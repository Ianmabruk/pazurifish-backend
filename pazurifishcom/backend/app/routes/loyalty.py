from flask import Blueprint, jsonify, request
from sqlalchemy import func
from datetime import datetime

from app.extensions import db
from app.models import (
    LoyaltyAccount, LoyaltyTransaction, LoyaltySettings, LoyaltyConsent, LoyaltyRedemption,
    Customer, Order, OrderItem, Product
)
from app.loyalty_redemptions import (
    LoyaltyRedemptionError,
    apply_points_to_order,
    customer_from_request,
)
from app.phone_numbers import normalize_kenyan_phone

loyalty_bp = Blueprint('loyalty', __name__, url_prefix='/api/loyalty')


def require_admin():
    from app.routes.auth import get_authenticated_admin

    return get_authenticated_admin()


def get_loyalty_settings():
    settings = LoyaltySettings.query.first()
    if not settings:
        settings = LoyaltySettings()
        db.session.add(settings)
        db.session.commit()
    return settings


def get_loyalty_terms():
    settings = get_loyalty_settings()
    # Default terms - in production, this could be stored in database
    return {
        'version': '1.0',
        'title': 'Pazuri Rewards Programme Terms & Conditions',
        'intro': 'Welcome to the Pazuri Rewards Programme. By participating, you agree to these terms.',
        'sections': [
            {'title': 'Earning Points', 'content': f'Earn {settings.points_per_kes:g} points for every KSh 1 spent on eligible purchases. Points are awarded on the net amount after discounts.'},
            {'title': 'Point Value', 'content': f"Each point is worth KSh {settings.point_value_kes:g}. Points can be redeemed for discounts on future orders."},
            {'title': 'Redemption', 'content': f"Minimum redemption is {settings.min_redemption_points} points. Maximum redemption is {settings.max_redemption_percent:g}% of order value. Points are applied at checkout."},
            {'title': 'Expiry', 'content': f'Points expire after {settings.points_expire_days} days. You will be notified before points expire.'},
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
    if require_admin() is None:
        return jsonify({'error': 'Unauthorized'}), 401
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
            'outstanding_value_kes': round(int(outstanding_points) * float(settings.point_value_kes), 2),
        },
        'settings': settings.to_dict(),
    })


@loyalty_bp.get('/customers')
def loyalty_customers():
    if require_admin() is None:
        return jsonify({'error': 'Unauthorized'}), 401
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

    customer_rows = []
    for account in accounts:
        row = account.to_dict()
        row.update({
            'customer_name': account.customer.full_name if account.customer else '',
            'phone': account.customer.phone if account.customer else '',
            'email': account.customer.email if account.customer else '',
        })
        customer_rows.append(row)

    return jsonify({
        'customers': customer_rows,
        'total': total,
        'pages': pages,
        'page': page,
        'per_page': per_page,
    })


@loyalty_bp.get('/admin/customers')
def admin_customers():
    if require_admin() is None:
        return jsonify({'error': 'Unauthorized'}), 401
    page = max(request.args.get('page', 1, type=int), 1)
    per_page = min(max(request.args.get('per_page', 50, type=int), 1), 100)
    search = request.args.get('search', '').strip()
    query = Customer.query
    if search:
        pattern = f'%{search}%'
        query = query.filter(db.or_(Customer.full_name.ilike(pattern), Customer.phone.ilike(pattern)))
    pagination = query.order_by(Customer.created_at.desc()).paginate(page=page, per_page=per_page, error_out=False)
    rows = []
    for customer in pagination.items:
        row = customer.to_dict()
        loyalty_account = LoyaltyAccount.query.filter_by(customer_id=customer.id).first()
        row['loyalty_account'] = loyalty_account.to_dict() if loyalty_account else None
        rows.append(row)
    return jsonify({
        'customers': rows,
        'total': pagination.total,
        'pages': pagination.pages,
        'page': pagination.page,
        'per_page': pagination.per_page,
    })

@loyalty_bp.get('/customers/<int:account_id>')
def loyalty_customer_detail(account_id):
    if require_admin() is None:
        return jsonify({'error': 'Unauthorized'}), 401

    account = LoyaltyAccount.query.get_or_404(account_id)
    phone = normalize_kenyan_phone(account.customer.phone if account.customer else '')
    phone_variants = [phone, f'+{phone}', f'0{phone[3:]}'] if phone else []
    orders = Order.query.filter(Order.customer_phone.in_(phone_variants)).order_by(Order.created_at.desc()).limit(50).all() if phone_variants else []
    transactions = LoyaltyTransaction.query.filter_by(account_id=account.id).order_by(LoyaltyTransaction.created_at.desc()).limit(100).all()
    redemptions = LoyaltyRedemption.query.filter_by(account_id=account.id).order_by(LoyaltyRedemption.created_at.desc()).limit(100).all()

    return jsonify({
        'account': account.to_dict(),
        'transactions': [transaction.to_dict() for transaction in transactions],
        'orders': [order.to_dict() for order in orders],
        'redemptions': [redemption.to_dict() for redemption in redemptions],
    })


@loyalty_bp.get('/settings')
def get_settings():
    settings = get_loyalty_settings()
    return jsonify({'settings': settings.to_dict()})


@loyalty_bp.put('/settings')
def update_settings():
    if require_admin() is None:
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


@loyalty_bp.route('/admin/loyalty/settings', methods=['GET', 'PUT'])
def admin_loyalty_settings_alias():
    if require_admin() is None:
        return jsonify({'error': 'Unauthorized'}), 401
    if request.method == 'PUT':
        return update_settings()
    return get_settings()


@loyalty_bp.get('/account')
def get_account():
    customer = customer_from_request()
    if customer is None or not customer.is_active:
        return jsonify({'error': 'Unauthorized'}), 401

    account = LoyaltyAccount.query.filter_by(customer_id=customer.id).first()
    if not account:
        return jsonify({'error': 'Loyalty account not found'}), 404

    settings = get_loyalty_settings()
    consent = LoyaltyConsent.query.filter_by(account_id=account.id, terms_version=settings.terms_version if hasattr(settings, 'terms_version') else '1.0').first()
    has_consented = consent.accepted if consent else False

    return jsonify({
        'account': account.to_dict(),
        'settings': settings.to_dict(),
        'has_consented': has_consented,
    })


@loyalty_bp.post('/adjust')
def adjust_points():
    admin = require_admin()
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


@loyalty_bp.post('/admin/loyalty/adjust')
def adjust_points_alias():
    return adjust_points()


@loyalty_bp.post('/redeem')
def redeem_points():
    payload = request.get_json(silent=True) or {}
    customer = customer_from_request()
    if customer is None or not customer.is_active:
        return jsonify({'error': 'Unauthorized'}), 401
    order_id = payload.get('order_id')
    if not order_id:
        return jsonify({'error': 'Points must be applied to an order at checkout.'}), 400
    if isinstance(payload.get('points'), bool):
        return jsonify({'error': 'Points must be a whole number.'}), 400
    try:
        points = int(payload.get('points', 0))
    except (TypeError, ValueError):
        return jsonify({'error': 'Points must be a whole number.'}), 400
    try:
        order_id = int(order_id)
    except (TypeError, ValueError):
        return jsonify({'error': 'Order ID must be a whole number.'}), 400

    order = Order.query.filter_by(id=order_id).with_for_update().first()
    if order is None:
        return jsonify({'error': 'Order not found.'}), 404

    try:
        redemption, account, transaction = apply_points_to_order(customer, order, points)
    except LoyaltyRedemptionError as redemption_error:
        db.session.rollback()
        return jsonify({'error': str(redemption_error)}), 400
    if transaction is None:
        db.session.rollback()
        return jsonify({'error': 'The redemption record is incomplete. Contact support before retrying.'}), 409

    db.session.commit()

    return jsonify({
        'account': account.to_dict(),
        'transaction': transaction.to_dict(),
        'redemption': redemption.to_dict(),
        'monetary_value': redemption.monetary_value,
    }), 200


@loyalty_bp.post('/earn')
def earn_points():
    admin = require_admin()
    if admin is None:
        return jsonify({'error': 'Unauthorized'}), 401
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
    customer = customer_from_request()
    if customer is None or not customer.is_active:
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
    customer = customer_from_request()
    if customer is None or not customer.is_active:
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
    customer = customer_from_request()
    if customer is None or not customer.is_active:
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