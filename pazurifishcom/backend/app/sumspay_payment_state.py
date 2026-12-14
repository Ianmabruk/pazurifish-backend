import hashlib
from datetime import datetime
from decimal import Decimal, InvalidOperation

from app.extensions import db
from app.models import OrderPaymentVerification


TERMINAL_PAYMENT_STATUSES = {'SUCCESS', 'FAILED', 'EXPIRED', 'REVERSED', 'REVIEW'}


def _update_order_payment_status(order):
    amount_paid = db.session.query(
        db.func.coalesce(db.func.sum(OrderPaymentVerification.amount), 0)
    ).filter_by(order_id=order.id).scalar()
    amount_paid = round(float(amount_paid or 0), 2)
    total = round(float(order.total or 0), 2)
    if amount_paid >= total:
        order.payment_status = 'PAID'
    elif amount_paid > 0:
        order.payment_status = 'PARTIALLY_PAID'
    else:
        order.payment_status = 'PENDING'


def _expected_minor_units(payment):
    try:
        amount = Decimal(str(payment.amount)) * 100
    except (InvalidOperation, TypeError, ValueError):
        return None
    if not amount.is_finite() or amount != amount.to_integral_value():
        return None
    return int(amount)


def _verification_reference(collection_id):
    if len(collection_id) <= 120:
        return collection_id
    return 'SUMSPAY-' + hashlib.sha256(collection_id.encode('utf-8')).hexdigest()


def apply_sumspay_collection_status(payment, payload):
    """Apply a verified provider status without allowing late events to regress state."""
    status = str(payload.get('status') or '').lower()
    current_status = str(payment.internal_status or '').upper()
    payment.provider_status = status[:80]
    snapshot_fields = (
        'id', 'status', 'amount', 'confirmed_amount', 'currency',
        'transaction_id', 'collection_reference', 'payment_reference',
        'mpesa_code', 'paid_at',
    )
    payment.provider_response = {
        key: payload[key] for key in snapshot_fields if key in payload
    }

    if current_status == 'REVERSED':
        return 'IGNORED_OUT_OF_ORDER'
    if status == 'pending':
        if current_status in TERMINAL_PAYMENT_STATUSES:
            return 'IGNORED_OUT_OF_ORDER'
        payment.internal_status = 'PENDING'
        return 'PROCESSED'
    if status in {'failed', 'expired'}:
        if current_status in TERMINAL_PAYMENT_STATUSES:
            return 'IGNORED_OUT_OF_ORDER'
        payment.internal_status = status.upper()
        if status == 'failed':
            failure_code = payload.get('failure_code')
            failure_reason = payload.get('failure_reason')
            payment.failure_code = str(failure_code)[:80] if failure_code else None
            payment.failure_description = (
                str(failure_reason)[:500] if failure_reason else None
            )
        return 'PROCESSED'
    if status == 'confirmed':
        if current_status == 'REVERSED':
            return 'IGNORED_OUT_OF_ORDER'
        payment.internal_status = 'SUCCESS'
        payment.confirmed_at = payment.confirmed_at or datetime.utcnow()
        mpesa_code = payload.get('mpesa_code') or payload.get('payment_reference')
        payment.mpesa_receipt_code = str(mpesa_code)[:100] if mpesa_code else None

        expected_amount = _expected_minor_units(payment)
        amount = payload.get('amount')
        confirmed_amount = payload.get('confirmed_amount', amount)
        currency = str(payload.get('currency') or '').upper()
        if (
            expected_amount is None
            or isinstance(amount, bool)
            or not isinstance(amount, int)
            or amount != expected_amount
            or isinstance(confirmed_amount, bool)
            or not isinstance(confirmed_amount, int)
            or confirmed_amount != expected_amount
            or currency != str(payment.currency or '').upper()
        ):
            payment.internal_status = 'REVIEW'
            payment.failure_code = 'AMOUNT_MISMATCH'
            payment.failure_description = (
                'Provider confirmation did not match the stored order amount.'
            )
            return 'AMOUNT_MISMATCH'
        payment.failure_code = None
        payment.failure_description = None

        collection_id = str(
            payload.get('id') or payment.provider_payment_id or ''
        ).strip()
        if not collection_id:
            payment.internal_status = 'REVIEW'
            payment.failure_code = 'AMOUNT_MISMATCH'
            payment.failure_description = (
                'Provider confirmation did not include a collection identifier.'
            )
            return 'AMOUNT_MISMATCH'
        verification_reference = _verification_reference(collection_id)
        existing_verification = OrderPaymentVerification.query.filter_by(
            payment_reference=verification_reference
        ).first()
        if existing_verification and existing_verification.order_id != payment.order_id:
            payment.internal_status = 'REVIEW'
            payment.failure_code = 'AMOUNT_MISMATCH'
            payment.failure_description = (
                'Provider collection reference is already linked to another order.'
            )
            return 'AMOUNT_MISMATCH'
        if existing_verification is None:
            amount_paid = db.session.query(
                db.func.coalesce(db.func.sum(OrderPaymentVerification.amount), 0)
            ).filter_by(order_id=payment.order_id).scalar()
            remaining = round(
                float(payment.order.total or 0) - float(amount_paid or 0), 2
            )
            if round(float(payment.amount or 0), 2) > remaining:
                payment.internal_status = 'REVIEW'
                payment.failure_code = 'AMOUNT_MISMATCH'
                payment.failure_description = (
                    'Provider confirmation exceeds the order balance.'
                )
                return 'AMOUNT_MISMATCH'
            db.session.add(OrderPaymentVerification(
                order_id=payment.order_id,
                payment_method='M-Pesa',
                payment_reference=verification_reference,
                amount=float(payment.amount),
                verification_source='sumspay_webhook',
                note='Confirmed by a signature-verified SumsPay collection result.',
            ))
        _update_order_payment_status(payment.order)
        return 'PROCESSED'
    if status == 'reversed':
        payment.internal_status = 'REVERSED'
        collection_id = str(
            payload.get('id') or payment.provider_payment_id or ''
        ).strip()
        original_verification = OrderPaymentVerification.query.filter_by(
            order_id=payment.order_id,
            payment_reference=_verification_reference(collection_id),
        ).first()
        if original_verification is not None:
            reversal_reference = 'SUMSPAY-REV-' + hashlib.sha256(
                collection_id.encode('utf-8')
            ).hexdigest()
            existing_reversal = OrderPaymentVerification.query.filter_by(
                payment_reference=reversal_reference
            ).first()
            if existing_reversal is None:
                db.session.add(OrderPaymentVerification(
                    order_id=payment.order_id,
                    payment_method='M-Pesa Reversal',
                    payment_reference=reversal_reference,
                    amount=-float(payment.amount),
                    verification_source='sumspay_webhook',
                    note='Reversal reported by a verified SumsPay collection result.',
                ))
            _update_order_payment_status(payment.order)
        return 'PROCESSED'
    return 'IGNORED_UNSUPPORTED'
