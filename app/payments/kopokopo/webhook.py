"""
Kopo Kopo Webhook Handler.

Processes incoming webhook notifications from Kopo Kopo.
Handles signature verification and event routing.
"""

import json
import logging
from datetime import datetime
from typing import Any, Dict

from flask import Blueprint, current_app, request, jsonify

from sqlalchemy.exc import IntegrityError

from app import db
from app.models import Order, RechargeRequest, Customer, LoyaltyAccount, LoyaltyTransaction
from app.payments.kopokopo.service import (
    get_kopokopo_payment_service,
    payment_amount_matches_order,
)
from app.payments.kopokopo.models import KopokopoPayment, KopokopoWebhookEvent
from app.payments.kopokopo.exceptions import KopokopoWebhookError
from app.routes.wallet import calculate_loyalty_points, _send_wallet_credited_email
from app.phone_numbers import normalize_kenyan_phone
from app.wallet_recharges import RechargeVerificationError, process_verified_recharge
from app.order_notifications import notify_payment_confirmed

logger = logging.getLogger(__name__)

# Create blueprint
kopokopo_webhook_bp = Blueprint('kopokopo_webhook', __name__, url_prefix='/api/payments/kopokopo/webhook')


@kopokopo_webhook_bp.route('', methods=['POST'])
def handle_webhook():
    """
    Handle incoming Kopo Kopo webhook notifications.

    Expected headers:
    - X-KopoKopo-Signature: HMAC-SHA256 signature of the payload
    - X-KopoKopo-Event: Event type (optional, also in payload)

    Expected payload:
    {
        "type": "incoming_payment.completed" | "incoming_payment.failed" | ...,
        "id": "evt_...",
        "created_at": "2024-01-15T10:30:00Z",
        "data": { ... payment object ... }
    }
    """
    # Get raw payload for signature verification
    raw_payload = request.get_data()

    # Get signature from header
    signature = request.headers.get('X-KopoKopo-Signature', '')

    # Verify signature
    service = get_kopokopo_payment_service()
    if not service.verify_webhook_signature(raw_payload, signature):
        logger.warning(
            "Invalid webhook signature from IP: %s",
            request.remote_addr,
        )
        return jsonify({'error': 'Invalid signature'}), 401

    # Parse JSON payload
    try:
        payload = json.loads(raw_payload)
    except json.JSONDecodeError as exc:
        logger.error("Invalid JSON in webhook payload: %s", exc)
        return jsonify({'error': 'Invalid JSON'}), 400

    # Parse and validate event
    try:
        event = service.parse_webhook_event(payload)
    except KopokopoWebhookError as exc:
        logger.error("Invalid webhook event: %s", exc)
        return jsonify({'error': 'Invalid event'}), 400

    event_id = event.get('event_id')
    if not event_id:
        return jsonify({'error': 'Webhook event is missing its provider event ID.'}), 400

    try:
        webhook_event, duplicate_processed = _store_webhook_event(payload, event)
    except Exception:
        logger.exception("Unable to persist KopoKopo webhook event %s", event_id)
        db.session.rollback()
        return jsonify({'error': 'Unable to record webhook event.'}), 503
    if duplicate_processed:
        return jsonify({'status': 'duplicate'}), 200

    # Process event based on type
    try:
        payment = event.get('payment')
        attempt = (
            KopokopoPayment.query.filter_by(payment_id=payment.payment_id).first()
            if payment else None
        )
        if attempt and attempt.order_id is None and attempt.reference.startswith('recharge_'):
            verified_payment = service.get_payment_status(payment.payment_id)
            if verified_payment.payment_id != attempt.payment_id or verified_payment.reference != attempt.reference:
                raise RechargeVerificationError(
                    'Provider payment ID or recharge reference does not match the stored attempt.',
                )
            event['payment'] = verified_payment
        _process_webhook_event(event, webhook_event=webhook_event)
    except RechargeVerificationError as exc:
        db.session.rollback()
        logger.warning("KopoKopo webhook %s failed recharge validation: %s", event_id, exc)
        _record_webhook_failure(event_id, str(exc), event.get('payment'))
        if exc.retryable:
            return jsonify({'error': 'Recharge attempt is not available yet; retry the event.'}), 503
        return jsonify({'status': 'rejected', 'error': 'Payment could not be matched to a recharge.'}), 200
    except Exception as exc:
        logger.exception("Error processing webhook event: %s", exc)
        db.session.rollback()
        _record_webhook_failure(event_id, str(exc))
        return jsonify({'error': 'Webhook processing failed; retry the event.'}), 503

    return jsonify({'status': 'received'}), 200


def _store_webhook_event(payload: Dict[str, Any], event: Dict[str, Any]):
    """Persist a provider event and identify already completed duplicate deliveries."""
    event_id = event.get('event_id') or payload.get('id')
    existing = KopokopoWebhookEvent.query.filter_by(event_id=event_id).with_for_update().first()
    if existing:
        return existing, bool(existing.processed)

    webhook_event = KopokopoWebhookEvent(
        event_id=event_id,
        event_type=event.get('event_type') or payload.get('type') or 'unknown',
        payment_id=event.get('payment').payment_id if event.get('payment') else None,
        payload=payload,
        processed=False,
    )
    try:
        db.session.add(webhook_event)
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        existing = KopokopoWebhookEvent.query.filter_by(event_id=event_id).with_for_update().first()
        if existing:
            return existing, bool(existing.processed)
        raise
    return webhook_event, False


def _record_webhook_failure(event_id: str, error: str, provider_payment=None) -> None:
    """Record an unsuccessful delivery so transient failures remain retryable."""
    try:
        webhook_event = KopokopoWebhookEvent.query.filter_by(event_id=event_id).first()
        if webhook_event:
            if provider_payment and provider_payment.status == 'completed':
                local_payment = KopokopoPayment.query.filter_by(
                    payment_id=provider_payment.payment_id,
                ).with_for_update().first()
                if local_payment and local_payment.reference.startswith('recharge_'):
                    local_payment.status = provider_payment.status
                    local_payment.amount = provider_payment.amount
                    local_payment.currency = provider_payment.currency or local_payment.currency
                    local_payment.phone_number = provider_payment.phone_number or local_payment.phone_number
                    local_payment.payment_metadata = provider_payment.metadata or local_payment.payment_metadata
                    local_payment.failure_reason = error[:1000]
                    local_payment.completed_at = provider_payment.completed_at or datetime.utcnow()
                    local_payment.updated_at = datetime.utcnow()
                    recharge = RechargeRequest.query.filter_by(
                        payment_reference=local_payment.reference,
                    ).with_for_update().first()
                    if recharge and recharge.status in {'pending', 'awaiting_verification'}:
                        recharge.status = 'failed'
                        recharge.verification_source = 'kopokopo_webhook'
                        recharge.provider_transaction_ref = local_payment.payment_id
                        recharge.provider_receipt_number = (provider_payment.metadata or {}).get('receipt_number')
                        recharge.updated_at = datetime.utcnow()
            webhook_event.processed = False
            webhook_event.processing_error = error[:4000]
            webhook_event.processed_at = None
            db.session.commit()
    except Exception:
        logger.exception("Unable to record failure for KopoKopo webhook %s", event_id)
        db.session.rollback()


def _process_webhook_event(event: Dict[str, Any], webhook_event=None) -> None:
    """
    Process a validated webhook event.

    This integrates with the order system:
    - Update order payment status
    - Update KopokopoPayment record
    - Send notifications (if implemented)

    Args:
        event: Parsed webhook event from parse_webhook_event
    """
    event_type = event['event_type']
    payment = event.get('payment')

    if not payment:
        raise RechargeVerificationError(f'Webhook event is missing payment data: {event_type}')

    payment_id = payment.payment_id
    reference = payment.reference  # This should be our order reference (e.g., "order_123")
    status = payment.status

    logger.info(
        "Processing webhook: event=%s, payment_id=%s, order_ref=%s, status=%s",
        event_type,
        payment_id,
        reference,
        status,
    )

    if reference and reference.startswith('recharge_'):
        kopokopo_payment = KopokopoPayment.query.filter_by(payment_id=payment_id).first()
        if not kopokopo_payment:
            raise RechargeVerificationError(
                'Provider payment does not match a known recharge attempt.',
                retryable=True,
            )
        if kopokopo_payment.reference != reference:
            raise RechargeVerificationError('Provider payment reference does not match the stored attempt.')

        if status == 'completed':
            recharge, wallet, credited = process_verified_recharge(
                payment,
                source='kopokopo_webhook',
                webhook_event=webhook_event,
            )
            if credited:
                _send_wallet_credited_email(
                    customer=recharge.customer,
                    recharge=recharge,
                    wallet=wallet,
                    kopokopo_payment=kopokopo_payment,
                    verified_at=recharge.approved_at or datetime.utcnow(),
                )
        elif status in ('failed', 'cancelled', 'expired'):
            recharge_id = int(reference.removeprefix('recharge_'))
            recharge = RechargeRequest.query.filter_by(id=recharge_id, payment_reference=reference).with_for_update().first()
            if not recharge:
                raise RechargeVerificationError('Recharge request was not found for the provider reference.')
            kopokopo_payment.status = status
            kopokopo_payment.amount = payment.amount
            kopokopo_payment.currency = payment.currency or kopokopo_payment.currency
            kopokopo_payment.phone_number = payment.phone_number or kopokopo_payment.phone_number
            kopokopo_payment.payment_metadata = payment.metadata or kopokopo_payment.payment_metadata
            kopokopo_payment.failure_reason = payment.failure_reason
            kopokopo_payment.updated_at = datetime.utcnow()
            if recharge.status == 'pending':
                recharge.status = 'failed'
                recharge.verification_source = 'kopokopo_webhook'
                recharge.updated_at = datetime.utcnow()
            if webhook_event:
                webhook_event.processed = True
                webhook_event.processing_error = None
                webhook_event.processed_at = datetime.utcnow()
            db.session.commit()
        else:
            kopokopo_payment.status = status
            kopokopo_payment.amount = payment.amount
            kopokopo_payment.currency = payment.currency or kopokopo_payment.currency
            kopokopo_payment.updated_at = datetime.utcnow()
            if webhook_event:
                webhook_event.processed = True
                webhook_event.processing_error = None
                webhook_event.processed_at = datetime.utcnow()
            db.session.commit()
        return

    # Extract order ID from reference (format: "order_{order_id}")
    order_id = None
    if reference and reference.startswith('order_'):
        try:
            order_id = int(reference.split('_')[1])
        except (IndexError, ValueError):
            logger.warning("Invalid order reference format: %s", reference)

    if not order_id:
        logger.warning("Could not extract order ID from reference: %s", reference)
        return

    # Find the order
    order = Order.query.get(order_id)
    if not order:
        logger.warning("Order not found for ID: %s (reference: %s)", order_id, reference)
        return

    # Find or create KopokopoPayment record
    kopokopo_payment = KopokopoPayment.query.filter_by(payment_id=payment_id).first()

    if not kopokopo_payment:
        kopokopo_payment = KopokopoPayment(
            payment_id=payment.payment_id,
            reference=reference,
            order_id=order.id,
            amount=payment.amount,
            currency=payment.currency or 'KES',
            phone_number=payment.phone_number,
            till_number=payment.till_number,
            status=payment.status,
            payment_metadata=payment.metadata,
            request_id=event.get('event_id'),
        )
        db.session.add(kopokopo_payment)
    else:
        # Update existing payment record
        kopokopo_payment.status = payment.status
        kopokopo_payment.amount = payment.amount
        kopokopo_payment.currency = payment.currency or kopokopo_payment.currency
        kopokopo_payment.updated_at = payment.updated_at
        if payment.completed_at:
            kopokopo_payment.completed_at = payment.completed_at
        if payment.failure_reason:
            kopokopo_payment.failure_reason = payment.failure_reason

    # Update order payment status based on webhook event
    was_fully_paid = str(order.payment_status or '').upper() == 'PAID'
    will_be_fully_paid = False
    
    if payment.status == 'completed':
        if payment_amount_matches_order(payment, order.total):
            order.payment_status = 'PAID'
            order.paid_at = payment.completed_at or payment.updated_at
            will_be_fully_paid = True
            logger.info("Order %s marked as PAID via Kopo Kopo webhook", order.id)
        else:
            logger.error(
                "Kopo Kopo webhook amount or currency mismatch for order %s; leaving order unpaid",
                order.id,
            )
    elif payment.status == 'failed' and str(order.payment_status or '').upper() != 'PAID':
        order.payment_status = 'FAILED'
        logger.info("Order %s marked as FAILED via Kopo Kopo webhook: %s", order.id, payment.failure_reason)
    elif payment.status == 'cancelled' and str(order.payment_status or '').upper() != 'PAID':
        order.payment_status = 'CANCELLED'
        logger.info("Order %s marked as CANCELLED via Kopo Kopo webhook", order.id)
    elif payment.status == 'expired' and str(order.payment_status or '').upper() != 'PAID':
        order.payment_status = 'EXPIRED'
        logger.info("Order %s marked as EXPIRED via Kopo Kopo webhook", order.id)

    # Award loyalty points when order becomes fully paid
    if not was_fully_paid and will_be_fully_paid:
        customer = Customer.query.filter_by(phone=normalize_kenyan_phone(order.customer_phone)).first()
        if customer and customer.is_active:
            loyalty_account = LoyaltyAccount.query.filter_by(customer_id=customer.id).with_for_update().first()
            if loyalty_account and loyalty_account.is_active:
                points_earned = calculate_loyalty_points(float(order.total or 0))
                if points_earned > 0:
                    # Check if points already awarded for this order
                    existing = LoyaltyTransaction.query.filter_by(
                        account_id=loyalty_account.id,
                        reference_type='order',
                        reference_id=str(order.id),
                        transaction_type='earned',
                    ).first()
                    if not existing:
                        loyalty_account.available_points += points_earned
                        loyalty_account.total_earned += points_earned
                        loyalty_account.last_activity_at = datetime.utcnow()

                        loyalty_tx = LoyaltyTransaction(
                            account_id=loyalty_account.id,
                            transaction_type='earned',
                            points=points_earned,
                            balance_after=loyalty_account.available_points,
                            reference_type='order',
                            reference_id=str(order.id),
                            description=f'Earned {points_earned} points from order {order.order_number}',
                            order_amount=float(order.total or 0),
                        )
                        db.session.add(loyalty_tx)
                        logger.info("Awarded %d loyalty points to customer %s for order %s", points_earned, customer.id, order.id)

    if webhook_event:
        webhook_event.processed = True
        webhook_event.processing_error = None
        webhook_event.processed_at = datetime.utcnow()
    try:
        db.session.commit()
        if will_be_fully_paid:
            try:
                notify_payment_confirmed(order)
            except Exception:
                logger.exception("Telegram payment confirmation dispatch failed for order %s", order.id)

        logger.info("Successfully processed webhook for order %s, payment %s", order.id, payment_id)
    except Exception as exc:
        logger.exception("Failed to commit webhook processing for order %s: %s", order.id, exc)
        db.session.rollback()
        raise


@kopokopo_webhook_bp.route('/test', methods=['POST'])
def test_webhook():
    """
    Test endpoint for webhook development.

    Accepts a test payload and processes it without signature verification.
    Only available in development mode.
    """
    if not current_app.config.get('DEBUG', False):
        return jsonify({'error': 'Not available in production'}), 404

    raw_payload = request.get_data()
    try:
        payload = json.loads(raw_payload)
    except json.JSONDecodeError:
        return jsonify({'error': 'Invalid JSON'}), 400

    service = get_kopokopo_payment_service()
    try:
        event = service.parse_webhook_event(payload)
        payment = event.get('payment')
        attempt = (
            KopokopoPayment.query.filter_by(payment_id=payment.payment_id).first()
            if payment else None
        )
        if attempt and attempt.order_id is None and attempt.reference.startswith('recharge_'):
            event['payment'] = service.get_payment_status(payment.payment_id)
        _process_webhook_event(event)
    except Exception as exc:
        logger.exception("Test webhook error: %s", exc)
        return jsonify({'error': str(exc)}), 400

    return jsonify({'status': 'processed', 'event': event['event_type']}), 200