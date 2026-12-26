import re
from datetime import datetime, timedelta
from uuid import uuid4
from flask import Blueprint, jsonify, request
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import joinedload
from werkzeug.security import check_password_hash, generate_password_hash

from app.email_service import ResendEmailError, get_resend_service
from app.customer_sessions import (
    customer_for_token,
    issue_customer_token,
    revoke_all_customer_tokens,
    revoke_customer_token,
)
from app.extensions import db
from app.extensions import limiter
from app.rate_limiting import (
    email_identity_key,
    phone_identity_key,
    token_or_phone_identity_key,
)
from app.security import turnstile_required
from app.models import (
    Customer,
    CustomerActivityEvent,
    CustomerEmailVerification,
    LegalAcceptance,
    LoyaltyAccount,
    LoyaltySettings,
    Order,
    PinResetRequest,
)
from app.phone_numbers import normalize_kenyan_phone
from app.routes.legal import PRIVACY_VERSION, TERMS_VERSION, _session_hash
from app.pin_security import (
    EMAIL_VERIFICATION_MAX_ATTEMPTS,
    EMAIL_VERIFICATION_TTL_MINUTES,
    RESET_CODE_TTL_MINUTES,
    RESET_MAX_ATTEMPTS,
    find_customer_by_phone,
    hash_pin,
    hash_reset_code,
    log_security_event,
    normalize_phone,
    phone_matches,
    generate_reset_code,
    verify_pin,
    verify_reset_code,
)

customer_auth_bp = Blueprint('customer_auth', __name__, url_prefix='/api/customer')


def record_customer_activity(customer, event_type, event_key=None, session_id=None, order_id=None, success=True):
    if event_key:
        existing = CustomerActivityEvent.query.filter_by(event_key=event_key).first()
        if existing is not None:
            return existing
    event = CustomerActivityEvent(
        customer_id=customer.id,
        event_type=event_type,
        event_key=event_key,
        session_id=session_id,
        order_id=order_id,
        success=bool(success),
    )
    db.session.add(event)
    return event


def validate_pin(pin: str) -> bool:
    """Validate 4-digit PIN."""
    return bool(re.match(r'^\d{4}$', pin))


def get_customer_from_token(token: str):
    """Get customer by auth token."""
    return customer_for_token(token)


@customer_auth_bp.post('/register')
@limiter.limit("5 per 15 minutes", escalate=True, scope='customer-register-ip')
@limiter.limit(
    '5 per day',
    key_func=phone_identity_key,
    escalate=True,
    scope='customer-register-phone',
)
@limiter.limit(
    '5 per day',
    key_func=email_identity_key,
    escalate=True,
    scope='customer-register-email',
)
def register_customer():
    payload = request.get_json(silent=True) or {}
    full_name = str(payload.get('full_name') or payload.get('name') or '').strip()[:200]
    phone = normalize_kenyan_phone(payload.get('phone') or '')
    email = str(payload.get('email') or '').strip().lower()[:200]
    pin = (payload.get('pin') or '').strip()
    confirm_pin = (payload.get('confirm_pin') or '').strip()
    turnstile_ok, turnstile_message = turnstile_required(payload)
    if not turnstile_ok:
        log_security_event('customer_registration_turnstile_failed', phone, False, details=turnstile_message)
        db.session.commit()
        return jsonify({'error': turnstile_message}), 403

    if not all([full_name, phone, pin]):
        return jsonify({'error': 'full_name, phone, and pin are required'}), 400
    if not phone:
        return jsonify({'error': 'Enter a valid Kenyan mobile number.'}), 400
    if email and not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+', email):
        return jsonify({'error': 'Enter a valid email address.'}), 400
    if email:
        existing_email = Customer.query.filter(db.func.lower(Customer.email) == email).first()
        if existing_email:
            return jsonify({'error': 'An account with this email already exists'}), 409

    if not validate_pin(pin):
        return jsonify({'error': 'PIN must be exactly 4 digits'}), 400

    if pin != confirm_pin:
        return jsonify({'error': 'PIN and confirm PIN do not match'}), 400

    phone_variants = [phone, f'+{phone}', f'0{phone[3:]}' ]
    existing = Customer.query.filter(Customer.phone.in_(phone_variants)).first()
    if existing:
        if not existing.is_active:
            return jsonify({'error': 'This loyalty account is inactive.'}), 403
        if not existing.pin_hash:
            return jsonify({'error': 'This account needs PIN migration. Please contact support.'}), 409
        if not check_password_hash(existing.pin_hash, pin):
            return jsonify({'error': 'Invalid PIN for the existing account'}), 401
        token = issue_customer_token(existing)
        existing.updated_at = datetime.utcnow()
        record_customer_activity(
            existing,
            'login',
            event_key=f'login:{existing.id}:{token}',
        )
        db.session.commit()
        loyalty_account = LoyaltyAccount.query.filter_by(customer_id=existing.id).first()
        if loyalty_account is None:
            loyalty_account = LoyaltyAccount(
                customer_id=existing.id,
                customer_name=existing.full_name,
                phone=existing.phone,
                available_points=0,
                total_earned=0,
                total_redeemed=0,
            )
            db.session.add(loyalty_account)
            db.session.commit()
        return jsonify({
            'message': 'Existing account login successful',
            'token': token,
            'customer': existing.to_dict(),
            'loyalty': loyalty_account.to_dict(),
            'existing': True,
        }), 200

    session_hash = _session_hash(payload.get('session_id'))
    if session_hash is None or payload.get('privacy_accepted') is not True:
        return jsonify({'error': 'Accept the Privacy Policy before creating an account.'}), 400
    terms_accepted = LegalAcceptance.query.filter_by(
        session_hash=session_hash,
        consent_type='terms',
        policy_version=TERMS_VERSION,
    ).first()
    if terms_accepted is None:
        return jsonify({'error': 'Accept the current Terms and Conditions before creating an account.'}), 428

    pin_hash = hash_pin(pin)
    try:
        customer = Customer(
            full_name=full_name,
            phone=phone,
            email=email or None,
            pin_hash=pin_hash,
        )
        db.session.add(customer)
        db.session.flush()
        token = issue_customer_token(customer)
        db.session.add(LegalAcceptance(
            session_hash=session_hash,
            customer_id=customer.id,
            consent_type='privacy_account',
            policy_version=PRIVACY_VERSION,
        ))

        loyalty_account = LoyaltyAccount.query.filter_by(customer_id=customer.id).first()
        if loyalty_account is None:
            loyalty_account = LoyaltyAccount(
                customer_id=customer.id,
                customer_name=full_name,
                phone=phone,
                available_points=0,
                total_earned=0,
                total_redeemed=0,
            )
            db.session.add(loyalty_account)
        record_customer_activity(
            customer,
            'registration',
            event_key=f'registration:{customer.id}',
        )
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify({'error': 'An account with this phone number already exists'}), 409
    except Exception:
        db.session.rollback()
        return jsonify({'error': 'Unable to create the rewards account. Please try again.'}), 500

    return jsonify({
        'message': 'Registration successful',
        'token': token,
        'customer': customer.to_dict(),
        'loyalty': loyalty_account.to_dict(),
    }), 201


@customer_auth_bp.post('/login')
@limiter.limit("10 per minute")
@limiter.limit(
    '5 per 15 minutes',
    key_func=phone_identity_key,
    escalate=True,
    scope='customer-login-phone',
)
def login_customer():
    payload = request.get_json(silent=True) or {}
    phone = normalize_kenyan_phone(payload.get('phone') or '')
    pin = (payload.get('pin') or '').strip()

    if not all([phone, pin]):
        return jsonify({'error': 'phone and pin are required'}), 400
    if not phone:
        return jsonify({'error': 'Enter a valid Kenyan mobile number.'}), 400

    if not validate_pin(pin):
        return jsonify({'error': 'PIN must be exactly 4 digits'}), 400

    phone_variants = [
        phone,
        f'+{phone}',
        f'0{phone[3:]}',
    ]
    customer = Customer.query.filter(Customer.phone.in_(phone_variants)).first()
    if not customer or not customer.is_active:
        return jsonify({'error': 'Invalid credentials'}), 401

    if not customer.pin_hash or not verify_pin(customer.pin_hash, pin):
        log_security_event('login_failed', customer.phone, False, customer_id=customer.id, details='Invalid customer PIN')
        return jsonify({'error': 'Invalid credentials'}), 401

    token = issue_customer_token(customer)
    customer.updated_at = datetime.utcnow()
    record_customer_activity(
        customer,
        'login',
        event_key=f'login:{customer.id}:{token}',
    )
    db.session.commit()

    loyalty_account = LoyaltyAccount.query.filter_by(customer_id=customer.id).first()
    return jsonify({
        'message': 'Login successful',
        'token': token,
        'customer': customer.to_dict(),
        'loyalty': loyalty_account.to_dict() if loyalty_account else None,
    }), 200


@customer_auth_bp.post('/checkout/start')
@limiter.limit('30 per minute', scope='checkout-start-ip')
@limiter.limit(
    '20 per minute',
    key_func=token_or_phone_identity_key,
    scope='checkout-start-customer',
)
def start_checkout_visit():
    auth_header = request.headers.get('Authorization', '')
    if not auth_header.startswith('Bearer '):
        return jsonify({'error': 'Unauthorized'}), 401
    token = auth_header.split(' ', 1)[1].strip()
    customer = get_customer_from_token(token)
    if customer is None:
        return jsonify({'error': 'Unauthorized'}), 401

    payload = request.get_json(silent=True) or {}
    session_id = str(payload.get('session_id') or '').strip()[:120]
    event_key = f"checkout-start:{customer.id}:{session_id}" if session_id else f"checkout-start:{customer.id}:{uuid4().hex}"
    record_customer_activity(
        customer,
        'checkout_start',
        event_key=event_key,
        session_id=session_id or None,
    )
    db.session.commit()
    return jsonify({'tracked': True}), 201


@customer_auth_bp.post('/change-pin')
def change_pin():
    auth_header = request.headers.get('Authorization', '')
    if not auth_header.startswith('Bearer '):
        return jsonify({'error': 'Unauthorized'}), 401
    token = auth_header.split(' ', 1)[1].strip()

    payload = request.get_json(silent=True) or {}
    current_pin = (payload.get('current_pin') or '').strip()
    new_pin = (payload.get('new_pin') or '').strip()
    confirm_pin = (payload.get('confirm_pin') or '').strip()

    if not all([current_pin, new_pin, confirm_pin]):
        return jsonify({'error': 'current_pin, new_pin, and confirm_pin are required'}), 400

    if not validate_pin(new_pin):
        return jsonify({'error': 'New PIN must be exactly 4 digits'}), 400

    if new_pin != confirm_pin:
        return jsonify({'error': 'New PIN and confirm PIN do not match'}), 400

    customer = get_customer_from_token(token)
    if not customer:
        return jsonify({'error': 'Unauthorized'}), 401

    if not check_password_hash(customer.pin_hash, current_pin):
        return jsonify({'error': 'Current PIN is incorrect'}), 400

    customer.pin_hash = hash_pin(new_pin)
    customer.updated_at = datetime.utcnow()
    db.session.commit()
    return jsonify({'message': 'PIN changed successfully'}), 200


@customer_auth_bp.get('/me')
def get_customer():
    auth_header = request.headers.get('Authorization', '')
    if not auth_header.startswith('Bearer '):
        return jsonify({'error': 'Unauthorized'}), 401
    token = auth_header.split(' ', 1)[1].strip()

    customer = get_customer_from_token(token)
    if not customer:
        return jsonify({'error': 'Unauthorized'}), 401

    loyalty_account = LoyaltyAccount.query.filter_by(customer_id=customer.id).first()
    return jsonify({
        'customer': customer.to_dict(),
        'loyalty': loyalty_account.to_dict() if loyalty_account else None,
    }), 200


@customer_auth_bp.get('/orders')
def get_customer_orders():
    auth_header = request.headers.get('Authorization', '')
    if not auth_header.startswith('Bearer '):
        return jsonify({'error': 'Unauthorized'}), 401
    token = auth_header.split(' ', 1)[1].strip()
    customer = get_customer_from_token(token)
    if customer is None or not customer.is_active:
        return jsonify({'error': 'Unauthorized'}), 401

    phone = normalize_kenyan_phone(customer.phone)
    phone_variants = [phone, f'+{phone}', f'0{phone[3:]}'] if phone else []
    orders = Order.query.filter(
        Order.customer_phone.in_(phone_variants),
    ).options(
        joinedload(Order.items),
    ).order_by(Order.created_at.desc()).limit(50).all() if phone_variants else []

    return jsonify({'orders': [{
        'id': order.id,
        'order_number': order.order_number,
        'tracking_number': order.tracking_number or order.order_number,
        'created_at': order.created_at.isoformat() if order.created_at else None,
        'order_status': order.order_status,
        'payment_status': order.payment_status,
        'total': float(order.total or 0),
        'items': [{
            'product_name': item.product_name,
            'quantity': int(item.quantity),
            'unit_price': float(item.unit_price or 0),
            'total_price': float(item.total_price or 0),
        } for item in order.items],
    } for order in orders]}), 200


@customer_auth_bp.post('/email-verification/request')
@limiter.limit('3 per hour')
@limiter.limit(
    '3 per hour',
    key_func=phone_identity_key,
    escalate=True,
    scope='email-verification-request-phone',
)
def request_customer_email_verification():
    payload = request.get_json(silent=True) or {}
    phone = normalize_kenyan_phone(payload.get('phone') or '')
    turnstile_ok, turnstile_message = turnstile_required(payload, 'email_verification')
    if not turnstile_ok:
        log_security_event('customer_email_verification_turnstile_failed', phone, False, details=turnstile_message)
        db.session.commit()
        return jsonify({'error': turnstile_message}), 403
    if not phone:
        return jsonify({'error': 'Enter a valid Kenyan mobile number.'}), 400

    customer = find_customer_by_phone(phone)
    generic_message = 'If an account is associated with this number, an email verification code has been prepared.'
    if customer is None or not customer.is_active or not (customer.email or '').strip():
        log_security_event('customer_email_verification_requested', phone, False, details='No active account with a registered email')
        db.session.commit()
        return jsonify({'message': generic_message}), 202

    code = generate_reset_code()
    now = datetime.utcnow()
    verification = CustomerEmailVerification(
        customer_id=customer.id,
        email=customer.email.strip().lower(),
        code_hash=hash_reset_code(code),
        status='issuing',
        expires_at=now + timedelta(minutes=EMAIL_VERIFICATION_TTL_MINUTES),
    )
    db.session.add(verification)
    db.session.commit()

    try:
        email_result = get_resend_service().send_customer_email_verification(
            customer_email=customer.email.strip(),
            customer_name=customer.full_name,
            verification_code=code,
            expires_at=verification.expires_at,
        )
    except ResendEmailError:
        verification.status = 'rejected'
        verification.failure_reason = 'Verification email was not accepted by the email provider.'
        log_security_event(
            'customer_email_verification_email_failed',
            customer.phone,
            False,
            customer_id=customer.id,
            details=f'Request {verification.id}; provider did not accept the message',
        )
        db.session.commit()
        return jsonify({'message': generic_message}), 202

    verification.status = 'pending'
    verification.email_provider_id = str(email_result.get('id') or '')[:120] or None
    for previous in CustomerEmailVerification.query.filter_by(customer_id=customer.id, status='pending').all():
        if previous.id != verification.id:
            previous.status = 'rejected'
            previous.failure_reason = 'Superseded by a newly accepted verification email'
    log_security_event(
        'customer_email_verification_email_accepted',
        customer.phone,
        True,
        customer_id=customer.id,
        details=f'Request {verification.id}; Resend accepted the message',
    )
    db.session.commit()
    return jsonify({'message': generic_message}), 202


@customer_auth_bp.post('/email-verification/confirm')
@limiter.limit('5 per 15 minutes')
@limiter.limit(
    '5 per 15 minutes',
    key_func=phone_identity_key,
    escalate=True,
    scope='email-verification-confirm-phone',
)
def confirm_customer_email_verification():
    payload = request.get_json(silent=True) or {}
    phone = normalize_kenyan_phone(payload.get('phone') or '')
    turnstile_ok, turnstile_message = turnstile_required(payload, 'email_verification_confirm')
    if not turnstile_ok:
        log_security_event('customer_email_verification_turnstile_failed', phone, False, details=turnstile_message)
        db.session.commit()
        return jsonify({'error': turnstile_message}), 403

    code = str(payload.get('code') or '').strip()
    if not phone or not re.fullmatch(r'\d{6}', code):
        return jsonify({'error': 'Enter your mobile number and six-digit verification code.'}), 400
    customer = find_customer_by_phone(phone)
    if customer is None or not customer.is_active:
        return jsonify({'error': 'The verification code is invalid or expired.'}), 400

    verification = CustomerEmailVerification.query.filter_by(
        customer_id=customer.id,
        status='pending',
    ).order_by(CustomerEmailVerification.id.desc()).with_for_update().first()
    if verification is None:
        return jsonify({'error': 'The verification code is invalid or expired.'}), 400
    if verification.expires_at <= datetime.utcnow():
        verification.status = 'expired'
        log_security_event('customer_email_verification_expired', customer.phone, False, customer_id=customer.id, details=f'Request {verification.id}')
        db.session.commit()
        return jsonify({'error': 'The verification code is invalid or expired.'}), 400
    if verification.attempts >= min(verification.max_attempts, EMAIL_VERIFICATION_MAX_ATTEMPTS):
        verification.status = 'rejected'
        verification.failure_reason = 'Too many incorrect verification attempts'
        log_security_event('customer_email_verification_locked', customer.phone, False, customer_id=customer.id, details=f'Request {verification.id}')
        db.session.commit()
        return jsonify({'error': 'Too many incorrect verification attempts. Request a new code.'}), 429
    if (customer.email or '').strip().lower() != verification.email:
        verification.status = 'rejected'
        verification.failure_reason = 'Customer email changed before verification'
        log_security_event('customer_email_verification_failed', customer.phone, False, customer_id=customer.id, details=f'Request {verification.id}; registered email changed')
        db.session.commit()
        return jsonify({'error': 'The registered email changed. Request a new verification code.'}), 400
    if not verify_reset_code(verification.code_hash, code):
        verification.attempts += 1
        if verification.attempts >= min(verification.max_attempts, EMAIL_VERIFICATION_MAX_ATTEMPTS):
            verification.status = 'rejected'
            verification.failure_reason = 'Too many incorrect verification attempts'
        log_security_event(
            'customer_email_verification_failed',
            customer.phone,
            False,
            customer_id=customer.id,
            details=f'Request {verification.id}; attempt {verification.attempts}',
        )
        db.session.commit()
        return jsonify({'error': 'The verification code is invalid or expired.'}), 400

    now = datetime.utcnow()
    verification.status = 'verified'
    verification.verified_at = now
    customer.email_verified_at = now
    customer.updated_at = now
    log_security_event(
        'customer_email_verified',
        customer.phone,
        True,
        customer_id=customer.id,
        details=f'Request {verification.id}',
    )
    db.session.commit()
    return jsonify({'message': 'Your registered email address is verified.'}), 200


@customer_auth_bp.post('/pin-reset/request')
@limiter.limit("3 per hour")
@limiter.limit(
    '3 per hour',
    key_func=phone_identity_key,
    escalate=True,
    scope='pin-reset-request-phone',
)
def request_pin_reset():
    payload = request.get_json(silent=True) or {}
    phone = normalize_kenyan_phone(payload.get('phone') or '')
    turnstile_ok, turnstile_message = turnstile_required(payload, 'pin_reset')
    if not turnstile_ok:
        log_security_event('pin_reset_turnstile_failed', phone, False, details=turnstile_message)
        db.session.commit()
        return jsonify({'error': turnstile_message}), 403
    if not phone:
        return jsonify({'error': 'Enter a valid Kenyan mobile number.'}), 400

    customer = find_customer_by_phone(phone)
    if customer is None or not customer.is_active:
        # Do not reveal whether the mobile number is registered.
        log_security_event('pin_reset_requested', phone, False, details='No active customer account')
        return jsonify({'message': 'If an account is associated with this number, reset instructions have been prepared.'}), 202

    if not customer.email_verified_at or not (customer.email or '').strip():
        log_security_event('pin_reset_email_unverified', phone, False, customer_id=customer.id, details='Recovery email is missing or has not been verified')
        db.session.commit()
        return jsonify({'message': 'If an account is associated with this number, reset instructions have been prepared.'}), 202

    code = generate_reset_code()
    now = datetime.utcnow()
    reset = PinResetRequest(
        customer_id=customer.id,
        phone=normalize_phone(customer.phone),
        temporary_code_hash=hash_reset_code(code),
        status='issuing',
        email_status='pending',
        expires_at=now + timedelta(minutes=RESET_CODE_TTL_MINUTES),
    )
    db.session.add(reset)
    db.session.commit()

    try:
        email_result = get_resend_service().send_customer_pin_recovery(
            customer_email=customer.email.strip(),
            customer_name=customer.full_name,
            recovery_code=code,
            expires_at=reset.expires_at,
        )
    except ResendEmailError:
        reset.status = 'rejected'
        reset.email_status = 'failed'
        reset.failure_reason = 'Recovery email was not accepted by the email provider.'
        reset.rejection_reason = 'Recovery email failed'
        reset.rejected_at = datetime.utcnow()
        log_security_event('pin_reset_email_failed', phone, False, customer_id=customer.id, details=f'Request {reset.id}; provider did not accept the message')
        db.session.commit()
        return jsonify({'message': 'If an account is associated with this number, reset instructions have been prepared.'}), 202

    reset.email_status = 'accepted'
    reset.email_provider_id = str(email_result.get('id') or '')[:120] or None
    reset.status = 'pending'
    for previous in PinResetRequest.query.filter_by(customer_id=customer.id, status='pending').all():
        if previous.id != reset.id:
            previous.status = 'rejected'
            previous.rejected_at = datetime.utcnow()
            previous.rejection_reason = 'Superseded by a newly accepted recovery email'
    log_security_event('pin_reset_email_accepted', phone, True, customer_id=customer.id, details=f'Request {reset.id}; Resend accepted the message')
    db.session.commit()
    return jsonify({'message': 'If an account is associated with this number, reset instructions have been prepared.'}), 202


@customer_auth_bp.post('/pin-reset/confirm')
@limiter.limit("5 per 15 minutes")
@limiter.limit(
    '5 per 15 minutes',
    key_func=phone_identity_key,
    escalate=True,
    scope='pin-reset-confirm-phone',
)
def confirm_pin_reset():
    payload = request.get_json(silent=True) or {}
    turnstile_ok, turnstile_message = turnstile_required(payload, 'pin_reset_confirm')
    if not turnstile_ok:
        log_security_event('pin_reset_turnstile_failed', '', False, details=turnstile_message)
        db.session.commit()
        return jsonify({'error': turnstile_message}), 403
    request_id = payload.get('request_id')
    if request_id:
        try:
            reset = PinResetRequest.query.filter_by(id=int(request_id)).with_for_update().first()
        except (TypeError, ValueError):
            return jsonify({'error': 'A valid reset request is required.'}), 400
    else:
        phone = normalize_kenyan_phone(payload.get('phone') or '')
        customer_for_reset = find_customer_by_phone(phone) if phone else None
        reset = PinResetRequest.query.filter_by(
            customer_id=customer_for_reset.id,
            status='pending',
        ).order_by(PinResetRequest.id.desc()).with_for_update().first() if customer_for_reset else None
    if reset is None:
        return jsonify({'error': 'A valid reset request is required.'}), 400
    code = (payload.get('code') or '').strip()
    new_pin = (payload.get('new_pin') or '').strip()

    if not code or not new_pin:
        return jsonify({'error': 'The reset code and a new PIN are required.'}), 400
    if not re.fullmatch(r'\d{4}', new_pin):
        return jsonify({'error': 'New PIN must be exactly 4 digits.'}), 400

    customer = reset.customer
    if customer is None or not customer.is_active:
        return jsonify({'error': 'This reset request is invalid.'}), 404
    if reset.email_status != 'accepted' or not customer.email_verified_at:
        log_security_event(
            'pin_reset_confirm_failed',
            customer.phone,
            False,
            customer_id=customer.id,
            details=f'Request {reset.id}; recovery email is not verified and accepted',
        )
        db.session.commit()
        return jsonify({'error': 'This reset request is no longer valid. Request a new code.'}), 400

    if reset.status != 'pending':
        return jsonify({'error': 'This reset request is no longer active.'}), 400
    if reset.expires_at is None or reset.expires_at < datetime.utcnow():
        reset.status = 'expired'
        log_security_event('pin_reset_expired', customer.phone, False, customer_id=customer.id, details=f'Request {reset.id}')
        db.session.commit()
        return jsonify({'error': 'This reset request has expired. Please request a new code.'}), 400

    if reset.attempts >= reset.max_attempts:
        reset.status = 'rejected'
        reset.failure_reason = 'Too many incorrect reset attempts'
        log_security_event('pin_reset_locked', customer.phone, False, customer_id=customer.id, details=f'Request {reset.id}')
        db.session.commit()
        return jsonify({'error': 'Too many incorrect reset attempts. Please contact support.'}), 429

    if not verify_reset_code(reset.temporary_code_hash, code):
        reset.attempts += 1
        if reset.attempts >= reset.max_attempts:
            reset.status = 'rejected'
            reset.failure_reason = 'Too many incorrect reset attempts'
        log_security_event('pin_reset_confirm_failed', customer.phone, False, customer_id=customer.id, details=f'Request {reset.id}; attempt {reset.attempts}')
        db.session.commit()
        return jsonify({'error': 'The reset code is incorrect.'}), 401

    if customer.pin_hash and verify_pin(customer.pin_hash, new_pin):
        return jsonify({'error': 'The new PIN must be different from the current PIN.'}), 400

    customer.pin_hash = hash_pin(new_pin)
    customer.updated_at = datetime.utcnow()
    revoke_all_customer_tokens(customer)
    reset.status = 'completed'
    reset.completed_at = datetime.utcnow()
    log_security_event('pin_reset_completed', customer.phone, True, customer_id=customer.id, details=f'Request {reset.id}')
    db.session.commit()
    return jsonify({'message': 'Your PIN has been reset successfully.'}), 200


@customer_auth_bp.post('/logout')
def logout_customer():
    auth_header = request.headers.get('Authorization', '')
    if not auth_header.startswith('Bearer '):
        return jsonify({'error': 'Unauthorized'}), 401
    token = auth_header.split(' ', 1)[1].strip()

    customer = get_customer_from_token(token)
    if customer:
        revoke_customer_token(customer, token)
        db.session.commit()

    return jsonify({'message': 'Logged out successfully'}), 200