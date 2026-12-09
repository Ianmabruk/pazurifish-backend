import os

os.environ['DATABASE_URL'] = 'sqlite:///:memory:'
os.environ['ADMIN_ALLOWED_EMAILS'] = 'ian@gmail.com,dickson@gmail.com,noah@gmail.com'

from app import create_app
from app.extensions import db
from app.models import Product


def _admin_client(monkeypatch):
    app = create_app()
    client = app.test_client()
    monkeypatch.setenv('ADMIN_PROVISION_TOKEN', 'bulk-delete-test-provision')
    provision = client.post(
        '/api/auth/provision-admin',
        headers={'X-Admin-Provision-Token': 'bulk-delete-test-provision'},
        json={
            'email': 'ian@gmail.com',
            'password': 'ChangeMe123!',
            'full_name': 'Test Administrator',
        },
    )
    assert provision.status_code == 201
    login = client.post('/api/auth/login', json={
        'email': 'ian@gmail.com',
        'password': 'ChangeMe123!',
    })
    assert login.status_code == 200
    return app, client, {'Authorization': f"Bearer {login.get_json()['token']}"}


def _create_products(count, prefix='BULK'):
    products = []
    for index in range(count):
        products.append(Product(
            sku=f'{prefix}-{index:03d}',
            name=f'Bulk Product {index}',
            description='Created for bulk deletion testing.',
            category='Raw Fish Butchery',
            selling_price=500,
            stock_quantity=10,
            image_url=f'https://res.cloudinary.com/test/image/upload/v1/{prefix.lower()}-{index}.jpg',
        ))
    return products


def test_bulk_delete_two_products(monkeypatch):
    app, client, headers = _admin_client(monkeypatch)
    with app.app_context():
        products = _create_products(2)
        db.session.add_all(products)
        db.session.commit()
        ids = [p.id for p in products]

    response = client.post('/api/admin/products/bulk-delete', headers=headers, json={
        'product_ids': ids,
        'confirmation': 'DELETE PRODUCTS PERMANENTLY',
    })
    assert response.status_code == 200
    payload = response.get_json()
    assert payload['deleted_count'] == 2
    assert set(payload['deleted_ids']) == set(ids)

    with app.app_context():
        assert Product.query.filter(Product.id.in_(ids)).count() == 0


def test_bulk_delete_five_products(monkeypatch):
    app, client, headers = _admin_client(monkeypatch)
    with app.app_context():
        products = _create_products(5, prefix='FIVE')
        db.session.add_all(products)
        db.session.commit()
        ids = [p.id for p in products]

    response = client.post('/api/admin/products/bulk-delete', headers=headers, json={
        'product_ids': ids,
        'confirmation': 'DELETE PRODUCTS PERMANENTLY',
    })
    assert response.status_code == 200
    payload = response.get_json()
    assert payload['deleted_count'] == 5
    assert set(payload['deleted_ids']) == set(ids)

    with app.app_context():
        assert Product.query.filter(Product.id.in_(ids)).count() == 0


def test_bulk_delete_ten_or_more_products(monkeypatch):
    app, client, headers = _admin_client(monkeypatch)
    with app.app_context():
        products = _create_products(12, prefix='TEN')
        db.session.add_all(products)
        db.session.commit()
        ids = [p.id for p in products]

    response = client.post('/api/admin/products/bulk-delete', headers=headers, json={
        'product_ids': ids,
        'confirmation': 'DELETE PRODUCTS PERMANENTLY',
    })
    assert response.status_code == 200
    payload = response.get_json()
    assert payload['deleted_count'] == 12
    assert set(payload['deleted_ids']) == set(ids)

    with app.app_context():
        assert Product.query.filter(Product.id.in_(ids)).count() == 0


def test_bulk_delete_empty_selection_is_rejected(monkeypatch):
    app, client, headers = _admin_client(monkeypatch)

    response = client.post('/api/admin/products/bulk-delete', headers=headers, json={
        'product_ids': [],
        'confirmation': 'DELETE PRODUCTS PERMANENTLY',
    })
    assert response.status_code == 400


def test_bulk_delete_invalid_and_missing_ids_are_reported_accurately(monkeypatch):
    app, client, headers = _admin_client(monkeypatch)
    with app.app_context():
        real = Product(sku='BULK-REAL-1', name='Real Product', description='x', category='Raw Fish Butchery', selling_price=500, stock_quantity=5)
        db.session.add(real)
        db.session.commit()
        real_id = real.id

    response = client.post('/api/admin/products/bulk-delete', headers=headers, json={
        'product_ids': [real_id, 999991, 999992, -5],
        'confirmation': 'DELETE PRODUCTS PERMANENTLY',
    })
    assert response.status_code == 400  # -5 is not a positive integer

    response = client.post('/api/admin/products/bulk-delete', headers=headers, json={
        'product_ids': [real_id, 999991, 999992],
        'confirmation': 'DELETE PRODUCTS PERMANENTLY',
    })
    assert response.status_code == 200
    payload = response.get_json()
    assert payload['deleted_count'] == 1
    assert real_id in payload['deleted_ids']
    assert 999991 in payload.get('skipped_ids', [])
    assert 999992 in payload.get('skipped_ids', [])
    assert any(failure['id'] == 999991 and failure['reason'] == 'Product does not exist.' for failure in payload.get('failed', []))

    with app.app_context():
        assert db.session.get(Product, real_id) is None


def test_bulk_delete_already_deleted_products_are_handled_safely(monkeypatch):
    app, client, headers = _admin_client(monkeypatch)
    with app.app_context():
        product = Product(sku='BULK-ALREADY-1', name='Already Deleted', description='x', category='Raw Fish Butchery', selling_price=500, stock_quantity=5)
        db.session.add(product)
        db.session.commit()
        product_id = product.id
        db.session.delete(product)
        db.session.commit()

    response = client.post('/api/admin/products/bulk-delete', headers=headers, json={
        'product_ids': [product_id],
        'confirmation': 'DELETE PRODUCTS PERMANENTLY',
    })
    assert response.status_code == 200
    payload = response.get_json()
    assert payload['deleted_count'] == 0
    assert product_id in payload.get('skipped_ids', [])
    assert any(failure['id'] == product_id and failure['reason'] == 'Product does not exist.' for failure in payload.get('failed', []))


def test_bulk_delete_unauthorized_request_is_rejected(monkeypatch):
    app, client, headers = _admin_client(monkeypatch)

    response = client.post('/api/admin/products/bulk-delete', json={
        'product_ids': [1],
        'confirmation': 'DELETE PRODUCTS PERMANENTLY',
    })
    assert response.status_code == 401


def test_bulk_delete_duplicate_submission_is_idempotent(monkeypatch):
    app, client, headers = _admin_client(monkeypatch)
    with app.app_context():
        products = _create_products(3, prefix='IDEMP')
        db.session.add_all(products)
        db.session.commit()
        ids = [p.id for p in products]

    first = client.post('/api/admin/products/bulk-delete', headers=headers, json={
        'product_ids': ids,
        'confirmation': 'DELETE PRODUCTS PERMANENTLY',
    })
    assert first.status_code == 200
    assert first.get_json()['deleted_count'] == 3

    second = client.post('/api/admin/products/bulk-delete', headers=headers, json={
        'product_ids': ids,
        'confirmation': 'DELETE PRODUCTS PERMANENTLY',
    })
    assert second.status_code == 200
    payload = second.get_json()
    assert payload['deleted_count'] == 0
    assert set(payload.get('skipped_ids', [])) == set(ids)

    with app.app_context():
        assert Product.query.filter(Product.id.in_(ids)).count() == 0
