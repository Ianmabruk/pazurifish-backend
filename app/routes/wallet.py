from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation, ROUND_DOWN
import secrets

from flask import Blueprint, current_app, jsonify, request
from sqlalchemy import func
from sqlalchemy import update

from app.extensions import db
from app.models import (
    Customer,
    LoyaltyAccount,
    LoyaltySettings,
    LoyaltyTransaction,
    Order,
    OrderPaymentVerification,
    RechargeRequest,
    WalletAccount,
    WalletTransaction,
)
from app.payments.kopokopo.models import KopokopoPayment
from app.payments.kopokopo.service import (
    get_kopokopo_payment_service,
    payment_amount_matches_order,
)
from app.payments.kopokopo.exceptions import (
    KopokopoAPIError,
    KopokopoAuthenticationError,
    KopokopoValidationError,
)
from app.loyalty_redemptions import customer_from_request
from app.routes.auth import get_authenticated_admin
from app.phone_numbers import normalize_kenyan_phone
from app.email_service import get_resend_service, ResendEmailError
from app.pin_security import hash_pin
from werkzeug.security import generate_password_hash, check_password_hash

wallet_bp = Blueprint('wallet', __name__, url_prefix='/api/wallet')


def require_admin():
    return get_authenticated_admin()


def _serialize_recharges(recharges):
    if not recharges:
        return []

    references = {
        recharge.payment_reference
        for recharge in recharges
        if recharge.payment_reference
    }
    payments = KopokopoPayment.query.filter(
        KopokopoPayment.reference.in_(references)
    ).order_by(KopokopoPayment.updated_at.desc()).all() if references else []
    payments_by_reference = {}
    for payment in payments:
        payments_by_reference.setdefault(payment.reference, payment)

    serialized = []
    for recharge in recharges:
        payment = payments_by_reference.get(recharge.payment_reference)
        item = recharge.to_dict()
        wallet = WalletAccount.query.filter_by(customer_id=recharge.customer_id).first()
        item.update({
            'payment_provider': 'Kopo Kopo' if recharge.payment_method == 'M-Pesa' else None,
            'payment_status': payment.status if payment else 'not_initiated',
            'payment_id': payment.payment_id if payment else None,
            'payment_verified': bool(
                payment
                and payment.status == 'completed'
                and payment_amount_matches_order(payment, recharge.amount)
            ),
            'available_balance_before_approval': round(float(wallet.balance or 0), 2) if wallet else 0.0,
            'transaction_reference': recharge.provider_transaction_ref or (payment.payment_id if payment else None),
        })
        serialized.append(item)
    return serialized


def calculate_loyalty_points(amount: float) -> int:
    """Central loyalty points calculation: 1 point per KSh 100 spent."""
    settings = LoyaltySettings.query.first()
    if not settings:
        settings = LoyaltySettings()
        db.session.add(settings)
        db.session.flush()
    configured_rate = float(settings.points_per_kes or 0.01)
    points_per_kes = configured_rate if configured_rate < 1.0 else configured_rate / 100.0
    eligible_amount = Decimal(str(max(0.0, float(amount))))
    return int((eligible_amount * Decimal(str(points_per_kes))).to_integral_value(rounding=ROUND_DOWN))


# ---------- Wallet Authentication ----------


@wallet_bp.post('/register')
def register_wallet():
    """Register a new customer with prepaid wallet."""
    payload = request.get_json(silent=True) or {}
    full_name = str(payload.get('full_name') or '').strip()
    email = str(payload.get('email') or '').strip().lower()
    phone = str(payload.get('phone') or '').strip()
    pin = str(payload.get('pin') or '').strip()
    pin_confirmation = str(payload.get('pin_confirmation') or '').strip()

    if not all([full_name, email, phone, pin, pin_confirmation]):
        return jsonify({'error': 'All fields are required: full_name, email, phone, pin, pin_confirmation'}), 400

    if pin != pin_confirmation:
        return jsonify({'error': 'PIN confirmation does not match.'}), 400

    if len(pin) != 4 or not pin.isdigit():
        return jsonify({'error': 'PIN must be 4 digits.'}), 400

    # Normalize phone
    normalized_phone = normalize_kenyan_phone(phone)
    if not normalized_phone:
        return jsonify({'error': 'Invalid Kenyan mobile number format.'}), 400

    # Check if customer already exists
    existing = Customer.query.filter_by(phone=normalized_phone).first()
    if existing:
        return jsonify({'error': 'A customer with this phone number already exists.'}), 409

    if Customer.query.filter_by(email=email).first():
        return jsonify({'error': 'A customer with this email already exists.'}), 409

    # Create customer
    pin_hash = hash_pin(pin)
    auth_token = secrets.token_urlsafe(32)

    customer = Customer(
        full_name=full_name,
        email=email,
        phone=normalized_phone,
        pin_hash=pin_hash,
        auth_token=auth_token,
        is_active=True,
    )
    db.session.add(customer)
    db.session.flush()

    # Create wallet account
    wallet = WalletAccount(
        customer_id=customer.id,
        balance=0.0,
        total_deposited=0.0,
        total_spent=0.0,
    )
    db.session.add(wallet)

    # Create loyalty account
    loyalty = LoyaltyAccount(
        customer_id=customer.id,
        customer_name=full_name,
        phone=normalized_phone,
        email=email,
        available_points=0,
        total_earned=0,
        total_redeemed=0,
        is_active=True,
    )
    db.session.add(loyalty)

    db.session.commit()

    return jsonify({
        'message': 'Wallet account created successfully.',
        'token': auth_token,
        'customer': customer.to_dict(),
    }), 201


@wallet_bp.post('/login')
def login_wallet():
    """Login to wallet with phone and PIN."""
    payload = request.get_json(silent=True) or {}
    phone = str(payload.get('phone') or '').strip()
    pin = str(payload.get('pin') or '').strip()

    if not phone or not pin:
        return jsonify({'error': 'Phone and PIN are required.'}), 400

    if len(pin) != 4 or not pin.isdigit():
        return jsonify({'error': 'PIN must be 4 digits.'}), 400

    normalized_phone = normalize_kenyan_phone(phone)
    if not normalized_phone:
        return jsonify({'error': 'Invalid phone number format.'}), 400

    customer = Customer.query.filter_by(phone=normalized_phone).first()
    if not customer or not customer.is_active:
        return jsonify({'error': 'Invalid phone number or PIN.'}), 401

    if not customer.pin_hash or not check_password_hash(customer.pin_hash, pin):
        return jsonify({'error': 'Invalid phone number or PIN.'}), 401

    # Generate new auth token
    auth_token = secrets.token_urlsafe(32)
    customer.auth_token = auth_token
    customer.updated_at = datetime.utcnow()
    db.session.commit()

    # Ensure wallet exists
    wallet = WalletAccount.query.filter_by(customer_id=customer.id).first()
    if not wallet:
        wallet = WalletAccount(
            customer_id=customer.id,
            balance=0.0,
            total_deposited=0.0,
            total_spent=0.0,
        )
        db.session.add(wallet)
        db.session.commit()

    return jsonify({
        'message': 'Login successful.',
        'token': auth_token,
        'customer': customer.to_dict(),
    }), 200


@wallet_bp.get('/me')
def get_wallet_me():
    """Get current customer info from wallet token."""
    customer = customer_from_request()
    if not customer:
        return jsonify({'error': 'Unauthorized'}), 401

    wallet = WalletAccount.query.filter_by(customer_id=customer.id).first()
    if not wallet:
        wallet = WalletAccount(customer_id=customer.id, balance=0.0, total_deposited=0.0, total_spent=0.0)
        db.session.add(wallet)
        db.session.commit()

    return jsonify({
        'customer': customer.to_dict(),
        'wallet': wallet.to_dict(),
    })


# ---------- Wallet Balance ----------
    """Central loyalty points calculation: 1 point per KSh 100 spent."""
    settings = LoyaltySettings.query.first()
    if not settings:
        settings = LoyaltySettings()
        db.session.add(settings)
        db.session.flush()
    configured_rate = float(settings.points_per_kes or 0.01)
    points_per_kes = configured_rate if configured_rate < 1.0 else configured_rate / 100.0
    eligible_amount = Decimal(str(max(0.0, float(amount))))
    return int((eligible_amount * Decimal(str(points_per_kes))).to_integral_value(rounding=ROUND_DOWN))


@wallet_bp.get('/balance')
def get_wallet_balance():
    customer = customer_from_request()
    if not customer or not customer.is_active:
        return jsonify({'error': 'Unauthorized'}), 401

    wallet = WalletAccount.query.filter_by(customer_id=customer.id).first()
    if not wallet:
        wallet = WalletAccount(customer_id=customer.id, balance=0.0, total_deposited=0.0, total_spent=0.0)
        db.session.add(wallet)
        db.session.commit()

    return jsonify({'wallet': wallet.to_dict()})


@wallet_bp.get('/transactions')
def get_wallet_transactions():
    customer = customer_from_request()
    if not customer or not customer.is_active:
        return jsonify({'error': 'Unauthorized'}), 401

    wallet = WalletAccount.query.filter_by(customer_id=customer.id).first()
    if not wallet:
        return jsonify({'transactions': [], 'total': 0, 'pages': 0, 'page': 1, 'per_page': 20})

    page = int(request.args.get('page', 1))
    per_page = int(request.args.get('per_page', 20))

    query = WalletTransaction.query.filter_by(account_id=wallet.id).order_by(WalletTransaction.created_at.desc())
    total = query.count()
    pages = (total + per_page - 1) // per_page
    transactions = query.offset((page - 1) * per_page).limit(per_page).all()

    return jsonify({
        'transactions': [t.to_dict() for t in transactions],
        'total': total,
        'pages': pages,
        'page': page,
        'per_page': per_page,
    })


@wallet_bp.get('/summary')
def get_wallet_summary():
    customer = customer_from_request()
    if not customer or not customer.is_active:
        return jsonify({'error': 'Unauthorized'}), 401

    wallet = WalletAccount.query.filter_by(customer_id=customer.id).first()
    if not wallet:
        wallet = WalletAccount(
            customer_id=customer.id,
            balance=0.0,
            total_deposited=0.0,
            total_spent=0.0,
        )
        db.session.add(wallet)
        db.session.commit()

    completed = WalletTransaction.query.filter(
        WalletTransaction.account_id == wallet.id,
        WalletTransaction.status == 'completed',
    ).all()
    deposited = sum(float(tx.amount) for tx in completed if tx.transaction_type in {'recharge_approved', 'refund'} and float(tx.amount) > 0)
    spent = abs(sum(float(tx.amount) for tx in completed if tx.transaction_type == 'purchase_deduction' and float(tx.amount) < 0))
    if deposited <= 0 and float(wallet.total_deposited or 0) > 0:
        deposited = float(wallet.total_deposited)
    if spent <= 0 and float(wallet.total_spent or 0) > 0:
        spent = float(wallet.total_spent)

    latest = WalletTransaction.query.filter_by(account_id=wallet.id).order_by(WalletTransaction.created_at.desc()).limit(4).all()
    pending_recharge = sum(
        float(recharge.amount or 0)
        for recharge in RechargeRequest.query.filter_by(customer_id=customer.id).filter(
            RechargeRequest.status.in_(['pending', 'awaiting_verification'])
        ).all()
    )
    return jsonify({
        'wallet': wallet.to_dict(),
        'totals': {
            'deposited': round(deposited, 2),
            'spent': round(spent, 2),
            'pending_recharge': round(pending_recharge, 2),
        },
        'pending_recharge': round(pending_recharge, 2),
        'transactions': [tx.to_dict() for tx in latest],
    })


@wallet_bp.post('/recharge/request')
def create_recharge_request():
    customer = customer_from_request()
    if not customer or not customer.is_active:
        return jsonify({'error': 'Unauthorized'}), 401

    payload = request.get_json(silent=True) or {}
    amount = float(payload.get('amount', 0) or 0)
    payment_reference = str(payload.get('payment_reference', '')).strip()
    payment_method = str(payload.get('payment_method', 'M-Pesa')).strip()

    if amount <= 0:
        return jsonify({'error': 'Amount must be greater than zero.'}), 400
    if not payment_reference:
        return jsonify({'error': 'Payment reference is required.'}), 400

    recharge = RechargeRequest(
        customer_id=customer.id,
        amount=amount,
        payment_reference=payment_reference,
        payment_method=payment_method,
        status='pending',
    )
    db.session.add(recharge)
    db.session.commit()

    return jsonify({'recharge': recharge.to_dict()}), 201


@wallet_bp.post('/recharge/mpesa/initiate')
def initiate_mpesa_recharge():
    customer = customer_from_request()
    if not customer or not customer.is_active:
        return jsonify({'error': 'Unauthorized'}), 401

    payload = request.get_json(silent=True) or {}
    try:
        amount = float(payload.get('amount', 0) or 0)
    except (TypeError, ValueError):
        return jsonify({'error': 'Enter a valid recharge amount.'}), 400
    if amount < 1:
        return jsonify({'error': 'Minimum recharge amount is KSh 1.'}), 400

    normalized_phone = normalize_kenyan_phone(payload.get('phone') or customer.phone)
    if not normalized_phone:
        return jsonify({'error': 'Enter a valid Kenyan mobile number.'}), 400
    if normalize_kenyan_phone(customer.phone) != normalized_phone:
        return jsonify({'error': 'M-Pesa must use your verified account mobile number.'}), 403

    recharge = RechargeRequest(
        customer_id=customer.id,
        amount=round(amount, 2),
        payment_method='M-Pesa',
        status='pending',
    )
    db.session.add(recharge)
    db.session.flush()
    recharge.payment_reference = f'recharge_{recharge.id}'
    db.session.commit()

    try:
        service = get_kopokopo_payment_service()
        callback_url = f"{request.host_url.rstrip('/')}/api/payments/kopokopo/webhook"
        response = service.initiate_incoming_payment(
            amount=int(round(amount * 100)),
            phone_number=normalized_phone,
            reference=recharge.payment_reference,
            callback_url=callback_url,
            metadata={
                'customer_name': customer.full_name,
                'recharge_id': recharge.id,
                'notes': 'Pazuri Fish wallet recharge',
            },
            idempotency_key=f'pazuri-wallet-recharge-{recharge.id}',
        )
        payment = KopokopoPayment(
            payment_id=response.payment_id,
            reference=recharge.payment_reference,
            order_id=None,
            amount=int(round(amount * 100)),
            phone_number=normalized_phone,
            till_number=service.config.till_number,
            status='pending',
            payment_metadata={'recharge_id': recharge.id},
            request_id=response.request_id,
        )
        db.session.add(payment)
        db.session.commit()
        return jsonify({
            'recharge': recharge.to_dict(),
            'payment': {
                'payment_id': payment.payment_id,
                'status': payment.status,
                'reference': payment.reference,
                'amount': payment.amount,
            },
        }), 201
    except (KopokopoValidationError, KopokopoAuthenticationError, KopokopoAPIError) as exc:
        db.session.rollback()
        return jsonify({
            'message': 'Your recharge request was saved, but the M-Pesa prompt could not be started. You can retry it.',
            'recharge': recharge.to_dict(),
            'payment': {
                'payment_id': None,
                'status': 'not_initiated',
                'reference': recharge.payment_reference,
                'amount': int(round(recharge.amount * 100)),
            },
        }), 202


def _credit_completed_recharge(recharge):
    if recharge.status != 'pending':
        return

    now = datetime.utcnow()
    claimed = db.session.execute(
        update(RechargeRequest)
        .where(RechargeRequest.id == recharge.id, RechargeRequest.status == 'pending')
        .values(status='approved', approved_at=now, updated_at=now)
    )
    if claimed.rowcount != 1:
        db.session.rollback()
        return
    db.session.refresh(recharge)

    wallet = WalletAccount.query.filter_by(customer_id=recharge.customer_id).with_for_update().first()
    if not wallet:
        wallet = WalletAccount(customer_id=recharge.customer_id, balance=0.0, total_deposited=0.0, total_spent=0.0)
        db.session.add(wallet)
        db.session.flush()

    wallet.balance += recharge.amount
    wallet.total_deposited += recharge.amount
    wallet.updated_at = now

    existing = WalletTransaction.query.filter_by(
        account_id=wallet.id,
        reference_type='recharge',
        reference_id=str(recharge.id),
    ).first()
    if not existing:
        db.session.add(WalletTransaction(
            account_id=wallet.id,
            transaction_type='recharge_approved',
            amount=recharge.amount,
            balance_after=wallet.balance,
            reference_type='recharge',
            reference_id=str(recharge.id),
            description=f'M-Pesa recharge confirmed: {recharge.payment_reference}',
            status='completed',
        ))
    db.session.commit()


@wallet_bp.get('/recharge/<int:recharge_id>/status')
def get_mpesa_recharge_status(recharge_id):
    customer = customer_from_request()
    if not customer or not customer.is_active:
        return jsonify({'error': 'Unauthorized'}), 401

    recharge = RechargeRequest.query.filter_by(id=recharge_id, customer_id=customer.id).first()
    if not recharge:
        return jsonify({'error': 'Recharge request not found.'}), 404

    payment = KopokopoPayment.query.filter_by(reference=recharge.payment_reference).first()
    if payment:
        try:
            status = get_kopokopo_payment_service().get_payment_status(payment.payment_id)
            payment.status = status.status
            payment.amount = status.amount
            payment.currency = status.currency or ''
            payment.updated_at = datetime.utcnow()
            if status.status == 'completed':
                payment.completed_at = datetime.utcnow()
                if recharge.status == 'pending':
                    if payment_amount_matches_order(status, recharge.amount):
                        recharge.status = 'awaiting_verification'
                        recharge.verification_source = 'kopokopo_polling'
                        recharge.provider_transaction_ref = payment.payment_id
                        recharge.provider_receipt_number = status.metadata.get('receipt_number') if status.metadata else None
                        recharge.updated_at = datetime.utcnow()
                    else:
                        recharge.status = 'payment_mismatch'
                        recharge.updated_at = datetime.utcnow()
            elif status.status in ('failed', 'cancelled', 'expired'):
                if recharge.status == 'pending':
                    recharge.status = status.status
                    recharge.updated_at = datetime.utcnow()
        except (KopokopoValidationError, KopokopoAuthenticationError, KopokopoAPIError):
            db.session.rollback()

    wallet = WalletAccount.query.filter_by(customer_id=customer.id).first()
    db.session.commit()
    return jsonify({
        'recharge': recharge.to_dict(),
        'payment': {
            'payment_id': payment.payment_id,
            'status': payment.status,
            'reference': payment.reference,
            'amount': payment.amount,
        } if payment else {
            'payment_id': None,
            'status': 'not_initiated',
            'reference': recharge.payment_reference,
            'amount': int(round(recharge.amount * 100)),
        },
        'wallet': wallet.to_dict() if wallet else None,
    })


@wallet_bp.post('/recharge/<int:recharge_id>/resend')
def resend_mpesa_recharge(recharge_id):
    customer = customer_from_request()
    if not customer or not customer.is_active:
        return jsonify({'error': 'Unauthorized'}), 401

    recharge = RechargeRequest.query.filter_by(id=recharge_id, customer_id=customer.id).first()
    if not recharge:
        return jsonify({'error': 'Recharge request not found.'}), 404
    if recharge.status != 'pending':
        return jsonify({'error': 'This recharge prompt is no longer active.'}), 400

    try:
        service = get_kopokopo_payment_service()
        callback_url = f"{request.host_url.rstrip('/')}/api/payments/kopokopo/webhook"
        response = service.initiate_incoming_payment(
            amount=int(round(recharge.amount * 100)),
            phone_number=normalize_kenyan_phone(customer.phone),
            reference=recharge.payment_reference,
            callback_url=callback_url,
            metadata={'customer_name': customer.full_name, 'recharge_id': recharge.id, 'notes': 'Pazuri Fish wallet recharge'},
            idempotency_key=f'pazuri-wallet-recharge-{recharge.id}-resend-{datetime.utcnow().timestamp():.0f}',
        )
        payment = KopokopoPayment.query.filter_by(reference=recharge.payment_reference).first()
        if payment:
            payment.payment_id = response.payment_id
            payment.status = 'pending'
            payment.request_id = response.request_id
            payment.updated_at = datetime.utcnow()
        else:
            payment = KopokopoPayment(
                payment_id=response.payment_id,
                reference=recharge.payment_reference,
                order_id=None,
                amount=int(round(recharge.amount * 100)),
                phone_number=normalize_kenyan_phone(customer.phone),
                till_number=service.config.till_number,
                status='pending',
                payment_metadata={'recharge_id': recharge.id},
                request_id=response.request_id,
            )
            db.session.add(payment)
        db.session.commit()
        return jsonify({
            'recharge': recharge.to_dict(),
            'payment': {
                'payment_id': payment.payment_id,
                'status': payment.status,
                'reference': payment.reference,
                'amount': payment.amount,
            },
        }), 201
    except (KopokopoValidationError, KopokopoAuthenticationError, KopokopoAPIError) as exc:
        db.session.rollback()
        return jsonify({'error': str(exc)}), 400


@wallet_bp.get('/recharge/history')
def get_recharge_history():
    customer = customer_from_request()
    if not customer or not customer.is_active:
        return jsonify({'error': 'Unauthorized'}), 401

    page = int(request.args.get('page', 1))
    per_page = int(request.args.get('per_page', 20))

    query = RechargeRequest.query.filter_by(customer_id=customer.id).order_by(RechargeRequest.created_at.desc())
    total = query.count()
    pages = (total + per_page - 1) // per_page
    recharges = query.offset((page - 1) * per_page).limit(per_page).all()

    return jsonify({
        'recharges': _serialize_recharges(recharges),
        'total': total,
        'pages': pages,
        'page': page,
        'per_page': per_page,
    })


# Admin endpoints
@wallet_bp.get('/admin/recharges')
def admin_list_recharges():
    admin = require_admin()
    if not admin:
        return jsonify({'error': 'Unauthorized'}), 401

    page = int(request.args.get('page', 1))
    per_page = int(request.args.get('per_page', 20))
    status = request.args.get('status', '').strip().lower()
    search = request.args.get('search', '').strip()

    query = RechargeRequest.query.join(Customer)
    if status:
        if status in {'approved', 'verified'}:
            query = query.filter(RechargeRequest.status.in_(['approved', 'verified_and_credited']))
        elif status in {'successful', 'awaiting_approval'}:
            query = query.filter(RechargeRequest.status == 'awaiting_verification')
        elif status in {'failed', 'failure'}:
            query = query.filter(RechargeRequest.status.in_(['failed', 'cancelled', 'expired', 'payment_mismatch']))
        elif status in {'pending', 'pending_verification'}:
            query = query.filter(RechargeRequest.status == 'pending')
        else:
            query = query.filter(RechargeRequest.status == status)
    if search:
        query = query.filter(
            Customer.full_name.ilike(f'%{search}%') |
            Customer.phone.ilike(f'%{search}%') |
            RechargeRequest.payment_reference.ilike(f'%{search}%') |
            RechargeRequest.provider_transaction_ref.ilike(f'%{search}%') |
            RechargeRequest.provider_receipt_number.ilike(f'%{search}%')
        )

    query = query.order_by(RechargeRequest.created_at.desc())
    total = query.count()
    pages = (total + per_page - 1) // per_page
    recharges = query.offset((page - 1) * per_page).limit(per_page).all()

    return jsonify({
        'recharges': _serialize_recharges(recharges),
        'total': total,
        'pages': pages,
        'page': page,
        'per_page': per_page,
    })


@wallet_bp.post('/admin/recharges/<int:recharge_id>/verify')
@wallet_bp.post('/admin/recharges/<int:recharge_id>/approve')
def admin_verify_recharge(recharge_id):
    """
    Verify a wallet recharge deposit that has been confirmed by Kopo Kopo.
    This endpoint is used by administrators to credit the customer's wallet
    after manually verifying the payment was received.
    
    The recharge must be in 'awaiting_verification' status (set by webhook).
    """
    admin = require_admin()
    if not admin:
        return jsonify({'error': 'Unauthorized'}), 401

    payload = request.get_json(silent=True) or {}
    admin_note = str(payload.get('admin_note', '')).strip()
    if payload.get('confirm_receipt') is not True:
        return jsonify({'error': 'Confirm the top-up payment was received before verifying it.'}), 400

    recharge = RechargeRequest.query.get_or_404(recharge_id)
    if recharge.status != 'awaiting_verification':
        return jsonify({'error': 'This recharge request is not awaiting verification.'}), 400

    # Verify the Kopo Kopo payment record exists and is completed
    kopokopo_payment = KopokopoPayment.query.filter_by(reference=recharge.payment_reference).first()
    if not kopokopo_payment:
        return jsonify({'error': 'No Kopo Kopo payment record found for this recharge.'}), 400
    if kopokopo_payment.status != 'completed':
        return jsonify({'error': 'Kopo Kopo payment is not completed. Cannot verify.'}), 400
    if not payment_amount_matches_order(kopokopo_payment, recharge.amount):
        return jsonify({'error': 'Kopo Kopo payment amount or currency does not match this recharge.'}), 400

    now = datetime.utcnow()
    claimed = db.session.execute(
        update(RechargeRequest)
        .where(
            RechargeRequest.id == recharge_id,
            RechargeRequest.status == 'awaiting_verification',
        )
        .values(
            status='verified_and_credited',
            admin_note=admin_note,
            approved_by=admin.id,
            approved_at=now,
            updated_at=now,
        )
    )
    if claimed.rowcount != 1:
        db.session.rollback()
        return jsonify({'error': 'This recharge request has already been processed.'}), 400
    db.session.refresh(recharge)

    customer = Customer.query.get(recharge.customer_id)
    if not customer:
        db.session.rollback()
        return jsonify({'error': 'Customer not found.'}), 404

    wallet = WalletAccount.query.filter_by(customer_id=customer.id).with_for_update().first()
    if not wallet:
        wallet = WalletAccount(customer_id=customer.id, balance=0.0, total_deposited=0.0, total_spent=0.0)
        db.session.add(wallet)
        db.session.flush()

    wallet.balance += recharge.amount
    wallet.total_deposited += recharge.amount
    wallet.updated_at = now
    wallet_balance_before = round(wallet.balance - recharge.amount, 2)

    # Check for duplicate wallet transaction
    existing = WalletTransaction.query.filter_by(
        account_id=wallet.id,
        reference_type='recharge',
        reference_id=str(recharge.id),
        transaction_type='recharge_verified',
    ).first()
    if not existing:
        wallet_tx = WalletTransaction(
            account_id=wallet.id,
            transaction_type='recharge_verified',
            amount=recharge.amount,
            balance_before=wallet_balance_before,
            balance_after=wallet.balance,
            reference_type='recharge',
            reference_id=str(recharge.id),
            description=f'Recharge verified and credited: {recharge.payment_reference} (Kopo Kopo: {kopokopo_payment.payment_id})',
            status='completed',
            admin_id=admin.id,
        )
        db.session.add(wallet_tx)
    else:
        # Transaction already exists - this prevents duplicate credits
        current_app.logger.warning("Duplicate verification attempt for recharge %s - wallet transaction already exists", recharge_id)
        db.session.rollback()
        return jsonify({'error': 'This recharge has already been verified and credited.'}), 409

    db.session.commit()

    current_app.logger.info("Admin %s verified recharge %s for customer %s, amount %s", admin.id, recharge_id, customer.id, recharge.amount)

    # Send customer notification email (wallet credited)
    _send_wallet_credited_email(
        customer=customer,
        recharge=recharge,
        wallet=wallet,
        kopokopo_payment=kopokopo_payment,
        verified_at=now,
    )

    return jsonify({'recharge': recharge.to_dict(), 'wallet': wallet.to_dict()})


@wallet_bp.post('/admin/recharges/<int:recharge_id>/reject')
def admin_reject_recharge(recharge_id):
    admin = require_admin()
    if not admin:
        return jsonify({'error': 'Unauthorized'}), 401

    payload = request.get_json(silent=True) or {}
    admin_note = str(payload.get('admin_note', '')).strip()

    recharge = RechargeRequest.query.get_or_404(recharge_id)
    if recharge.status not in ('pending', 'awaiting_verification', 'payment_mismatch'):
        return jsonify({'error': 'This recharge request has already been processed.'}), 400

    now = datetime.utcnow()
    claimed = db.session.execute(
        update(RechargeRequest)
        .where(
            RechargeRequest.id == recharge_id,
            RechargeRequest.status.in_(['pending', 'awaiting_verification', 'payment_mismatch']),
        )
        .values(
            status='rejected',
            admin_note=admin_note,
            rejected_by=admin.id,
            rejected_at=now,
            updated_at=now,
        )
    )
    if claimed.rowcount != 1:
        db.session.rollback()
        return jsonify({'error': 'This recharge request has already been processed.'}), 400
    db.session.refresh(recharge)
    db.session.commit()

    return jsonify({'recharge': recharge.to_dict()})


@wallet_bp.get('/admin/wallets')
def admin_list_wallets():
    admin = require_admin()
    if not admin:
        return jsonify({'error': 'Unauthorized'}), 401

    page = int(request.args.get('page', 1))
    per_page = int(request.args.get('per_page', 20))
    search = request.args.get('search', '').strip()

    query = WalletAccount.query.join(Customer)
    if search:
        query = query.filter(
            Customer.full_name.ilike(f'%{search}%') |
            Customer.phone.ilike(f'%{search}%')
        )

    query = query.order_by(WalletAccount.updated_at.desc())
    total = query.count()
    pages = (total + per_page - 1) // per_page
    wallets = query.offset((page - 1) * per_page).limit(per_page).all()

    wallet_rows = []
    for wallet in wallets:
        row = wallet.to_dict()
        approved_recharges = db.session.query(func.coalesce(func.sum(RechargeRequest.amount), 0)).filter(
            RechargeRequest.customer_id == wallet.customer_id,
            RechargeRequest.status.in_(['approved', 'verified_and_credited']),
        ).scalar()
        pending_recharges = db.session.query(func.coalesce(func.sum(RechargeRequest.amount), 0)).filter(
            RechargeRequest.customer_id == wallet.customer_id,
            RechargeRequest.status.in_(['pending', 'awaiting_verification']),
        ).scalar()
        spent = db.session.query(func.coalesce(func.sum(WalletTransaction.amount), 0)).filter(
            WalletTransaction.account_id == wallet.id,
            WalletTransaction.status.in_(['completed', 'successful']),
            WalletTransaction.transaction_type.in_(['purchase_deduction', 'purchase']),
        ).scalar()
        row.update({
            'customer_name': wallet.customer.full_name if wallet.customer else '',
            'phone': wallet.customer.phone if wallet.customer else '',
            'email': wallet.customer.email if wallet.customer else '',
            'total_approved_recharge': round(float(approved_recharges or 0), 2),
            'pending_recharge_amount': round(float(pending_recharges or 0), 2),
            'total_amount_spent': round(abs(float(spent or 0)), 2),
            'total_spent': round(abs(float(spent or 0)), 2),
        })
        wallet_rows.append(row)

    return jsonify({
        'wallets': wallet_rows,
        'total': total,
        'pages': pages,
        'page': page,
        'per_page': per_page,
    })


@wallet_bp.get('/admin/wallets/<int:wallet_id>')
def admin_wallet_detail(wallet_id):
    admin = require_admin()
    if not admin:
        return jsonify({'error': 'Unauthorized'}), 401

    wallet = WalletAccount.query.get_or_404(wallet_id)
    transactions = WalletTransaction.query.filter_by(account_id=wallet.id).order_by(WalletTransaction.created_at.desc()).limit(100).all()
    recharges = RechargeRequest.query.filter_by(customer_id=wallet.customer_id).order_by(RechargeRequest.created_at.desc()).limit(100).all()
    approved_recharge = sum(float(recharge.amount or 0) for recharge in recharges if recharge.status in {'approved', 'verified_and_credited'})
    pending_recharge = sum(float(recharge.amount or 0) for recharge in recharges if recharge.status in {'pending', 'awaiting_verification'})
    amount_spent = sum(abs(float(transaction.amount or 0)) for transaction in transactions if transaction.transaction_type in {'purchase_deduction', 'purchase'} and transaction.status in {'completed', 'successful'})

    return jsonify({
        'wallet': wallet.to_dict(),
        'customer': wallet.customer.to_dict() if wallet.customer else None,
        'total_approved_recharge': round(approved_recharge, 2),
        'pending_recharge_amount': round(pending_recharge, 2),
        'total_amount_spent': round(amount_spent, 2),
        'transactions': [t.to_dict() for t in transactions],
        'recharges': [r.to_dict() for r in recharges],
    })


@wallet_bp.post('/admin/wallets/<int:wallet_id>/adjust')
def admin_adjust_wallet(wallet_id):
    admin = require_admin()
    if not admin:
        return jsonify({'error': 'Unauthorized'}), 401

    payload = request.get_json(silent=True) or {}
    amount = float(payload.get('amount', 0) or 0)
    reason = str(payload.get('reason', 'Manual adjustment')).strip()
    transaction_type = str(payload.get('type', 'adjustment')).strip()

    if amount == 0:
        return jsonify({'error': 'Amount is required.'}), 400

    wallet = WalletAccount.query.filter_by(id=wallet_id).with_for_update().first()
    if not wallet:
        return jsonify({'error': 'Wallet not found.'}), 404

    new_balance = wallet.balance + amount
    if new_balance < 0:
        return jsonify({'error': 'Insufficient balance for this adjustment.'}), 400

    balance_before = round(float(wallet.balance or 0), 2)
    wallet.balance = new_balance
    wallet.updated_at = datetime.utcnow()
    if amount > 0:
        wallet.total_deposited += amount
    else:
        wallet.total_spent += abs(amount)

    wallet_tx = WalletTransaction(
        account_id=wallet.id,
        transaction_type=transaction_type,
        amount=amount,
        balance_before=balance_before,
        balance_after=wallet.balance,
        reference_type='adjustment',
        reference_id=None,
        description=reason,
        status='completed',
        admin_id=admin.id,
    )
    db.session.add(wallet_tx)
    db.session.commit()

    return jsonify({'wallet': wallet.to_dict(), 'transaction': wallet_tx.to_dict()})


@wallet_bp.post('/deduct')
def deduct_wallet():
    customer = customer_from_request()
    if not customer or not customer.is_active:
        return jsonify({'error': 'Unauthorized'}), 401

    payload = request.get_json(silent=True) or {}
    order_id = payload.get('order_id')
    try:
        amount_value = Decimal(str(payload.get('amount', 0) or 0)).quantize(Decimal('0.01'))
    except (InvalidOperation, TypeError, ValueError):
        return jsonify({'error': 'Enter a valid payment amount.'}), 400
    if not amount_value.is_finite():
        return jsonify({'error': 'Enter a valid payment amount.'}), 400
    amount = float(amount_value)

    if not order_id:
        return jsonify({'error': 'Order ID is required.'}), 400
    if amount <= 0:
        return jsonify({'error': 'Amount must be greater than zero.'}), 400

    order = Order.query.filter_by(id=order_id).with_for_update().first()
    if not order:
        return jsonify({'error': 'Order not found.'}), 404
    if normalize_kenyan_phone(order.customer_phone) != normalize_kenyan_phone(customer.phone):
        return jsonify({'error': 'This order does not belong to the signed-in customer.'}), 403
    if str(order.order_status or '').upper() in {'CANCELLED', 'CANCELED'}:
        return jsonify({'error': 'A cancelled order cannot be paid from a prepaid account.'}), 400

    wallet = WalletAccount.query.filter_by(customer_id=customer.id).with_for_update().first()
    if not wallet:
        return jsonify({'error': 'No wallet account found.'}), 404

    amount_paid = sum(float(payment.amount or 0) for payment in order.payment_verifications)
    amount_due = max(0.0, round(float(order.total or 0) - amount_paid, 2))
    if amount_due <= 0 or round(amount, 2) != round(amount_due, 2):
        return jsonify({'error': f'Account Balance checkout requires the exact order total of KSh {amount_due:,.2f}.'}), 400
    if wallet.balance < amount:
        return jsonify({'error': f'Insufficient wallet balance. Available: KSh {wallet.balance:,.2f}'}), 400

    existing = WalletTransaction.query.filter_by(
        account_id=wallet.id,
        reference_type='order',
        reference_id=str(order.id),
        transaction_type='purchase_deduction',
        status='completed'
    ).first()
    if existing:
        return jsonify({'error': 'Wallet already deducted for this order.'}), 409

    balance_before = round(float(wallet.balance or 0), 2)
    wallet.balance -= amount
    wallet.total_spent += amount
    wallet.updated_at = datetime.utcnow()

    wallet_tx = WalletTransaction(
        account_id=wallet.id,
        transaction_type='purchase_deduction',
        amount=-amount,
        balance_before=balance_before,
        balance_after=wallet.balance,
        reference_type='order',
        reference_id=str(order.id),
        description=f'Purchase deduction for order {order.order_number}',
        status='completed',
    )
    db.session.add(wallet_tx)
    db.session.flush()
    db.session.add(OrderPaymentVerification(
        order_id=order.id,
        payment_method='Prepaid Account',
        payment_reference=f'WALLET-{wallet_tx.id}',
        amount=amount,
        verification_source='wallet_ledger',
        note='Confirmed from the customer prepaid wallet ledger.',
    ))
    new_amount_paid = round(amount_paid + amount, 2)
    order.payment_status = 'PAID' if new_amount_paid >= round(float(order.total or 0), 2) else 'PARTIALLY_PAID'

    points_earned = calculate_loyalty_points(amount)
    if points_earned > 0:
        loyalty_account = LoyaltyAccount.query.filter_by(customer_id=customer.id).with_for_update().first()
        if loyalty_account and loyalty_account.is_active:
            loyalty_account.available_points += points_earned
            loyalty_account.total_earned += points_earned

            loyalty_tx = LoyaltyTransaction(
                account_id=loyalty_account.id,
                transaction_type='earned',
                points=points_earned,
                balance_after=loyalty_account.available_points,
                reference_type='order',
                reference_id=str(order.id),
                description=f'Earned {points_earned} points from wallet purchase',
                order_amount=amount,
            )
            db.session.add(loyalty_tx)

    db.session.commit()

    return jsonify({
        'wallet': wallet.to_dict(),
        'transaction': wallet_tx.to_dict(),
        'points_earned': points_earned,
    })


def _send_wallet_credited_email(
    customer: Customer,
    recharge: RechargeRequest,
    wallet: WalletAccount,
    kopokopo_payment: KopokopoPayment,
    verified_at: datetime,
) -> None:
    """
    Send email notification to customer when wallet is credited after admin verification.

    Email failures are logged but don't affect the financial transaction.
    """
    try:
        email_service = get_resend_service()
    except ResendEmailError as exc:
        current_app.logger.warning("Resend email service not configured: %s", exc)
        return

    if not customer.email:
        current_app.logger.info("Customer %s has no email, skipping wallet credited notification", customer.id)
        return

    try:
        email_service.send_customer_wallet_credited(
            customer_email=customer.email,
            customer_name=customer.full_name,
            amount=float(recharge.amount or 0),
            new_balance=float(wallet.balance or 0),
            transaction_ref=f"{recharge.payment_reference} (Kopo Kopo: {kopokopo_payment.payment_id})",
            verified_at=verified_at,
        )
        current_app.logger.info("Wallet credited notification email sent to customer %s for recharge %s", customer.id, recharge.id)
    except ResendEmailError as exc:
        current_app.logger.error("Failed to send wallet credited notification for customer %s: %s", customer.id, exc)
    except Exception as exc:
        current_app.logger.exception("Unexpected error sending wallet credited notification for customer %s: %s", customer.id, exc)

