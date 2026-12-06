import os
import sys
from io import BytesIO
from types import ModuleType

from app import create_app
from app import ensure_schema_compatibility
from app.extensions import db
from app.models import AdminSession, AdminUser, Customer, LoyaltyAccount, LoyaltySettings, Order, Product
from sqlalchemy import text
from werkzeug.security import generate_password_hash


def provision_test_admin(client, monkeypatch, email='route-test-admin@example.com'):
    monkeypatch.setenv('ADMIN_PROVISION_TOKEN', 'route-test-provision-secret')
    monkeypatch.setenv('ADMIN_ALLOWED_EMAILS', email)
    provision = client.post(
        '/api/auth/provision-admin',
        headers={'X-Admin-Provision-Token': 'route-test-provision-secret'},
        json={
            'email': email,
            'password': 'RouteTestPass123!',
            'full_name': 'Route Test Admin',
        },
    )
    assert provision.status_code == 201
    login = client.post('/api/auth/login', json={
        'email': email,
        'password': 'RouteTestPass123!',
    })
    assert login.status_code == 200
    return {'Authorization': f"Bearer {login.get_json()['token']}"}


def test_production_cors_preflight():
    app = create_app()
    client = app.test_client()

    response = client.options(
        '/api/products',
        headers={
            'Origin': 'https://pazurifish.com',
            'Access-Control-Request-Method': 'GET',
            'Access-Control-Request-Headers': 'accept,authorization,content-type',
        },
    )
    assert response.status_code == 200
    assert response.headers['Access-Control-Allow-Origin'] == 'https://pazurifish.com'
    assert 'GET' in response.headers['Access-Control-Allow-Methods']
    allowed_headers = response.headers['Access-Control-Allow-Headers'].lower()
    assert 'authorization' in allowed_headers
    assert 'content-type' in allowed_headers


def test_unapproved_cors_origin_is_not_returned():
    app = create_app()
    client = app.test_client()

    response = client.get(
        '/api/products',
        headers={'Origin': 'https://unapproved.example'},
    )
    assert response.status_code == 200
    assert 'Access-Control-Allow-Origin' not in response.headers


def test_health_check():
    app = create_app()
    client = app.test_client()

    response = client.get('/api/health')
    assert response.status_code == 200
    assert response.get_json()['status'] == 'ok'


def test_product_list_endpoint():
    app = create_app()
    client = app.test_client()

    response = client.get('/api/products')
    assert response.status_code == 200
    payload = response.get_json()
    assert 'products' in payload
    assert isinstance(payload['products'], list)


def test_order_creation_calculates_subtotal_and_reference():
    app = create_app()
    client = app.test_client()

    response = client.post(
        '/api/orders',
        json={
            'items': [
                {'product_id': 1, 'name': 'Fresh Whole Tilapia', 'price': 650, 'quantity': 2},
                {'product_id': 2, 'name': 'Fresh Juice', 'price': 250, 'quantity': 1},
            ],
            'delivery_area': 'Langata',
            'customer': {'name': 'Jane', 'phone': '+254700000001'},
        },
    )

    assert response.status_code == 201
    payload = response.get_json()['order']
    assert payload['subtotal'] == 1550
    assert payload['delivery_area'] == 'Langata'
    assert 'order_number' in payload
    assert payload['status'] == 'PENDING_CONFIRMATION'


def test_latest_orders_requires_admin_and_reports_new_order_cursor(monkeypatch):
    app = create_app()
    client = app.test_client()

    unauthorized = client.get('/api/orders/latest')
    assert unauthorized.status_code == 401

    monkeypatch.setenv('ADMIN_PROVISION_TOKEN', 'order-alert-provision-secret')
    monkeypatch.setenv('ADMIN_ALLOWED_EMAILS', 'order-alert-admin@example.com')
    provision = client.post(
        '/api/auth/provision-admin',
        headers={'X-Admin-Provision-Token': 'order-alert-provision-secret'},
        json={
            'email': 'order-alert-admin@example.com',
            'password': 'ChangeMe123!',
            'full_name': 'Order Alert Admin',
        },
    )
    assert provision.status_code == 201
    login = client.post('/api/auth/login', json={
        'email': 'order-alert-admin@example.com',
        'password': 'ChangeMe123!',
    })
    assert login.status_code == 200
    headers = {'Authorization': f"Bearer {login.get_json()['token']}"}

    with app.app_context():
        baseline_order = Order(order_number='PF-ORDER-ALERT-BASELINE')
        db.session.add(baseline_order)
        db.session.commit()
        baseline_id = baseline_order.id

    baseline = client.get('/api/orders/latest', headers=headers)
    assert baseline.status_code == 200
    assert baseline.get_json() == {
        'latestOrderId': baseline_id,
        'newOrdersCount': 0,
    }

    with app.app_context():
        new_order = Order(order_number='PF-ORDER-ALERT-NEW')
        db.session.add(new_order)
        db.session.commit()
        new_order_id = new_order.id

    updated = client.get(f'/api/orders/latest?after_id={baseline_id}', headers=headers)
    assert updated.status_code == 200
    assert updated.get_json() == {
        'latestOrderId': new_order_id,
        'newOrdersCount': 1,
    }

    assert client.get('/api/orders/latest?after_id=-1', headers=headers).status_code == 400
    assert client.get('/api/orders/latest?after_id=invalid', headers=headers).status_code == 400


def test_hero_and_offer_endpoints_expose_content():
    app = create_app()
    client = app.test_client()

    hero_response = client.get('/api/content/hero')
    offers_response = client.get('/api/offers')

    assert hero_response.status_code == 200
    assert 'hero' in hero_response.get_json()
    assert offers_response.status_code == 200
    assert isinstance(offers_response.get_json()['offers'], list)


def test_shop_categories_have_at_least_three_purchasable_products_and_hero_rotation():
    app = create_app()
    client = app.test_client()

    products = client.get('/api/products').get_json()['products']
    for category in ('Fish Butchery', 'Combos', 'Kitchen', 'Drinks'):
        category_products = [product for product in products if product['category'] == category]
        assert len(category_products) >= 3
        assert all(not product['demo_only'] for product in category_products)
        assert all(product['price'] > 0 and product['image_url'] and product['stock_quantity'] > 0 for product in category_products)
        assert len({product['id'] for product in category_products}) == len(category_products)

    slides = client.get('/api/content/hero').get_json()['slides']
    assert len(slides) >= 6
    assert len({slide['image_url'] for slide in slides}) >= 6


def test_seeded_category_products_can_be_ordered():
    app = create_app()
    client = app.test_client()
    product = next(
        product for product in client.get('/api/products').get_json()['products']
        if product['category'] == 'Combos'
    )

    response = client.post(
        '/api/orders',
        json={
            'items': [{'product_id': product['id'], 'quantity': 1}],
            'customer': {'name': 'Jane Doe', 'phone': '+254700000001'},
        },
    )

    assert response.status_code == 201
    assert response.get_json()['order']['items'][0]['product_name'] == product['name']


def test_admin_login_requires_valid_credentials():
    app = create_app()
    client = app.test_client()

    bad_response = client.post('/api/auth/login', json={'email': 'wrong@example.com', 'password': 'badpass'})
    assert bad_response.status_code == 403

    os.environ['ADMIN_PROVISION_TOKEN'] = 'test-provision-secret'
    provision = client.post('/api/auth/provision-admin', headers={'X-Admin-Provision-Token': 'test-provision-secret'}, json={
        'email': 'ien@gmail.com',
        'password': 'ChangeMe123!',
        'full_name': 'Ian',
    })
    assert provision.status_code == 201
    good_response = client.post('/api/auth/login', json={'email': 'ien@gmail.com', 'password': 'ChangeMe123!'})
    assert good_response.status_code == 200
    payload = good_response.get_json()
    assert 'token' in payload
    token = payload['token']
    assert client.get('/api/auth/me', headers={'Authorization': f'Bearer {token}'}).status_code == 200
    assert client.post('/api/auth/logout', headers={'Authorization': f'Bearer {token}'}).status_code == 200
    assert client.get('/api/auth/me', headers={'Authorization': f'Bearer {token}'}).status_code == 401


def test_category_delete_deactivates_instead_of_removing_record(monkeypatch):
    app = create_app()
    client = app.test_client()
    headers = provision_test_admin(client, monkeypatch)

    created = client.post('/api/admin/categories', headers=headers, json={
        'name': 'Route Test Category',
        'description': 'Category description',
    })
    assert created.status_code == 201
    category_id = created.get_json()['category']['id']
    assert created.get_json()['category']['description'] == 'Category description'

    deleted = client.delete(f'/api/admin/categories/{category_id}', headers=headers)
    assert deleted.status_code == 200
    assert deleted.get_json()['deleted'] is True
    admin_categories = client.get('/api/admin/categories', headers=headers).get_json()['categories']
    assert next(item for item in admin_categories if item['id'] == category_id)['is_active'] is False
    public_categories = client.get('/api/categories').get_json()['categories']
    assert all(item['id'] != category_id for item in public_categories)


def test_deal_prices_are_validated_and_discount_is_derived(monkeypatch):
    app = create_app()
    client = app.test_client()
    headers = provision_test_admin(client, monkeypatch)

    invalid = client.post('/api/admin/deals', headers=headers, json={
        'title': 'Invalid Route Test Deal',
        'original_price': 100,
        'deal_price': 120,
    })
    assert invalid.status_code == 400

    created = client.post('/api/admin/deals', headers=headers, json={
        'title': 'Route Test Deal',
        'original_price': 100,
        'deal_price': 75,
    })
    assert created.status_code == 201
    deal = created.get_json()['deal']
    assert deal['discount_info'] == 'Save KSh 25.00 (25% off)'

    invalid_update = client.put(
        f"/api/admin/deals/{deal['id']}",
        headers=headers,
        json={'deal_price': 101},
    )
    assert invalid_update.status_code == 400


def test_upload_requires_matching_image_signature_and_keeps_local_fallback(
    monkeypatch, tmp_path
):
    app = create_app()
    app.instance_path = str(tmp_path)
    client = app.test_client()
    headers = provision_test_admin(client, monkeypatch)
    monkeypatch.delenv('CLOUDINARY_CLOUD_NAME', raising=False)
    monkeypatch.delenv('CLOUDINARY_API_KEY', raising=False)
    monkeypatch.delenv('CLOUDINARY_API_SECRET', raising=False)

    mismatch = client.post(
        '/api/admin/uploads',
        headers=headers,
        data={'file': (BytesIO(b'not an image'), 'image.png')},
        content_type='multipart/form-data',
    )
    assert mismatch.status_code == 400

    uploaded = client.post(
        '/api/admin/uploads',
        headers=headers,
        data={'file': (BytesIO(b'\x89PNG\r\n\x1a\n' + b'\x00' * 16), 'image.png')},
        content_type='multipart/form-data',
    )
    assert uploaded.status_code == 201
    image_url = uploaded.get_json()['image_url']
    assert '/api/uploads/' in image_url
    filename = image_url.rsplit('/', 1)[-1]
    assert (tmp_path / 'uploads' / filename).is_file()


def test_upload_uses_cloudinary_when_configured(monkeypatch):
    app = create_app()
    client = app.test_client()
    headers = provision_test_admin(client, monkeypatch)
    monkeypatch.setenv('CLOUDINARY_CLOUD_NAME', 'test-cloud')
    monkeypatch.setenv('CLOUDINARY_API_KEY', 'test-key')
    monkeypatch.setenv('CLOUDINARY_API_SECRET', 'test-secret')

    cloudinary = ModuleType('cloudinary')
    cloudinary.__path__ = []
    cloudinary.config = lambda **kwargs: None
    uploader = ModuleType('cloudinary.uploader')
    uploader.upload = lambda image, **kwargs: {
        'secure_url': 'https://images.example.test/test.png',
        'public_id': 'pazuri-website/test',
    }
    cloudinary.uploader = uploader
    monkeypatch.setitem(sys.modules, 'cloudinary', cloudinary)
    monkeypatch.setitem(sys.modules, 'cloudinary.uploader', uploader)

    uploaded = client.post(
        '/api/admin/uploads',
        headers=headers,
        data={'file': (BytesIO(b'\x89PNG\r\n\x1a\n' + b'\x00' * 16), 'image.png')},
        content_type='multipart/form-data',
    )

    assert uploaded.status_code == 201
    assert uploaded.get_json()['image_url'] == 'https://images.example.test/test.png'
    assert uploaded.get_json()['public_id'] == 'pazuri-website/test'


def test_admin_login_migrates_legacy_admin_sessions_table():
    app = create_app()
    client = app.test_client()

    with app.app_context():
        db.session.execute(text('DROP TABLE admin_sessions'))
        db.session.execute(text('''
            CREATE TABLE admin_sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                token VARCHAR(255) UNIQUE NOT NULL,
                expires_at TIMESTAMP NOT NULL,
                created_at TIMESTAMP
            )
        '''))
        db.session.add(AdminUser(
            email='ien@gmail.com',
            full_name='Ian',
            role='administrator',
            password_hash=generate_password_hash('ChangeMe123!'),
        ))
        db.session.commit()
        ensure_schema_compatibility()

    response = client.post('/api/auth/login', json={
        'email': 'ien@gmail.com',
        'password': 'ChangeMe123!',
    })

    assert response.status_code == 200
    with app.app_context():
        session = AdminSession.query.filter_by(token=response.get_json()['token']).first()
        assert session is not None
        assert session.admin_id is not None


def test_admin_password_environment_variable_bootstraps_login(monkeypatch):
    monkeypatch.setenv('ADMIN_PASSWORD', 'deployment-test-password')
    monkeypatch.setenv('ADMIN_ALLOWED_EMAILS', 'ien@gmail.com')
    app = create_app()
    client = app.test_client()

    response = client.post('/api/auth/login', json={
        'email': 'ien@gmail.com',
        'password': 'deployment-test-password',
    })

    assert response.status_code == 200
    assert 'token' in response.get_json()


def test_configured_admin_can_register_login_and_access_session(monkeypatch):
    monkeypatch.setenv('ADMIN_ALLOWED_EMAILS', 'configured-admin@example.com')
    app = create_app()
    client = app.test_client()

    denied_registration = client.post('/api/auth/register', json={
        'full_name': 'Former Administrator',
        'email': 'ian@gmail.com',
        'password': 'FormerPass123!',
    })
    assert denied_registration.status_code == 403

    registration = client.post('/api/auth/register', json={
        'full_name': 'Configured Administrator',
        'email': 'configured-admin@example.com',
        'password': 'ConfiguredPass123!',
    })
    assert registration.status_code == 201

    login = client.post('/api/auth/login', json={
        'email': 'configured-admin@example.com',
        'password': 'ConfiguredPass123!',
    })
    assert login.status_code == 200

    session = client.get('/api/auth/me', headers={
        'Authorization': f"Bearer {login.get_json()['token']}",
    })
    assert session.status_code == 200
    assert session.get_json()['user']['email'] == 'configured-admin@example.com'


def test_existing_admin_can_login_when_not_in_default_allowlist(monkeypatch):
    monkeypatch.delenv('ADMIN_ALLOWED_EMAILS', raising=False)
    app = create_app()
    client = app.test_client()

    with app.app_context():
        db.session.add(AdminUser(
            email='legacy-admin@example.com',
            full_name='Legacy Administrator',
            role='administrator',
            password_hash=generate_password_hash('LegacyPass123!'),
        ))
        db.session.commit()

    response = client.post('/api/auth/login', json={
        'email': 'legacy-admin@example.com',
        'password': 'LegacyPass123!',
    })

    assert response.status_code == 200
    assert 'token' in response.get_json()
    session = client.get('/api/auth/me', headers={
        'Authorization': f"Bearer {response.get_json()['token']}",
    })
    assert session.status_code == 200
    assert session.get_json()['user']['email'] == 'legacy-admin@example.com'


def test_admin_login_upgrades_legacy_null_password_hash(monkeypatch):
    monkeypatch.setenv('ADMIN_PASSWORD', 'deployment-test-password')
    monkeypatch.setenv('ADMIN_ALLOWED_EMAILS', 'ien@gmail.com')
    app = create_app()
    client = app.test_client()

    with app.app_context():
        db.session.execute(text('PRAGMA foreign_keys=OFF'))
        db.session.commit()
        db.session.execute(text('DROP TABLE admin_users'))
        db.session.execute(text('''
            CREATE TABLE admin_users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email VARCHAR(200) UNIQUE NOT NULL,
                full_name VARCHAR(200),
                role VARCHAR(80),
                created_at TIMESTAMP
            )
        '''))
        db.session.execute(text('''
            INSERT INTO admin_users (email, full_name, role)
            VALUES ('ien@gmail.com', 'Legacy Admin', 'administrator')
        '''))
        db.session.commit()
        ensure_schema_compatibility()

    response = client.post('/api/auth/login', json={
        'email': 'ien@gmail.com',
        'password': 'deployment-test-password',
    })

    assert response.status_code == 200
    assert 'token' in response.get_json()


def test_customer_registration_creates_loyalty_account_and_normalizes_kenyan_phone():
    app = create_app()
    client = app.test_client()

    response = client.post('/api/customer/register', json={
        'full_name': 'Jane Doe',
        'phone': '0712345678',
        'pin': '1234',
        'confirm_pin': '1234',
    })

    assert response.status_code == 201
    payload = response.get_json()
    assert payload['customer']['full_name'] == 'Jane Doe'
    assert payload['customer']['phone'] == '254712345678'
    assert payload['loyalty']['available_points'] == 0

    assert client.post('/api/customer/register', json={
        'full_name': 'Jane Doe',
        'phone': '+254712345678',
        'pin': '1234',
        'confirm_pin': '1234',
    }).status_code == 409
    assert client.post('/api/customer/register', json={
        'full_name': 'Invalid Phone',
        'phone': '071234567',
        'pin': '1234',
        'confirm_pin': '1234',
    }).status_code == 400


def test_authenticated_customer_can_restore_loyalty_account():
    app = create_app()
    client = app.test_client()

    assert client.get('/api/loyalty/account').status_code == 401

    registration = client.post('/api/customer/register', json={
        'full_name': 'Rewards Customer',
        'phone': '0712345678',
        'pin': '1234',
        'confirm_pin': '1234',
    })
    assert registration.status_code == 201
    registration_data = registration.get_json()

    response = client.get('/api/loyalty/account', headers={
        'Authorization': f"Bearer {registration_data['token']}",
    })

    assert response.status_code == 200
    payload = response.get_json()
    assert payload['account']['customer_id'] == registration_data['customer']['id']
    assert payload['settings']
    assert payload['has_consented'] is False


def test_customer_login_accepts_legacy_phone_format():
    app = create_app()
    client = app.test_client()

    with app.app_context():
        customer = Customer(
            full_name='Legacy Customer',
            phone='0712345678',
            pin_hash=generate_password_hash('1234'),
            is_active=True,
        )
        db.session.add(customer)
        db.session.flush()
        db.session.add(LoyaltyAccount(
            customer_id=customer.id,
            customer_name='Legacy Customer',
            phone='0712345678',
        ))
        db.session.commit()

    response = client.post('/api/customer/login', json={
        'phone': '0712345678',
        'pin': '1234',
    })

    assert response.status_code == 200
    assert response.get_json()['customer']['phone'] == '0712345678'


def test_loyalty_endpoints_upgrade_legacy_loyalty_tables():
    app = create_app()
    client = app.test_client()

    with app.app_context():
        db.session.execute(text('PRAGMA foreign_keys=OFF'))
        db.session.execute(text('DROP TABLE loyalty_accounts'))
        db.session.execute(text('DROP TABLE loyalty_settings'))
        db.session.execute(text('''
            CREATE TABLE loyalty_accounts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                customer_name VARCHAR(200),
                phone VARCHAR(80) UNIQUE NOT NULL,
                available_points INTEGER DEFAULT 0,
                total_earned INTEGER DEFAULT 0,
                total_redeemed INTEGER DEFAULT 0,
                is_active BOOLEAN DEFAULT 1,
                last_activity_at TIMESTAMP,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        '''))
        db.session.execute(text('''
            CREATE TABLE loyalty_settings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                key VARCHAR(100) UNIQUE NOT NULL,
                value TEXT DEFAULT '',
                description TEXT DEFAULT '',
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        '''))
        db.session.commit()
        ensure_schema_compatibility()

    settings_response = client.get('/api/loyalty/settings')
    assert settings_response.status_code == 200
    assert settings_response.get_json()['settings']['programme_active'] is True

    registration = client.post('/api/customer/register', json={
        'full_name': 'Legacy Schema Customer',
        'phone': '0712345678',
        'pin': '1234',
        'confirm_pin': '1234',
    })
    assert registration.status_code == 201
    assert registration.get_json()['loyalty']['available_points'] == 0


def test_loyalty_admin_routes_and_earn_are_protected():
    app = create_app()
    client = app.test_client()

    assert client.get('/api/loyalty/overview').status_code == 401
    assert client.get('/api/loyalty/customers').status_code == 401
    assert client.post('/api/loyalty/earn', json={
        'account_id': 1,
        'points': 10,
    }).status_code == 401
    assert client.post('/api/loyalty/redeem', json={
        'account_id': 1,
        'points': 1,
    }).status_code == 401


def test_checkout_loyalty_redemption_is_idempotent_and_released_on_cancellation():
    app = create_app()
    client = app.test_client()
    registration = client.post('/api/customer/register', json={
        'full_name': 'Rewards Customer',
        'phone': '0712345678',
        'pin': '1234',
        'confirm_pin': '1234',
    })
    assert registration.status_code == 201
    customer_token = registration.get_json()['token']

    product = client.get('/api/products/1').get_json()['product']
    with app.app_context():
        db_product = db.session.get(Product, product['id'])
        db_product.discount_price = 0
        account = LoyaltyAccount.query.filter_by(customer_id=registration.get_json()['customer']['id']).first()
        account.available_points = 20
        settings = LoyaltySettings.query.first()
        if settings is None:
            settings = LoyaltySettings()
            db.session.add(settings)
        settings.point_value_kes = 100
        settings.min_redemption_points = 2
        settings.max_redemption_percent = 50
        db.session.commit()

    order_data = {
        'idempotency_key': 'loyalty-redemption-cancel-test',
        'items': [{'product_id': product['id'], 'quantity': 1}],
        'customer': {'name': 'Rewards Customer', 'phone': '0712345678'},
        'loyalty_points': 2,
    }
    created = client.post('/api/orders', headers={
        'Authorization': f'Bearer {customer_token}',
    }, json=order_data)
    assert created.status_code == 201
    order = created.get_json()['order']
    assert order['discount'] == 200
    assert order['total'] == order['subtotal'] - 200

    repeated = client.post('/api/orders', headers={
        'Authorization': f'Bearer {customer_token}',
    }, json=order_data)
    assert repeated.status_code == 200
    assert repeated.get_json()['duplicate'] is True
    with app.app_context():
        account = LoyaltyAccount.query.filter_by(customer_id=registration.get_json()['customer']['id']).first()
        assert account.available_points == 18

    os.environ['ADMIN_PROVISION_TOKEN'] = 'test-loyalty-provision-secret'
    provisioned = client.post('/api/auth/provision-admin', headers={
        'X-Admin-Provision-Token': 'test-loyalty-provision-secret',
    }, json={'email': 'ien@gmail.com', 'password': 'ChangeMe123!'})
    assert provisioned.status_code == 201
    login = client.post('/api/auth/login', json={
        'email': 'ien@gmail.com',
        'password': 'ChangeMe123!',
    })
    assert login.status_code == 200
    admin_token = login.get_json()['token']
    cancelled = client.put(f"/api/admin/orders/{order['id']}/status", headers={
        'Authorization': f'Bearer {admin_token}',
    }, json={'status': 'CANCELLED'})
    assert cancelled.status_code == 200

    with app.app_context():
        account = LoyaltyAccount.query.filter_by(customer_id=registration.get_json()['customer']['id']).first()
        assert account.available_points == 20


def test_pos_sales_require_admin_and_use_database_prices():
    app = create_app()
    client = app.test_client()

    product = client.get('/api/products/1').get_json()['product']
    with app.app_context():
        db_product = db.session.get(Product, product['id'])
        db_product.discount_price = 0
        db.session.commit()

    denied = client.post('/api/pos/sales', json={
        'items': [{'product_id': product['id'], 'quantity': 1, 'price': 1}],
        'total': 1,
    })
    assert denied.status_code == 401

    os.environ['ADMIN_PROVISION_TOKEN'] = 'test-pos-provision-secret'
    client.post('/api/auth/provision-admin', headers={
        'X-Admin-Provision-Token': 'test-pos-provision-secret',
    }, json={'email': 'ien@gmail.com', 'password': 'ChangeMe123!'})
    login = client.post('/api/auth/login', json={
        'email': 'ien@gmail.com',
        'password': 'ChangeMe123!',
    })
    token = login.get_json()['token']

    created = client.post('/api/pos/sales', headers={
        'Authorization': f'Bearer {token}',
    }, json={
        'items': [{'product_id': product['id'], 'quantity': 1, 'price': 1}],
        'discount': 0,
        'total': 1,
    })
    assert created.status_code == 201
    sale = created.get_json()['sale']
    assert sale['items'][0]['unit_price'] == product['price']
    assert sale['total'] == product['price']


def test_product_detail_endpoint_uses_database_id():
    app = create_app()
    client = app.test_client()

    response = client.get('/api/products/1')
    assert response.status_code == 200
    payload = response.get_json()['product']
    assert payload['id'] == 1
    assert 'name' in payload


def test_product_update_preserves_zero_values_and_rejects_invalid_numbers():
    app = create_app()
    client = app.test_client()

    os.environ['ADMIN_PROVISION_TOKEN'] = 'test-product-numeric-provision-secret'
    provisioned = client.post('/api/auth/provision-admin', headers={
        'X-Admin-Provision-Token': 'test-product-numeric-provision-secret',
    }, json={'email': 'ien@gmail.com', 'password': 'ChangeMe123!'})
    assert provisioned.status_code == 201
    login = client.post('/api/auth/login', json={
        'email': 'ien@gmail.com',
        'password': 'ChangeMe123!',
    })
    token = login.get_json()['token']
    headers = {'Authorization': f'Bearer {token}'}

    updated = client.put('/api/products/1', headers=headers, json={
        'selling_price': 0,
        'cost_price': 0,
        'stock_quantity': 0,
        'minimum_stock': 0,
        'discount_price': 0,
    })
    assert updated.status_code == 200
    product = updated.get_json()['product']
    assert product['selling_price'] == 0
    assert product['cost_price'] == 0
    assert product['stock_quantity'] == 0
    assert product['minimum_stock'] == 0
    assert product['discount_price'] == 0

    invalid_price = client.put('/api/products/1', headers=headers, json={'selling_price': 'NaN'})
    invalid_stock = client.put('/api/products/1', headers=headers, json={'stock_quantity': 1.5})
    assert invalid_price.status_code == 400
    assert invalid_stock.status_code == 400
    assert client.get('/api/products/1').get_json()['product']['selling_price'] == 0


def test_order_reduces_stock_and_blocks_over_quantity():
    app = create_app()
    client = app.test_client()

    product_response = client.get('/api/products/1')
    product = product_response.get_json()['product']
    product_before = product['stock_quantity']
    with app.app_context():
        db_product = db.session.get(Product, product['id'])
        db_product.discount_price = 0
        db.session.commit()

    order_response = client.post(
        '/api/orders',
        json={
            'items': [{'product_id': 1, 'quantity': 2, 'price': 650}],
            'customer': {'name': 'Jane Doe', 'phone': '+254700000001'},
        },
    )
    assert order_response.status_code == 201
    order = order_response.get_json()['order']
    assert order['items'][0]['unit_price'] == product['price']

    updated_product = client.get('/api/products/1').get_json()['product']
    assert updated_product['stock_quantity'] == product_before - 2

    blocked_response = client.post(
        '/api/orders',
        json={
            'items': [{'product_id': 1, 'quantity': 999, 'price': 650}],
            'customer': {'name': 'Jane Doe', 'phone': '+254700000001'},
        },
    )
    assert blocked_response.status_code == 400


def test_admin_sales_report_requires_authentication():
    app = create_app()
    client = app.test_client()

    response = client.get('/api/admin/reports/sales')
    assert response.status_code == 401


def test_admin_can_assign_kitchen_serving_sizes():
    app = create_app()
    client = app.test_client()

    os.environ['ADMIN_PROVISION_TOKEN'] = 'test-provision-secret'
    client.post('/api/auth/provision-admin', headers={'X-Admin-Provision-Token': 'test-provision-secret'}, json={
        'email': 'ien@gmail.com',
        'password': 'ChangeMe123!',
    })
    login = client.post('/api/auth/login', json={
        'email': 'ien@gmail.com',
        'password': 'ChangeMe123!',
    })
    token = login.get_json()['token']
    headers = {'Authorization': f'Bearer {token}'}

    response = client.post('/api/products', headers=headers, json={
        'sku': 'TEST-KITCHEN-1',
        'name': 'Test Family Meal',
        'description': 'A test kitchen menu item.',
        'category': 'Kitchen',
        'selling_price': 900,
        'unit': 'per platter',
        'stock_quantity': 5,
        'is_available': True,
        'featured': True,
        'status': 'Active',
        'serving_sizes': ['2–3 People', '4–5 People'],
    })
    assert response.status_code == 201
    product = response.get_json()['product']
    assert product['serving_sizes'] == ['2–3 People', '4–5 People']
    assert product['featured'] is True


def test_order_tracking_returns_sanitized_order_and_generated_tracking_number():
    app = create_app()
    client = app.test_client()
    created = client.post('/api/orders', json={
        'idempotency_key': 'frontend-tracking-test',
        'items': [{'product_id': 1, 'quantity': 1, 'price': 650}],
        'customer': {'name': 'Private Customer', 'phone': '+254700000001'},
    })
    assert created.status_code == 201
    order = created.get_json()['order']
    tracking_number = order['tracking_number']
    assert tracking_number.startswith('PAZ-')

    tracked = client.get(f'/api/orders/tracking/{tracking_number}')
    assert tracked.status_code == 200
    payload = tracked.get_json()['order']
    assert payload['tracking_number'] == tracking_number
    assert 'customer_name' not in payload
    assert 'customer_phone' not in payload
    assert payload['items']
