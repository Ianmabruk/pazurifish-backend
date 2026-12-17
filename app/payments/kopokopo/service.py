"""
Kopo Kopo Payment Service.

High-level business logic for payment operations:
- Incoming payment (STK Push) initiation
- Payment status checking
- Webhook event processing
"""

import hashlib
import hmac
import logging
import uuid
from dataclasses import dataclass
from datetime import datetime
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
        if not isinstance(amount, int):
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

        # Use provided till number or config default
        till = till_number or self.config.till_number
        if not till:
            raise KopokopoValidationError(
                "Till number is required. Set KOPOKOPO_TILL_NUMBER or provide till_number parameter."
            )

        # Generate idempotency key if not provided
        if not idempotency_key:
            idempotency_key = f"pazuri-{reference}-{uuid.uuid4().hex[:8]}"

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
                "value": amount,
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
                if key != 'customer_name' and isinstance(value, (str, int, float, bool))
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
        links = attributes.get('_links') or data.get('_links') or {}

        status = attributes.get('status') or data.get('status') or 'unknown'
        if isinstance(status, str):
            status = status.lower()
        if status == 'success':
            status = 'completed'
        elif status == 'received':
            status = 'completed'
        else:
            status = 'pending'

        amount = resource.get('amount', attributes.get('amount', 0))
        try:
            amount = int(float(amount))
        except (TypeError, ValueError):
            amount = 0

        return PaymentStatus(
            payment_id=data.get('id') or attributes.get('id') or '',
            status=status,
            amount=amount,
            phone_number=resource.get('sender_phone_number') or attributes.get('phone_number') or '',
            till_number=resource.get('till_number') or attributes.get('till_number') or '',
            reference=resource.get('reference') or attributes.get('reference') or '',
            metadata=attributes.get('metadata') or data.get('metadata'),
            created_at=parse_dt(attributes.get('initiation_time') or data.get('created_at')) or datetime.utcnow(),
            updated_at=parse_dt(data.get('updated_at') or attributes.get('updated_at')) or datetime.utcnow(),
            completed_at=parse_dt(data.get('completed_at')),
            failure_reason=attributes.get('failure_reason') or (event.get('errors')[0] if event.get('errors') else None),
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
        api_key = self.config.api_key
        if not api_key:
            logger.warning("Webhook API key not configured, rejecting signature verification")
            return False

        if not signature:
            return False

        # Kopo Kopo signs webhook bodies with HMAC-SHA256 using the application API key.
        expected = hmac.new(
            api_key.encode('utf-8'),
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