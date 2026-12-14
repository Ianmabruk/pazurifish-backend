import hashlib
import hmac
import os
import re
import threading
import time
from dataclasses import dataclass, field
from urllib.parse import quote
from urllib.parse import urlparse
from uuid import UUID

import requests


COLLECTION_STATUSES = {'pending', 'confirmed', 'failed', 'expired', 'reversed'}


class SumsPayConfigurationError(Exception):
    pass


def _read_sumspay_webhook_secret(values):
    raw_secret = values.get('SUMSPAY_WEBHOOK_SECRET')
    return raw_secret.strip() if isinstance(raw_secret, str) else ''


def load_sumspay_webhook_secret(environ=None):
    values = os.environ if environ is None else environ
    secret = _read_sumspay_webhook_secret(values)
    if not secret:
        raise SumsPayConfigurationError(
            'SUMSPAY_WEBHOOK_SECRET is not configured.'
        )
    return secret


def _read_sumspay_credential(name, values):
    value = values.get(name, '')
    if value is None:
        return ''
    if not isinstance(value, str):
        raise SumsPayConfigurationError(f'{name} must be a string.')
    if value != value.strip():
        raise SumsPayConfigurationError(
            f'{name} must not contain surrounding whitespace.'
        )
    if (
        len(value) >= 2
        and value[0] == value[-1]
        and value[0] in {'"', "'"}
    ):
        raise SumsPayConfigurationError(
            f'{name} must not include surrounding quotation marks.'
        )
    return value


class SumsPayProviderError(Exception):
    def __init__(
        self,
        message,
        *,
        status_code=None,
        provider_status_code=None,
        error_type=None,
        error_code=None,
        provider_message=None,
        request_id=None,
    ):
        super().__init__(message)
        self.status_code = status_code
        self.provider_status_code = provider_status_code
        self.error_type = error_type
        self.error_code = error_code
        self.provider_message = provider_message
        self.request_id = request_id


class SumsPayAuthError(SumsPayProviderError):
    def __init__(self, message, **provider_details):
        provider_details.setdefault(
            'provider_status_code', provider_details.get('status_code')
        )
        super().__init__(message, **provider_details)


class SumsPayHTTPError(SumsPayProviderError):
    def __init__(self, status_code, message, **provider_details):
        super().__init__(message, status_code=status_code, **provider_details)


def _safe_provider_text(value, *, sensitive_values=(), limit=300, identifier=False):
    if not isinstance(value, str):
        return None

    text = value.strip()
    for sensitive_value in sensitive_values:
        if isinstance(sensitive_value, str) and sensitive_value:
            text = text.replace(sensitive_value, '[REDACTED]')
    text = re.sub(r'(?i)\bBearer\s+[^\s,;]+', 'Bearer [REDACTED]', text)
    text = re.sub(r'(?i)\bBasic\s+[^\s,;]+', 'Basic [REDACTED]', text)
    text = re.sub(
        r'(?i)\b(authorization|access_token|consumer_secret|password)'
        r'(\s*[:=]\s*)(?:"[^"]*"|\'[^\']*\'|[^\s,;]+)',
        r'\1\2[REDACTED]',
        text,
    )
    text = ' '.join(text.split())
    if identifier:
        text = re.sub(r'[^A-Za-z0-9._:-]', '', text)
    return text[:limit] or None


def _provider_error_details(response, *, sensitive_values=()):
    details = {'status_code': getattr(response, 'status_code', None)}
    try:
        payload = response.json()
    except (AttributeError, TypeError, ValueError):
        payload = None
    if not isinstance(payload, dict):
        return details

    error = payload.get('error')
    error_details = error if isinstance(error, dict) else {}
    error_type = (
        payload.get('type')
        or payload.get('error_type')
        or error_details.get('type')
        or (error if isinstance(error, str) else None)
    )
    error_code = (
        payload.get('code')
        or payload.get('error_code')
        or error_details.get('code')
        or (error if isinstance(error, str) else None)
    )
    provider_message = (
        payload.get('message')
        or payload.get('error_description')
        or payload.get('description')
        or error_details.get('message')
    )
    request_id = payload.get('request_id') or payload.get('requestId')
    details.update({
        'error_type': _safe_provider_text(
            error_type, sensitive_values=sensitive_values, limit=80, identifier=True,
        ),
        'error_code': _safe_provider_text(
            error_code, sensitive_values=sensitive_values, limit=80, identifier=True,
        ),
        'provider_message': _safe_provider_text(
            provider_message, sensitive_values=sensitive_values,
        ),
        'request_id': _safe_provider_text(
            request_id, sensitive_values=sensitive_values, limit=100, identifier=True,
        ),
    })
    return details


@dataclass(frozen=True)
class SumsPayConfiguration:
    environment: str
    base_url: str
    consumer_key: str = field(repr=False)
    consumer_secret: str = field(repr=False)
    wallet_number: str = field(default='', repr=False)
    webhook_secret: str = field(default='', repr=False)


class AccessTokenCache:
    def __init__(self, clock=None):
        self._clock = clock or time.monotonic
        self._lock = threading.Lock()
        self._token = None
        self._expires_at = 0.0

    def get(self):
        with self._lock:
            if not self._token or self._clock() >= self._expires_at:
                self._token = None
                self._expires_at = 0.0
                return None
            return self._token

    def store(self, token, expires_at):
        if not isinstance(token, str) or not token.strip():
            raise ValueError('An access token is required.')
        if not isinstance(expires_at, (int, float)) or expires_at <= self._clock():
            raise ValueError('The token expiration must be in the future.')
        with self._lock:
            self._token = token.strip()
            self._expires_at = float(expires_at)

    def clear(self):
        with self._lock:
            self._token = None
            self._expires_at = 0.0


def load_sumspay_configuration(environ=None, *, require_payment_settings=True):
    values = os.environ if environ is None else environ
    environment = str(values.get('SUMSPAY_ENVIRONMENT', '')).strip().lower()
    base_url = str(values.get('SUMSPAY_BASE_URL', '')).strip().rstrip('/')
    consumer_key = _read_sumspay_credential('SUMSPAY_CONSUMER_KEY', values)
    consumer_secret = _read_sumspay_credential(
        'SUMSPAY_CONSUMER_SECRET', values
    )
    wallet_number = str(values.get('SUMSPAY_WALLET_NUMBER', '')).strip()
    webhook_secret = _read_sumspay_webhook_secret(values)

    required = {
        'SUMSPAY_ENVIRONMENT': environment,
        'SUMSPAY_BASE_URL': base_url,
        'SUMSPAY_CONSUMER_KEY': consumer_key,
        'SUMSPAY_CONSUMER_SECRET': consumer_secret,
    }
    if require_payment_settings:
        required.update({
            'SUMSPAY_WALLET_NUMBER': wallet_number,
        })
    missing = [name for name, value in required.items() if not value]
    if missing:
        raise SumsPayConfigurationError(
            'SumsPay configuration is incomplete. Missing: ' + ', '.join(missing) + '.'
        )
    if environment not in {'sandbox', 'production'}:
        raise SumsPayConfigurationError(
            'SUMSPAY_ENVIRONMENT must be sandbox or production.'
        )
    if consumer_key.lower().startswith(('sp_live_', 'sp_test_')):
        raise SumsPayConfigurationError(
            'SUMSPAY_CONSUMER_KEY must be the OAuth consumer key, not a bearer API key.'
        )

    parsed_url = urlparse(base_url)
    if (
        parsed_url.scheme != 'https'
        or not parsed_url.hostname
        or parsed_url.username
        or parsed_url.password
    ):
        raise SumsPayConfigurationError(
            'SUMSPAY_BASE_URL must be an HTTPS URL supplied by official SumsPay documentation.'
        )

    return SumsPayConfiguration(
        environment=environment,
        base_url=base_url,
        consumer_key=consumer_key,
        consumer_secret=consumer_secret,
        wallet_number=wallet_number,
        webhook_secret=webhook_secret,
    )


class SumsPayOAuthClient:
    """OAuth client for the documented SumsPay client-credentials flow."""

    def __init__(self, session=None, clock=None, token_cache=None):
        self.session = session or requests.Session()
        self.clock = clock or time.monotonic
        self.token_cache = token_cache or AccessTokenCache(clock=self.clock)
        self._request_lock = threading.Lock()

    def validate_configuration(self):
        return load_sumspay_configuration(require_payment_settings=False)

    def get_access_token(self):
        configuration = self.validate_configuration()
        with self._request_lock:
            cached_token = self.token_cache.get()
            if cached_token:
                return cached_token
            try:
                response = self.session.post(
                    f'{configuration.base_url}/v1/oauth/token',
                    auth=(configuration.consumer_key, configuration.consumer_secret),
                    data={'grant_type': 'client_credentials'},
                    headers={'Accept': 'application/json'},
                    timeout=(5, 10),
                    allow_redirects=False,
                )
            except requests.Timeout as error:
                raise SumsPayHTTPError(
                    503, 'SumsPay authentication timed out.'
                ) from error
            except requests.RequestException as error:
                raise SumsPayHTTPError(
                    502, 'SumsPay authentication is temporarily unavailable.'
                ) from error

            provider_details = _provider_error_details(
                response,
                sensitive_values=(
                    configuration.consumer_key,
                    configuration.consumer_secret,
                ),
            )
            if response.status_code == 401:
                raise SumsPayAuthError(
                    'SumsPay rejected the configured credentials.',
                    **provider_details,
                )
            if response.status_code == 429:
                raise SumsPayHTTPError(
                    429,
                    'SumsPay authentication is rate limited.',
                    provider_status_code=response.status_code,
                    **{
                        key: value for key, value in provider_details.items()
                        if key != 'status_code'
                    },
                )
            if response.status_code >= 500:
                raise SumsPayHTTPError(
                    response.status_code,
                    'SumsPay authentication is temporarily unavailable.',
                    provider_status_code=response.status_code,
                    **{
                        key: value for key, value in provider_details.items()
                        if key != 'status_code'
                    },
                )
            if response.status_code >= 400:
                raise SumsPayAuthError(
                    f'SumsPay rejected the token request (HTTP {response.status_code}).',
                    **provider_details,
                )

            try:
                payload = response.json()
            except (TypeError, ValueError) as error:
                raise SumsPayAuthError(
                    'SumsPay returned an invalid authentication response.'
                ) from error
            if not isinstance(payload, dict):
                raise SumsPayAuthError(
                    'SumsPay returned an invalid authentication response.'
                )

            access_token = payload.get('access_token')
            token_type = payload.get('token_type')
            expires_in = payload.get('expires_in')
            if not isinstance(access_token, str) or not access_token.strip():
                raise SumsPayAuthError(
                    'SumsPay authentication response omitted an access token.'
                )
            if not isinstance(token_type, str) or token_type.lower() != 'bearer':
                raise SumsPayAuthError(
                    'SumsPay returned an unsupported authentication token type.'
                )
            if (
                isinstance(expires_in, bool)
                or not isinstance(expires_in, (int, float))
                or expires_in <= 0
            ):
                raise SumsPayAuthError(
                    'SumsPay authentication response omitted token expiration.'
                )

            refresh_skew = min(60.0, float(expires_in) * 0.10)
            self.token_cache.store(
                access_token,
                self.clock() + max(0.1, float(expires_in) - refresh_skew),
            )
            return access_token.strip()

    def clear_access_token(self):
        self.token_cache.clear()


class SumsPayCollectionsService:
    """Documented SumsPay M-Pesa collections API."""

    def __init__(self, oauth_client=None, session=None, sleeper=None):
        self.oauth_client = oauth_client or SumsPayOAuthClient()
        self.session = session or requests.Session()
        self.sleeper = sleeper or time.sleep

    @staticmethod
    def _safe_response_payload(response):
        try:
            payload = response.json()
        except (TypeError, ValueError):
            return None
        return payload if isinstance(payload, dict) else None

    @staticmethod
    def _safe_collection_snapshot(payload):
        fields = (
            'id', 'status', 'amount', 'confirmed_amount', 'currency',
            'transaction_id', 'collection_reference', 'payment_reference',
            'mpesa_code', 'paid_at',
        )
        return {key: payload[key] for key in fields if key in payload}

    def _request_headers(self, idempotency_key=None):
        headers = {
            'Accept': 'application/json',
            'Authorization': f'Bearer {self.oauth_client.get_access_token()}',
        }
        if idempotency_key:
            headers['Idempotency-Key'] = idempotency_key
            headers['Content-Type'] = 'application/json'
        return headers

    @staticmethod
    def _bearer_token(headers):
        authorization = headers.get('Authorization', '')
        prefix = 'Bearer '
        return authorization[len(prefix):] if authorization.startswith(prefix) else ''

    def initiate_payment(
        self,
        *,
        amount_minor,
        phone,
        source_ref,
        collection_reference,
        idempotency_key,
    ):
        configuration = load_sumspay_configuration(require_payment_settings=True)
        if (
            isinstance(amount_minor, bool)
            or not isinstance(amount_minor, int)
            or amount_minor < 100
            or amount_minor % 100 != 0
        ):
            raise ValueError('SumsPay accepts whole-shilling amounts in minor units.')
        if (
            not isinstance(phone, str)
            or len(phone) != 12
            or not phone.startswith('254')
            or phone[3] not in {'1', '7'}
            or not phone.isdigit()
        ):
            raise ValueError('SumsPay requires a normalized Kenyan mobile number.')
        try:
            parsed_source_ref = UUID(str(source_ref))
        except (TypeError, ValueError, AttributeError) as error:
            raise ValueError('source_ref must be a UUID.') from error
        if (
            not isinstance(collection_reference, str)
            or not 1 <= len(collection_reference) <= 64
            or any(
                char not in 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._:-'
                for char in collection_reference
            )
        ):
            raise ValueError('collection_reference must contain 1 to 64 valid characters.')
        if (
            not isinstance(idempotency_key, str)
            or not 1 <= len(idempotency_key) <= 64
        ):
            raise ValueError('Idempotency-Key must contain 1 to 64 characters.')

        payload = {
            'amount': amount_minor,
            'currency': 'KES',
            'payer_phone': phone,
            'source': 'eshop',
            'payment_method': 'MPESA_KEN',
            'source_ref': str(parsed_source_ref),
            'collection_reference': collection_reference,
        }
        url = f'{configuration.base_url}/v1/collections'
        headers = self._request_headers(idempotency_key)
        self.validate_mpesa_network(phone)

        for attempt in range(2):
            try:
                response = self.session.post(
                    url,
                    headers=headers,
                    json=payload,
                    timeout=(5, 15),
                    allow_redirects=False,
                )
            except requests.Timeout as error:
                if attempt == 0:
                    self.sleeper(0.25)
                    continue
                raise SumsPayHTTPError(
                    503,
                    'SumsPay did not confirm the collection request. The same payment attempt must be retried or reconciled.',
                ) from error
            except requests.RequestException as error:
                raise SumsPayHTTPError(
                    502, 'SumsPay is temporarily unavailable.'
                ) from error

            if response.status_code >= 500 and attempt == 0:
                self.sleeper(0.25)
                continue
            if response.status_code not in {200, 201}:
                provider_details = _provider_error_details(
                    response,
                    sensitive_values=(
                        configuration.consumer_key,
                        configuration.consumer_secret,
                        self._bearer_token(headers),
                    ),
                )
                raise SumsPayHTTPError(
                    response.status_code,
                    f'SumsPay rejected the collection request (HTTP {response.status_code}).',
                    provider_status_code=response.status_code,
                    **{
                        key: value for key, value in provider_details.items()
                        if key != 'status_code'
                    },
                )

            result = self._safe_response_payload(response)
            if not isinstance(result, dict):
                raise SumsPayHTTPError(
                    502, 'SumsPay returned an invalid collection response.'
                )
            collection_id = result.get('id')
            status = result.get('status')
            if (
                not isinstance(collection_id, str)
                or not collection_id.strip()
                or len(collection_id) > 200
                or not isinstance(status, str)
                or status not in COLLECTION_STATUSES
                or result.get('amount') != amount_minor
                or result.get('currency') != 'KES'
                or result.get('collection_reference') != collection_reference
                or result.get('wallet_account') != configuration.wallet_number
            ):
                raise SumsPayHTTPError(
                    502, 'SumsPay returned a collection that did not match the payment request.'
                )
            return result

        raise SumsPayHTTPError(503, 'SumsPay is temporarily unavailable.')

    def get_payment_status(self, provider_payment_id):
        configuration = self.oauth_client.validate_configuration()
        if not isinstance(provider_payment_id, str) or not provider_payment_id.strip():
            raise ValueError('A SumsPay collection ID is required.')
        headers = self._request_headers()
        try:
            response = self.session.get(
                f'{configuration.base_url}/v1/collections/{quote(provider_payment_id, safe="")}',
                headers=headers,
                timeout=(5, 10),
                allow_redirects=False,
            )
        except requests.Timeout as error:
            raise SumsPayHTTPError(503, 'SumsPay status check timed out.') from error
        except requests.RequestException as error:
            raise SumsPayHTTPError(
                502, 'SumsPay is temporarily unavailable.'
            ) from error
        if response.status_code != 200:
            provider_details = _provider_error_details(
                response,
                sensitive_values=(
                    configuration.consumer_key,
                    configuration.consumer_secret,
                    self._bearer_token(headers),
                ),
            )
            raise SumsPayHTTPError(
                response.status_code,
                f'SumsPay status check failed (HTTP {response.status_code}).',
                provider_status_code=response.status_code,
                **{
                    key: value for key, value in provider_details.items()
                    if key != 'status_code'
                },
            )

        result = self._safe_response_payload(response)
        if (
            not isinstance(result, dict)
            or result.get('id') != provider_payment_id
            or not isinstance(result.get('status'), str)
            or result.get('status') not in COLLECTION_STATUSES
            or result.get('currency') != 'KES'
            or isinstance(result.get('amount'), bool)
            or not isinstance(result.get('amount'), int)
        ):
            raise SumsPayHTTPError(
                502, 'SumsPay returned an invalid collection status response.'
            )
        if result['status'] == 'confirmed':
            confirmed_amount = result.get('confirmed_amount')
            if (
                isinstance(confirmed_amount, bool)
                or not isinstance(confirmed_amount, int)
            ):
                raise SumsPayHTTPError(
                    502, 'SumsPay returned an invalid confirmed amount.'
                )
        return result

    def validate_mpesa_network(self, phone):
        configuration = self.oauth_client.validate_configuration()
        try:
            response = self.session.get(
                f'{configuration.base_url}/v1/payment_networks',
                headers=self._request_headers(),
                timeout=(5, 10),
                allow_redirects=False,
            )
        except requests.Timeout as error:
            raise SumsPayHTTPError(503, 'SumsPay network check timed out.') from error
        except requests.RequestException as error:
            raise SumsPayHTTPError(
                502, 'SumsPay is temporarily unavailable.'
            ) from error
        if response.status_code != 200:
            raise SumsPayHTTPError(
                response.status_code,
                f'SumsPay network check failed (HTTP {response.status_code}).',
            )
        result = self._safe_response_payload(response)
        networks = result.get('networks') if isinstance(result, dict) else None
        prefixes = result.get('prefixes') if isinstance(result, dict) else None
        if not isinstance(networks, list) or not isinstance(prefixes, list):
            raise SumsPayHTTPError(502, 'SumsPay returned invalid network information.')
        mpesa = next(
            (
                network for network in networks
                if isinstance(network, dict)
                and network.get('payment_method') == 'MPESA_KEN'
                and network.get('network') == 'mpesa'
                and network.get('currency') == 'KES'
            ),
            None,
        )
        if mpesa is None or mpesa.get('enabled') is not True:
            raise SumsPayHTTPError(422, 'M-Pesa is not enabled for this SumsPay account.')
        national_phone = f'0{phone[3:]}'
        matching_prefix = any(
            isinstance(prefix, dict)
            and prefix.get('network') == 'mpesa'
            and isinstance(prefix.get('from'), str)
            and isinstance(prefix.get('to'), str)
            and prefix['from'] <= national_phone[:4] <= prefix['to']
            for prefix in prefixes
        )
        if not matching_prefix:
            raise SumsPayHTTPError(
                422, 'This phone number is not supported on the enabled M-Pesa network.'
            )
        return mpesa


sumspay_oauth = SumsPayOAuthClient()
sumspay_collections = SumsPayCollectionsService(sumspay_oauth)


def sumspay_collections_initiate_payment(*, amount_minor, phone, source_ref, collection_reference, idempotency_key):
    """Initiate a SumsPay collection payment.

    Wrapper around :meth:`SumsPayCollectionsService.initiate_payment` for
    convenient import as ``from app.sumspay import sumspay_collections_initiate_payment``.
    """
    return sumspay_collections.initiate_payment(
        amount_minor=amount_minor,
        phone=phone,
        source_ref=source_ref,
        collection_reference=collection_reference,
        idempotency_key=idempotency_key,
    )


def verify_sumspay_webhook_signature(raw_body, signature_header, secret, now=None):
    if not isinstance(raw_body, bytes) or not raw_body:
        return False
    if not isinstance(signature_header, str) or not signature_header.strip():
        return False
    if not isinstance(secret, str) or not secret:
        return False

    timestamp_text = None
    signatures = []
    for item in signature_header.split(','):
        part = item.strip()
        if part.startswith('t='):
            if timestamp_text is not None:
                return False
            timestamp_text = part[2:]
        elif part.startswith('v1='):
            signatures.append(part[3:])

    if (
        not timestamp_text
        or not timestamp_text.isdigit()
        or not signatures
    ):
        return False
    timestamp = int(timestamp_text)
    current_time = int(time.time() if now is None else now)
    if abs(current_time - timestamp) > 300:
        return False

    signed_content = timestamp_text.encode('ascii') + b'.' + raw_body
    expected = hmac.new(
        secret.encode('utf-8'), signed_content, hashlib.sha256
    ).hexdigest()
    return any(
        hmac.compare_digest(expected, signature.lower())
        for signature in signatures
        if signature
    )
