import os
import threading
import time
import base64
from dataclasses import dataclass

import requests


class SumsPayOAuthError(Exception):
    pass


@dataclass(frozen=True)
class SumsPayAccessToken:
    token: str
    expires_at: float


class SumsPayOAuthClient:
    def __init__(self, session=None, clock=None):
        self.session = session or requests.Session()
        self.clock = clock or time.monotonic
        self._cached_token = None
        self._lock = threading.Lock()

    def _configuration(self):
        consumer_key = str(os.getenv('SUMSPAY_CONSUMER_KEY') or '').strip()
        consumer_secret = str(os.getenv('SUMSPAY_CONSUMER_SECRET') or '').strip()
        base_url = str(os.getenv(
            'SUMSPAY_BASE_URL',
            'https://pay-api.sumspos.com',
        )).strip().rstrip('/')
        missing = [
            name
            for name, value in (
                ('SUMSPAY_CONSUMER_KEY', consumer_key),
                ('SUMSPAY_CONSUMER_SECRET', consumer_secret),
            )
            if not value
        ]
        if missing:
            raise SumsPayOAuthError(
                'SumsPay OAuth configuration is incomplete. Missing: '
                + ', '.join(missing)
                + '.'
            )
        if base_url != 'https://pay-api.sumspos.com':
            raise SumsPayOAuthError(
                'SUMSPAY_BASE_URL must be https://pay-api.sumspos.com.'
            )
        return consumer_key, consumer_secret, base_url

    def get_access_token(self):
        now = self.clock()
        if self._cached_token and now < self._cached_token.expires_at - 60:
            return self._cached_token.token

        with self._lock:
            now = self.clock()
            if self._cached_token and now < self._cached_token.expires_at - 60:
                return self._cached_token.token

            consumer_key, consumer_secret, base_url = self._configuration()
            try:
                response = self.session.post(
                    f'{base_url}/v1/oauth/token',
                    data={
                        'grant_type': 'client_credentials',
                        'scope': 'collections:write collections:read',
                    },
                    headers={
                        'Accept': 'application/json',
                        'Content-Type': 'application/x-www-form-urlencoded',
                        'Authorization': 'Basic ' + base64.b64encode(
                            f'{consumer_key}:{consumer_secret}'.encode('utf-8')
                        ).decode('ascii'),
                    },
                    timeout=(5, 15),
                )
            except requests.Timeout as error:
                raise SumsPayOAuthError(
                    'SumsPay OAuth request timed out.'
                ) from error
            except requests.RequestException as error:
                raise SumsPayOAuthError(
                    'SumsPay OAuth service is temporarily unavailable.'
                ) from error

            if response.status_code >= 400:
                raise SumsPayOAuthError(
                    f'SumsPay OAuth authentication failed (HTTP {response.status_code}).'
                )
            try:
                payload = response.json()
            except (TypeError, ValueError) as error:
                raise SumsPayOAuthError(
                    'SumsPay OAuth returned an invalid response.'
                ) from error
            access_token = payload.get('access_token')
            if not isinstance(access_token, str) or not access_token.strip():
                raise SumsPayOAuthError(
                    'SumsPay OAuth response did not include an access token.'
                )
            try:
                expires_in = max(60, int(payload.get('expires_in', 3600)))
            except (TypeError, ValueError):
                expires_in = 3600
            self._cached_token = SumsPayAccessToken(
                token=access_token.strip(),
                expires_at=now + expires_in,
            )
            return self._cached_token.token
