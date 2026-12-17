"""
Kopo Kopo OAuth 2.0 Authentication.

Implements the Client Credentials Grant flow for server-to-server authentication.
Handles token caching, automatic refresh, and thread-safe access.
"""

import logging
import os
import threading
import time
from dataclasses import dataclass
from typing import Optional

import requests

from app.payments.kopokopo.config import KopokopoConfig, get_kopokopo_config
from app.payments.kopokopo.exceptions import KopokopoAuthenticationError, KopokopoConfigurationError

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class KopokopoAccessToken:
    """Represents a Kopo Kopo access token with expiry tracking."""
    token: str
    expires_at: float  # Unix timestamp

    @property
    def is_expired(self) -> bool:
        """Check if token is expired (with 60 second buffer)."""
        return time.time() >= (self.expires_at - 60)

    @property
    def expires_in(self) -> int:
        """Get remaining lifetime in seconds."""
        return max(0, int(self.expires_at - time.time()))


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

        try:
            response = self.session.post(
                token_url,
                data=data,
                headers=headers,
                timeout=(5, 30),  # 5s connect, 30s read
            )
        except requests.Timeout as exc:
            logger.error("Kopo Kopo token request timed out: url=%s", token_url)
            raise KopokopoAuthenticationError(
                "Kopo Kopo token request timed out.",
                status_code=504,
            ) from exc
        except requests.RequestException as exc:
            logger.error("Kopo Kopo token request failed: url=%s, error=%s", token_url, exc)
            raise KopokopoAuthenticationError(
                f"Kopo Kopo token request failed: {exc}",
                status_code=502,
            ) from exc

        # Diagnostic: log response details (sanitized)
        logger.info(
            "Kopo Kopo token response: status=%d, content_type=%s",
            response.status_code,
            response.headers.get('Content-Type', 'unknown'),
        )

        # Handle HTTP errors
        if response.status_code >= 400:
            self._handle_token_error(response)

        # Parse response
        try:
            payload = response.json()
        except ValueError as exc:
            logger.error("Kopo Kopo returned invalid JSON: status=%d, body=%s", response.status_code, response.text[:500])
            raise KopokopoAuthenticationError(
                "Kopo Kopo returned invalid JSON response.",
                status_code=response.status_code,
            ) from exc

        access_token = payload.get('access_token')
        if not access_token or not isinstance(access_token, str):
            logger.error("Kopo Kopo response missing access_token: payload_keys=%s", list(payload.keys()))
            raise KopokopoAuthenticationError(
                "Kopo Kopo response missing access_token.",
                status_code=response.status_code,
            )

        # Token expires in seconds (default 3600 per Kopo Kopo docs)
        expires_in = payload.get('expires_in', 3600)
        try:
            expires_in = int(expires_in)
        except (TypeError, ValueError):
            expires_in = 3600

        # Ensure minimum lifetime
        expires_in = max(60, expires_in)

        now = self.clock()
        logger.info("Successfully obtained Kopo Kopo access token: expires_in=%ds", expires_in)
        return KopokopoAccessToken(
            token=access_token.strip(),
            expires_at=now + expires_in,
        )

    def _handle_token_error(self, response: requests.Response) -> None:
        """Handle token endpoint error responses."""
        error_code = None
        error_message = "Kopo Kopo authentication failed."
        response_body = ""

        try:
            payload = response.json()
            error_code = payload.get('error')
            error_description = payload.get('error_description')
            if error_description:
                error_message = error_description
            elif error_code:
                error_message = f"Kopo Kopo error: {error_code}"
            response_body = str(payload)
        except ValueError:
            response_body = response.text[:500] if response.text else ""

        # Diagnostic: log full error details (sanitized)
        logger.error(
            "Kopo Kopo authentication failed: status=%d, error_code=%s, error_message=%s, "
            "token_url=%s, client_id_present=%s, response_body=%s",
            response.status_code,
            error_code,
            error_message,
            self.config.token_url,
            bool(self.config.client_id),
            response_body,
        )

        raise KopokopoAuthenticationError(
            error_message,
            status_code=response.status_code,
            error_code=error_code,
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
        if self._cached_token and not self._cached_token.is_expired:
            return self._cached_token.token

        # Slow path: acquire lock and fetch new token
        with self._lock:
            # Double-check after acquiring lock
            if self._cached_token and not self._cached_token.is_expired:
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
            'expires_in': self._cached_token.expires_in,
            'is_expired': self._cached_token.is_expired,
            'token_preview': f"{self._cached_token.token[:8]}...{self._cached_token.token[-4:]}",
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