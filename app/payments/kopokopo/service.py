"""
Kopo Kopo Payment Service.

High-level business logic for payment operations:
- Incoming payment (STK Push) initiation
- Payment status checking
- Webhook event processing
- Webhook subscription management
"""

import hashlib
import hmac
import logging
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Dict, List, Optional

from app.payments.kopokopo.client import KopokopoClient, get_kopokopo_client
from app.payments.kopokopo.config import KopokopoConfig, get_kopokopo_config
from app.payments.kopokopo.exceptions import (
    KopokopoAPIError,
    KopokopoValidationError,
    KopokopoWebhookError,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class IncomingPaymentRequest:
    """Request parameters for initiating an incoming payment (STK Push)."""
    amount: int  # Amount in cents (KES)
    phone_number: str  # Format: 2547XXXXXXXX
    till_number: str  # Buy goods till number
    callback_url: str  # Webhook callback URL
    reference: str  # Merchant reference (order ID)
    metadata: Optional[Dict[str, Any]] = None


@dataclass(frozen=True)
class IncomingPaymentResponse:
    """Response from initiating an incoming payment."""
    payment_id: str  # Kopo Kopo payment ID
    location: str  # Resource location header
    status: str  # Initial status (typically 'pending')
    request_id: str  # Kopo Kopo request ID


@dataclass(frozen=True)
class PaymentStatus:
    """Payment status information."""
    payment_id: str
    status: str  # pending, completed, failed, cancelled
    amount: int
    phone_number: str
    till_number: str
    reference: str
    metadata: Optional[Dict[str, Any]]
    created_at: datetime
    updated_at: datetime
    completed_at: Optional[datetime] = None
    failure_reason: Optional[str] = None
    currency: str = ''


def payment_amount_matches_order(payment: PaymentStatus, order_total: float) -> bool:
    """Return whether a provider-reported amount exactly covers an order in KES."""
    try:
        expected_amount = int(
            (Decimal(str(order_total)) * 100).quantize(
                Decimal('1'),
                rounding=ROUND_HALF_UP,
            )
        )
    except (InvalidOperation, TypeError, ValueError, OverflowError):
        return False

    return (
        payment.currency.strip().upper() == 'KES'
        and payment.amount == expected_amount
    )


@dataclass(frozen=True)
class WebhookSubscription:
    """Webhook subscription information."""
    id: str
    event_type: str
    scope: str
    scope_reference: str
    target_url: str
    status: str
    created_at: datetime
    updated_at: datetime


class KopokopoPaymentService:
    """
    High-level payment service for Kopo Kopo integration.

    Provides business logic for:
    - Initiating STK Push (incoming payments)
    - Checking payment status
    - Processing webhook notifications
    """

    def __init__(
        self,
        client: Optional[KopokopoClient] = None,
        config: Optional[KopokopoConfig] = None,
    ):
        """
        Initialize the payment service.

        Args:
            client: Kopo Kopo API client
            config: Kopo Kopo configuration
        """
        self.client = client or get_kopokopo_client()
        self.config = config or get_kopokopo_config()

    def _validate_phone_number(self, phone: str) -> str:
        """
        Validate and normalize Kenyan phone number.

        Accepts formats: 07XXXXXXXX, 2547XXXXXXXX, +2547XXXXXXXX
        Returns: 2547XXXXXXXX format
        """
        cleaned = phone.replace(' ', '').replace('-', '').replace('+', '')

        if cleaned.startswith('254') and len(cleaned) == 12 and cleaned[3] in ('1', '7'):
            national = cleaned[3:]
            return f'+{cleaned}'
        if cleaned.startswith(('07', '01')) and len(cleaned) == 10:
            return '+254' + cleaned[1:]
        if cleaned.startswith(('7', '1')) and len(cleaned) == 9:
            return '+254' + cleaned

        raise KopokopoValidationError(
            f"Invalid Kenyan phone number format: {phone}. "
            "Expected formats: 07XXXXXXXX, 01XXXXXXXX, 2547XXXXXXXX, 2541XXXXXXXX, or their +254 equivalent."
        )

    def _validate_amount(self, amount: int) -> int:
        """
        Validate payment amount.

        Args:
            amount: Amount in cents (KES)

        Returns:
            Validated amount

        Raises:
            KopokopoValidationError: If amount is invalid
        """
        if not isinstance(amount, int) or isinstance(amount, bool):
            raise KopokopoValidationError("Amount must be an integer (cents).")

        if amount <= 0:
            raise KopokopoValidationError("Amount must be greater than zero.")

        if amount > 10_000_000:  # 100,000 KES max
            raise KopokopoValidationError("Amount exceeds maximum allowed (100,000 KES).")

        return amount

    def initiate_incoming_payment(
        self,
        amount: int,
        phone_number: str,
        reference: str,
        callback_url: str,
        metadata: Optional[Dict[str, Any]] = None,
        till_number: Optional[str] = None,
        idempotency_key: Optional[str] = None,
    ) -> IncomingPaymentResponse:
        """
        Initiate an incoming payment (STK Push) via Kopo Kopo.

        Args:
            amount: Amount in cents (KES)
            phone_number: Customer phone number (07XXXXXXXX or 2547XXXXXXXX)
            reference: Merchant reference (e.g., order ID)
            callback_url: Webhook URL for payment notifications
            metadata: Optional metadata to attach to payment
            till_number: Buy goods till number (uses config default if not provided)
            idempotency_key: Optional idempotency key for safe retries

        Returns:
            IncomingPaymentResponse with payment details

        Raises:
            KopokopoValidationError: If input validation fails
            KopokopoAPIError: If API request fails
        """
        # Validate inputs
        amount = self._validate_amount(amount)
        phone_number = self._validate_phone_number(phone_number)
        if not reference or not reference.strip():
            raise KopokopoValidationError("Payment reference is required.")

        # Use provided till number or config default
        till = till_number or self.config.till_number
        if not till:
            raise KopokopoValidationError(
                "Till number is required. Set KOPOKOPO_TILL_NUMBER or provide till_number parameter."
            )

        # Generate idempotency key if not provided
        if not idempotency_key:
            idempotency_key = f"pazuri-{reference}"

        name = str((metadata or {}).get('customer_name') or 'Pazuri').strip() or 'Pazuri'
        name_parts = name.split()
        payload = {
            "payment_channel": "M-PESA STK Push",
            "till_number": till,
            "subscriber": {
                "first_name": name_parts[0],
                "last_name": ' '.join(name_parts[1:]) if len(name_parts) > 1 else 'Customer',
                "phone_number": phone_number,
            },
            "amount": {
                "currency": "KES",
                "value": amount // 100 if amount % 100 == 0 else amount / 100,
            },
            "metadata": {
                "reference": reference,
                "notes": "Pazuri Fish order",
            },
            "_links": {
                "callback_url": callback_url,
            },
        }
        if metadata:
            payload["metadata"].update({
                key: value for key, value in metadata.items()
                if key not in ('customer_name', 'reference', 'notes')
                and isinstance(value, (str, int, float, bool))
            })
            if len(payload["metadata"]) > 5:
                payload["metadata"] = dict(list(payload["metadata"].items())[:5])

        logger.info(
            "Initiating incoming payment: amount=%d, phone=%s, till=%s, reference=%s",
            amount,
            phone_number[-4:],  # Log only last 4 digits for privacy
            till,
            reference,
        )

        # Make API request
        response = self.client.post(
            '/api/v2/incoming_payments',
            json_data=payload,
            idempotency_key=idempotency_key,
        )

        # Kopo Kopo 201 responses normally contain the resource URL in Location.
        location = response.get('location', '')
        payment_id = response.get('id') or response.get('payment_id')
        if not payment_id and location:
            payment_id = location.rstrip('/').rsplit('/', 1)[-1]
        if not payment_id:
            raise KopokopoAPIError(
                "Kopo Kopo response missing payment ID.",
                status_code=200,
            )

        return IncomingPaymentResponse(
            payment_id=payment_id,
            location=location,
            status=response.get('status', 'pending'),
            request_id=response.get('request_id', ''),
        )

    def get_payment_status(self, payment_id: str) -> PaymentStatus:
        """
        Get payment status from Kopo Kopo.

        Args:
            payment_id: Kopo Kopo payment ID

        Returns:
            PaymentStatus with current payment state

        Raises:
            KopokopoAPIError: If API request fails
        """
        if not payment_id:
            raise KopokopoValidationError("Payment ID is required.")

        logger.debug("Fetching payment status for: %s", payment_id)

        response = self.client.get(f'/api/v2/incoming_payments/{payment_id}')

        return self._parse_payment_status(response)

    def _parse_payment_status(self, data: Dict[str, Any]) -> PaymentStatus:
        """Parse payment status from API response."""
        if isinstance(data.get('data'), dict):
            data = data['data']

        # Parse timestamps
        def parse_dt(value: Optional[str]) -> Optional[datetime]:
            if not value:
                return None
            try:
                # Kopo Kopo uses ISO 8601 format
                return datetime.fromisoformat(value.replace('Z', '+00:00'))
            except ValueError:
                logger.warning("Failed to parse datetime: %s", value)
                return None

        attributes = data.get('attributes') or data
        event = attributes.get('event') or {}
        resource = attributes.get('resource') or event.get('resource') or {}
        metadata = attributes.get('metadata') or data.get('metadata')
        if not isinstance(metadata, dict):
            metadata = None

        provider_status = str(attributes.get('status') or data.get('status') or 'unknown').strip().lower()
        status_map = {
            'success': 'completed',
            'completed': 'completed',
            'received': 'completed',
            'failed': 'failed',
            'failure': 'failed',
            'cancelled': 'cancelled',
            'canceled': 'cancelled',
            'expired': 'expired',
            'pending': 'pending',
            'processing': 'processing',
            'created': 'pending',
        }
        status = status_map.get(provider_status, 'pending')
        if provider_status not in status_map:
            logger.warning("Unknown Kopo Kopo payment status: %s", provider_status)

        try:
            amount_value = Decimal(str(resource.get('amount', attributes.get('amount', 0))))
            if not amount_value.is_finite() or amount_value < 0:
                raise InvalidOperation
            amount = int((amount_value * 100).quantize(Decimal('1'), rounding=ROUND_HALF_UP))
        except (InvalidOperation, TypeError, ValueError, OverflowError):
            amount = 0

        errors = event.get('errors')
        if isinstance(errors, list):
            failure_reason = str(errors[0]) if errors else None
        elif isinstance(errors, str):
            failure_reason = errors
        else:
            failure_reason = None

        return PaymentStatus(
            payment_id=data.get('id') or attributes.get('id') or '',
            status=status,
            amount=amount,
            phone_number=resource.get('sender_phone_number') or attributes.get('phone_number') or '',
            till_number=resource.get('till_number') or attributes.get('till_number') or '',
            reference=(
                (metadata or {}).get('reference')
                or resource.get('reference')
                or attributes.get('reference')
                or ''
            ),
            metadata=metadata,
            created_at=parse_dt(attributes.get('initiation_time') or data.get('created_at')) or datetime.utcnow(),
            updated_at=parse_dt(data.get('updated_at') or attributes.get('updated_at')) or datetime.utcnow(),
            completed_at=parse_dt(
                data.get('completed_at')
                or attributes.get('completed_at')
                or resource.get('origination_time')
            ),
            failure_reason=attributes.get('failure_reason') or failure_reason,
            currency=str(resource.get('currency') or attributes.get('currency') or '').strip(),
        )

    def verify_webhook_signature(self, payload: bytes, signature: str) -> bool:
        """
        Verify Kopo Kopo webhook signature using HMAC-SHA256.

        Args:
            payload: Raw request body bytes
            signature: Signature from X-KopoKopo-Signature header

        Returns:
            True if signature is valid
        """
        client_secret = self.config.client_secret
        if not client_secret:
            logger.warning("KopoKopo client secret not configured, rejecting signature verification")
            return False

        if not signature:
            return False

        # KopoKopo's webhook guide specifies the OAuth application's client secret.
        expected = hmac.new(
            client_secret.encode('utf-8'),
            payload,
            hashlib.sha256,
        ).hexdigest()

        # Constant-time comparison
        return hmac.compare_digest(expected, signature)

    def parse_webhook_event(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """
        Parse and validate webhook event payload.

        Args:
            payload: Parsed JSON payload from webhook

        Returns:
            Normalized event data

        Raises:
            KopokopoWebhookError: If payload is invalid
        """
        event_type = payload.get('topic') or payload.get('type') or payload.get('event')
        if not event_type:
            raise KopokopoWebhookError("Webhook payload missing event type.")

        data = payload.get('data') or payload.get('resource') or {}
        if payload.get('event') and isinstance(payload['event'], dict):
            data = payload['event']
        elif payload.get('event') and not isinstance(payload['event'], dict):
            data = payload

        event = {
            'event_type': event_type,
            'event_id': payload.get('id') or payload.get('event_id'),
            'timestamp': payload.get('created_at') or payload.get('timestamp'),
            'payment': self._parse_payment_status(data) if data else None,
        }

        logger.info("Received webhook event: type=%s, payment_id=%s",
                    event_type, event['payment'].payment_id if event['payment'] else 'N/A')

        return event

    # --- Webhook Subscription Management ---

    def create_webhook_subscription(
        self,
        event_type: str = 'buygoods_transaction_received',
        scope: str = 'till',
        scope_reference: Optional[str] = None,
        target_url: Optional[str] = None,
    ) -> WebhookSubscription:
        """
        Create a webhook subscription for Kopo Kopo events.

        Args:
            event_type: Type of event to subscribe to (default: buygoods_transaction_received)
            scope: Scope type ('till' or 'paybill')
            scope_reference: Till number or paybill number (uses config default if not provided)
            target_url: Webhook target URL (uses default callback URL if not provided)

        Returns:
            WebhookSubscription with subscription details

        Raises:
            KopokopoValidationError: If required parameters are missing
            KopokopoAPIError: If API request fails
        """
        # Use provided scope_reference or config default
        scope_ref = scope_reference or self.config.till_number
        if not scope_ref:
            raise KopokopoValidationError(
                "Scope reference (till number) is required. Set KOPOKOPO_TILL_NUMBER or provide scope_reference parameter."
            )

        # Use provided target_url or default callback URL
        if not target_url:
            backend_url = self.config.base_url.replace('api.kopokopo.com', '').rstrip('/')
            # We need to get the actual backend URL from app config, but we don't have it here
            # The caller should provide the target_url
            raise KopokopoValidationError(
                "Target URL is required for webhook subscription. Provide target_url parameter."
            )

        payload = {
            "event_type": event_type,
            "scope": scope,
            "scope_reference": scope_ref,
            "target_url": target_url,
        }

        logger.info(
            "Creating webhook subscription: event_type=%s, scope=%s, scope_reference=%s, target_url=%s",
            event_type, scope, scope_ref, target_url
        )

        response = self.client.post(
            '/api/v2/webhook_subscriptions',
            json_data=payload,
        )

        # Parse response
        location = response.get('location', '')
        subscription_id = response.get('id') or (location.rstrip('/').rsplit('/', 1)[-1] if location else '')

        return WebhookSubscription(
            id=subscription_id,
            event_type=event_type,
            scope=scope,
            scope_reference=scope_ref,
            target_url=target_url,
            status=response.get('status', 'active'),
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
        )

    def get_webhook_subscriptions(self) -> List[WebhookSubscription]:
        """
        List all webhook subscriptions.

        Returns:
            List of WebhookSubscription objects

        Raises:
            KopokopoAPIError: If API request fails
        """
        logger.debug("Fetching webhook subscriptions")

        response = self.client.get('/api/v2/webhook_subscriptions')

        subscriptions = []
        for item in response.get('data', []):
            attrs = item.get('attributes', {})
            subscriptions.append(WebhookSubscription(
                id=item.get('id', ''),
                event_type=attrs.get('event_type', ''),
                scope=attrs.get('scope', ''),
                scope_reference=attrs.get('scope_reference', ''),
                target_url=attrs.get('target_url', ''),
                status=attrs.get('status', 'unknown'),
                created_at=datetime.utcnow(),  # Will parse if available
                updated_at=datetime.utcnow(),
            ))

        return subscriptions

    def ensure_webhook_subscription(
        self,
        target_url: str,
        event_type: str = 'buygoods_transaction_received',
        scope: str = 'till',
        scope_reference: Optional[str] = None,
    ) -> WebhookSubscription:
        """
        Ensure a webhook subscription exists for the given parameters.
        Checks existing subscriptions first, creates new one if needed.

        Args:
            target_url: Webhook target URL (required)
            event_type: Type of event to subscribe to
            scope: Scope type ('till' or 'paybill')
            scope_reference: Till number or paybill number

        Returns:
            WebhookSubscription (existing or newly created)

        Raises:
            KopokopoAPIError: If API request fails
        """
        logger.info("Ensuring webhook subscription exists for: %s", target_url)

        # Check existing subscriptions
        existing = self.get_webhook_subscriptions()
        for sub in existing:
            if (sub.event_type == event_type and
                sub.scope == scope and
                sub.scope_reference == (scope_reference or self.config.till_number) and
                sub.target_url == target_url and
                sub.status == 'active'):
                logger.info("Found existing active webhook subscription: %s", sub.id)
                return sub

        # Create new subscription
        logger.info("No existing subscription found, creating new one")
        return self.create_webhook_subscription(
            event_type=event_type,
            scope=scope,
            scope_reference=scope_reference,
            target_url=target_url,
        )


# Global service instance
_service_instance: Optional[KopokopoPaymentService] = None
_service_lock = __import__('threading').Lock()


def get_kopokopo_payment_service() -> KopokopoPaymentService:
    """Get the global Kopo Kopo payment service instance (singleton)."""
    global _service_instance
    if _service_instance is None:
        with _service_lock:
            if _service_instance is None:
                _service_instance = KopokopoPaymentService()
    return _service_instance


def reset_kopokopo_payment_service() -> None:
    """Reset the global service instance (for testing)."""
    global _service_instance
    with _service_lock:
        _service_instance = None