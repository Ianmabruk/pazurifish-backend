"""
Kopo Kopo Payment Gateway Integration for Pazuri Fish.

This module provides a complete integration with the Kopo Kopo API for
processing M-Pesa payments via their Buy Goods (Till) service.
"""

from app.payments.kopokopo.config import KopokopoConfig, get_kopokopo_config
from app.payments.kopokopo.authentication import KopokopoAuth, get_kopokopo_auth
from app.payments.kopokopo.client import KopokopoClient, get_kopokopo_client
from app.payments.kopokopo.service import KopokopoPaymentService, get_kopokopo_payment_service
from app.payments.kopokopo.exceptions import (
    KopokopoError,
    KopokopoAuthenticationError,
    KopokopoConfigurationError,
    KopokopoAPIError,
    KopokopoWebhookError,
    KopokopoValidationError,
)

__all__ = [
    'KopokopoConfig',
    'get_kopokopo_config',
    'KopokopoAuth',
    'get_kopokopo_auth',
    'KopokopoClient',
    'get_kopokopo_client',
    'KopokopoPaymentService',
    'get_kopokopo_payment_service',
    'KopokopoError',
    'KopokopoAuthenticationError',
    'KopokopoConfigurationError',
    'KopokopoAPIError',
    'KopokopoWebhookError',
    'KopokopoValidationError',
]