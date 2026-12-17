"""
Kopo Kopo Configuration Management.

Handles loading and validation of Kopo Kopo configuration from environment variables.
Supports both sandbox and production environments.
"""

import os
from dataclasses import dataclass, field
from typing import Optional


@dataclass(frozen=True)
class KopokopoConfig:
    """Kopo Kopo configuration loaded from environment variables."""

    # Environment: 'sandbox' or 'production'
    environment: str

    # Base API URL
    base_url: str

    # OAuth credentials
    client_id: str
    client_secret: str

    # Kopo Kopo API key used to verify webhook signatures
    api_key: str

    # User agent for API requests
    user_agent: str = "PazuriFish / 1.0 Backend payment integration"

    # Till number (buy goods shortcode) - required for payment initiation
    till_number: str = ""

    # OAuth token URL
    token_url: str = ""

    # Optional: Incoming payments URL (defaults to base_url + /api/v2/incoming_payments)
    incoming_payments_url: str = field(init=False)

    # Optional: Webhook subscriptions URL
    webhook_subscriptions_url: str = field(init=False)

    def __post_init__(self):
        # Set derived URLs
        if not self.token_url:
            token_host = 'app.kopokopo.com' if self.environment == 'production' else self.base_url.rstrip('/')
            object.__setattr__(
                self,
                'token_url',
                f"https://{token_host}/oauth/token" if self.environment == 'production' else f"{token_host}/oauth/token",
            )
        object.__setattr__(self, 'incoming_payments_url', f"{self.base_url.rstrip('/')}/api/v2/incoming_payments")
        object.__setattr__(self, 'webhook_subscriptions_url', f"{self.base_url.rstrip('/')}/api/v2/webhook_subscriptions")

    @property
    def is_sandbox(self) -> bool:
        """Check if running in sandbox mode."""
        return self.environment.lower() == 'sandbox'

    @property
    def is_production(self) -> bool:
        """Check if running in production mode."""
        return self.environment.lower() == 'production'


def _read_required_env(name: str) -> str:
    """Read a required environment variable, raising an error if missing."""
    value = os.getenv(name)
    if not value or not value.strip():
        raise KopokopoConfigurationError(f"Required environment variable {name} is not set or is empty.")
    return value.strip()


def _read_optional_env(name: str, default: str = "") -> str:
    """Read an optional environment variable with a default."""
    value = os.getenv(name)
    if value is None or not value.strip():
        return default
    return value.strip()


def get_kopokopo_config() -> KopokopoConfig:
    """
    Load and validate Kopo Kopo configuration from environment variables.

    Required environment variables:
    - KOPOKOPO_ENVIRONMENT: 'sandbox' or 'production'
    - KOPOKOPO_BASE_URL: Base API URL (e.g., https://sandbox.kopokopo.com)
    - KOPOKOPO_CLIENT_ID: Application client ID
    - KOPOKOPO_CLIENT_SECRET: Application client secret
    - KOPOKOPO_API_KEY: API key used to verify webhook signatures
    - KOPOKOPO_TOKEN_URL: OAuth token URL

    Optional environment variables:
    - KOPOKOPO_TILL_NUMBER: Buy goods till number (required for payments)
    - KOPOKOPO_USER_AGENT: Custom user agent string

    Returns:
        KopokopoConfig: Validated configuration object

    Raises:
        KopokopoConfigurationError: If configuration is invalid or incomplete
    """
    environment = _read_required_env('KOPOKOPO_ENVIRONMENT').lower()
    if environment not in ('sandbox', 'production'):
        raise KopokopoConfigurationError(
            f"KOPOKOPO_ENVIRONMENT must be 'sandbox' or 'production', got '{environment}'"
        )

    base_url = _read_required_env('KOPOKOPO_BASE_URL').rstrip('/')

    # Validate base URL format
    if environment == 'sandbox':
        expected_host = 'sandbox.kopokopo.com'
    else:
        expected_host = 'api.kopokopo.com'

    if expected_host not in base_url:
        raise KopokopoConfigurationError(
            f"KOPOKOPO_BASE_URL must contain '{expected_host}' for {environment} environment, got '{base_url}'"
        )

    client_id = _read_required_env('KOPOKOPO_CLIENT_ID')
    client_secret = _read_required_env('KOPOKOPO_CLIENT_SECRET')
    api_key = _read_required_env('KOPOKOPO_API_KEY')

    # Till number is required for payment initiation but optional for config loading
    # (allows webhook-only deployments)
    till_number = _read_optional_env('KOPOKOPO_TILL_NUMBER')

    user_agent = _read_optional_env('KOPOKOPO_USER_AGENT', 'PazuriFish/1.0 PaymentIntegration')
    default_token_url = (
        'https://app.kopokopo.com/oauth/token'
        if environment == 'production'
        else f"{base_url}/oauth/token"
    )
    token_url = _read_optional_env('KOPOKOPO_TOKEN_URL', default_token_url)
    if environment == 'production' and token_url != 'https://app.kopokopo.com/oauth/token':
        raise KopokopoConfigurationError(
            "KOPOKOPO_TOKEN_URL must be https://app.kopokopo.com/oauth/token in production."
        )

    return KopokopoConfig(
        environment=environment,
        base_url=base_url,
        client_id=client_id,
        client_secret=client_secret,
        api_key=api_key,
        token_url=token_url,
        till_number=till_number,
        user_agent=user_agent,
    )


# Import exceptions for validation
from app.payments.kopokopo.exceptions import KopokopoConfigurationError