from app.services.sumspay_oauth import SumsPayOAuthClient, SumsPayOAuthError


class MockResponse:
    def __init__(self, status_code, payload):
        self.status_code = status_code
        self.payload = payload

    def json(self):
        return self.payload


class MockSession:
    def __init__(self, response):
        self.response = response
        self.calls = []

    def post(self, url, **kwargs):
        self.calls.append((url, kwargs))
        return self.response


def test_oauth_requires_consumer_credentials(monkeypatch):
    monkeypatch.delenv('SUMSPAY_CONSUMER_KEY', raising=False)
    monkeypatch.delenv('SUMSPAY_CONSUMER_SECRET', raising=False)

    try:
        SumsPayOAuthClient().get_access_token()
        assert False, 'Missing credentials should raise'
    except SumsPayOAuthError as error:
        assert 'SUMSPAY_CONSUMER_KEY' in str(error)
        assert 'SUMSPAY_CONSUMER_SECRET' in str(error)


def test_oauth_acquires_and_caches_access_token(monkeypatch):
    monkeypatch.setenv('SUMSPAY_CONSUMER_KEY', 'test-consumer-key')
    monkeypatch.setenv('SUMSPAY_CONSUMER_SECRET', 'test-consumer-secret')
    session = MockSession(MockResponse(200, {
        'access_token': 'test-access-token',
        'expires_in': 3600,
    }))
    clock = lambda: 100.0
    client = SumsPayOAuthClient(session=session, clock=clock)

    first = client.get_access_token()
    second = client.get_access_token()

    assert first == 'test-access-token'
    assert second == 'test-access-token'
    assert len(session.calls) == 1
    url, kwargs = session.calls[0]
    assert url == 'https://pay-api.sumspos.com/v1/oauth/token'
    authorization = kwargs['headers']['Authorization']
    assert authorization.startswith('Basic ')
    assert authorization != 'Basic test-consumer-key:test-consumer-secret'
    assert kwargs['data']['grant_type'] == 'client_credentials'
