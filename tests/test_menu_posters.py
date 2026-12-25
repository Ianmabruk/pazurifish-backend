import io
import json
import os
from uuid import uuid4

from sqlalchemy import inspect, text

os.environ['DATABASE_URL'] = 'sqlite:///:memory:'
os.environ['ADMIN_ALLOWED_EMAILS'] = 'ian@gmail.com'

from app import create_app, ensure_schema_compatibility
from app.extensions import db
from app.models import AdminSetting, MenuPoster, Order, OrderItem
from app.routes import content as content_routes


def _admin_client(monkeypatch):
    app = create_app()
    client = app.test_client()
    monkeypatch.setenv('ADMIN_PROVISION_TOKEN', 'menu-poster-test-provision')
    provision = client.post(
        '/api/auth/provision-admin',
        headers={'X-Admin-Provision-Token': 'menu-poster-test-provision'},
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


def _poster_payload(**overrides):
    return {
        'title': 'Weekend Family Feast',
        'category': 'Promotions',
        'image_url': 'https://res.cloudinary.com/pazuri-test/image/upload/v1/family-feast.webp',
        'description': 'A shared menu for the whole family.',
        'price': 1800,
        'is_published': True,
        'display_order': 0,
        **overrides,
    }


def test_schema_upgrade_adds_nullable_menu_poster_order_reference():
    app = create_app()
    with app.app_context():
        db.session.execute(text('DROP TABLE order_items'))
        db.session.execute(text(
            'CREATE TABLE order_items ('
            'id INTEGER PRIMARY KEY, '
            'order_id INTEGER, '
            'product_id INTEGER, '
            'product_name VARCHAR(200), '
            'quantity INTEGER, '
            'unit_price FLOAT, '
            'total_price FLOAT'
            ')'
        ))
        db.session.commit()

        ensure_schema_compatibility()

        columns = {column['name'] for column in inspect(db.engine).get_columns('order_items')}
        assert {'variation_id', 'variation_name', 'menu_poster_id'}.issubset(columns)


def test_menu_poster_admin_operations_remain_independent(monkeypatch):
    app, client, headers = _admin_client(monkeypatch)
    with app.app_context():
        db.session.add(AdminSetting(
            key='featured_menu_config',
            value=json.dumps({
                'items': [{
                    'id': 8,
                    'name': 'Family Fish Combo',
                    'price': 2400,
                    'image_url': '/images/categories/combos/family-feast.jpg',
                    'visible': True,
                    'display_order': 1,
                }],
            }),
        ))
        db.session.commit()

    assert client.get('/api/admin/menu/posters').status_code == 401
    assert client.get('/api/menu/posters').get_json()['posters'] == []

    imported = client.post(
        '/api/admin/menu/posters/import-featured',
        headers=headers,
        json={'featured_menu_id': 8},
    )
    assert imported.status_code == 404

    created = client.post('/api/admin/menu/posters', headers=headers, json=_poster_payload(display_order=2))
    assert created.status_code == 201
    uploaded_poster = created.get_json()['poster']
    assert [poster['id'] for poster in client.get('/api/menu/posters').get_json()['posters']] == [
        uploaded_poster['id'],
    ]

    unpublished = client.put(
        f"/api/admin/menu/posters/{uploaded_poster['id']}",
        headers=headers,
        json=_poster_payload(is_published=False),
    )
    assert unpublished.status_code == 200
    assert client.get('/api/menu/posters').get_json()['posters'] == []

    deleted = client.delete(f"/api/admin/menu/posters/{uploaded_poster['id']}", headers=headers)
    assert deleted.status_code == 200
    assert client.get('/api/menu/posters').get_json()['posters'] == []
    with app.app_context():
        assert db.session.get(MenuPoster, uploaded_poster['id']).is_deleted is True
        stored_setting = db.session.query(AdminSetting).filter_by(key='featured_menu_config').one()
        assert json.loads(stored_setting.value)['items'][0]['name'] == 'Family Fish Combo'


def test_menu_upload_persists_cloudinary_url_and_publishes_to_customer_api(monkeypatch):
    app, client, headers = _admin_client(monkeypatch)
    uploaded_files = []
    cloudinary_url = 'https://res.cloudinary.com/pazuri-test/image/upload/v7/new-menu.webp'

    def fake_cloudinary_upload(image, *args, **kwargs):
        uploaded_files.append(image.filename)
        return cloudinary_url

    monkeypatch.setattr(content_routes, 'upload_image_file', fake_cloudinary_upload)
    upload = client.post(
        '/api/admin/uploads',
        headers=headers,
        data={'file': (io.BytesIO(b'image-bytes'), 'new-menu.webp')},
        content_type='multipart/form-data',
    )
    assert upload.status_code == 201
    assert uploaded_files == ['new-menu.webp']
    assert upload.get_json()['image_url'] == cloudinary_url

    created = client.post(
        '/api/admin/menu/posters',
        headers=headers,
        json=_poster_payload(title='New uploaded menu', image_url=upload.get_json()['image_url']),
    )
    assert created.status_code == 201
    poster = created.get_json()['poster']
    assert poster['is_published'] is True
    assert poster['image_url'] == cloudinary_url
    public_posters = client.get('/api/menu/posters').get_json()['posters']
    assert [item['image_url'] for item in public_posters] == [cloudinary_url]

    replacement_url = 'https://res.cloudinary.com/pazuri-test/image/upload/v8/replacement-menu.webp'
    updated = client.put(
        f"/api/admin/menu/posters/{poster['id']}",
        headers=headers,
        json=_poster_payload(title='New uploaded menu', image_url=replacement_url),
    )
    assert updated.status_code == 200
    with app.app_context():
        saved = db.session.get(MenuPoster, poster['id'])
        assert saved.image_url == replacement_url
    assert client.get('/api/menu/posters').get_json()['posters'][0]['image_url'] == replacement_url

    deleted = client.delete(f"/api/admin/menu/posters/{poster['id']}", headers=headers)
    assert deleted.status_code == 200
    assert client.get('/api/menu/posters').get_json()['posters'] == []


def test_menu_poster_order_uses_server_price_and_keeps_poster_reference(monkeypatch):
    app, client, headers = _admin_client(monkeypatch)
    created = client.post('/api/admin/menu/posters', headers=headers, json=_poster_payload(price=1800))
    assert created.status_code == 201
    poster = created.get_json()['poster']

    session_id = f'menu-poster-checkout-{uuid4()}'
    accepted = client.post('/api/legal/session/accept', json={
        'session_id': session_id,
        'terms_version': '1.0',
        'accepted': True,
    })
    assert accepted.status_code == 200
    response = client.post('/api/orders', json={
        'session_id': session_id,
        'privacy_acknowledged': True,
        'food_safety_acknowledged': True,
        'items': [{'poster_id': poster['id'], 'quantity': 2, 'unit_price': 1}],
        'customer': {'name': 'Jane Customer', 'phone': '+254700000001'},
    })

    assert response.status_code == 201, response.get_json()
    result = response.get_json()['order']
    assert result['subtotal'] == 3600
    assert result['items'] == [{
        'id': result['items'][0]['id'],
        'product_id': None,
        'menu_poster_id': poster['id'],
        'product_name': 'Weekend Family Feast',
        'quantity': 2,
        'unit_price': 1800.0,
        'total_price': 3600.0,
        'variation_id': None,
        'variation_name': '',
    }]
    with app.app_context():
        order = db.session.get(Order, result['id'])
        line = db.session.get(OrderItem, result['items'][0]['id'])
        assert order.payment_status == 'PENDING'
        assert line.menu_poster_id == poster['id']
