"""
Kopo Kopo Payment Status Polling Service.

Provides background polling for pending payments to ensure payment confirmation
without relying on webhook delivery.
"""

import logging
import threading
import time
from datetime import datetime, timedelta
from typing import List, Optional

from flask import current_app

from app import db
from app.models import Order
from app.payments.kopokopo.models import KopokopoPayment
from app.payments.kopokopo.service import (
    KopokopoPaymentService,
    get_kopokopo_payment_service,
    payment_amount_matches_order,
)
from app.payments.kopokopo.exceptions import KopokopoAPIError, KopokopoAuthenticationError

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
        payment.updated_at = status.updated_at or datetime.utcnow()

        if status.completed_at:
            payment.completed_at = status.completed_at

        if status.failure_reason:
            payment.failure_reason = status.failure_reason

        # Update order payment status if this is a terminal status
        if new_status in self.TERMINAL_STATUSES and payment.order_id:
            order = Order.query.get(payment.order_id)
            if order:
                if new_status == 'completed':
                    if payment_amount_matches_order(status, order.total):
                        order.payment_status = 'PAID'
                        order.paid_at = status.completed_at or status.updated_at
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

                try:
                    db.session.commit()
                except Exception as exc:
                    logger.exception("Failed to commit order status update for order %s: %s", payment.order_id, exc)
                    db.session.rollback()
            else:
                try:
                    db.session.commit()
                except Exception as exc:
                    logger.exception("Failed to commit payment status update for payment %s: %s", payment.payment_id, exc)
                    db.session.rollback()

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
