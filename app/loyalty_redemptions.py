from datetime import datetime, timedelta

from flask import request

from app.extensions import db
from app.models import (
    Customer,
    LoyaltyAccount,
    LoyaltyRedemption,
    LoyaltySettings,
    LoyaltyTransaction,
    Order,
)
from app.customer_sessions import customer_for_token
from app.phone_numbers import normalize_kenyan_phone


class LoyaltyRedemptionError(ValueError):
    pass


def customer_from_request():
    auth_header = request.headers.get('Authorization', '')
    if not auth_header.startswith('Bearer '):
        return None
    token = auth_header.split(' ', 1)[1].strip()
    return customer_for_token(token)


def apply_points_to_order(customer: Customer, order: Order, points: int):
    if not customer.is_active:
        raise LoyaltyRedemptionError('Customer account is inactive.')
    if normalize_kenyan_phone(customer.phone) != normalize_kenyan_phone(order.customer_phone):
        raise LoyaltyRedemptionError('The order phone number must match your loyalty account.')
    if order.payment_status != 'PENDING' or order.order_status in {'CANCELLED', 'CANCELED'}:
        raise LoyaltyRedemptionError('Loyalty points can only be used on an unpaid order.')

    account = LoyaltyAccount.query.filter_by(customer_id=customer.id).with_for_update().first()
    if account is None or not account.is_active:
        raise LoyaltyRedemptionError('An active loyalty account is required.')

    existing = LoyaltyRedemption.query.filter_by(order_id=order.id).with_for_update().first()
    if existing is not None:
        if existing.account_id == account.id and existing.points_reserved == points and existing.status == 'confirmed':
            transaction = LoyaltyTransaction.query.filter_by(
                account_id=account.id,
                transaction_type='redeemed',
                reference_type='order',
                reference_id=str(order.id),
            ).first()
            return existing, account, transaction
        raise LoyaltyRedemptionError('This order already has a loyalty redemption.')

    if points <= 0:
        raise LoyaltyRedemptionError('Points must be greater than zero.')
    if points > account.available_points:
        raise LoyaltyRedemptionError('Insufficient points for redemption.')

    settings = LoyaltySettings.query.first()
    if settings is None:
        settings = LoyaltySettings()
        db.session.add(settings)
        db.session.flush()
    if not settings.programme_active:
        raise LoyaltyRedemptionError('The loyalty programme is currently unavailable.')
    if points < settings.min_redemption_points:
        raise LoyaltyRedemptionError(f'Minimum redemption is {settings.min_redemption_points} points.')

    point_value = float(settings.point_value_kes)
    maximum_percent = float(settings.max_redemption_percent)
    if point_value <= 0 or not 0 <= maximum_percent <= 100:
        raise LoyaltyRedemptionError('Loyalty redemption settings are invalid.')

    monetary_value = round(points * point_value, 2)
    maximum_discount = round(float(order.subtotal) * maximum_percent / 100, 2)
    remaining_discount = max(0.0, maximum_discount - float(order.discount or 0))
    if monetary_value > remaining_discount:
        raise LoyaltyRedemptionError('The requested points exceed the maximum discount for this order.')

    now = datetime.utcnow()
    redemption = LoyaltyRedemption(
        account_id=account.id,
        order_id=order.id,
        points_reserved=points,
        monetary_value=monetary_value,
        status='confirmed',
        expires_at=now + timedelta(days=max(1, int(settings.points_expire_days))),
        confirmed_at=now,
    )
    account.available_points -= points
    account.total_redeemed += points
    order.discount = float(order.discount or 0) + monetary_value
    order.total = max(0.0, float(order.subtotal) + float(order.delivery_fee or 0) - order.discount)

    transaction = LoyaltyTransaction(
        account_id=account.id,
        transaction_type='redeemed',
        points=-points,
        balance_after=account.available_points,
        reference_type='order',
        reference_id=str(order.id),
        description=f'Redeemed {points} points for KSh {monetary_value:,.2f} off order {order.order_number}',
        order_amount=monetary_value,
    )
    db.session.add_all([redemption, transaction])
    db.session.flush()
    return redemption, account, transaction


def release_order_redemption(order: Order):
    redemption = LoyaltyRedemption.query.filter_by(order_id=order.id).with_for_update().first()
    if redemption is None or redemption.status != 'confirmed':
        return

    account = LoyaltyAccount.query.filter_by(id=redemption.account_id).with_for_update().first()
    if account is None:
        raise LoyaltyRedemptionError('The loyalty account for this redemption no longer exists.')

    reference_id = str(redemption.id)
    existing_release = LoyaltyTransaction.query.filter_by(
        account_id=account.id,
        reference_type='redemption_release',
        reference_id=reference_id,
    ).first()
    if existing_release:
        redemption.status = 'released'
        return

    points = int(redemption.points_reserved)
    account.available_points += points
    account.total_redeemed = max(0, account.total_redeemed - points)
    redemption.status = 'released'
    db.session.add(LoyaltyTransaction(
        account_id=account.id,
        transaction_type='adjusted',
        points=points,
        balance_after=account.available_points,
        reference_type='redemption_release',
        reference_id=reference_id,
        description=f'Returned {points} points for cancelled order {order.order_number}',
        order_amount=redemption.monetary_value,
    ))
