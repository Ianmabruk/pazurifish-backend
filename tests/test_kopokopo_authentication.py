import json
import logging
import os

import pytest
import requests
from requests.structures import CaseInsensitiveDict

os.environ['DATABASE_URL'] = 'sqlite:///:memory:'
os.environ['PAZURI_AUTO_SEED_CATALOG'] = 'true'
os.environ.setdefault(
    'ADMIN_ALLOWED_EMAILS',
    'ian@gmail.com,dickson@gmail.com,noah@gmail.com',
)

from app.payments.kopokopo.authentication import KopokopoAuth
from app.payments.kopokopo.config import KopokopoConfig, get_kopokopo_config
from app.payments.kopokopo.exceptions import KopokopoAuthenticationError


TOKEN_URL = 'https://api.kopokopo.com/oauth/token'


def make_config():
    return KopokopoConfig(
        environment='production',
        base_url='https://api.kopokopo.com',
        client_id='test-client-id',
        client_secret='test-client-secret',
        api_key='test-api-key',
        token_url=TOKEN_URL,
    )


class StubSession:
    def __init__(self, response):
        self.headers = CaseInsensitiveDict()
        self.proxies = {}
        self.trust_env = False
        self.response = response
        self.call = None
        self.call_count = 0

    def post(self, url, **kwargs):
        self.call_count += 1
        self.call = {'url': url, **kwargs}
        self.response.url = url
        self.response.request = requests.Request(
            method='POST',
            url=url,
            data=kwargs['data'],
            headers=kwargs['headers'],
        ).prepare()
        self.response.history = []
        return self.response


def make_response(status_code, body, headers=None):
    response = requests.Response()
    response.status_code = status_code
    response.headers = CaseInsensitiveDict(headers or {})
    response._content = body.encode()
    return response


def test_token_request_uses_form_data_and_does_not_follow_redirects():
    session = StubSession(make_response(200, '{"access_token":"sample-token","expires_in":3600}'))
    auth = KopokopoAuth(config=make_config(), session=session)

    assert auth.get_access_token() == 'sample-token'

    call = session.call
    assert call['url'] == TOKEN_URL
    assert call['allow_redirects'] is False
    assert call['data'] == {
        'grant_type': 'client_credentials',
        'client_id': 'test-client-id',
        'client_secret': 'test-client-secret',
    }
    request = session.response.request
    assert request.method == 'POST'
    assert request.headers['Content-Type'] == 'application/x-www-form-urlencoded'
    assert request.headers['Accept'] == 'application/json'
    assert request.headers['User-Agent'] == 'PazuriFish / 1.0 Backend payment integration'
    assert 'Authorization' not in request.headers
    assert 'auth' not in call
    assert request.body.startswith('grant_type=client_credentials&')


def test_production_config_uses_documented_endpoint_and_descriptive_user_agent(monkeypatch):
    monkeypatch.setenv('KOPOKOPO_ENVIRONMENT', 'production')
    monkeypatch.setenv('KOPOKOPO_BASE_URL', 'https://api.kopokopo.com')
    monkeypatch.setenv('KOPOKOPO_CLIENT_ID', 'test-client-id')
    monkeypatch.setenv('KOPOKOPO_CLIENT_SECRET', 'test-client-secret')
    monkeypatch.setenv('KOPOKOPO_API_KEY', 'test-api-key')
    monkeypatch.delenv('KOPOKOPO_TOKEN_URL', raising=False)
    monkeypatch.delenv('KOPOKOPO_USER_AGENT', raising=False)

    config = get_kopokopo_config()

    assert config.token_url == TOKEN_URL
    assert config.user_agent == 'PazuriFish / 1.0 Backend payment integration'


@pytest.mark.parametrize(
    ('status_code', 'body', 'content_type', 'category', 'provider_error_code'),
    [
        (400, '{"error":"invalid_request"}', 'application/json', 'invalid_request', 'invalid_request'),
        (401, '{"error":"invalid_client"}', 'application/json', 'credentials_rejected', 'invalid_client'),
        (403, '{"error":"access_denied"}', 'application/json', 'forbidden_or_access_control', 'access_denied'),
        (429, '{"error":"rate_limited"}', 'application/json', 'rate_limited', 'rate_limited'),
        (503, '{"error":"unavailable"}', 'application/json', 'provider_server_error', 'unavailable'),
    ],
)
def test_oauth_http_errors_keep_status_and_classify_category(
    status_code, body, content_type, category, provider_error_code
):
    session = StubSession(make_response(
        status_code,
        body,
        {'Content-Type': content_type},
    ))
    auth = KopokopoAuth(config=make_config(), session=session)

    with pytest.raises(KopokopoAuthenticationError) as caught:
        auth.get_access_token()

    assert caught.value.status_code == status_code
    assert caught.value.error_code == provider_error_code
    assert caught.value.details['category'] == category
    assert caught.value.details['form_encoded'] is True


def test_html_403_records_safe_gateway_diagnostics(caplog):
    response = make_response(
        403,
        '<html><body>Forbidden test-client-secret</body></html>',
        {
            'Content-Type': 'text/html',
            'Server': 'nginx',
            'X-Request-ID': 'request-123',
        },
    )
    session = StubSession(response)
    auth = KopokopoAuth(config=make_config(), session=session)

    with caplog.at_level(logging.ERROR):
        with pytest.raises(KopokopoAuthenticationError) as caught:
            auth.get_access_token()

    error = caught.value
    assert error.status_code == 403
    assert error.error_code == 'gateway_html_403'
    assert error.details['server'] == 'nginx'
    assert error.details['correlation_id'] == 'request-123'
    assert error.details['final_url'] == TOKEN_URL
    assert error.details['redirect_history'] == []
    assert error.details['response_body'].endswith('[REDACTED]</body></html>')
    assert 'test-client-secret' not in caplog.text


def test_redirect_is_reported_without_following_it():
    response = make_response(
        302,
        '',
        {'Location': 'https://app.kopokopo.com/login?client_secret=unsafe'},
    )
    session = StubSession(response)
    auth = KopokopoAuth(config=make_config(), session=session)

    with pytest.raises(KopokopoAuthenticationError) as caught:
        auth.get_access_token()

    assert session.call['allow_redirects'] is False
    assert caught.value.error_code == 'unexpected_redirect'
    assert caught.value.details['redirect_location'] == 'https://app.kopokopo.com/login'


def test_token_cache_uses_injected_clock_and_does_not_expose_token():
    now = [1000.0]
    session = StubSession(make_response(200, '{"access_token":"sample-token","expires_in":3600}'))
    auth = KopokopoAuth(config=make_config(), session=session, clock=lambda: now[0])

    assert auth.get_access_token() == 'sample-token'
    assert auth.get_token_info() == {'expires_in': 3600, 'is_expired': False}
    assert auth.get_access_token() == 'sample-token'
    assert session.call_count == 1

    now[0] += 3540
    assert auth.get_token_info() == {'expires_in': 60, 'is_expired': True}
    assert auth.get_access_token() == 'sample-token'
    assert session.call_count == 2


@pytest.mark.parametrize('expires_in', ['invalid', 0, -1, True])
def test_invalid_token_expiry_is_not_silently_extended(expires_in):
    session = StubSession(make_response(
        200,
        f'{{"access_token":"sample-token","expires_in":{json.dumps(expires_in)}}}',
    ))
    auth = KopokopoAuth(config=make_config(), session=session)

    with pytest.raises(KopokopoAuthenticationError) as caught:
        auth.get_access_token()

    assert caught.value.error_code == 'invalid_token_response'
