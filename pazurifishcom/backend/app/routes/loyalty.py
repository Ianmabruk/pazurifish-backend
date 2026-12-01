from flask import Blueprint, jsonify, request
from sqlalchemy import func
from datetime import datetime

from app.extensions import db
from app.models import (
    LoyaltyAccount, LoyaltyTransaction, LoyaltySettings, LoyaltyConsent,
    Customer, Order, OrderItem, Product
)

loyalty_bp = Blueprint('loyalty', __name__, url_prefix='/api/loyalty')


def get_loyalty_settings():
    settings = LoyaltySettings.query.first()
    if not settings:
        settings = LoyaltySettings()
        db.session.add(settings)
        db.session.commit()
    return settings


def get_loyalty_terms():
    # Default terms - in production, this could be stored in database
    return {
        'version': '1.0',
        'title': 'Pazuri Rewards Programme Terms & Conditions',
        'intro': 'Welcome to the Pazuri Rewards Programme. By participating, you agree to these terms.',
        'sections': [
            {'title': 'Earning Points', 'content': 'Earn 1 point for every KSh 1 spent on eligible purchases. Points are awarded on the net amount after discounts.'},
            {'title': 'Point Value', 'content': 'Each point is worth KSh 100. Points can be redeemed for discounts on future orders.'},
            {'title': 'Redemption', 'content': 'Minimum redemption is 1 point. Maximum redemption is 100% of order value. Points are applied at checkout.'},
            {'title': 'Expiry', 'content': 'Points expire after 365 days of inactivity. You will be notified before points expire.'},
            {'title': 'Account Management', 'content': 'Your loyalty account is linked to your phone number. Keep your PIN secure. Contact support for account issues.'},
            {'title': 'Programme Changes', 'content': 'Pazuri Fish reserves the right to modify the programme terms with 30 days notice.'},
        ],
        'privacy_policy_url': '/privacy',
        'terms_conditions_url': '/terms',
        'decline_button': 'Decline',
        'accept_button': 'Accept',
    }


@loyalty_bp.get('/overview')
def loyalty_overview():
    total_accounts = LoyaltyAccount.query.filter_by(is_active=True).count()
    total_points_issued = db.session.query(func.coalesce(func.sum(LoyaltyAccount.total_earned), 0)).scalar() or 0
    total_points_redeemed = db.session.query(func.coalesce(func.sum(LoyaltyAccount.total_redeemed), 0)).scalar() or 0
    outstanding_points = db.session.query(func.coalesce(func.sum(LoyaltyAccount.available_points), 0)).scalar() or 0

    settings = get_loyalty_settings()
    return jsonify({
        'overview': {
            'total_accounts': total_accounts,
            'total_points_issued': int(total_points_issued),
            'total_points_redeemed': int(total_points_redeemed),
            'outstanding_points': int(outstanding_points),
            'outstanding_value_kes': int(outstanding_points) * int(settings.point_value_kes),
        },
        'settings': settings.to_dict(),
    })


@loyalty_bp.get('/customers')
def loyalty_customers():
    page = int(request.args.get('page', 1))
    per_page = int(request.args.get('per_page', 20))
    search = request.args.get('search', '').strip()

    query = LoyaltyAccount.query.join(Customer).filter(LoyaltyAccount.is_active == True)
    if search:
        query = query.filter(
            Customer.full_name.ilike(f'%{search}%') |
            Customer.phone.ilike(f'%{search}%')
        )

    total = query.count()
    pages = (total + per_page - 1) // per_page
    accounts = query.order_by(LoyaltyAccount.updated_at.desc()).offset((page - 1) * per_page).limit(per_page).all()

    return jsonify({
        'customers': [account.to_dict() for account in accounts],
        'total': total,
        'pages': pages,
        'page': page,
        'per_page': per_page,
    })


@loyalty_bp.get('/settings')
def get_settings():
    settings = get_loyalty_settings()
    return jsonify({'settings': settings.to_dict()})


@loyalty_bp.put('/settings')
def update_settings():
    from app.routes.auth import get_authenticated_admin
    if get_authenticated_admin() is None:
        return jsonify({'error': 'Unauthorized'}), 401

    payload = request.get_json(silent=True) or {}
    settings = get_loyalty_settings()

    for key, default in LoyaltySettings.DEFAULTS.items():
        if key in payload:
            value = payload[key]
            if isinstance(default, bool):
                setattr(settings, key, bool(value))
            elif isinstance(default, int):
                setattr(settings, key, int(value))
            elif isinstance(default, float):
                setattr(settings, key, float(value))
            else:
                setattr(settings, key, value)

    db.session.commit()
    return jsonify({'settings': settings.to_dict()})


@loyalty_bp.post('/adjust')
def adjust_points():
    from app.routes.auth import get_authenticated_admin
    admin = get_authenticated_admin()
    if admin is None:
        return jsonify({'error': 'Unauthorized'}), 401

    payload = request.get_json(silent=True) or {}
    account_id = payload.get('account_id')
    points = int(payload.get('points', 0))
    reason = payload.get('reason', 'Manual adjustment')
    transaction_type = payload.get('type', 'adjustment')

    if not account_id or points == 0:
        return jsonify({'error': 'account_id and points are required'}), 400

    account = LoyaltyAccount.query.get_or_404(account_id)
    new_balance = account.available_points + points

    if new_balance < 0:
        return jsonify({'error': 'Insufficient points for this adjustment'}), 400

    account.available_points = new_balance
    if points > 0:
        account.total_earned += points
    else:
        account.total_redeemed += abs(points)

    transaction = LoyaltyTransaction(
        account_id=account.id,
        transaction_type=transaction_type,
        points=points,
        balance_after=account.available_points,
        reference_type='adjustment',
        reference_id=None,
        description=reason,
        admin_id=admin.id,
    )
    db.session.add(transaction)
    db.session.commit()

    return jsonify({
        'account': account.to_dict(),
        'transaction': transaction.to_dict(),
    }), 200


@loyalty_bp.post('/redeem')
def redeem_points():
    payload = request.get_json(silent=True) or {}
    account_id = payload.get('account_id')
    points = int(payload.get('points', 0))
    order_id = payload.get('order_id')
    reference_id = payload.get('reference_id', str(order_id) if order_id else None)

    if not account_id or points <= 0:
        return jsonify({'error': 'account_id and points are required'}), 400

    account = LoyaltyAccount.query.get_or_404(account_id)

    if account.available_points < points:
        return jsonify({'error': 'Insufficient points for redemption'}), 400

    settings = get_loyalty_settings()
    if points < settings.min_redemption_points:
        return jsonify({'error': f'Minimum redemption is {settings.min_redemption_points} points'}), 400

    monetary_value = points * float(settings.point_value_kes)
    account.available_points -= points
    account.total_redeemed += points

    transaction = LoyaltyTransaction(
        account_id=account.id,
        transaction_type='redeemed',
        points=-points,
        balance_after=account.available_points,
        reference_type='redemption',
        reference_id=reference_id,
        description=f'Redeemed {points} points for KSh {int(monetary_value)}',
        order_amount=monetary_value,
    )
    db.session.add(transaction)
    db.session.commit()

    return jsonify({
        'account': account.to_dict(),
        'transaction': transaction.to_dict(),
        'monetary_value': monetary_value,
    }), 200


@loyalty_bp.post('/earn')
def earn_points():
    payload = request.get_json(silent=True) or {}
    account_id = payload.get('account_id')
    points = int(payload.get('points', 0))
    order_id = payload.get('order_id')
    order_amount = float(payload.get('order_amount', 0))
    reference_id = payload.get('reference_id', str(order_id) if order_id else None)

    if not account_id or points <= 0:
        return jsonify({'error': 'account_id and points are required'}), 400

    account = LoyaltyAccount.query.get_or_404(account_id)
    account.available_points += points
    account.total_earned += points

    transaction = LoyaltyTransaction(
        account_id=account.id,
        transaction_type='earned',
        points=points,
        balance_after=account.available_points,
        reference_type='order',
        reference_id=reference_id,
        description=f'Earned {points} points from order',
        order_amount=order_amount,
    )
    db.session.add(transaction)
    db.session.commit()

    return jsonify({
        'account': account.to_dict(),
        'transaction': transaction.to_dict(),
    }), 200


# Customer-facing: Transaction history
@loyalty_bp.get('/transactions')
def loyalty_transactions():
    auth_header = request.headers.get('Authorization', '')
    if not auth_header.startswith('Bearer '):
        return jsonify({'error': 'Unauthorized'}), 401
    token = auth_header.split(' ', 1)[1].strip()

    customer = Customer.query.filter_by(auth_token=token).first()
    if not customer:
        return jsonify({'error': 'Unauthorized'}), 401

    account = LoyaltyAccount.query.filter_by(customer_id=customer.id).first()
    if not account:
        return jsonify({'transactions': []})

    page = int(request.args.get('page', 1))
    per_page = int(request.args.get('per_page', 20))

    query = LoyaltyTransaction.query.filter_by(account_id=account.id).order_by(LoyaltyTransaction.created_at.desc())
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


# Loyalty Terms
@loyalty_bp.get('/terms')
def loyalty_terms():
    return jsonify({'terms': get_loyalty_terms()})


@loyalty_bp.post('/terms/accept')
def accept_loyalty_terms():
    auth_header = request.headers.get('Authorization', '')
    if not auth_header.startswith('Bearer '):
        return jsonify({'error': 'Unauthorized'}), 401
    token = auth_header.split(' ', 1)[1].strip()

    customer = Customer.query.filter_by(auth_token=token).first()
    if not customer:
        return jsonify({'error': 'Unauthorized'}), 401

    payload = request.get_json(silent=True) or {}
    terms_version = payload.get('terms_version', '1.0')

    account = LoyaltyAccount.query.filter_by(customer_id=customer.id).first()
    if not account:
        return jsonify({'error': 'Loyalty account not found'}), 404

    consent = LoyaltyConsent.query.filter_by(account_id=account.id, terms_version=terms_version).first()
    if not consent:
        consent = LoyaltyConsent(account_id=account.id, terms_version=terms_version)
        db.session.add(consent)

    consent.accepted = True
    consent.accepted_at = datetime.utcnow()
    db.session.commit()

    return jsonify({
        'message': 'Terms accepted',
        'consent': consent.to_dict() if hasattr(consent, 'to_dict') else {'id': consent.id, 'accepted': True},
        'account': account.to_dict(),
    })


@loyalty_bp.post('/terms/decline')
def decline_loyalty_terms():
    auth_header = request.headers.get('Authorization', '')
    if not auth_header.startswith('Bearer '):
        return jsonify({'error': 'Unauthorized'}), 401
    token = auth_header.split(' ', 1)[1].strip()

    customer = Customer.query.filter_by(auth_token=token).first()
    if not customer:
        return jsonify({'error': 'Unauthorized'}), 401

    payload = request.get_json(silent=True) or {}
    terms_version = payload.get('terms_version', '1.0')

    account = LoyaltyAccount.query.filter_by(customer_id=customer.id).first()
    if not account:
        return jsonify({'error': 'Loyalty account not found'}), 404

    consent = LoyaltyConsent.query.filter_by(account_id=account.id, terms_version=terms_version).first()
    if not consent:
        consent = LoyaltyConsent(account_id=account.id, terms_version=terms_version)
        db.session.add(consent)

    consent.accepted = False
    consent.accepted_at = datetime.utcnow()
    db.session.commit()

    return jsonify({
        'message': 'Terms declined',
        'consent': consent.to_dict() if hasattr(consent, 'to_dict') else {'id': consent.id, 'accepted': False},
        'account': account.to_dict(),
    })