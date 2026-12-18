import json
import os
from uuid import uuid4

from sqlalchemy import inspect, text

os.environ['DATABASE_URL'] = 'sqlite:///:memory:'
os.environ['ADMIN_ALLOWED_EMAILS'] = 'ian@gmail.com'

from app import create_app, ensure_schema_compatibility
from app.extensions import db
from app.models import AdminSetting, MenuPoster, Order, OrderItem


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


def test_menu_poster_admin_operations_preserve_featured_menu_source(monkeypatch):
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
    assert imported.status_code == 201
    source_poster = imported.get_json()['poster']
    assert source_poster['source_type'] == 'featured_menu'
    assert source_poster['source_featured_menu_id'] == 8
    assert source_poster['image_url'] == '/images/categories/combos/family-feast.jpg'

    duplicate = client.post(
        '/api/admin/menu/posters/import-featured',
        headers=headers,
        json={'featured_menu_id': 8},
    )
    assert duplicate.status_code == 409

    created = client.post('/api/admin/menu/posters', headers=headers, json=_poster_payload(display_order=2))
    assert created.status_code == 201
    uploaded_poster = created.get_json()['poster']
    assert [poster['id'] for poster in client.get('/api/menu/posters').get_json()['posters']] == [
        source_poster['id'],
        uploaded_poster['id'],
    ]

    unpublished = client.put(
        f"/api/admin/menu/posters/{uploaded_poster['id']}",
        headers=headers,
        json=_poster_payload(is_published=False),
    )
    assert unpublished.status_code == 200
    assert [poster['id'] for poster in client.get('/api/menu/posters').get_json()['posters']] == [source_poster['id']]

    deleted = client.delete(f"/api/admin/menu/posters/{source_poster['id']}", headers=headers)
    assert deleted.status_code == 200
    assert client.get('/api/menu/posters').get_json()['posters'] == []
    with app.app_context():
        assert db.session.get(MenuPoster, source_poster['id']).is_deleted is True
        stored_setting = db.session.query(AdminSetting).filter_by(key='featured_menu_config').one()
        assert json.loads(stored_setting.value)['items'][0]['name'] == 'Family Fish Combo'

    restored = client.post(
        '/api/admin/menu/posters/import-featured',
        headers=headers,
        json={'featured_menu_id': 8},
    )
    assert restored.status_code == 201
    assert restored.get_json()['poster']['id'] == source_poster['id']
    assert restored.get_json()['restored'] is True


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
