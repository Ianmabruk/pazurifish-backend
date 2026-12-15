import os
from sqlalchemy import inspect, text

os.environ['DATABASE_URL'] = 'sqlite:///:memory:'
os.environ['ADMIN_ALLOWED_EMAILS'] = 'ian@gmail.com,dickson@gmail.com,noah@gmail.com'

from app import create_app, ensure_schema_compatibility
from app.extensions import db
from app.models import HeroContent


def _admin_client(monkeypatch):
    app = create_app()
    client = app.test_client()
    monkeypatch.setenv('ADMIN_PROVISION_TOKEN', 'hero-content-test-provision')
    provision = client.post(
        '/api/auth/provision-admin',
        headers={'X-Admin-Provision-Token': 'hero-content-test-provision'},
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


def _create_slide(client, headers, title, image_url, sort_order, is_published=True, **extra):
    payload = {
        'title': title,
        'subtitle': 'Fresh from Lake Victoria',
        'description': 'Admin-uploaded hero content.',
        'image_url': image_url,
        'cta_label': 'Shop Now',
        'cta_url': '/shop',
        'sort_order': sort_order,
        'is_published': is_published,
    }
    payload.update(extra)
    response = client.post('/api/admin/content/hero', headers=headers, json=payload)
    assert response.status_code == 201, response.get_json()
    return response.get_json()['slide']


def test_schema_compatibility_adds_missing_hero_content_columns():
    app = create_app()

    with app.app_context():
        db.session.execute(text('DROP TABLE hero_content'))
        db.session.execute(text(
            'CREATE TABLE hero_content ('
            'id INTEGER PRIMARY KEY, '
            'title VARCHAR(200), '
            'subtitle VARCHAR(200)'
            ')'
        ))
        db.session.commit()

        ensure_schema_compatibility()

        columns = {column['name'] for column in inspect(db.engine).get_columns('hero_content')}
        assert {
            'description',
            'cta_label',
            'cta_url',
            'image_url',
            'product_id',
            'sort_order',
            'is_published',
            'created_at',
            'updated_at',
        }.issubset(columns)


def test_admin_uploaded_hero_image_is_saved_and_returned_by_public_api(monkeypatch):
    app, client, headers = _admin_client(monkeypatch)

    slide = _create_slide(
        client, headers,
        'Fresh Tilapia Special',
        'https://res.cloudinary.com/pazuri-test/image/upload/v1/hero-tilapia.jpg',
        0,
    )

    with app.app_context():
        stored = db.session.get(HeroContent, slide['id'])
        assert stored is not None
        assert stored.image_url == 'https://res.cloudinary.com/pazuri-test/image/upload/v1/hero-tilapia.jpg'
        assert stored.is_published is True
        assert stored.sort_order == 0

    public = client.get('/api/content/hero').get_json()
    assert public['hero'] is not None
    assert public['hero']['image_url'] == slide['image_url']
    assert [s['image_url'] for s in public['slides']] == [slide['image_url']]


def test_deleted_hero_image_disappears_from_public_api(monkeypatch):
    app, client, headers = _admin_client(monkeypatch)

    slide = _create_slide(
        client, headers,
        'Seasonal Catch',
        'https://res.cloudinary.com/pazuri-test/image/upload/v1/hero-seasonal.jpg',
        0,
    )

    deleted = client.delete(f'/api/admin/content/hero?id={slide["id"]}', headers=headers)
    assert deleted.status_code == 200
    assert deleted.get_json().get('deleted') is True

    public = client.get('/api/content/hero').get_json()
    assert public['hero'] is None
    assert public['slides'] == []

    with app.app_context():
        assert db.session.get(HeroContent, slide['id']) is None


def test_hero_image_ordering_matches_admin_configuration(monkeypatch):
    app, client, headers = _admin_client(monkeypatch)

    slides = [
        _create_slide(client, headers, 'Third Slide', 'https://res.cloudinary.com/pazuri-test/image/upload/v1/hero-c.jpg', 2),
        _create_slide(client, headers, 'First Slide', 'https://res.cloudinary.com/pazuri-test/image/upload/v1/hero-a.jpg', 0),
        _create_slide(client, headers, 'Second Slide', 'https://res.cloudinary.com/pazuri-test/image/upload/v1/hero-b.jpg', 1),
    ]

    public = client.get('/api/content/hero').get_json()
    assert [s['title'] for s in public['slides']] == ['First Slide', 'Second Slide', 'Third Slide']
    assert [s['image_url'] for s in public['slides']] == [s['image_url'] for s in sorted(slides, key=lambda s: s['sort_order'])]


def test_hero_content_with_no_active_images_returns_empty_state(monkeypatch):
    app, client, headers = _admin_client(monkeypatch)

    public = client.get('/api/content/hero').get_json()
    assert public['hero'] is None
    assert public['slides'] == []


def test_unpublished_hero_content_is_excluded_from_public_api(monkeypatch):
    app, client, headers = _admin_client(monkeypatch)

    _create_slide(client, headers, 'Published Slide', 'https://res.cloudinary.com/pazuri-test/image/upload/v1/hero-pub.jpg', 0, is_published=True)
    _create_slide(client, headers, 'Hidden Slide', 'https://res.cloudinary.com/pazuri-test/image/upload/v1/hero-hidden.jpg', 1, is_published=False)

    public = client.get('/api/content/hero').get_json()
    assert [s['title'] for s in public['slides']] == ['Published Slide']
    assert public['hero']['title'] == 'Published Slide'


def test_unauthorized_requests_cannot_manage_hero_content(monkeypatch):
    app, client, headers = _admin_client(monkeypatch)

    unauthorized = client.post('/api/admin/content/hero', json={
        'title': 'Unauthorized Slide',
        'image_url': 'https://res.cloudinary.com/pazuri-test/image/upload/v1/hero-bad.jpg',
    })
    assert unauthorized.status_code == 401

    unauthorized_delete = client.delete('/api/admin/content/hero?id=1')
    assert unauthorized_delete.status_code == 401
