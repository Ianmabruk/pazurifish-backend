import os

os.environ['DATABASE_URL'] = 'sqlite:///:memory:'
TEST_ADMIN_EMAIL = 'noah@gmail.com'
TEST_ADMIN_PASSWORD = 'Test-only-password-123!'
os.environ['INITIAL_ADMIN_EMAIL'] = TEST_ADMIN_EMAIL
os.environ['INITIAL_ADMIN_PASSWORD'] = TEST_ADMIN_PASSWORD

from app import create_app
from app.extensions import db
from app.models import AdminUser, AdminToken


def _client():
    app = create_app()
    return app, app.test_client()


def test_admin_registration_creates_account_without_plaintext_password():
    app, client = _client()
    response = client.post('/api/auth/register', json={
        'full_name': 'Ian Admin',
        'email': 'ian@gmail.com',
        'password': 'ChangeMe123!',
    })
    assert response.status_code == 201
    assert response.get_json()['message'] == 'User registered successfully.'

    with app.app_context():
        user = AdminUser.query.filter_by(email='ian@gmail.com').one()
        assert user.password_hash != 'ChangeMe123!'
        assert '$' in user.password_hash


def test_admin_registration_duplicate_email_is_rejected():
    app, client = _client()
    first = client.post('/api/auth/register', json={
        'full_name': 'Ian Admin',
        'email': 'ian@gmail.com',
        'password': 'ChangeMe123!',
    })
    assert first.status_code == 201
    duplicate = client.post('/api/auth/register', json={
        'full_name': 'Ian Admin Again',
        'email': 'ian@gmail.com',
        'password': 'ChangeMe123!',
    })
    assert duplicate.status_code == 409
    assert 'already exists' in duplicate.get_json()['error']


def test_admin_registration_rejects_unauthorized_email_and_short_password():
    app, client = _client()
    unauthorized = client.post('/api/auth/register', json={
        'full_name': 'Evil Actor',
        'email': 'attacker@example.com',
        'password': 'ChangeMe123!',
    })
    assert unauthorized.status_code == 403

    short = client.post('/api/auth/register', json={
        'full_name': 'Short Pass',
        'email': 'ian@gmail.com',
        'password': 'short',
    })
    assert short.status_code == 400


def test_admin_valid_login_returns_token():
    app, client = _client()
    login = client.post('/api/auth/login', json={
        'email': TEST_ADMIN_EMAIL,
        'password': TEST_ADMIN_PASSWORD,
    })
    assert login.status_code == 200
    payload = login.get_json()
    assert 'token' in payload
    assert payload['user']['email'] == 'noah@gmail.com'


def test_admin_login_rejects_invalid_password_and_unknown_email():
    app, client = _client()
    bad_password = client.post('/api/auth/login', json={
        'email': TEST_ADMIN_EMAIL,
        'password': 'WrongPassword123!',
    })
    assert bad_password.status_code == 401

    unknown_email = client.post('/api/auth/login', json={
        'email': 'stranger@gmail.com',
        'password': 'ChangeMe123!',
    })
    assert unknown_email.status_code == 403

    missing = client.post('/api/auth/login', json={'email': TEST_ADMIN_EMAIL})
    assert missing.status_code == 400


def test_admin_token_refresh_issues_new_token():
    app, client = _client()
    first = client.post('/api/auth/login', json={
        'email': TEST_ADMIN_EMAIL,
        'password': TEST_ADMIN_PASSWORD,
    }).get_json()['token']
    second = client.post('/api/auth/login', json={
        'email': TEST_ADMIN_EMAIL,
        'password': TEST_ADMIN_PASSWORD,
    }).get_json()['token']
    assert first != second

    with app.app_context():
        assert AdminToken.query.filter_by(token=second).one() is not None


def test_concurrent_admin_logins_are_both_valid():
    app, client = _client()
    token_a = client.post('/api/auth/login', json={
        'email': TEST_ADMIN_EMAIL,
        'password': TEST_ADMIN_PASSWORD,
    }).get_json()['token']
    token_b = client.post('/api/auth/login', json={
        'email': TEST_ADMIN_EMAIL,
        'password': TEST_ADMIN_PASSWORD,
    }).get_json()['token']

    headers_a = {'Authorization': f'Bearer {token_a}'}
    headers_b = {'Authorization': f'Bearer {token_b}'}
    assert client.get('/api/auth/me', headers=headers_a).status_code == 200
    assert client.get('/api/auth/me', headers=headers_b).status_code == 200
