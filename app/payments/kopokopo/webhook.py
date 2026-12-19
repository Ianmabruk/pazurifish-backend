"""
Kopo Kopo Webhook Handler.

Processes incoming webhook notifications from Kopo Kopo.
Handles signature verification and event routing.
"""

import json
import logging
import os
from datetime import datetime
from typing import Any, Dict, Optional

from flask import Blueprint, current_app, request, jsonify

from sqlalchemy import update

from app import db
from app.models import Order, RechargeRequest, WalletAccount, WalletTransaction, Customer, LoyaltyAccount, LoyaltyTransaction, LoyaltySettings
from app.payments.kopokopo.service import (
    KopokopoPaymentService,
    get_kopokopo_payment_service,
    payment_amount_matches_order,
)
from app.payments.kopokopo.models import KopokopoPayment, KopokopoWebhookEvent
from app.payments.kopokopo.exceptions import KopokopoWebhookError, KopokopoValidationError
from app.routes.wallet import calculate_loyalty_points
from app.phone_numbers import normalize_kenyan_phone
from app.email_service import get_resend_service, ResendEmailError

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

    # Store webhook event for audit
    _store_webhook_event(payload, event)

    # Process event based on type
    try:
        _process_webhook_event(event)
    except Exception as exc:
        logger.exception("Error processing webhook event: %s", exc)
        # Return 200 to prevent Kopo Kopo retries for processing errors
        # (we log and handle internally)
        return jsonify({'status': 'processed'}), 200

    return jsonify({'status': 'received'}), 200


def _store_webhook_event(payload: Dict[str, Any], event: Dict[str, Any]) -> None:
    """Store webhook event for audit trail."""
    try:
        webhook_event = KopokopoWebhookEvent(
            event_id=event.get('event_id') or payload.get('id'),
            event_type=event.get('event_type') or payload.get('type'),
            payment_id=event.get('payment', {}).get('payment_id') if event.get('payment') else None,
            payload=payload,
            processed=False,
        )
        db.session.add(webhook_event)
        db.session.commit()
    except Exception as exc:
        logger.error("Failed to store webhook event: %s", exc)
        db.session.rollback()


def _process_webhook_event(event: Dict[str, Any]) -> None:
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
        logger.warning("Webhook event missing payment data: %s", event_type)
        return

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
        try:
            recharge_id = int(reference.split('_', 1)[1])
        except (IndexError, ValueError):
            logger.warning("Invalid wallet recharge reference: %s", reference)
            return

        recharge = RechargeRequest.query.filter_by(id=recharge_id).first()
        if not recharge:
            logger.warning("Wallet recharge not found: %s", recharge_id)
            return

        kopokopo_payment = KopokopoPayment.query.filter_by(payment_id=payment_id).first()
        if not kopokopo_payment:
            kopokopo_payment = KopokopoPayment(
                payment_id=payment.payment_id,
                reference=reference,
                order_id=None,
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
            kopokopo_payment.status = payment.status
            kopokopo_payment.amount = payment.amount
            kopokopo_payment.currency = payment.currency or kopokopo_payment.currency
            kopokopo_payment.phone_number = payment.phone_number or kopokopo_payment.phone_number
            kopokopo_payment.till_number = payment.till_number or kopokopo_payment.till_number
            kopokopo_payment.payment_metadata = payment.metadata or kopokopo_payment.payment_metadata
            kopokopo_payment.updated_at = datetime.utcnow()

        notification_confirmation = None
        if status == 'completed':
            payment_matches_recharge = payment_amount_matches_order(payment, recharge.amount)
            now = datetime.utcnow()
            claimed = db.session.execute(
                update(RechargeRequest)
                .where(RechargeRequest.id == recharge.id, RechargeRequest.status == 'pending')
                .values(
                    status='awaiting_verification' if payment_matches_recharge else 'payment_mismatch',
                    verification_source='kopokopo_webhook',
                    provider_transaction_ref=payment.payment_id,
                    provider_receipt_number=payment.metadata.get('receipt_number') if payment.metadata else None,
                    updated_at=now
                )
            )
            if claimed.rowcount == 1:
                db.session.refresh(recharge)
                kopokopo_payment.completed_at = now
                if payment_matches_recharge:
                    logger.info("Recharge %s set to awaiting_verification via webhook", recharge_id)
                    notification_confirmation = now
                else:
                    logger.error(
                        "Kopo Kopo payment amount or currency mismatch for recharge %s; "
                        "requiring manual investigation",
                        recharge_id,
                    )
        elif status in ('failed', 'cancelled', 'expired'):
            db.session.execute(
                update(RechargeRequest)
                .where(RechargeRequest.id == recharge.id, RechargeRequest.status == 'pending')
                .values(status=status, updated_at=datetime.utcnow())
            )

        db.session.commit()
        if notification_confirmation:
            _send_recharge_notification_emails(
                recharge=recharge,
                kopokopo_payment=kopokopo_payment,
                confirmed_at=notification_confirmation,
            )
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

    try:
        db.session.commit()

        # Mark webhook event as processed
        _mark_webhook_processed(event.get('event_id') or event.get('event_type'))

        logger.info("Successfully processed webhook for order %s, payment %s", order.id, payment_id)
    except Exception as exc:
        logger.exception("Failed to commit webhook processing for order %s: %s", order.id, exc)
        db.session.rollback()
        raise


def _mark_webhook_processed(event_id: Optional[str]) -> None:
    """Mark webhook event as processed."""
    if not event_id:
        return
    try:
        webhook_event = KopokopoWebhookEvent.query.filter_by(event_id=event_id).first()
        if webhook_event:
            from datetime import datetime
            webhook_event.processed = True
            webhook_event.processed_at = datetime.utcnow()
            db.session.commit()
    except Exception as exc:
        logger.error("Failed to mark webhook as processed: %s", exc)
        db.session.rollback()


def _send_recharge_notification_emails(
    recharge: RechargeRequest,
    kopokopo_payment: KopokopoPayment,
    confirmed_at: datetime,
) -> None:
    """
    Send email notifications for a completed wallet recharge.

    Sends:
    1. Admin notification (awaiting verification)
    2. Customer notification (payment received, awaiting verification)

    Email failures are logged but don't affect the financial transaction.
    """
    try:
        email_service = get_resend_service()
    except ResendEmailError as exc:
        logger.warning("Resend email service not configured: %s", exc)
        return

    customer = recharge.customer
    if not customer:
        logger.warning("Cannot send recharge emails: customer not found for recharge %s", recharge.id)
        return

    # Prepare common data
    amount = float(recharge.amount or 0)
    kopokopo_ref = kopokopo_payment.payment_id
    mpesa_receipt = kopokopo_payment.payment_metadata.get('receipt_number') if kopokopo_payment.payment_metadata else None

    # 1. Send admin notification
    admin_email = os.getenv('RECHARGE_ADMIN_EMAIL', '').strip()
    if admin_email:
        try:
            email_service.send_admin_recharge_notification(
                admin_email=admin_email,
                customer_name=customer.full_name,
                customer_email=customer.email,
                customer_phone=customer.phone,
                amount=amount,
                kopokopo_ref=kopokopo_ref,
                mpesa_receipt=mpesa_receipt,
                confirmed_at=confirmed_at,
            )
            logger.info("Admin recharge notification email sent for recharge %s", recharge.id)
        except ResendEmailError as exc:
            logger.error("Failed to send admin recharge notification for recharge %s: %s", recharge.id, exc)
        except Exception as exc:
            logger.exception("Unexpected error sending admin recharge notification for recharge %s: %s", recharge.id, exc)

    # 2. Send customer notification (if customer has email)
    if customer.email:
        try:
            email_service.send_customer_recharge_received(
                customer_email=customer.email,
                customer_name=customer.full_name,
                amount=amount,
                kopokopo_ref=kopokopo_ref,
                mpesa_receipt=mpesa_receipt,
                confirmed_at=confirmed_at,
            )
            logger.info("Customer recharge received notification email sent for recharge %s", recharge.id)
        except ResendEmailError as exc:
            logger.error("Failed to send customer recharge notification for recharge %s: %s", recharge.id, exc)
        except Exception as exc:
            logger.exception("Unexpected error sending customer recharge notification for recharge %s: %s", recharge.id, exc)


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
        _process_webhook_event(event)
    except Exception as exc:
        logger.exception("Test webhook error: %s", exc)
        return jsonify({'error': str(exc)}), 400

    return jsonify({'status': 'processed', 'event': event['event_type']}), 200