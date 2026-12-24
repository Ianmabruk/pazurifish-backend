import os
import secrets
from datetime import datetime, timedelta

from flask import Blueprint, current_app, jsonify, request
from werkzeug.security import check_password_hash, generate_password_hash

from app.extensions import db
from app.extensions import limiter
from app.models import AdminUser, AdminToken
from app.rate_limiting import email_identity_key

auth_bp = Blueprint('auth', __name__, url_prefix='/api/auth')

DEFAULT_ADMIN_EMAILS = {
    'ien@gmail.com',
    'dickson@gmail.com',
    'noah@gmail.com',
}


def get_allowed_admin_emails():
    configured = os.getenv('ADMIN_ALLOWED_EMAILS', '')
    emails = {item.strip().lower() for item in configured.split(',') if item.strip()}
    # Also include INITIAL_ADMIN_EMAIL if set
    initial_email = os.getenv('INITIAL_ADMIN_EMAIL', '').strip().lower()
    if initial_email:
        emails.add(initial_email)
    return emails or DEFAULT_ADMIN_EMAILS


def normalize_admin_email(email):
    return str(email or '').strip().lower()


def get_authenticated_admin():
    header = request.headers.get('Authorization', '')
    if not header.startswith('Bearer '):
        current_app.logger.warning(
            'admin_authentication_failed path=%s reason=missing_bearer_token',
            request.path,
        )
        return None
    token = header.split(' ', 1)[1].strip()
    admin_token = AdminToken.query.filter_by(token=token).first()
    if not admin_token or not admin_token.is_valid():
        current_app.logger.warning(
            'admin_authentication_failed path=%s reason=invalid_or_expired_token',
            request.path,
        )
        return None
    email = normalize_admin_email(admin_token.email)
    if email not in get_allowed_admin_emails():
        current_app.logger.warning(
            'admin_authentication_failed path=%s reason=admin_not_allowed',
            request.path,
        )
        return None
    # Update last used timestamp
    admin_token.last_used_at = datetime.utcnow()
    db.session.commit()
    user = AdminUser.query.filter_by(email=email).first()
    if user is None:
        current_app.logger.warning(
            'admin_authentication_failed path=%s reason=admin_account_not_found',
            request.path,
        )
    return user


def cleanup_expired_tokens():
    """Remove expired and revoked tokens from the database."""
    try:
        AdminToken.query.filter(
            (AdminToken.expires_at < datetime.utcnow()) | (AdminToken.revoked == True)
        ).delete()
        db.session.commit()
    except Exception:
        db.session.rollback()


@auth_bp.post('/register')
@limiter.limit(
    '3 per hour',
    key_func=email_identity_key,
    escalate=True,
    scope='admin-register-email',
)
def register_user():
    payload = request.get_json(silent=True) or {}
    name = payload.get('full_name') or payload.get('name')
    email = normalize_admin_email(payload.get('email'))
    password = payload.get('password')

    if not all([name, email, password]):
        return jsonify({'error': 'full_name, email and password are required'}), 400
    if email not in get_allowed_admin_emails():
        return jsonify({'error': 'This email is not authorized for administrator access.'}), 403
    if len(password) < 8:
        return jsonify({'error': 'Password must contain at least 8 characters.'}), 400

    if AdminUser.query.filter_by(email=email).first():
        return jsonify({'error': 'An admin account with that email already exists.'}), 409

    db.session.add(AdminUser(
        email=email,
        full_name=name,
        role='administrator',
        password_hash=generate_password_hash(password),
    ))
    db.session.commit()
    return jsonify({'message': 'User registered successfully.'}), 201


@auth_bp.post('/login')
@limiter.limit(
    '5 per 15 minutes',
    key_func=email_identity_key,
    escalate=True,
    scope='admin-login-email',
)
def login_user():
    try:
        payload = request.get_json(silent=True) or {}
        email = normalize_admin_email(payload.get('email'))
        password = payload.get('password') or ''

        if not all([email, password]):
            return jsonify({'error': 'email and password are required'}), 400
        if email not in get_allowed_admin_emails():
            return jsonify({'error': 'This email is not authorized for administrator access.'}), 403

        admin_password = os.getenv('ADMIN_PASSWORD', '')
        user = AdminUser.query.filter_by(email=email).first()

        if user is None:
            # Allow first-time login with the shared admin password, provisioning securely.
            if admin_password and secrets.compare_digest(password, admin_password):
                user = AdminUser(
                    email=email,
                    full_name='Pazuri Administrator',
                    role='administrator',
                    password_hash=generate_password_hash(password),
                )
                db.session.add(user)
                db.session.commit()
            else:
                return jsonify({'error': 'Invalid credentials'}), 401
        elif not check_password_hash(user.password_hash, password):
            # Allow rotation: if password matches env var, update hash.
            if admin_password and secrets.compare_digest(password, admin_password):
                user.password_hash = generate_password_hash(password)
                db.session.commit()
            else:
                return jsonify({'error': 'Invalid credentials'}), 401

        token = secrets.token_urlsafe(32)
        expires_at = datetime.utcnow() + timedelta(hours=8)
        admin_token = AdminToken(token=token, email=email, expires_at=expires_at)
        db.session.add(admin_token)
        db.session.commit()
        return jsonify({'message': 'Login successful.', 'token': token, 'user': user.to_dict()}), 200
    except Exception as e:
        db.session.rollback()
        import logging
        logging.exception('Administrator login failed')
        return jsonify({'error': 'Authentication service temporarily unavailable'}), 500


@auth_bp.post('/provision-admin')
def provision_admin():
    provision_token = os.getenv('ADMIN_PROVISION_TOKEN', '')
    supplied_token = str(request.headers.get('X-Admin-Provision-Token') or '').strip()
    if not provision_token or supplied_token != provision_token:
        return jsonify({'error': 'Administrator provisioning is not authorized.'}), 403

    payload = request.get_json(silent=True) or {}
    email = normalize_admin_email(payload.get('email'))
    password = payload.get('password') or ''
    full_name = str(payload.get('full_name') or 'Pazuri Administrator').strip()
    if email not in get_allowed_admin_emails():
        return jsonify({'error': 'This email is not authorized for administrator access.'}), 403
    if len(password) < 8:
        return jsonify({'error': 'Password must contain at least 8 characters.'}), 400

    user = AdminUser.query.filter_by(email=email).first()
    if user:
        user.full_name = full_name
        user.password_hash = generate_password_hash(password)
    else:
        db.session.add(AdminUser(
            email=email,
            full_name=full_name,
            role='administrator',
            password_hash=generate_password_hash(password),
        ))
    db.session.commit()
    return jsonify({'message': 'Administrator account provisioned securely.'}), 201


@auth_bp.post('/logout')
def logout_user():
    header = request.headers.get('Authorization', '')
    if header.startswith('Bearer '):
        token = header.split(' ', 1)[1].strip()
        admin_token = AdminToken.query.filter_by(token=token).first()
        if admin_token:
            admin_token.revoked = True
            db.session.commit()
    return jsonify({'message': 'Logged out successfully.'}), 200


@auth_bp.get('/me')
def me():
    user = get_authenticated_admin()
    if user is None:
        return jsonify({'error': 'Unauthorized'}), 401
    return jsonify({'user': user.to_dict()})


@auth_bp.post('/password')
def change_password():
    user = get_authenticated_admin()
    if user is None:
        return jsonify({'error': 'Unauthorized'}), 401
    payload = request.get_json(silent=True) or {}
    current_password = payload.get('current_password', '')
    new_password = payload.get('new_password', '')
    if not check_password_hash(user.password_hash, current_password):
        return jsonify({'error': 'Current password is incorrect.'}), 400
    if len(new_password) < 8:
        return jsonify({'error': 'New password must be at least 8 characters.'}), 400
    user.password_hash = generate_password_hash(new_password)
    db.session.commit()
    return jsonify({'message': 'Password changed successfully.'})
