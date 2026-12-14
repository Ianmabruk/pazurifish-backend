from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from uuid import uuid4

from flask import Blueprint, current_app, jsonify, request
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.extensions import db
from app.models import (
    Customer,
    Order,
    OrderPaymentVerification,
    SumsPayPayment,
    SumsPayPaymentAttempt,
)
from app.phone_numbers import normalize_kenyan_phone
from app.sumspay import (
    SumsPayAuthError,
    SumsPayConfigurationError,
    SumsPayHTTPError,
    sumspay_collections_initiate_payment,
    sumspay_collections,
)
from app.sumspay_payment_state import apply_sumspay_collection_status


payments_bp = Blueprint('payments', __name__, url_prefix='/api/payments/sumspay')
ACTIVE_STATUSES = {'CREATED', 'PROCESSING', 'PENDING', 'SUCCESS', 'REVIEW'}
POLL_INTERVAL = timedelta(seconds=3)
POLL_WINDOW = timedelta(minutes=2)


def _authenticated_customer():
    auth_header = request.headers.get('Authorization', '')
    if not auth_header.startswith('Bearer '):
        return None
    token = auth_header.split(' ', 1)[1].strip()
    customer = Customer.query.filter_by(auth_token=token).first()
    if customer is None or not customer.is_active:
        return None
    return customer


def _payment_response(payment, order, message=None):
    result = {
        'payment': payment.to_dict(),
        'order_payment_status': order.payment_status,
    }
    if message:
        result['message'] = message
    return jsonify(result)


def _log_sumspay_provider_error(stage, error):
    current_app.logger.error(
        'SumsPay request failed: stage=%s provider_http_status=%s '
        'error_type=%s error_code=%s request_id=%s message=%s',
        stage,
        error.provider_status_code or 'unknown',
        error.error_type or 'unknown',
        error.error_code or 'unknown',
        error.request_id or 'unknown',
        error.provider_message or str(error),
    )


def _sumspay_access_error_message(error, operation):
    code = (error.error_code or '').lower()
    if code == 'invalid_api_key':
        return 'SumsPay rejected the configured API key. Verify its validity and environment.'
    if code == 'address_needed':
        return 'SumsPay rejected the request because the backend outbound address is not allowlisted.'
    if code == 'scope_denied':
        scope = 'collections:write' if operation == 'collection' else 'collections:read'
        return f'The SumsPay API key is missing the required {scope} permission.'
    return 'SumsPay denied this API request. Verify the API key permissions and allowed address.'


def _sumspay_rate_limited_response(error, message):
    response = jsonify({
        'error': message,
        'retry_after': error.retry_after,
    })
    if error.retry_after:
        response.headers['Retry-After'] = error.retry_after
    return response, 429


def _payment_amount_due(order):
    paid = db.session.query(
        db.func.coalesce(db.func.sum(OrderPaymentVerification.amount), 0)
    ).filter_by(order_id=order.id).scalar()
    return max(0.0, round(float(order.total or 0) - float(paid or 0), 2))


def _amount_in_minor_units(amount):
    try:
        minor = Decimal(str(amount)) * 100
    except (InvalidOperation, TypeError, ValueError):
        return None
    if (
        not minor.is_finite()
        or minor != minor.to_integral_value()
        or int(minor) < 100
        or int(minor) % 100 != 0
    ):
        return None
    return int(minor)


def _latest_attempt(order_id, *, lock=False):
    query = SumsPayPaymentAttempt.query.filter_by(
        order_id=order_id
    ).order_by(SumsPayPaymentAttempt.id.desc())
    if lock:
        query = query.with_for_update()
    return query.first()


def _next_collection_reference(order_id):
    attempt_number = 1
    while True:
        reference = f'ORDER-{order_id}-{attempt_number}'
        attempt_exists = SumsPayPaymentAttempt.query.filter_by(
            provider_reference=reference
        ).first()
        legacy_exists = SumsPayPayment.query.filter_by(
            provider_reference=reference
        ).first()
        if not attempt_exists and not legacy_exists:
            return reference
        attempt_number += 1


def _provider_failure(payment, status, code, message):
    payment.internal_status = status
    payment.provider_status = code
    payment.failure_code = code
    payment.failure_description = message
    payment.updated_at = datetime.utcnow()


def _initiate_attempt(payment, phone):
    try:
        provider_result = sumspay_collections.initiate_payment(
            amount_minor=_amount_in_minor_units(payment.amount),
            phone=phone,
            source_ref=payment.source_ref,
            collection_reference=payment.provider_reference,
            idempotency_key=payment.idempotency_key,
        )
    except SumsPayConfigurationError as error:
        current_app.logger.error(
            'SumsPay payment configuration rejected: %s',
            error,
        )
        _provider_failure(
            payment, 'FAILED', 'CONFIGURATION_ERROR',
            'SumsPay payment configuration is incomplete.',
        )
        db.session.commit()
        return jsonify({'error': 'SumsPay is not configured for payments.'}), 503
    except SumsPayAuthError as error:
        _log_sumspay_provider_error('api_key', error)
        _provider_failure(
            payment, 'FAILED', (error.error_code or 'ACCESS_DENIED').upper(),
            _sumspay_access_error_message(error, 'collection'),
        )
        db.session.commit()
        return jsonify({
            'error': _sumspay_access_error_message(error, 'collection'),
        }), 502
    except ValueError as error:
        _provider_failure(payment, 'FAILED', 'INVALID_REQUEST', str(error))
        db.session.commit()
        return jsonify({'error': str(error)}), 400
    except SumsPayHTTPError as error:
        _log_sumspay_provider_error('collection', error)
        if error.status_code == 429:
            _provider_failure(
                payment, 'PROCESSING', 'RATE_LIMITED',
                'SumsPay rate limited this request. Wait before retrying.',
            )
            db.session.commit()
            return _sumspay_rate_limited_response(
                error,
                'SumsPay rate limited this request. Wait before retrying.',
            )
        if error.status_code == 409:
            _provider_failure(
                payment, 'PROCESSING', 'RECONCILIATION_REQUIRED',
                'SumsPay could not confirm the outcome for this collection reference. Do not retry until reconciled.',
            )
            status_code = 202
            message = (
                'Payment outcome is unknown. Do not try again until this collection is reconciled.'
            )
        elif error.status_code >= 500:
            _provider_failure(
                payment, 'PROCESSING', 'OUTCOME_UNKNOWN',
                'SumsPay has not confirmed the result of this request. Retry only with this same payment attempt.',
            )
            status_code = 202
            message = (
                'Payment request outcome is being reconciled. Do not start another payment.'
            )
        elif error.status_code == 404:
            _provider_failure(
                payment, 'FAILED', 'ENDPOINT_NOT_FOUND',
                'SumsPay did not recognize the collection endpoint. Check the configured API base URL.',
            )
            status_code = 502
            message = 'SumsPay collection endpoint was not found. Check the configured API base URL.'
        elif error.status_code == 422:
            _provider_failure(
                payment, 'FAILED', 'COLLECTION_REJECTED',
                'SumsPay rejected the payment details.',
            )
            status_code = 422
            message = 'SumsPay rejected the payment details. Verify the phone number and collection settings.'
        else:
            _provider_failure(
                payment, 'FAILED', f'HTTP_{error.status_code}',
                'SumsPay rejected the payment request.',
            )
            status_code = 502
            message = 'SumsPay could not start this payment. Verify the API configuration before retrying.'
        db.session.commit()
        if status_code == 202:
            return _payment_response(payment, payment.order, message), status_code
        return jsonify({'error': message, 'payment': payment.to_dict()}), status_code

    payment.provider_payment_id = provider_result['id']
    payment.provider_status = provider_result['status']
    outcome = apply_sumspay_collection_status(payment, provider_result)
    if outcome == 'AMOUNT_MISMATCH':
        payment.failure_code = 'AMOUNT_MISMATCH'
        db.session.commit()
        return _payment_response(
            payment, payment.order,
            'SumsPay confirmed a collection that needs manual amount reconciliation.',
        ), 202
    db.session.commit()
    return _payment_response(payment, payment.order), 200


@payments_bp.post('/stk-push')
def sumspay_stk_push():
    customer = _authenticated_customer()
    if customer is None:
        return jsonify({'error': 'Unauthorized'}), 401
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({'error': 'A valid payment request is required.'}), 400
    order_id = payload.get('order_id')
    if isinstance(order_id, bool) or not isinstance(order_id, int) or order_id < 1:
        return jsonify({'error': 'A valid order ID is required.'}), 400

    order = Order.query.filter_by(id=order_id).with_for_update().first()
    if order is None:
        return jsonify({'error': 'Order not found.'}), 404
    customer_phone = normalize_kenyan_phone(customer.phone)
    order_phone = normalize_kenyan_phone(order.customer_phone)
    if not customer_phone or customer_phone != order_phone:
        return jsonify({'error': 'This order does not belong to the signed-in customer.'}), 403
    payer_phone = normalize_kenyan_phone(payload.get('phone') or order.customer_phone)
    if not payer_phone or payer_phone != customer_phone:
        return jsonify({
            'error': 'The M-Pesa phone number must match the phone on the order and customer account.',
        }), 400
    if str(order.order_status or '').upper() in {'CANCELLED', 'CANCELED'}:
        return jsonify({'error': 'A cancelled order cannot be paid.'}), 400
    if str(order.payment_status or '').upper() == 'PAID':
        return jsonify({'error': 'This order is already paid.'}), 409

    latest = _latest_attempt(order.id)
    if latest and latest.internal_status == 'EXPIRED':
        return jsonify({
            'error': 'This payment expired and could still be confirmed late. Contact support before starting another payment.',
            'payment': latest.to_dict(),
        }), 409
    if latest and latest.internal_status in ACTIVE_STATUSES:
        if latest.internal_status == 'REVIEW':
            return jsonify({
                'error': 'This payment requires support review before another attempt.',
                'payment': latest.to_dict(),
            }), 409
        if latest.internal_status == 'SUCCESS':
            return _payment_response(latest, order), 200
        if latest.provider_payment_id:
            return _payment_response(latest, order), 200
        if latest.provider_status == 'RECONCILIATION_REQUIRED':
            return _payment_response(
                latest,
                order,
                'Payment outcome is unknown. Do not retry until this collection is reconciled.',
            ), 202
        if latest.provider_status != 'OUTCOME_UNKNOWN' and latest.internal_status != 'PROCESSING':
            return _payment_response(latest, order), 202
        return _initiate_attempt(latest, payer_phone)

    legacy = SumsPayPayment.query.filter_by(order_id=order.id).first()
    if legacy and legacy.internal_status in ACTIVE_STATUSES:
        return jsonify({
            'error': 'An existing SumsPay payment attempt is still active for this order.',
            'payment': legacy.to_dict(),
        }), 409

    amount_due = _payment_amount_due(order)
    amount_minor = _amount_in_minor_units(amount_due)
    if amount_minor is None:
        return jsonify({
            'error': 'The remaining order balance must be a whole KES amount of at least KSh 1 for M-Pesa.',
        }), 400

    source_ref = latest.source_ref if latest else str(uuid4())
    collection_reference = _next_collection_reference(order.id)
    payment = SumsPayPaymentAttempt(
        order_id=order.id,
        provider_reference=collection_reference,
        source_ref=source_ref,
        idempotency_key=str(uuid4()),
        amount=amount_due,
        currency='KES',
        phone_masked=f'{payer_phone[:3]}****{payer_phone[-3:]}',
        internal_status='PROCESSING',
        provider_status='CREATING',
    )
    try:
        db.session.add(payment)
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        existing = _latest_attempt(order.id)
        if existing and existing.internal_status in ACTIVE_STATUSES:
            return jsonify({
                'error': 'A payment attempt is already active for this order.',
                'payment': existing.to_dict(),
            }), 409
        return jsonify({'error': 'Payment attempt could not be created.'}), 503
    except SQLAlchemyError:
        db.session.rollback()
        return jsonify({'error': 'Database temporarily unavailable.'}), 503

    return _initiate_attempt(payment, payer_phone)


@payments_bp.get('/orders/<int:order_id>/status')
def sumspay_order_status(order_id):
    customer = _authenticated_customer()
    guest_phone = None
    if customer is None:
        guest_phone = request.args.get('phone')
        if guest_phone:
            guest_phone = normalize_kenyan_phone(guest_phone)

    order = Order.query.filter_by(id=order_id).first()
    if order is None:
        return jsonify({'error': 'Order not found.'}), 404

    if customer is not None:
        if normalize_kenyan_phone(customer.phone) != normalize_kenyan_phone(order.customer_phone):
            return jsonify({'error': 'This order does not belong to the signed-in customer.'}), 403
    elif guest_phone:
        if guest_phone != normalize_kenyan_phone(order.customer_phone):
            return jsonify({'error': 'Phone number does not match the order.'}), 403
    else:
        return jsonify({'error': 'Unauthorized'}), 401

    payment = _latest_attempt(order.id, lock=True)
    if payment is None:
        payment = SumsPayPayment.query.filter_by(order_id=order.id).with_for_update().first()
    if payment is None:
        return jsonify({'error': 'No SumsPay payment attempt exists for this order.'}), 404
    if payment.internal_status in ACTIVE_STATUSES and payment.provider_payment_id:
        now = datetime.utcnow()
        created_at = payment.created_at or now
        last_poll = payment.last_poll_at
        within_window = now - created_at <= POLL_WINDOW
        poll_due = last_poll is None or now - last_poll >= POLL_INTERVAL
        if within_window and poll_due:
            payment.last_poll_at = now
            try:
                db.session.commit()
                provider_result = sumspay_collections.get_payment_status(
                    payment.provider_payment_id
                )
                outcome = apply_sumspay_collection_status(payment, provider_result)
                if outcome == 'AMOUNT_MISMATCH':
                    payment.failure_code = 'AMOUNT_MISMATCH'
                    payment.failure_description = (
                        'Provider confirmation did not match the outstanding order amount.'
                    )
                db.session.commit()
            except SumsPayConfigurationError:
                db.session.rollback()
                return jsonify({'error': 'SumsPay is not configured for status checks.'}), 503
            except SumsPayAuthError as error:
                _log_sumspay_provider_error('api_key_status', error)
                db.session.rollback()
                return jsonify({
                    'error': _sumspay_access_error_message(error, 'status'),
                }), 502
            except SumsPayHTTPError as error:
                _log_sumspay_provider_error('status', error)
                db.session.rollback()
                if error.status_code == 429:
                    return _sumspay_rate_limited_response(
                        error,
                        'SumsPay rate limited this status check. Wait before retrying.',
                    )
                if error.status_code == 404:
                    return jsonify({
                        'error': 'SumsPay could not find this collection.',
                        'provider_status_code': 404,
                    }), 404
                return jsonify({
                    'error': 'SumsPay status is temporarily unavailable.',
                    'provider_status_code': error.status_code,
                    'provider_error_code': error.error_code,
                }), 503
            except SQLAlchemyError:
                db.session.rollback()
                return jsonify({'error': 'Database temporarily unavailable.'}), 503

    # Return order with payment status
    order_response = order.to_dict()
    if payment:
        order_response['payment'] = payment.to_dict()
    return jsonify(order_response)


@payments_bp.post('/initiate')
def initiate_sumspay_collection():
    """Initiate a SumsPay collection for a guest checkout order."""
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({'error': 'A valid payment request is required.'}), 400
    order_id = payload.get('order_id')
    if isinstance(order_id, bool) or not isinstance(order_id, int) or order_id < 1:
        return jsonify({'error': 'A valid order ID is required.'}), 400

    order = Order.query.filter_by(id=order_id).with_for_update().first()
    if order is None:
        return jsonify({'error': 'Order not found.'}), 404

    order_phone = normalize_kenyan_phone(order.customer_phone)
    payer_phone = normalize_kenyan_phone(
        payload.get('phone') or order.customer_phone
    )
    if not payer_phone:
        return jsonify({'error': 'Enter a valid Kenyan mobile number.'}), 400
    if not order_phone or payer_phone != order_phone:
        return jsonify({
            'error': 'The M-Pesa phone number must match the phone on the order.',
        }), 403

    if str(order.order_status or '').upper() in {'CANCELLED', 'CANCELED'}:
        return jsonify({'error': 'A cancelled order cannot be paid.'}), 400
    if str(order.payment_status or '').upper() == 'PAID':
        return jsonify({'error': 'This order is already paid.'}), 409

    latest = _latest_attempt(order.id, lock=True)
    if latest and latest.internal_status == 'EXPIRED':
        return jsonify({
            'error': 'This payment expired and could still be confirmed late. Contact support before starting another payment.',
            'payment': latest.to_dict(),
        }), 409
    if latest and latest.internal_status in ACTIVE_STATUSES:
        expected_phone = f'{payer_phone[:3]}****{payer_phone[-3:]}'
        if latest.phone_masked != expected_phone:
            return jsonify({
                'error': 'An active payment attempt already exists for a different phone number.',
                'payment': latest.to_dict(),
            }), 409
        if latest.internal_status == 'REVIEW':
            return jsonify({
                'error': 'This payment requires support review before another attempt.',
                'payment': latest.to_dict(),
            }), 409
        if latest.internal_status == 'SUCCESS' or latest.provider_payment_id:
            return _payment_response(latest, order), 200
        if latest.provider_status == 'RECONCILIATION_REQUIRED':
            return _payment_response(
                latest,
                order,
                'Payment outcome is unknown. Do not retry until this collection is reconciled.',
            ), 202
        if latest.provider_status != 'OUTCOME_UNKNOWN' and latest.internal_status != 'PROCESSING':
            return _payment_response(latest, order), 202
        return _initiate_attempt(latest, payer_phone)

    legacy = SumsPayPayment.query.filter_by(order_id=order.id).first()
    if legacy and legacy.internal_status in ACTIVE_STATUSES:
        return jsonify({
            'error': 'An existing SumsPay payment attempt is still active for this order.',
            'payment': legacy.to_dict(),
        }), 409

    amount_due = _payment_amount_due(order)
    amount_minor = _amount_in_minor_units(amount_due)
    if amount_minor is None:
        return jsonify({
            'error': 'The remaining order balance must be a whole KES amount of at least KSh 1 for M-Pesa.',
        }), 400

    source_ref = latest.source_ref if latest else str(uuid4())
    payment = SumsPayPaymentAttempt(
        order_id=order.id,
        provider_reference=_next_collection_reference(order.id),
        source_ref=source_ref,
        idempotency_key=str(uuid4()),
        amount=amount_due,
        currency='KES',
        phone_masked=f'{payer_phone[:3]}****{payer_phone[-3:]}',
        internal_status='PROCESSING',
        provider_status='CREATING',
    )
    try:
        db.session.add(payment)
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        existing = _latest_attempt(order.id)
        if existing and existing.internal_status in ACTIVE_STATUSES:
            return _payment_response(existing, order), 202
        return jsonify({'error': 'Payment attempt could not be created.'}), 503
    except SQLAlchemyError:
        db.session.rollback()
        return jsonify({'error': 'Database temporarily unavailable.'}), 503

    return _initiate_attempt(payment, payer_phone)
