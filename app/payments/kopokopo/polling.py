"""
Kopo Kopo Payment Status Polling Service.

Provides background polling for pending payments to ensure payment confirmation
without relying on webhook delivery.
"""

import logging
import os
import threading
import time
from datetime import datetime, timedelta
from typing import List, Optional

from flask import current_app
from sqlalchemy import update

from app import db
from app.models import Order, Customer, LoyaltyAccount, LoyaltyTransaction, RechargeRequest
from app.payments.kopokopo.models import KopokopoPayment
from app.payments.kopokopo.service import (
    KopokopoPaymentService,
    get_kopokopo_payment_service,
    payment_amount_matches_order,
)
from app.payments.kopokopo.exceptions import KopokopoAPIError, KopokopoAuthenticationError
from app.routes.wallet import calculate_loyalty_points
from app.phone_numbers import normalize_kenyan_phone
from app.email_service import get_resend_service, ResendEmailError

logger = logging.getLogger(__name__)


class PaymentPollingService:
    """
    Background service for polling Kopo Kopo payment statuses.

    Ensures payment confirmation even when webhooks are not delivered
    or the customer closes their browser.
    """

    # Polling intervals (seconds)
    INITIAL_POLL_DELAY = 5      # First poll after 5 seconds
    SUBSEQUENT_POLL_INTERVAL = 10  # Subsequent polls every 10 seconds
    MAX_POLL_WINDOW = 300       # Stop polling after 5 minutes (300 seconds)
    MAX_POLLS_PER_PAYMENT = 30  # Maximum polls per payment

    # Payment statuses that are terminal
    TERMINAL_STATUSES = {'completed', 'failed', 'cancelled', 'expired'}

    def __init__(
        self,
        service: Optional[KopokopoPaymentService] = None,
        app=None,
    ):
        """
        Initialize the polling service.

        Args:
            service: Kopo Kopo payment service instance
            app: Flask app instance (for running outside request context)
        """
        self.service = service or get_kopokopo_payment_service()
        self.app = app
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self._poll_counts = {}  # payment_id -> poll count
        self._first_poll_times = {}  # payment_id -> first poll timestamp

    def start(self) -> None:
        """Start the background polling thread."""
        with self._lock:
            if self._running:
                logger.warning("Payment polling service already running")
                return

            self._running = True
            self._thread = threading.Thread(target=self._poll_loop, daemon=True)
            self._thread.start()
            logger.info("Payment polling service started")

    def stop(self) -> None:
        """Stop the background polling thread."""
        with self._lock:
            if not self._running:
                return

            self._running = False
            if self._thread and self._thread.is_alive():
                self._thread.join(timeout=5)
            logger.info("Payment polling service stopped")

    def _poll_loop(self) -> None:
        """Main polling loop."""
        while self._running:
            try:
                self._poll_pending_payments()
            except Exception as exc:
                logger.exception("Error in payment polling loop: %s", exc)

            # Sleep before next iteration
            time.sleep(5)

    def _poll_pending_payments(self) -> None:
        """Poll all pending payments that need status checks."""
        if not self.app:
            logger.warning("No Flask app configured, cannot poll payments")
            return

        with self.app.app_context():
            # Find pending payments that need polling
            pending_payments = self._get_pending_payments_for_polling()

            for payment in pending_payments:
                if not self._running:
                    break
                try:
                    self._poll_single_payment(payment)
                except Exception as exc:
                    logger.exception("Error polling payment %s: %s", payment.payment_id, exc)

    def _get_pending_payments_for_polling(self) -> List[KopokopoPayment]:
        """Get pending payments that should be polled."""
        now = datetime.utcnow()
        cutoff = now - timedelta(seconds=self.MAX_POLL_WINDOW)

        # Get payments with pending status that were created recently
        query = KopokopoPayment.query.filter(
            KopokopoPayment.status.in_(['pending', 'processing']),
            KopokopoPayment.created_at >= cutoff,
        ).order_by(KopokopoPayment.created_at.asc())

        payments = query.all()

        # Filter out payments that have exceeded max polls or max window
        filtered = []
        for payment in payments:
            poll_count = self._poll_counts.get(payment.payment_id, 0)
            first_poll = self._first_poll_times.get(payment.payment_id)

            if poll_count >= self.MAX_POLLS_PER_PAYMENT:
                logger.info("Payment %s exceeded max polls (%d), stopping",
                            payment.payment_id, self.MAX_POLLS_PER_PAYMENT)
                continue

            if first_poll and (now - first_poll).total_seconds() > self.MAX_POLL_WINDOW:
                logger.info("Payment %s exceeded max poll window (%ds), stopping",
                            payment.payment_id, self.MAX_POLL_WINDOW)
                continue

            filtered.append(payment)

        return filtered

    def _poll_single_payment(self, payment: KopokopoPayment) -> None:
        """Poll a single payment and update its status."""
        payment_id = payment.payment_id

        # Track poll count and first poll time
        if payment_id not in self._first_poll_times:
            self._first_poll_times[payment_id] = datetime.utcnow()
            self._poll_counts[payment_id] = 0

        self._poll_counts[payment_id] += 1
        poll_count = self._poll_counts[payment_id]

        # Determine delay for this poll
        if poll_count == 1:
            delay = self.INITIAL_POLL_DELAY
        else:
            delay = self.SUBSEQUENT_POLL_INTERVAL

        # Check if enough time has passed since last poll
        last_poll_attr = f'_last_poll_{payment_id}'
        last_poll = getattr(self, last_poll_attr, None)
        now = datetime.utcnow()

        if last_poll and (now - last_poll).total_seconds() < delay:
            return  # Not time to poll yet

        setattr(self, last_poll_attr, now)

        logger.debug("Polling payment %s (attempt %d)", payment_id, poll_count)

        try:
            status = self.service.get_payment_status(payment_id)
        except KopokopoAuthenticationError:
            # Token expired, will retry on next loop
            logger.warning("Authentication error polling payment %s, will retry", payment_id)
            return
        except KopokopoAPIError as exc:
            if exc.status_code == 404:
                logger.warning("Payment %s not found on Kopo Kopo", payment_id)
                # Don't mark as failed immediately, could be temporary
                return
            if exc.status_code == 429:
                logger.warning("Rate limited polling payment %s", payment_id)
                return
            if exc.status_code and exc.status_code >= 500:
                logger.warning("Kopo Kopo server error polling payment %s: %s", payment_id, exc)
                return
            logger.error("API error polling payment %s: %s", payment_id, exc)
            return
        except Exception as exc:
            logger.exception("Unexpected error polling payment %s: %s", payment_id, exc)
            return

        # Update local payment record
        self._update_payment_from_status(payment, status)

        # Check if we should stop polling this payment
        if status.status in self.TERMINAL_STATUSES:
            logger.info("Payment %s reached terminal status: %s", payment_id, status.status)
            self._cleanup_payment_tracking(payment_id)

    def _update_payment_from_status(self, payment: KopokopoPayment, status) -> None:
        """Update local payment record from Kopo Kopo status."""
        previous_status = payment.status
        new_status = status.status

        payment.status = new_status
        payment.amount = status.amount
        payment.currency = status.currency or payment.currency
        payment.phone_number = status.phone_number or payment.phone_number
        payment.till_number = status.till_number or payment.till_number
        payment.payment_metadata = status.metadata or payment.payment_metadata
        payment.updated_at = status.updated_at or datetime.utcnow()
        recharge_notification = None

        if status.completed_at:
            payment.completed_at = status.completed_at

        if status.failure_reason:
            payment.failure_reason = status.failure_reason

        # Update order payment status if this is a terminal status
        if new_status in self.TERMINAL_STATUSES and payment.order_id:
            order = Order.query.get(payment.order_id)
            if order:
                was_fully_paid = str(order.payment_status or '').upper() == 'PAID'
                will_be_fully_paid = False
                
                if new_status == 'completed':
                    if payment_amount_matches_order(status, order.total):
                        order.payment_status = 'PAID'
                        order.paid_at = status.completed_at or status.updated_at
                        will_be_fully_paid = True
                        logger.info("Order %s marked as PAID via polling", order.id)
                    else:
                        logger.error(
                            "Kopo Kopo payment amount or currency mismatch for order %s; "
                            "leaving order unpaid",
                            order.id,
                        )
                elif new_status == 'failed' and str(order.payment_status or '').upper() != 'PAID':
                    order.payment_status = 'FAILED'
                    logger.info("Order %s marked as FAILED via polling: %s", order.id, status.failure_reason)
                elif new_status == 'cancelled' and str(order.payment_status or '').upper() != 'PAID':
                    order.payment_status = 'CANCELLED'
                    logger.info("Order %s marked as CANCELLED via polling", order.id)
                elif new_status == 'expired' and str(order.payment_status or '').upper() != 'PAID':
                    order.payment_status = 'EXPIRED'
                    logger.info("Order %s marked as EXPIRED via polling", order.id)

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
                                    logger.info("Awarded %d loyalty points to customer %s for order %s via polling", points_earned, customer.id, order.id)

        # Handle recharge payments (where order_id is None)
        elif new_status in self.TERMINAL_STATUSES and not payment.order_id:
            # This is a wallet recharge payment
            if new_status == 'completed':
                # Find the recharge request by reference
                if payment.reference and payment.reference.startswith('recharge_'):
                    try:
                        recharge_id = int(payment.reference.split('_', 1)[1])
                    except (IndexError, ValueError):
                        logger.warning("Invalid wallet recharge reference in polling: %s", payment.reference)
                    else:
                        recharge = RechargeRequest.query.filter_by(id=recharge_id).first()
                        if recharge and recharge.status == 'pending':
                            now = datetime.utcnow()
                            payment_matches_recharge = payment_amount_matches_order(status, recharge.amount)
                            claimed = db.session.execute(
                                update(RechargeRequest)
                                .where(RechargeRequest.id == recharge.id, RechargeRequest.status == 'pending')
                                .values(
                                    status='awaiting_verification' if payment_matches_recharge else 'payment_mismatch',
                                    verification_source='kopokopo_polling',
                                    provider_transaction_ref=payment.payment_id,
                                    provider_receipt_number=status.metadata.get('receipt_number') if status.metadata else None,
                                    updated_at=now
                                )
                            )
                            if claimed.rowcount == 1:
                                db.session.refresh(recharge)
                                payment.completed_at = now
                                if payment_matches_recharge:
                                    logger.info("Recharge %s set to awaiting_verification via polling", recharge_id)
                                    recharge_notification = (recharge, now)
                                else:
                                    logger.error(
                                        "Kopo Kopo payment amount or currency mismatch for recharge %s; "
                                        "requiring manual investigation",
                                        recharge_id,
                                    )
            elif new_status in ('failed', 'cancelled', 'expired'):
                if payment.reference and payment.reference.startswith('recharge_'):
                    try:
                        recharge_id = int(payment.reference.split('_', 1)[1])
                    except (IndexError, ValueError):
                        logger.warning("Invalid wallet recharge reference in polling: %s", payment.reference)
                    else:
                        db.session.execute(
                            update(RechargeRequest)
                            .where(
                                RechargeRequest.id == recharge_id,
                                RechargeRequest.status == 'pending',
                            )
                            .values(status=new_status, updated_at=datetime.utcnow())
                        )
                        logger.info("Recharge %s set to %s via polling", recharge_id, new_status)

        try:
            db.session.commit()
        except Exception:
            logger.exception("Failed to commit payment status update for payment %s", payment.payment_id)
            db.session.rollback()
            return

        if recharge_notification:
            recharge, confirmed_at = recharge_notification
            _send_recharge_notification_emails_polling(
                recharge=recharge,
                kopokopo_payment=payment,
                confirmed_at=confirmed_at,
            )

    def _cleanup_payment_tracking(self, payment_id: str) -> None:
        """Clean up tracking data for a completed payment."""
        self._poll_counts.pop(payment_id, None)
        self._first_poll_times.pop(payment_id, None)
        last_poll_attr = f'_last_poll_{payment_id}'
        if hasattr(self, last_poll_attr):
            delattr(self, last_poll_attr)

    def register_payment_for_polling(self, payment_id: str) -> None:
        """Register a newly initiated payment for immediate polling."""
        with self._lock:
            self._first_poll_times[payment_id] = datetime.utcnow()
            self._poll_counts[payment_id] = 0
            logger.debug("Registered payment %s for polling", payment_id)

    def trigger_immediate_poll(self, payment_id: str) -> bool:
        """
        Trigger an immediate poll for a specific payment.

        Returns:
            True if payment was found and polled, False otherwise
        """
        if not self.app:
            return False

        with self.app.app_context():
            payment = KopokopoPayment.query.filter_by(payment_id=payment_id).first()
            if not payment:
                return False

            if payment.status in self.TERMINAL_STATUSES:
                return True

            try:
                self._poll_single_payment(payment)
                return True
            except Exception as exc:
                logger.exception("Error in immediate poll for payment %s: %s", payment_id, exc)
                return False


def _send_recharge_notification_emails_polling(
    recharge: RechargeRequest,
    kopokopo_payment: KopokopoPayment,
    confirmed_at: datetime,
) -> None:
    """
    Send email notifications for a completed wallet recharge (from polling).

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
            logger.info("Admin recharge notification email sent for recharge %s (polling)", recharge.id)
        except ResendEmailError as exc:
            logger.error("Failed to send admin recharge notification for recharge %s (polling): %s", recharge.id, exc)
        except Exception as exc:
            logger.exception("Unexpected error sending admin recharge notification for recharge %s (polling): %s", recharge.id, exc)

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
            logger.info("Customer recharge received notification email sent for recharge %s (polling)", recharge.id)
        except ResendEmailError as exc:
            logger.error("Failed to send customer recharge notification for recharge %s (polling): %s", recharge.id, exc)
        except Exception as exc:
            logger.exception("Unexpected error sending customer recharge notification for recharge %s (polling): %s", recharge.id, exc)


# Global polling service instance
_polling_service: Optional[PaymentPollingService] = None
_polling_lock = threading.Lock()


def get_payment_polling_service(app=None) -> PaymentPollingService:
    """Get the global payment polling service instance."""
    global _polling_service
    if _polling_service is None:
        with _polling_lock:
            if _polling_service is None:
                _polling_service = PaymentPollingService(app=app)
    elif app and _polling_service.app is None:
        _polling_service.app = app
    return _polling_service


def start_payment_polling(app) -> None:
    """Start the payment polling service with the given Flask app."""
    service = get_payment_polling_service(app)
    service.start()


def stop_payment_polling() -> None:
    """Stop the payment polling service."""
    global _polling_service
    if _polling_service:
        _polling_service.stop()
        _polling_service = None
