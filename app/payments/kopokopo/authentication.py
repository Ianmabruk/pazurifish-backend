"""
Kopo Kopo OAuth 2.0 Authentication.

Implements the Client Credentials Grant flow for server-to-server authentication.
Handles token caching, automatic refresh, and thread-safe access.
"""

import logging
import os
import re
import threading
import time
from dataclasses import dataclass
from typing import Optional
from urllib.parse import urlsplit, urlunsplit

import requests

from app.payments.kopokopo.config import KopokopoConfig, get_kopokopo_config
from app.payments.kopokopo.exceptions import KopokopoAuthenticationError, KopokopoConfigurationError

logger = logging.getLogger(__name__)

_PROXY_ENV_VARS = (
    'HTTP_PROXY',
    'HTTPS_PROXY',
    'ALL_PROXY',
    'http_proxy',
    'https_proxy',
    'all_proxy',
)
_NO_PROXY_ENV_VARS = ('NO_PROXY', 'no_proxy')
_CORRELATION_HEADERS = (
    'X-Request-ID',
    'Request-ID',
    'Correlation-ID',
    'X-Correlation-ID',
    'X-KopoKopo-Request-ID',
)


def _safe_url(value: Optional[str]) -> Optional[str]:
    """Return a URL without user info, query parameters, or fragments."""
    if not value:
        return value
    try:
        parsed = urlsplit(value)
        if not parsed.scheme or not parsed.hostname:
            return '[invalid-url]'
        host = parsed.hostname
        if parsed.port:
            host = f'{host}:{parsed.port}'
        return urlunsplit((parsed.scheme, host, parsed.path, '', ''))
    except ValueError:
        return '[invalid-url]'


def _sanitize_response_body(body: str, secrets: tuple[str, ...]) -> str:
    """Bound and redact a provider error body before logging it."""
    sanitized = body
    for secret in secrets:
        if secret:
            sanitized = sanitized.replace(secret, '[REDACTED]')
    sanitized = re.sub(
        r'(?i)(client_secret|access_token|refresh_token|api_key)(["\']?\s*[:=]\s*["\']?)[^"\'\s,}<]+',
        r'\1\2[REDACTED]',
        sanitized,
    )
    sanitized = re.sub(r'(?i)bearer\s+[A-Za-z0-9._~+/-]+=*', 'Bearer [REDACTED]', sanitized)
    return sanitized[:500]


@dataclass(frozen=True)
class KopokopoAccessToken:
    """Represents a Kopo Kopo access token with expiry tracking."""
    token: str
    expires_at: float  # Unix timestamp

    @property
    def is_expired(self) -> bool:
        """Check if token is expired (with 60 second buffer)."""
        return self.is_expired_at(time.time())

    @property
    def expires_in(self) -> int:
        """Get remaining lifetime in seconds."""
        return self.expires_in_at(time.time())

    def is_expired_at(self, now: float) -> bool:
        """Check token validity against a supplied clock."""
        return now >= self.expires_at - 60

    def expires_in_at(self, now: float) -> int:
        """Return remaining lifetime against a supplied clock."""
        return max(0, int(self.expires_at - now))


class KopokopoAuth:
    """
    Kopo Kopo OAuth 2.0 Client Credentials authentication handler.

    Manages access token lifecycle including:
    - Initial token acquisition
    - Token caching with thread safety
    - Automatic token refresh before expiry
    - Retry on 401 responses
    """

    # Token endpoint path
    TOKEN_PATH = '/oauth/token'

    def __init__(
        self,
        config: Optional[KopokopoConfig] = None,
        session: Optional[requests.Session] = None,
        clock: Optional[callable] = None
    ):
        """
        Initialize the authentication handler.

        Args:
            config: Kopo Kopo configuration (loads from env if not provided)
            session: HTTP session for requests (creates new if not provided)
            clock: Time function for testing (defaults to time.time)
        """
        self.config = config or get_kopokopo_config()
        self.session = session or requests.Session()
        self.clock = clock or time.time

        self._cached_token: Optional[KopokopoAccessToken] = None
        self._lock = threading.Lock()

        # Configure session headers
        self.session.headers.update({
            'Accept': 'application/json',
            'User-Agent': self.config.user_agent,
        })

    def _get_credentials(self) -> tuple[str, str]:
        """Get and validate client credentials."""
        client_id = self.config.client_id
        client_secret = self.config.client_secret

        if not client_id:
            raise KopokopoConfigurationError("KOPOKOPO_CLIENT_ID is not configured.")
        if not client_secret:
            raise KopokopoConfigurationError("KOPOKOPO_CLIENT_SECRET is not configured.")

        return client_id, client_secret

    def _request_token(self) -> KopokopoAccessToken:
        """
        Request a new access token from Kopo Kopo.

        Returns:
            KopokopoAccessToken: New access token with expiry

        Raises:
            KopokopoAuthenticationError: If token request fails
        """
        client_id, client_secret = self._get_credentials()
        token_url = self.config.token_url

        # Diagnostic: log request details (without secrets)
        logger.info(
            "Requesting Kopo Kopo access token: url=%s, method=POST, content_type=application/x-www-form-urlencoded, "
            "client_id_present=%s, client_secret_present=%s, grant_type=client_credentials",
            token_url,
            bool(client_id),
            bool(client_secret),
        )

        # Prepare form data for client credentials grant
        data = {
            'grant_type': 'client_credentials',
            'client_id': client_id,
            'client_secret': client_secret,
        }

        headers = {
            'Content-Type': 'application/x-www-form-urlencoded',
            'Accept': 'application/json',
            'User-Agent': self.config.user_agent,
        }
        proxy_configured = bool(getattr(self.session, 'proxies', {})) or any(
            os.getenv(name) for name in _PROXY_ENV_VARS
        )

        try:
            response = self.session.post(
                token_url,
                data=data,
                headers=headers,
                timeout=(5, 30),  # 5s connect, 30s read
                allow_redirects=False,
            )
        except requests.Timeout as exc:
            logger.error(
                "Kopo Kopo token request timed out: url=%s, proxy_configured=%s, "
                "session_trust_env=%s",
                token_url,
                proxy_configured,
                getattr(self.session, 'trust_env', None),
            )
            raise KopokopoAuthenticationError(
                "Kopo Kopo token request timed out.",
                status_code=504,
                error_code='network_timeout',
                token_url=token_url,
                request_method='POST',
                request_content_type=headers['Content-Type'],
                request_user_agent_present=bool(headers.get('User-Agent')),
                form_encoded=True,
                client_id_present=bool(client_id),
                client_secret_present=bool(client_secret),
                proxy_configured=proxy_configured,
                no_proxy_configured=any(os.getenv(name) for name in _NO_PROXY_ENV_VARS),
                session_trust_env=getattr(self.session, 'trust_env', None),
                exception_type=type(exc).__name__,
            ) from exc
        except requests.RequestException as exc:
            logger.error(
                "Kopo Kopo token request failed: url=%s, exception_type=%s, proxy_configured=%s",
                token_url,
                type(exc).__name__,
                proxy_configured,
            )
            raise KopokopoAuthenticationError(
                "Kopo Kopo token request failed before receiving a response.",
                status_code=502,
                error_code='network_error',
                token_url=token_url,
                request_method='POST',
                request_content_type=headers['Content-Type'],
                request_user_agent_present=bool(headers.get('User-Agent')),
                form_encoded=True,
                client_id_present=bool(client_id),
                client_secret_present=bool(client_secret),
                proxy_configured=proxy_configured,
                no_proxy_configured=any(os.getenv(name) for name in _NO_PROXY_ENV_VARS),
                session_trust_env=getattr(self.session, 'trust_env', None),
                exception_type=type(exc).__name__,
            ) from exc

        request = response.request
        request_headers = getattr(request, 'headers', {}) or {}
        request_method = getattr(request, 'method', None) or 'POST'
        request_content_type = request_headers.get('Content-Type', headers['Content-Type'])
        request_body_present = getattr(request, 'body', None) is not None
        request_user_agent_present = bool(request_headers.get('User-Agent'))
        content_type = response.headers.get('Content-Type', 'unknown')
        final_url = _safe_url(getattr(response, 'url', None) or token_url)
        redirect_history = [
            {
                'status': item.status_code,
                'url': _safe_url(getattr(item, 'url', None)),
            }
            for item in response.history
        ]
        correlation_id = next(
            (response.headers.get(name) for name in _CORRELATION_HEADERS if response.headers.get(name)),
            None,
        )

        logger.info(
            "Kopo Kopo token response: status=%d, content_type=%s, server=%s, "
            "final_url=%s, redirect_history=%s, correlation_id=%s, request_method=%s, "
            "request_content_type=%s, client_id_present=%s, client_secret_present=%s, "
            "request_user_agent_present=%s, form_encoded=%s, proxy_configured=%s, session_trust_env=%s",
            response.status_code,
            content_type,
            response.headers.get('Server', 'unknown'),
            final_url,
            redirect_history,
            correlation_id,
            request_method,
            request_content_type,
            bool(client_id),
            bool(client_secret),
            request_user_agent_present,
            request_content_type.split(';', 1)[0].strip().lower() == 'application/x-www-form-urlencoded'
            and request_body_present,
            proxy_configured,
            getattr(self.session, 'trust_env', None),
        )

        diagnostic_details = {
            'token_url': token_url,
            'request_method': request_method,
            'request_content_type': request_content_type,
            'request_user_agent_present': request_user_agent_present,
            'request_body_present': request_body_present,
            'form_encoded': request_content_type.split(';', 1)[0].strip().lower()
            == 'application/x-www-form-urlencoded' and request_body_present,
            'client_id_present': bool(client_id),
            'client_secret_present': bool(client_secret),
            'content_type': content_type,
            'server': response.headers.get('Server'),
            'final_url': final_url,
            'redirect_history': redirect_history,
            'correlation_id': correlation_id,
            'proxy_configured': proxy_configured,
            'no_proxy_configured': any(os.getenv(name) for name in _NO_PROXY_ENV_VARS),
            'session_trust_env': getattr(self.session, 'trust_env', None),
        }

        if 300 <= response.status_code < 400:
            location = _safe_url(response.headers.get('Location'))
            diagnostic_details['redirect_location'] = location
            logger.error(
                "Kopo Kopo OAuth endpoint returned a redirect: status=%d, details=%s",
                response.status_code,
                diagnostic_details,
            )
            raise KopokopoAuthenticationError(
                f"Kopo Kopo OAuth endpoint redirected the token request (HTTP {response.status_code}).",
                status_code=response.status_code,
                error_code='unexpected_redirect',
                **diagnostic_details,
            )

        # Handle HTTP errors
        if response.status_code >= 400:
            self._handle_token_error(response, diagnostic_details, client_id, client_secret)

        # Parse response
        try:
            payload = response.json()
        except ValueError as exc:
            logger.error(
                "Kopo Kopo returned invalid JSON: status=%d, content_type=%s, body=%s",
                response.status_code,
                content_type,
                _sanitize_response_body(response.text, (client_id, client_secret)),
            )
            raise KopokopoAuthenticationError(
                "Kopo Kopo returned invalid JSON response.",
                status_code=response.status_code,
            ) from exc

        if not isinstance(payload, dict):
            raise KopokopoAuthenticationError(
                "Kopo Kopo returned an invalid token response.",
                status_code=response.status_code,
                error_code='invalid_token_response',
                **diagnostic_details,
            )

        access_token = payload.get('access_token')
        if not isinstance(access_token, str) or not access_token.strip():
            logger.error("Kopo Kopo response missing access_token: payload_keys=%s", list(payload.keys()))
            raise KopokopoAuthenticationError(
                "Kopo Kopo response missing access_token.",
                status_code=response.status_code,
                error_code='invalid_token_response',
                **diagnostic_details,
            )

        # Token expires in seconds (default 3600 per Kopo Kopo docs)
        expires_in_value = payload.get('expires_in', 3600)
        try:
            if isinstance(expires_in_value, bool):
                raise ValueError
            expires_in = int(expires_in_value)
        except (TypeError, ValueError, OverflowError) as exc:
            raise KopokopoAuthenticationError(
                "Kopo Kopo returned an invalid token expiry.",
                status_code=response.status_code,
                error_code='invalid_token_response',
                **diagnostic_details,
            ) from exc
        if expires_in <= 0:
            raise KopokopoAuthenticationError(
                "Kopo Kopo returned an invalid token expiry.",
                status_code=response.status_code,
                error_code='invalid_token_response',
                **diagnostic_details,
            )

        now = self.clock()
        logger.info("Successfully obtained Kopo Kopo access token: expires_in=%ds", expires_in)
        return KopokopoAccessToken(
            token=access_token.strip(),
            expires_at=now + expires_in,
        )

    def _handle_token_error(
        self,
        response: requests.Response,
        diagnostic_details: dict,
        client_id: str,
        client_secret: str,
    ) -> None:
        """Handle token endpoint error responses."""
        error_code = None
        error_description = None
        body = response.text if response.text else ''

        try:
            payload = response.json()
            if isinstance(payload, dict):
                error_code = payload.get('error')
                error_description = payload.get('error_description')
        except ValueError:
            pass

        content_type = str(diagnostic_details.get('content_type', '')).lower()
        is_html = 'text/html' in content_type or '<html' in body.lower()
        if response.status_code == 400:
            category = 'invalid_request'
        elif response.status_code == 401:
            category = 'credentials_rejected'
        elif response.status_code == 403 and is_html:
            category = 'gateway_html_403'
        elif response.status_code == 403:
            category = 'forbidden_or_access_control'
        elif response.status_code == 429:
            category = 'rate_limited'
        elif response.status_code >= 500:
            category = 'provider_server_error'
        else:
            category = 'http_error'

        safe_body = _sanitize_response_body(body, (client_id, client_secret))
        diagnostic_details.update({
            'category': category,
            'response_body': safe_body,
            'provider_error_description': _sanitize_response_body(
                str(error_description or ''),
                (client_id, client_secret),
            ) or None,
        })
        error_code = error_code or category
        error_message = (
            f"Kopo Kopo OAuth {category.replace('_', ' ')} "
            f"(HTTP {response.status_code})."
        )

        logger.error(
            "Kopo Kopo OAuth request rejected: status=%d, error_code=%s, details=%s",
            response.status_code,
            error_code,
            diagnostic_details,
        )

        raise KopokopoAuthenticationError(
            error_message,
            status_code=response.status_code,
            error_code=error_code,
            **diagnostic_details,
        )

    def get_access_token(self) -> str:
        """
        Get a valid access token, fetching a new one if needed.

        This method is thread-safe and handles automatic token refresh.

        Returns:
            str: Valid access token

        Raises:
            KopokopoAuthenticationError: If token cannot be obtained
        """
        # Fast path: return cached token if still valid
        if self._cached_token and not self._cached_token.is_expired_at(self.clock()):
            return self._cached_token.token

        # Slow path: acquire lock and fetch new token
        with self._lock:
            # Double-check after acquiring lock
            if self._cached_token and not self._cached_token.is_expired_at(self.clock()):
                return self._cached_token.token

            self._cached_token = self._request_token()
            return self._cached_token.token

    def get_token_info(self) -> Optional[dict]:
        """
        Get information about the current token without triggering a refresh.

        Returns:
            dict with token info or None if no token cached
        """
        if self._cached_token is None:
            return None

        return {
            'expires_in': self._cached_token.expires_in_at(self.clock()),
            'is_expired': self._cached_token.is_expired_at(self.clock()),
        }

    def invalidate_token(self) -> None:
        """Force token invalidation (useful after 401 responses)."""
        with self._lock:
            self._cached_token = None


# Global auth instance (initialized lazily)
_auth_instance: Optional[KopokopoAuth] = None
_auth_lock = threading.Lock()


def get_kopokopo_auth() -> KopokopoAuth:
    """Get the global Kopo Kopo auth instance (singleton)."""
    global _auth_instance
    if _auth_instance is None:
        with _auth_lock:
            if _auth_instance is None:
                _auth_instance = KopokopoAuth()
    return _auth_instance


def reset_kopokopo_auth() -> None:
    """Reset the global auth instance (for testing)."""
    global _auth_instance
    with _auth_lock:
        _auth_instance = None