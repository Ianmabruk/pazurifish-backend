from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from uuid import uuid4

from flask import Blueprint, current_app, jsonify, request
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.extensions import db
from app.models import Order, OrderPaymentVerification
from app.phone_numbers import normalize_kenyan_phone


payments_bp = Blueprint('payments', __name__)


def _payment_response(payment, order, message=None):
    result = {
        'payment': payment.to_dict(),
        'order_payment_status': order.payment_status,
    }
    if message:
        result['message'] = message
    return jsonify(result)


def _expected_minor_units(amount):
    try:
        minor = Decimal(str(amount)) * 100
    except (InvalidOperation, TypeError, ValueError):
        return None
    if not minor.is_finite() or minor != minor.to_integral_value():
        return None
    return int(minor)


def _payment_amount_due(order):
    paid = db.session.query(
        db.func.coalesce(db.func.sum(OrderPaymentVerification.amount), 0)
    ).filter_by(order_id=order.id).scalar()
    return max(0.0, round(float(order.total or 0) - float(paid or 0), 2))


def _latest_attempt(order_id, *, lock=False):
    query = OrderPaymentVerification.query.filter_by(
        order_id=order_id
    ).order_by(OrderPaymentVerification.id.desc())
    if lock:
        query = query.with_for_update()
    return query.first()


@payments_bp.post('/orders/<int:order_id>/verify')
def verify_order_payment(order_id):
    from app.routes.auth import get_authenticated_admin

    admin = get_authenticated_admin()
    order = Order.query.filter_by(id=order_id).with_for_update().first()
    if order is None:
        return jsonify({'error': 'Order not found.'}), 404
    if str(order.order_status or '').upper() in {'CANCELLED', 'CANCELED'}:
        return jsonify({'error': 'A cancelled order cannot receive a payment verification.'}), 400

    payload = request.get_json(silent=True) or {}
    payment_method = str(payload.get('payment_method') or '').strip()
    if payment_method not in {'M-Pesa', 'Cash', 'Card'}:
        return jsonify({'error': 'Choose M-Pesa, Cash, or Card.'}), 400
    reference = str(payload.get('payment_reference') or '').strip().upper() or None
    if payment_method == 'M-Pesa' and not reference:
        return jsonify({'error': 'An M-Pesa transaction reference is required.'}), 400
    if payload.get('confirm_receipt') is not True:
        return jsonify({'error': 'Confirm that the payment was received before approving it.'}), 400
    note = str(payload.get('note') or '').strip()
    if len(note) > 500:
        return jsonify({'error': 'Payment note must be 500 characters or fewer.'}), 400

    try:
        amount = Decimal(str(payload.get('amount')))
        amount = amount.quantize(Decimal('0.01'))
    except (InvalidOperation, TypeError, ValueError):
        return jsonify({'error': 'Enter a valid payment amount.'}), 400
    if amount <= 0:
        return jsonify({'error': 'Payment amount must be greater than zero.'}), 400

    previous_reference = None
    if reference:
        previous_reference = OrderPaymentVerification.query.filter_by(payment_reference=reference).first()
    if previous_reference is not None:
        return jsonify({'error': 'This payment reference has already been recorded.'}), 409

    amount_paid = sum(float(payment.amount or 0) for payment in order.payment_verifications)
    amount_due = max(0.0, round(float(order.total or 0) - amount_paid, 2))
    if amount_due <= 0:
        return jsonify({'error': 'This order is already fully paid.'}), 409
    if amount > Decimal(str(amount_due)):
        return jsonify({'error': f'Payment cannot exceed the remaining balance of KSh {amount_due:,.2f}.'}), 400

    verification = OrderPaymentVerification(
        order_id=order.id,
        payment_method=payment_method,
        payment_reference=reference,
        amount=float(amount),
        verification_source='manual_admin',
        note=note,
        verified_by=admin.id,
    )
    db.session.add(verification)
    new_amount_paid = round(amount_paid + float(amount), 2)
    order.payment_status = 'PAID' if new_amount_paid >= round(float(order.total or 0), 2) else 'PARTIALLY_PAID'
    db.session.add(OrderStatusUpdate(
        order_id=order.id,
        status=order.order_status,
        note=f'Payment verified: KSh {float(amount):,.2f} via {payment_method}.',
        admin_id=admin.id,
    ))
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify({'error': 'This payment reference has already been recorded.'}), 409
    return jsonify({
        'payment': verification.to_dict(),
        'order': order.to_dict(include_admin_details=True),
    })


@payments_bp.get('/orders/<int:order_id>/status')
def order_status(order_id):
    order = Order.query.filter_by(id=order_id).first()
    if order is None:
        return jsonify({'error': 'Order not found.'}), 404

    order_response = order.to_dict()
    if order.payment_verifications:
        order_response['payment'] = order.payment_verifications[-1].to_dict()
    return jsonify(order_response)