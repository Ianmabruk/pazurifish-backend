from datetime import datetime, timedelta

from flask import Blueprint, current_app, jsonify, request

from app.email_service import ResendEmailError, get_resend_service
from app.extensions import db, limiter
from app.models import AdminUser, Customer, LoyaltyAccount, PinResetRequest, SecurityEvent, WalletAccount
from app.pin_security import (
    RESET_CODE_TTL_MINUTES,
    find_customer_by_phone,
    generate_reset_code,
    hash_reset_code,
    log_security_event,
    normalize_phone,
    rate_limit_reset_request,
)
from app.routes.auth import get_authenticated_admin

security_bp = Blueprint('security', __name__, url_prefix='/api/admin/security')


def _require_admin():
    return get_authenticated_admin()


def _pending_request_for(customer_id: int):
    return PinResetRequest.query.filter(
        PinResetRequest.customer_id == customer_id,
        PinResetRequest.status == 'pending',
    ).order_by(PinResetRequest.id.desc()).first()


@security_bp.get('/reset-requests')
def list_reset_requests():
    admin = _require_admin()
    if admin is None:
        return jsonify({'error': 'Unauthorized'}), 401

    status = (request.args.get('status') or '').strip()
    limit = min(max(int(request.args.get('limit', 50)), 1), 200)
    query = PinResetRequest.query
    if status:
        query = query.filter(PinResetRequest.status == status)
    requests = query.order_by(PinResetRequest.created_at.desc()).limit(limit).all()
    rows = []
    for reset in requests:
        row = reset.to_dict()
        customer = reset.customer
        row['customer_name'] = customer.full_name if customer else ''
        row['customer_email'] = customer.email if customer else ''
        row['approved_by_name'] = reset.approver.full_name if reset.approver else ''
        row['rejected_by_name'] = reset.rejecter.full_name if reset.rejecter else ''
        rows.append(row)
    return jsonify({'reset_requests': rows, 'total': len(rows)})


@security_bp.post('/reset-requests')
@limiter.limit('3 per hour')
def create_reset_request():
    admin = _require_admin()
    if admin is None:
        return jsonify({'error': 'Unauthorized'}), 401

    payload = request.get_json(silent=True) or {}
    phone = normalize_phone(payload.get('phone') or '')
    if not phone:
        return jsonify({'error': 'Enter a valid Kenyan mobile number.'}), 400
    customer = find_customer_by_phone(phone) if phone else None
    if customer is None or not customer.is_active:
        return jsonify({'error': 'No active customer account found for that mobile number.'}), 404
    if not (customer.email or '').strip():
        return jsonify({'error': 'A registered customer email address is required to send a recovery code.'}), 422
    if not customer.email_verified_at:
        return jsonify({'error': 'The customer must verify their registered email before a recovery code can be sent.'}), 422

    allowed, message = rate_limit_reset_request(customer.phone)
    if not allowed:
        log_security_event('pin_reset_rate_limited', customer.phone, False, customer_id=customer.id, admin_id=admin.id, details=message)
        db.session.commit()
        return jsonify({'error': message}), 429

    code = generate_reset_code()
    now = datetime.utcnow()
    reset = PinResetRequest(
        customer_id=customer.id,
        phone=normalize_phone(customer.phone),
        temporary_code_hash=hash_reset_code(code),
        status='issuing',
        email_status='pending',
        expires_at=now + timedelta(minutes=RESET_CODE_TTL_MINUTES),
        approved_by=admin.id,
        approved_at=now,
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
        reset.rejected_by = admin.id
        reset.rejected_at = datetime.utcnow()
        reset.rejection_reason = 'Recovery email failed'
        log_security_event(
            'pin_reset_email_failed',
            customer.phone,
            False,
            customer_id=customer.id,
            admin_id=admin.id,
            details=f'Request {reset.id}; provider did not accept the email',
        )
        db.session.commit()
        return jsonify({
            'error': 'The recovery email could not be accepted. Any existing active recovery code remains unchanged.',
            'reset_request': reset.to_dict(),
        }), 502

    reset.email_status = 'accepted'
    reset.email_provider_id = str(email_result.get('id') or '')[:120] or None
    reset.status = 'pending'
    for previous in PinResetRequest.query.filter_by(customer_id=customer.id, status='pending').all():
        if previous.id != reset.id:
            previous.status = 'rejected'
            previous.rejected_by = admin.id
            previous.rejected_at = datetime.utcnow()
            previous.rejection_reason = 'Superseded by a newly accepted recovery email'
    log_security_event(
        'pin_reset_email_accepted',
        customer.phone,
        True,
        customer_id=customer.id,
        admin_id=admin.id,
        details=f'Request {reset.id}; Resend accepted the message',
    )
    db.session.commit()
    return jsonify({
        'reset_request': reset.to_dict(),
        'expires_at': reset.expires_at.isoformat() if reset.expires_at else None,
        'delivery_status': 'accepted',
        'recipient_email': f"{customer.email.strip()[:1]}***@{customer.email.strip().split('@')[-1]}",
        'message': 'Recovery code generated and accepted by the email provider for the customer’s registered email address.',
    }), 201


@security_bp.get('/reset-requests/<int:reset_id>')
def get_reset_request(reset_id):
    admin = _require_admin()
    if admin is None:
        return jsonify({'error': 'Unauthorized'}), 401
    reset = PinResetRequest.query.get_or_404(reset_id)
    row = reset.to_dict()
    row['customer_name'] = reset.customer.full_name if reset.customer else ''
    row['customer_email'] = reset.customer.email if reset.customer else ''
    return jsonify({'reset_request': row})


@security_bp.post('/reset-requests/<int:reset_id>/approve')
def approve_reset_request(reset_id):
    admin = _require_admin()
    if admin is None:
        return jsonify({'error': 'Unauthorized'}), 401
    reset = PinResetRequest.query.get_or_404(reset_id)
    if reset.status not in {'pending', 'approved'}:
        return jsonify({'error': f'Reset request cannot be approved from status "{reset.status}".'}), 400
    if reset.expires_at and reset.expires_at < datetime.utcnow():
        return jsonify({'error': 'This reset request has expired.'}), 400
    reset.status = 'approved'
    reset.approved_by = admin.id
    reset.approved_at = datetime.utcnow()
    db.session.add(reset)
    log_security_event('pin_reset_approved', reset.phone, True, customer_id=reset.customer_id, admin_id=admin.id, details=f'Request {reset.id}')
    db.session.commit()
    return jsonify({'reset_request': reset.to_dict()})


@security_bp.post('/reset-requests/<int:reset_id>/reject')
def reject_reset_request(reset_id):
    admin = _require_admin()
    if admin is None:
        return jsonify({'error': 'Unauthorized'}), 401
    reset = PinResetRequest.query.get_or_404(reset_id)
    if reset.status in {'completed', 'rejected', 'expired'}:
        return jsonify({'error': f'Reset request cannot be rejected from status "{reset.status}".'}), 400
    payload = request.get_json(silent=True) or {}
    reset.status = 'rejected'
    reset.rejected_by = admin.id
    reset.rejected_at = datetime.utcnow()
    reset.rejection_reason = (payload.get('reason') or 'Rejected by administrator')[:200]
    db.session.add(reset)
    log_security_event('pin_reset_rejected', reset.phone, False, customer_id=reset.customer_id, admin_id=admin.id, details=f'Request {reset.id}')
    db.session.commit()
    return jsonify({'reset_request': reset.to_dict()})


@security_bp.get('/events')
def list_security_events():
    admin = _require_admin()
    if admin is None:
        return jsonify({'error': 'Unauthorized'}), 401
    limit = min(max(int(request.args.get('limit', 100)), 1), 500)
    event_type = (request.args.get('event_type') or '').strip()
    query = SecurityEvent.query
    if event_type:
        query = query.filter(SecurityEvent.event_type == event_type)
    events = query.order_by(SecurityEvent.created_at.desc()).limit(limit).all()
    return jsonify({'events': [event.to_dict() for event in events], 'total': len(events)})


@security_bp.get('/failed-attempts')
def list_failed_attempts():
    admin = _require_admin()
    if admin is None:
        return jsonify({'error': 'Unauthorized'}), 401
    since = datetime.utcnow() - timedelta(hours=24)
    events = SecurityEvent.query.filter(
        SecurityEvent.success.is_(False),
        SecurityEvent.created_at >= since,
    ).order_by(SecurityEvent.created_at.desc()).limit(500).all()
    counts = {}
    for event in events:
        key = f'{event.event_type} · {event.phone}'
        counts[key] = counts.get(key, 0) + 1
    repeated = [
        {'identifier': key, 'attempts': count}
        for key, count in sorted(counts.items(), key=lambda item: item[1], reverse=True)
        if count >= 3
    ]
    return jsonify({
        'events': [event.to_dict() for event in events],
        'repeated': repeated,
        'total': len(events),
    })


@security_bp.get('/customers')
def find_security_customer():
    admin = _require_admin()
    if admin is None:
        return jsonify({'error': 'Unauthorized'}), 401
    phone = normalize_phone(request.args.get('phone') or '')
    if not phone:
        return jsonify({'error': 'A mobile number is required.'}), 400
    customer = find_customer_by_phone(phone)
    if customer is None:
        return jsonify({'error': 'No customer found for that mobile number.'}), 404
    wallet = WalletAccount.query.filter_by(customer_id=customer.id).first()
    loyalty = LoyaltyAccount.query.filter_by(customer_id=customer.id).first()
    return jsonify({
        'customer': {
            'id': customer.id,
            'full_name': customer.full_name,
            'phone': customer.phone,
            'email': customer.email,
            'email_verified': customer.email_verified_at is not None,
            'is_active': bool(customer.is_active),
            'created_at': customer.created_at.isoformat() if customer.created_at else None,
        },
        'loyalty_account': loyalty.to_dict() if loyalty else None,
        'wallet': wallet.to_dict() if wallet else None,
    })


@security_bp.get('/admins')
def list_admins():
    admin = _require_admin()
    if admin is None:
        return jsonify({'error': 'Unauthorized'}), 401
    rows = AdminUser.query.order_by(AdminUser.id.asc()).all()
    return jsonify({'admins': [{'id': row.id, 'email': row.email, 'full_name': row.full_name, 'role': row.role} for row in rows]})