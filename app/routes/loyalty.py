from flask import Blueprint, jsonify, request
from sqlalchemy import func
from datetime import datetime

from app.extensions import db
from app.models import (
    LoyaltyAccount, LoyaltyTransaction, LoyaltySettings, LoyaltyConsent, LoyaltyRedemption,
    Customer, Order, OrderItem, Product, LoyaltyRewardProduct, LoyaltyRedemptionRequest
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
        'customer': {
            'id': account.customer.id if account.customer else account.customer_id,
            'name': account.customer.full_name if account.customer else account.customer_name or '',
            'email': account.customer.email if account.customer else account.email or '',
            'phone': account.customer.phone if account.customer else account.phone or '',
            'points_balance': int(account.available_points or 0),
            'created_at': account.customer.created_at.isoformat() if account.customer and account.customer.created_at else None,
            'status': 'active' if account.customer and account.customer.is_active else 'inactive',
        },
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


def _customer_from_request_or_401():
    customer = customer_from_request()
    if customer is None or not customer.is_active:
        return None, (jsonify({'error': 'Unauthorized'}), 401)
    return customer, None


def _eligible_rewards(account: LoyaltyAccount):
    rewards = LoyaltyRewardProduct.query.filter_by(is_active=True).order_by(
        LoyaltyRewardProduct.display_order.asc(), LoyaltyRewardProduct.id.asc()
    ).all()
    rows = []
    for reward in rewards:
        required = max(int(reward.points_required or 0), int(reward.min_available_points or 0))
        rows.append({
            **reward.to_dict(),
            'points_required': required,
            'eligible': int(account.available_points or 0) >= required,
        })
    return rows


def _process_redemption_request(request_obj: LoyaltyRedemptionRequest, admin, fulfill: bool = True):
    account = LoyaltyAccount.query.filter_by(id=request_obj.account_id).with_for_update().first()
    if account is None:
        raise LoyaltyRedemptionError('The loyalty account for this redemption no longer exists.')
    if request_obj.status == 'fulfilled':
        return account, None, True
    if request_obj.status in {'rejected', 'cancelled'}:
        raise LoyaltyRedemptionError(f'This redemption request cannot be processed from status "{request_obj.status}".')

    reward = LoyaltyRewardProduct.query.get(request_obj.reward_product_id)
    if reward is None or not reward.is_active:
        raise LoyaltyRedemptionError('This reward is no longer available.')

    points = int(request_obj.points_required)
    if points <= 0:
        raise LoyaltyRedemptionError('The redemption request has an invalid point value.')
    if account.available_points < points:
        raise LoyaltyRedemptionError('The customer does not have enough points for this redemption.')

    now = datetime.utcnow()
    account.available_points -= points
    account.total_redeemed += points
    transaction = LoyaltyTransaction(
        account_id=account.id,
        transaction_type='redeemed',
        points=-points,
        balance_after=account.available_points,
        reference_type='redemption_request',
        reference_id=str(request_obj.id),
        description=f'Redeemed {points} points for reward: {reward.name}',
        admin_id=admin.id if admin else None,
    )
    request_obj.status = 'fulfilled'
    request_obj.admin_id = admin.id if admin else None
    request_obj.processed_at = now
    db.session.add_all([transaction, request_obj])
    db.session.flush()
    return account, transaction, False


@loyalty_bp.get('/rewards')
def customer_rewards():
    customer, error = _customer_from_request_or_401()
    if error is not None:
        return error
    account = LoyaltyAccount.query.filter_by(customer_id=customer.id).first()
    if account is None:
        return jsonify({'error': 'Loyalty account not found'}), 404
    settings = get_loyalty_settings()
    rewards = _eligible_rewards(account)
    return jsonify({
        'account': account.to_dict(),
        'settings': settings.to_dict(),
        'rewards': rewards,
    }), 200


@loyalty_bp.post('/redemption-requests')
def create_redemption_request():
    customer, error = _customer_from_request_or_401()
    if error is not None:
        return error
    payload = request.get_json(silent=True) or {}
    try:
        reward_id = int(payload.get('reward_product_id'))
    except (TypeError, ValueError):
        return jsonify({'error': 'A valid reward product is required.'}), 400

    account = LoyaltyAccount.query.filter_by(customer_id=customer.id).with_for_update().first()
    if account is None or not account.is_active:
        return jsonify({'error': 'An active loyalty account is required.'}), 404

    reward = LoyaltyRewardProduct.query.get_or_404(reward_id)
    if not reward.is_active:
        return jsonify({'error': 'This reward is not available.'}), 400

    required = max(int(reward.points_required or 0), int(reward.min_available_points or 0))
    if required <= 0:
        return jsonify({'error': 'This reward has an invalid point requirement.'}), 400
    if account.available_points < required:
        return jsonify({'error': 'Insufficient points for this reward.'}), 400

    duplicate = LoyaltyRedemptionRequest.query.filter(
        LoyaltyRedemptionRequest.account_id == account.id,
        LoyaltyRedemptionRequest.reward_product_id == reward.id,
        LoyaltyRedemptionRequest.status.in_({'pending', 'approved'}),
    ).first()
    if duplicate is not None:
        return jsonify({'error': 'You already have a pending or approved request for this reward.'}), 409

    settings = get_loyalty_settings()
    if not settings.programme_active:
        return jsonify({'error': 'The loyalty programme is currently unavailable.'}), 400

    request_obj = LoyaltyRedemptionRequest(
        account_id=account.id,
        reward_product_id=reward.id,
        points_required=required,
        status='pending',
    )
    db.session.add(request_obj)
    db.session.commit()
    return jsonify({
        'redemption_request': request_obj.to_dict(),
        'account': account.to_dict(),
        'reward': reward.to_dict(),
        'message': 'Redemption request submitted. Points will be deducted only after administrator approval and fulfilment.',
    }), 201


@loyalty_bp.get('/redemption-requests')
def customer_redemption_requests():
    customer, error = _customer_from_request_or_401()
    if error is not None:
        return error
    account = LoyaltyAccount.query.filter_by(customer_id=customer.id).first()
    if account is None:
        return jsonify({'redemption_requests': []})
    requests = LoyaltyRedemptionRequest.query.filter_by(account_id=account.id).order_by(LoyaltyRedemptionRequest.created_at.desc()).limit(50).all()
    rows = []
    for request_obj in requests:
        row = request_obj.to_dict()
        reward = LoyaltyRewardProduct.query.get(request_obj.reward_product_id)
        row['reward'] = reward.to_dict() if reward else None
        rows.append(row)
    return jsonify({'redemption_requests': rows})


@loyalty_bp.get('/admin/rewards')
def admin_rewards():
    if require_admin() is None:
        return jsonify({'error': 'Unauthorized'}), 401
    rewards = LoyaltyRewardProduct.query.order_by(LoyaltyRewardProduct.is_active.desc(), LoyaltyRewardProduct.display_order.asc(), LoyaltyRewardProduct.id.desc()).all()
    return jsonify({'rewards': [reward.to_dict() for reward in rewards]})


@loyalty_bp.post('/admin/rewards')
def admin_create_reward():
    if require_admin() is None:
        return jsonify({'error': 'Unauthorized'}), 401
    payload = request.get_json(silent=True) or {}
    name = str(payload.get('name') or '').strip()
    if not name:
        return jsonify({'error': 'Reward name is required.'}), 400
    try:
        points_required = int(payload.get('points_required') or 0)
    except (TypeError, ValueError):
        return jsonify({'error': 'Points required must be a whole number.'}), 400
    if points_required <= 0:
        return jsonify({'error': 'Points required must be greater than zero.'}), 400
    try:
        min_available = int(payload.get('min_available_points') or points_required)
    except (TypeError, ValueError):
        return jsonify({'error': 'Minimum available points must be a whole number.'}), 400
    if min_available < 0:
        return jsonify({'error': 'Minimum available points cannot be negative.'}), 400
    reward = LoyaltyRewardProduct(
        name=name,
        description=str(payload.get('description') or ''),
        image_url=str(payload.get('image_url') or ''),
        points_required=points_required,
        min_available_points=min_available,
        category=str(payload.get('category') or ''),
        is_active=bool(payload.get('is_active', True)),
        display_order=int(payload.get('display_order') or 0),
    )
    db.session.add(reward)
    db.session.commit()
    return jsonify({'reward': reward.to_dict()}), 201


@loyalty_bp.put('/admin/rewards/<int:reward_id>')
def admin_update_reward(reward_id):
    if require_admin() is None:
        return jsonify({'error': 'Unauthorized'}), 401
    reward = LoyaltyRewardProduct.query.get_or_404(reward_id)
    payload = request.get_json(silent=True) or {}
    if 'name' in payload:
        name = str(payload.get('name') or '').strip()
        if not name:
            return jsonify({'error': 'Reward name is required.'}), 400
        reward.name = name
    if 'description' in payload:
        reward.description = str(payload.get('description') or '')
    if 'image_url' in payload:
        reward.image_url = str(payload.get('image_url') or '')
    if 'points_required' in payload:
        try:
            points_required = int(payload.get('points_required') or 0)
        except (TypeError, ValueError):
            return jsonify({'error': 'Points required must be a whole number.'}), 400
        if points_required <= 0:
            return jsonify({'error': 'Points required must be greater than zero.'}), 400
        reward.points_required = points_required
    if 'min_available_points' in payload:
        try:
            min_available = int(payload.get('min_available_points') or 0)
        except (TypeError, ValueError):
            return jsonify({'error': 'Minimum available points must be a whole number.'}), 400
        if min_available < 0:
            return jsonify({'error': 'Minimum available points cannot be negative.'}), 400
        reward.min_available_points = min_available
    if 'category' in payload:
        reward.category = str(payload.get('category') or '')
    if 'is_active' in payload:
        reward.is_active = bool(payload.get('is_active'))
    if 'display_order' in payload:
        reward.display_order = int(payload.get('display_order') or 0)
    db.session.commit()
    return jsonify({'reward': reward.to_dict()})


@loyalty_bp.delete('/admin/rewards/<int:reward_id>')
def admin_delete_reward(reward_id):
    if require_admin() is None:
        return jsonify({'error': 'Unauthorized'}), 401
    reward = LoyaltyRewardProduct.query.get_or_404(reward_id)
    reward.is_active = False
    db.session.commit()
    return jsonify({'reward': reward.to_dict(), 'deactivated': True})


@loyalty_bp.get('/admin/redemption-requests')
def admin_redemption_requests():
    if require_admin() is None:
        return jsonify({'error': 'Unauthorized'}), 401
    status = (request.args.get('status') or '').strip()
    limit = min(max(int(request.args.get('limit', 100)), 1), 500)
    query = LoyaltyRedemptionRequest.query
    if status:
        query = query.filter(LoyaltyRedemptionRequest.status == status)
    requests = query.order_by(LoyaltyRedemptionRequest.created_at.desc()).limit(limit).all()
    rows = []
    for request_obj in requests:
        row = request_obj.to_dict()
        account = LoyaltyAccount.query.filter_by(id=request_obj.account_id).first()
        customer = account.customer if account else None
        reward = LoyaltyRewardProduct.query.get(request_obj.reward_product_id)
        row['customer_name'] = customer.full_name if customer else ''
        row['phone'] = customer.phone if customer else ''
        row['available_points'] = account.available_points if account else 0
        row['total_earned'] = account.total_earned if account else 0
        row['total_redeemed'] = account.total_redeemed if account else 0
        row['reward'] = reward.to_dict() if reward else None
        rows.append(row)
    return jsonify({'redemption_requests': rows, 'total': len(rows)})


def _admin_redemption_action(request_obj, admin, action: str):
    if action == 'reject':
        if request_obj.status in {'fulfilled', 'rejected'}:
            return jsonify({'error': f'Redemption request is already "{request_obj.status}".'}), 400
        request_obj.status = 'rejected'
        request_obj.admin_id = admin.id
        request_obj.rejection_reason = 'Rejected by administrator'
        db.session.commit()
        return jsonify({'redemption_request': request_obj.to_dict()})
    if request_obj.status == 'fulfilled':
        return jsonify({'redemption_request': request_obj.to_dict(), 'already_processed': True})
    try:
        account, transaction, already = _process_redemption_request(request_obj, admin, fulfill=True)
    except LoyaltyRedemptionError as exc:
        db.session.rollback()
        return jsonify({'error': str(exc)}), 400
    db.session.commit()
    return jsonify({
        'redemption_request': request_obj.to_dict(),
        'account': account.to_dict(),
        'transaction': transaction.to_dict() if transaction else None,
        'already_processed': already,
    })


@loyalty_bp.post('/admin/redemption-requests/<int:request_id>/approve')
def admin_approve_redemption(request_id):
    admin = require_admin()
    if admin is None:
        return jsonify({'error': 'Unauthorized'}), 401
    request_obj = LoyaltyRedemptionRequest.query.get_or_404(request_id)
    return _admin_redemption_action(request_obj, admin, 'approve')


@loyalty_bp.post('/admin/redemption-requests/<int:request_id>/fulfill')
def admin_fulfill_redemption(request_id):
    admin = require_admin()
    if admin is None:
        return jsonify({'error': 'Unauthorized'}), 401
    request_obj = LoyaltyRedemptionRequest.query.get_or_404(request_id)
    return _admin_redemption_action(request_obj, admin, 'fulfill')


@loyalty_bp.post('/admin/redemption-requests/<int:request_id>/reject')
def admin_reject_redemption(request_id):
    admin = require_admin()
    if admin is None:
        return jsonify({'error': 'Unauthorized'}), 401
    request_obj = LoyaltyRedemptionRequest.query.get_or_404(request_id)
    return _admin_redemption_action(request_obj, admin, 'reject')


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