"""
Kopo Kopo API Client.

Provides low-level HTTP client for making authenticated requests to Kopo Kopo API.
Handles request signing, retries, and error handling.
"""

import json
import time
from typing import Any, Dict, Optional, Union

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from app.payments.kopokopo.authentication import KopokopoAuth, get_kopokopo_auth
from app.payments.kopokopo.config import KopokopoConfig, get_kopokopo_config
from app.payments.kopokopo.exceptions import (
    KopokopoAPIError,
    KopokopoAuthenticationError,
    KopokopoConfigurationError,
)


class KopokopoClient:
    """
    Kopo Kopo API Client.

    Handles authenticated API requests with:
    - Automatic token management
    - Request/response validation
    - Retry logic for transient errors
    - Proper error handling
    """

    # Default timeouts
    DEFAULT_CONNECT_TIMEOUT = 5
    DEFAULT_READ_TIMEOUT = 30

    def __init__(
        self,
        config: Optional[KopokopoConfig] = None,
        auth: Optional[KopokopoAuth] = None,
        session: Optional[requests.Session] = None,
    ):
        """
        Initialize the API client.

        Args:
            config: Kopo Kopo configuration
            auth: Authentication handler
            session: HTTP session (creates configured session if not provided)
        """
        self.config = config or get_kopokopo_config()
        self.auth = auth or get_kopokopo_auth()
        self.session = session or self._create_session()

    def _create_session(self) -> requests.Session:
        """Create a configured requests session with retry strategy."""
        session = requests.Session()

        # Configure retry strategy
        retry_strategy = Retry(
            total=3,
            backoff_factor=0.5,
            status_forcelist=[429, 500, 502, 503, 504],
            allowed_methods=["HEAD", "GET", "PUT", "DELETE", "OPTIONS", "TRACE", "POST"],
            raise_on_status=False,
        )
        adapter = HTTPAdapter(max_retries=retry_strategy)
        session.mount("http://", adapter)
        session.mount("https://", adapter)

        # Set default headers
        session.headers.update({
            'Accept': 'application/json',
            'Content-Type': 'application/json',
            'User-Agent': self.config.user_agent,
        })

        return session

    def _get_headers(self, *, idempotency_key: Optional[str] = None) -> Dict[str, str]:
        """Get headers for authenticated requests."""
        headers = {
            'Authorization': f'Bearer {self.auth.get_access_token()}',
            'Accept': 'application/json',
            'Content-Type': 'application/json',
            'User-Agent': self.config.user_agent,
        }
        if idempotency_key:
            headers['Idempotency-Key'] = idempotency_key
        return headers

    def _handle_response(self, response: requests.Response, operation: str) -> Dict[str, Any]:
        """
        Handle API response, raising appropriate exceptions on error.

        Args:
            response: Response object
            operation: Description of the operation for error messages

        Returns:
            Parsed JSON response

        Raises:
            KopokopoAPIError: On API errors
            KopokopoAuthenticationError: On 401 responses
        """
        # Handle 401 - token may be expired
        if response.status_code == 401:
            self.auth.invalidate_token()
            raise KopokopoAuthenticationError(
                "Kopo Kopo access token expired or invalid.",
                status_code=401,
            )

        # Handle other HTTP errors
        if response.status_code >= 400:
            self._handle_api_error(response, operation)

        # Parse JSON response
        try:
            payload = response.json() if response.content else {}
        except json.JSONDecodeError as exc:
            raise KopokopoAPIError(
                f"Kopo Kopo returned invalid JSON for {operation}.",
                status_code=response.status_code,
            ) from exc
        if not isinstance(payload, dict):
            payload = {}

        location = response.headers.get('Location')
        if location:
            payload = dict(payload)
            payload['location'] = location
        return payload

    def _handle_api_error(self, response: requests.Response, operation: str) -> None:
        """Parse and raise appropriate error from API response."""
        error_code = None
        error_type = None
        error_message = f"Kopo Kopo {operation} failed (HTTP {response.status_code})."
        request_id = None
        retry_after = None

        try:
            payload = response.json()
            error_code = payload.get('error') or payload.get('code')
            error_type = payload.get('error_type') or payload.get('type')
            error_message = (
                payload.get('message')
                or payload.get('error_description')
                or payload.get('description')
                or error_message
            )
            request_id = payload.get('request_id') or payload.get('requestId')
        except json.JSONDecodeError:
            pass

        # Check for Retry-After header
        retry_after_header = response.headers.get('Retry-After')
        if retry_after_header:
            try:
                retry_after = int(retry_after_header)
            except ValueError:
                pass

        raise KopokopoAPIError(
            error_message,
            status_code=response.status_code,
            error_code=error_code,
            error_type=error_type,
            request_id=request_id,
            retry_after=retry_after,
        )

    def request(
        self,
        method: str,
        path: str,
        *,
        json_data: Optional[Dict] = None,
        params: Optional[Dict] = None,
        idempotency_key: Optional[str] = None,
        timeout: Optional[tuple] = None,
    ) -> Dict[str, Any]:
        """
        Make an authenticated API request.

        Args:
            method: HTTP method (GET, POST, PUT, DELETE)
            path: API path (relative to base_url)
            json_data: Request body as dict
            params: Query parameters
            idempotency_key: Idempotency key for safe retries
            timeout: (connect, read) timeout tuple

        Returns:
            Parsed JSON response

        Raises:
            KopokopoAPIError: On API errors
            KopokopoAuthenticationError: On auth errors
        """
        url = f"{self.config.base_url.rstrip('/')}{path}"
        operation = method.lower()
        headers = self._get_headers(idempotency_key=idempotency_key)
        timeout = timeout or (self.DEFAULT_CONNECT_TIMEOUT, self.DEFAULT_READ_TIMEOUT)

        try:
            response = self.session.request(
                method=method.upper(),
                url=url,
                json=json_data,
                params=params,
                headers=headers,
                timeout=timeout,
            )
        except requests.Timeout as exc:
            raise KopokopoAPIError(
                f"Kopo Kopo {operation} request timed out.",
                status_code=504,
            ) from exc
        except requests.RequestException as exc:
            raise KopokopoAPIError(
                f"Kopo Kopo {operation} request failed: {exc}",
                status_code=502,
            ) from exc

        if response.status_code == 401:
            self.auth.invalidate_token()
            headers = self._get_headers(idempotency_key=idempotency_key)
            try:
                response = self.session.request(
                    method=method.upper(),
                    url=url,
                    json=json_data,
                    params=params,
                    headers=headers,
                    timeout=timeout,
                )
            except requests.Timeout as exc:
                raise KopokopoAPIError(
                    f"Kopo Kopo {operation} request timed out.",
                    status_code=504,
                ) from exc
            except requests.RequestException as exc:
                raise KopokopoAPIError(
                    f"Kopo Kopo {operation} request failed: {exc}",
                    status_code=502,
                ) from exc

        return self._handle_response(response, operation)

    def get(self, path: str, **kwargs) -> Dict[str, Any]:
        """Make a GET request."""
        return self.request('GET', path, **kwargs)

    def post(self, path: str, **kwargs) -> Dict[str, Any]:
        """Make a POST request."""
        return self.request('POST', path, **kwargs)

    def put(self, path: str, **kwargs) -> Dict[str, Any]:
        """Make a PUT request."""
        return self.request('PUT', path, **kwargs)

    def delete(self, path: str, **kwargs) -> Dict[str, Any]:
        """Make a DELETE request."""
        return self.request('DELETE', path, **kwargs)


# Global client instance
_client_instance: Optional[KopokopoClient] = None
_client_lock = __import__('threading').Lock()


def get_kopokopo_client() -> KopokopoClient:
    """Get the global Kopo Kopo client instance (singleton)."""
    global _client_instance
    if _client_instance is None:
        with _client_lock:
            if _client_instance is None:
                _client_instance = KopokopoClient()
    return _client_instance


def reset_kopokopo_client() -> None:
    """Reset the global client instance (for testing)."""
    global _client_instance
    with _client_lock:
        _client_instance = None