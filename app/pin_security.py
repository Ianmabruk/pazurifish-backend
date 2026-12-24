import secrets
from datetime import datetime, timedelta
from functools import wraps

from flask import request
from werkzeug.security import check_password_hash, generate_password_hash

from app.extensions import db
from app.models import Customer, SecurityEvent

RESET_CODE_TTL_MINUTES = 15
RESET_MAX_ATTEMPTS = 5
EMAIL_VERIFICATION_TTL_MINUTES = 15
EMAIL_VERIFICATION_MAX_ATTEMPTS = 5
RESET_REQUEST_WINDOW_MINUTES = 10
CONFIRM_WINDOW_MINUTES = 15


def hash_pin(pin: str) -> str:
    """Hash a short PIN with a strong salted KDF (scrypt by default in Werkzeug)."""
    return generate_password_hash(pin, method='scrypt')


def verify_pin(stored_hash: str | None, pin: str) -> bool:
    if not stored_hash:
        return False
    try:
        return check_password_hash(stored_hash, pin)
    except (ValueError, TypeError):
        return False


def generate_reset_code() -> str:
    """Generate a cryptographically secure, single-use temporary reset code."""
    return f'{secrets.randbelow(900000) + 100000:06d}'


def hash_reset_code(code: str) -> str:
    return generate_password_hash(code, method='scrypt')


def verify_reset_code(stored_hash: str | None, code: str) -> bool:
    if not stored_hash:
        return False
    try:
        return check_password_hash(stored_hash, code)
    except (ValueError, TypeError):
        return False


def normalize_phone(phone: str) -> str:
    digits = ''.join(char for char in str(phone or '') if char.isdigit())
    if digits.startswith('00254'):
        digits = digits[2:]
    if len(digits) == 9 and digits.startswith(('7', '1')):
        return f'0{digits}'
    if len(digits) == 10 and digits.startswith(('07', '01')):
        return digits
    if len(digits) == 12 and digits.startswith('254') and digits[3] in {'1', '7'}:
        return f'0{digits[3:]}'
    return ''


def phone_matches(customer_phone: str, input_phone: str) -> bool:
    return normalize_phone(customer_phone) == normalize_phone(input_phone)


def find_customer_by_phone(phone: str):
    normalized = normalize_phone(phone)
    if not normalized:
        return None
    country_number = f'254{normalized[1:]}'
    variants = {normalized, normalized[1:], country_number, f'+{country_number}'}
    matches = [
        customer
        for customer in Customer.query.filter(Customer.phone.in_(variants)).all()
        if normalize_phone(customer.phone) == normalized
    ]
    return matches[0] if len(matches) == 1 else None


def client_ip() -> str:
    return request.headers.get('X-Forwarded-For', '').split(',')[0].strip() or request.remote_addr or ''


def log_security_event(
    event_type: str,
    phone: str,
    success: bool,
    customer_id: int | None = None,
    admin_id: int | None = None,
    details: str = '',
) -> SecurityEvent:
    event = SecurityEvent(
        event_type=event_type,
        customer_id=customer_id,
        phone=normalize_phone(phone) or phone,
        admin_id=admin_id,
        success=bool(success),
        ip_address=client_ip(),
        user_agent=(request.headers.get('User-Agent') or '')[:500],
        details=details[:2000],
    )
    db.session.add(event)
    return event


def recent_reset_requests(phone: str, since: datetime):
    from app.models import PinResetRequest

    return PinResetRequest.query.filter(
        PinResetRequest.phone == normalize_phone(phone),
        PinResetRequest.created_at >= since,
    ).count()


def rate_limit_reset_request(phone: str) -> tuple[bool, str]:
    since = datetime.utcnow() - timedelta(minutes=RESET_REQUEST_WINDOW_MINUTES)
    if recent_reset_requests(phone, since) >= 3:
        return False, 'Too many reset requests. Please wait a few minutes and try again.'
    return True, ''


def recent_confirm_attempts(phone: str, since: datetime) -> int:
    return SecurityEvent.query.filter(
        SecurityEvent.event_type == 'pin_reset_confirm_failed',
        SecurityEvent.phone == normalize_phone(phone),
        SecurityEvent.created_at >= since,
    ).count()


def rate_limit_confirm(phone: str) -> tuple[bool, str]:
    since = datetime.utcnow() - timedelta(minutes=CONFIRM_WINDOW_MINUTES)
    if recent_confirm_attempts(phone, since) >= 10:
        return False, 'Too many incorrect reset attempts. Please wait a few minutes and try again.'
    return True, ''