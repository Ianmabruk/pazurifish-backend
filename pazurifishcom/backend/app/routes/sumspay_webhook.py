import json
from datetime import datetime

from flask import Blueprint, current_app, jsonify, request
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.extensions import db
from app.models import SumsPayPayment, SumsPayPaymentAttempt, SumsPayWebhookEvent
from app.sumspay import (
    SumsPayConfigurationError,
    load_sumspay_webhook_secret,
    verify_sumspay_webhook_signature,
)
from app.sumspay_payment_state import apply_sumspay_collection_status


sumspay_webhook_bp = Blueprint('sumspay_webhook', __name__, url_prefix='/api/webhooks')
COLLECTION_EVENTS = {
    'collection.confirmed',
    'collection.failed',
    'collection.expired',
    'collection.reversed',
}


def _find_payment(collection_id, collection_reference, source_ref):
    if collection_id:
        payment = SumsPayPaymentAttempt.query.filter_by(
            provider_payment_id=collection_id
        ).first()
        if payment is None:
            payment = SumsPayPayment.query.filter_by(
                provider_payment_id=collection_id
            ).first()
        if payment is not None:
            return payment
        if source_ref:
            candidates = SumsPayPaymentAttempt.query.filter_by(
                source_ref=source_ref,
                provider_payment_id=None,
            ).order_by(SumsPayPaymentAttempt.id.desc()).limit(2).all()
            return candidates[0] if len(candidates) == 1 else None
        return None
    if collection_reference:
        payment = SumsPayPaymentAttempt.query.filter_by(
            provider_reference=collection_reference
        ).first()
        if payment is None:
            payment = SumsPayPayment.query.filter_by(
                provider_reference=collection_reference
            ).first()
        if payment is not None:
            return payment
    if source_ref:
        candidates = SumsPayPaymentAttempt.query.filter_by(
            source_ref=source_ref
        ).order_by(SumsPayPaymentAttempt.id.desc()).limit(2).all()
        if len(candidates) == 1:
            return candidates[0]
    return None


def _process_collection_event(event_record, event_type, data):
    collection_id = str(data.get('collection_id') or '').strip()
    collection_reference = str(data.get('collection_reference') or '').strip()
    source_ref = str(data.get('source_ref') or '').strip()
    payment = _find_payment(collection_id, collection_reference, source_ref)
    if payment is None:
        current_app.logger.warning('SumsPay collection not found for webhook event.')
        event_record.processing_status = 'UNKNOWN_PAYMENT'
        event_record.safe_error_description = (
            'No local payment matched the SumsPay collection identifier.'
        )
        event_record.processed_at = datetime.utcnow()
        return 'UNKNOWN_PAYMENT'

    if collection_id and not payment.provider_payment_id:
        payment.provider_payment_id = collection_id
    event_record.provider_payment_id = collection_id or payment.provider_payment_id
    state_payload = dict(data)
    state_payload['id'] = collection_id or payment.provider_payment_id or ''
    state_payload['status'] = event_type.rsplit('.', 1)[-1]
    result = apply_sumspay_collection_status(payment, state_payload)
    event_record.processing_status = result
    event_record.processed_at = datetime.utcnow()
    if result == 'AMOUNT_MISMATCH':
        event_record.safe_error_description = (
            'The provider collection does not match the outstanding order amount.'
        )
    return result


@sumspay_webhook_bp.post('/sumspay2')
@sumspay_webhook_bp.post('/sumspay')
def sumspay_webhook():
    raw_body = request.get_data(cache=True)
    current_app.logger.info('SumsPay webhook received.')
    try:
        secret = load_sumspay_webhook_secret()
    except SumsPayConfigurationError:
        current_app.logger.error(
            'SumsPay webhook verification is disabled: SUMSPAY_WEBHOOK_SECRET is missing.'
        )
        return jsonify({'error': 'SumsPay webhook verification is not configured.'}), 503

    signature_header = request.headers.get('SumsPay-Signature', '')
    if not verify_sumspay_webhook_signature(raw_body, signature_header, secret):
        current_app.logger.warning('SumsPay webhook signature verification failed.')
        return jsonify({'error': 'Invalid SumsPay webhook signature.'}), 400
    current_app.logger.info('SumsPay webhook signature verified.')

    try:
        payload = json.loads(raw_body)
    except (TypeError, ValueError):
        current_app.logger.warning('SumsPay webhook event structure is invalid.')
        return jsonify({'error': 'Malformed SumsPay webhook body.'}), 400
    if not isinstance(payload, dict):
        current_app.logger.warning('SumsPay webhook event structure is invalid.')
        return jsonify({'error': 'Malformed SumsPay webhook body.'}), 400

    event_id = payload.get('id')
    event_type = payload.get('type')
    data = payload.get('data')
    if (
        not isinstance(event_id, str)
        or not event_id.strip()
        or len(event_id) > 200
        or not isinstance(event_type, str)
        or not event_type.strip()
        or len(event_type) > 100
        or not isinstance(data, dict)
    ):
        current_app.logger.warning('SumsPay webhook event structure is invalid.')
        return jsonify({'error': 'Malformed SumsPay webhook event.'}), 400
    event_id = event_id.strip()
    event_type = event_type.strip()
    collection_id = data.get('collection_id', '')
    collection_reference = data.get('collection_reference', '')
    if (
        not isinstance(collection_id, str)
        or not isinstance(collection_reference, str)
        or len(collection_id) > 200
        or len(collection_reference) > 64
    ):
        current_app.logger.warning('SumsPay webhook event structure is invalid.')
        return jsonify({'error': 'Malformed SumsPay collection event.'}), 400
    if (
        event_type in COLLECTION_EVENTS
        and not collection_id.strip()
        and not collection_reference.strip()
    ):
        current_app.logger.warning('SumsPay webhook event structure is invalid.')
        return jsonify({'error': 'Malformed SumsPay collection event.'}), 400
    if event_type == 'collection.confirmed':
        amount = data.get('amount')
        currency = data.get('currency')
        if (
            isinstance(amount, bool)
            or not isinstance(amount, int)
            or amount < 100
            or not isinstance(currency, str)
            or currency.upper() != 'KES'
        ):
            current_app.logger.warning('SumsPay webhook event structure is invalid.')
            return jsonify({'error': 'Malformed SumsPay confirmed collection event.'}), 400

    event = SumsPayWebhookEvent(
        event_id=event_id,
        provider_payment_id=collection_id.strip()[:200] or None,
        event_type=event_type,
        processing_status='RECEIVED',
    )
    try:
        db.session.add(event)
        db.session.flush()
        if event_type in COLLECTION_EVENTS:
            processing_result = _process_collection_event(event, event_type, data)
            if processing_result == 'UNKNOWN_PAYMENT':
                db.session.rollback()
                return jsonify({'error': 'SumsPay collection is not yet available for reconciliation.'}), 503
        else:
            event.processing_status = 'IGNORED_UNSUPPORTED'
            event.processed_at = datetime.utcnow()
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        if SumsPayWebhookEvent.query.filter_by(event_id=event_id).first():
            current_app.logger.info('Duplicate SumsPay webhook event received.')
            return jsonify({'received': True}), 200
        current_app.logger.error('SumsPay webhook transaction conflicted with stored data.')
        return jsonify({'error': 'SumsPay webhook conflicts with an existing transaction.'}), 503
    except SQLAlchemyError:
        db.session.rollback()
        current_app.logger.error('SumsPay webhook database transaction failed.')
        return jsonify({'error': 'SumsPay webhook could not be persisted.'}), 503

    if event_type == 'collection.confirmed' and event.processing_status == 'PROCESSED':
        current_app.logger.info('SumsPay webhook confirmed the matching order payment.')
    elif event.processing_status == 'PROCESSED':
        current_app.logger.info(
            'SumsPay webhook updated the payment attempt to %s.',
            event_type.rsplit('.', 1)[-1],
        )
    elif event.processing_status == 'AMOUNT_MISMATCH':
        current_app.logger.warning('SumsPay webhook confirmation requires amount review.')
    else:
        current_app.logger.info(
            'SumsPay webhook event processed with status %s.',
            event.processing_status,
        )
    return jsonify({'received': True}), 200
