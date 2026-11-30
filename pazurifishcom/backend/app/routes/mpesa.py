from flask import Blueprint, jsonify, request
from datetime import datetime
import os

from app.extensions import db
from app.models import MpesaTransaction, MpesaConfig, Order

mpesa_bp = Blueprint('mpesa', __name__, url_prefix='/api/mpesa')


@mpesa_bp.post('/stk-push')
def initiate_stk_push():
    payload = request.get_json(silent=True) or {}
    phone = str(payload.get('phone') or '').strip()
    amount = float(payload.get('amount', 0) or 0)
    order_id = payload.get('order_id')
    loyalty_redemption_id = payload.get('loyalty_redemption_id')

    if not phone or amount <= 0:
        return jsonify({'error': 'phone and amount are required'}), 400

    # Normalize phone
    import re
    phone = re.sub(r'[^0-9]', '', phone)
    if phone.startswith('0'):
        phone = '254' + phone[1:]
    elif not phone.startswith('254'):
        phone = '254' + phone

    # Get M-Pesa config
    config = MpesaConfig.query.first()
    if not config or not config.is_active:
        return jsonify({'error': 'M-Pesa is not configured'}), 503

    # In a real implementation, this would call Daraja API
    # For now, create a pending transaction record
    transaction = MpesaTransaction(
        order_id=order_id,
        loyalty_redemption_id=loyalty_redemption_id,
        phone=phone,
        amount=amount,
        account_reference=config.account_reference,
        transaction_desc=config.transaction_desc,
        checkout_request_id=f"ws_CO_{datetime.utcnow().strftime('%Y%m%d%H%M%S')}_{phone[-6:]}",
        merchant_request_id=f"mreq_{datetime.utcnow().strftime('%Y%m%d%H%M%S')}",
        status='initiated',
        retry_count=0,
    )
    db.session.add(transaction)
    db.session.commit()

    return jsonify({
        'checkout_request_id': transaction.checkout_request_id,
        'merchant_request_id': transaction.merchant_request_id,
        'transaction': transaction.to_dict(),
    }), 201


@mpesa_bp.get('/transaction/<checkout_request_id>')
def get_mpesa_transaction(checkout_request_id):
    transaction = MpesaTransaction.query.filter_by(checkout_request_id=checkout_request_id).first()
    if not transaction:
        return jsonify({'error': 'Transaction not found'}), 404
    return jsonify({'transaction': transaction.to_dict()})


@mpesa_bp.post('/query-status')
def query_mpesa_status():
    payload = request.get_json(silent=True) or {}
    checkout_request_id = payload.get('checkout_request_id')
    if not checkout_request_id:
        return jsonify({'error': 'checkout_request_id is required'}), 400

    transaction = MpesaTransaction.query.filter_by(checkout_request_id=checkout_request_id).first()
    if not transaction:
        return jsonify({'error': 'Transaction not found'}), 404

    # In a real implementation, this would query Daraja API
    # For now, return current status
    return jsonify({
        'transaction': transaction.to_dict(),
        'result_code': transaction.result_code,
        'result_desc': transaction.result_desc,
    })


@mpesa_bp.post('/callback')
def mpesa_callback():
    # This endpoint receives callbacks from Daraja API
    # For now, just log the callback
    callback_data = request.get_json(silent=True) or {}
    
    # Extract checkout_request_id from callback
    stk_callback = callback_data.get('Body', {}).get('stkCallback', {})
    checkout_request_id = stk_callback.get('CheckoutRequestID')
    result_code = stk_callback.get('ResultCode')
    result_desc = stk_callback.get('ResultDesc')
    
    if checkout_request_id:
        transaction = MpesaTransaction.query.filter_by(checkout_request_id=checkout_request_id).first()
        if transaction:
            transaction.result_code = result_code
            transaction.result_desc = result_desc
            transaction.callback_data = callback_data
            if result_code == 0:
                transaction.status = 'completed'
                transaction.mpesa_receipt_number = stk_callback.get('CallbackMetadata', {}).get('Item', [{}])[0].get('Value')
                transaction.transaction_date = datetime.utcnow()
                transaction.completed_at = datetime.utcnow()
                
                # Update order if linked
                if transaction.order_id:
                    order = Order.query.get(transaction.order_id)
                    if order:
                        order.payment_status = 'PAID'
                        order.order_status = 'PROCESSING'
            else:
                transaction.status = 'failed'
            db.session.commit()
    
    return jsonify({'ResultCode': 0, 'ResultDesc': 'Accepted'})


@mpesa_bp.route('/admin/config', methods=['GET', 'POST'])
def manage_mpesa_config():
    from app.routes.auth import get_authenticated_admin
    if get_authenticated_admin() is None:
        return jsonify({'error': 'Unauthorized'}), 401

    if request.method == 'POST':
        payload = request.get_json(silent=True) or {}
        config = MpesaConfig.query.first()
        if not config:
            config = MpesaConfig()
            db.session.add(config)
        
        config.env = payload.get('env', config.env)
        config.consumer_key = payload.get('consumer_key', config.consumer_key)
        config.consumer_secret = payload.get('consumer_secret', config.consumer_secret)
        config.shortcode = payload.get('shortcode', config.shortcode)
        config.passkey = payload.get('passkey', config.passkey)
        config.callback_url = payload.get('callback_url', config.callback_url)
        config.transaction_type = payload.get('transaction_type', config.transaction_type)
        config.account_reference = payload.get('account_reference', config.account_reference)
        config.is_active = bool(payload.get('is_active', config.is_active))
        
        db.session.commit()
        return jsonify({'config': config.to_dict()}), 200

    config = MpesaConfig.query.first()
    return jsonify({'config': config.to_dict() if config else MpesaConfig.DEFAULTS})


@mpesa_bp.post('/admin/reconcile')
def reconcile_mpesa():
    from app.routes.auth import get_authenticated_admin
    if get_authenticated_admin() is None:
        return jsonify({'error': 'Unauthorized'}), 401

    payload = request.get_json(silent=True) or {}
    checkout_request_id = payload.get('checkout_request_id')
    if not checkout_request_id:
        return jsonify({'error': 'checkout_request_id is required'}), 400

    transaction = MpesaTransaction.query.filter_by(checkout_request_id=checkout_request_id).first()
    if not transaction:
        return jsonify({'error': 'Transaction not found'}), 404

    # In a real implementation, this would query Daraja API for the transaction status
    # For now, return current status
    return jsonify({
        'query_result': {
            'checkout_request_id': transaction.checkout_request_id,
            'result_code': transaction.result_code,
            'result_desc': transaction.result_desc,
        },
        'transaction': transaction.to_dict(),
    })