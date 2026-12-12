from datetime import datetime
import re
from uuid import uuid4

from flask import Blueprint, current_app, jsonify, request
from sqlalchemy import text, update
from sqlalchemy.orm import joinedload

from app.business_hours import business_hours_status
from app.extensions import db
from app.models import (
    DeliveryDestination,
    DeliveryZone,
    LegalAcceptance,
    Order,
    OrderItem,
    OrderPaymentVerification,
    OrderStatusUpdate,
    Product,
    Sale,
    SaleItem,
    StockMovement,
    WalletAccount,
    WalletTransaction,
)
from app.models import ProductVariation
from app.order_notifications import notify_order_created
from app.loyalty_redemptions import (
    LoyaltyRedemptionError,
    apply_points_to_order,
    customer_from_request,
)
from app.routes.auth import get_authenticated_admin
from app.routes.legal import (
    PRIVACY_VERSION,
    TERMS_VERSION,
    _session_hash,
)
from app.phone_numbers import normalize_kenyan_phone

orders_bp = Blueprint('orders', __name__, url_prefix='/api')


def next_receipt_number():
    count = Sale.query.count() + 1
    return f"POS-{datetime.utcnow().strftime('%Y%m%d')}-{count:05d}"


def require_admin():
    return get_authenticated_admin() is not None


@orders_bp.post('/orders')
def create_order():
    payload = request.get_json(silent=True) or {}
    items = payload.get('items', [])
    customer = payload.get('customer', {}) or {}
    if not items:
        return jsonify({'error': 'Order must include at least one item.'}), 400

    session_hash = _session_hash(payload.get('session_id'))
    if session_hash is None:
        return jsonify({'error': 'A valid browser session identifier is required.'}), 400
    terms_accepted = LegalAcceptance.query.filter_by(
        session_hash=session_hash,
        consent_type='terms',
        policy_version=TERMS_VERSION,
    ).first()
    if terms_accepted is None:
        return jsonify({'error': 'Accept the current Terms and Conditions before placing an order.'}), 428
    if payload.get('privacy_acknowledged') is not True:
        return jsonify({'error': 'Confirm the Privacy Policy before placing an order.'}), 400

    idempotency_key = str(payload.get('idempotency_key') or '').strip()
    if len(idempotency_key) > 100:
        return jsonify({'error': 'Idempotency key must be 100 characters or fewer.'}), 400
    if idempotency_key and db.engine.dialect.name == 'postgresql':
        db.session.execute(
            text("SELECT pg_advisory_xact_lock(hashtext('pazuri_order:' || :key)::bigint)"),
            {'key': idempotency_key},
        )
    if idempotency_key:
        existing = Order.query.filter_by(idempotency_key=idempotency_key).first()
        if existing:
            return jsonify({'order': existing.to_dict(), 'duplicate': True}), 200

    hours_status = business_hours_status()
    if not hours_status['can_order']:
        return jsonify({
            'error': (
                'Thank you for choosing Pazuri Fish. Our shop is currently closed. '
                'Please come back during our opening hours to place your order.'
                if not hours_status['is_open']
                else 'Online ordering is temporarily paused.'
            ),
            'business_hours': hours_status,
        }), 423

    name = str(customer.get('name') or customer.get('full_name') or '').strip()
    phone = str(customer.get('phone') or customer.get('mobile') or '').strip()
    email = str(customer.get('email') or '').strip()
    if not name or not phone:
        return jsonify({'error': 'Customer name and phone are required.'}), 400
    if email and not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+', email):
        return jsonify({'error': 'Enter a valid email address.'}), 400

    raw_points = payload.get('loyalty_points', 0)
    if isinstance(raw_points, bool):
        return jsonify({'error': 'Loyalty points must be a non-negative integer.'}), 400
    try:
        loyalty_points = int(raw_points or 0)
    except (TypeError, ValueError):
        return jsonify({'error': 'Loyalty points must be a non-negative integer.'}), 400
    if loyalty_points < 0 or str(raw_points or 0).strip() != str(loyalty_points):
        return jsonify({'error': 'Loyalty points must be a non-negative integer.'}), 400

    use_prepaid_balance = payload.get('use_prepaid_balance', False)
    if not isinstance(use_prepaid_balance, bool):
        return jsonify({'error': 'use_prepaid_balance must be a boolean.'}), 400
    rewards_customer = None
    if loyalty_points > 0 or use_prepaid_balance:
        rewards_customer = customer_from_request()
        if (
            rewards_customer is None
            or not rewards_customer.is_active
            or normalize_kenyan_phone(rewards_customer.phone) != normalize_kenyan_phone(phone)
        ):
            return jsonify({'error': 'Sign in with the customer account linked to this mobile number to use rewards or prepaid funds.'}), 401

    subtotal = 0.0
    prepared_items = []
    for item in items:
        product_id = item.get('product_id')
        product = Product.query.get(product_id) if product_id else None
        if product is None:
            product = Product.query.filter_by(name=item.get('name', '')).first()
        if product is None:
            return jsonify({'error': f"Product not found: {item.get('name', 'unknown')}"}), 400
        quantity = int(item.get('quantity', 0) or 0)
        if quantity <= 0:
            return jsonify({'error': 'Item quantity must be greater than zero.'}), 400
        if not product.is_available:
            return jsonify({'error': f"{product.name} is currently unavailable."}), 400
        if quantity > product.stock_quantity:
            return jsonify({'error': f"Only {product.stock_quantity} units of {product.name} are available."}), 400
        variation = None
        variation_id = item.get('variation_id')
        if variation_id:
            variation = ProductVariation.query.filter_by(id=int(variation_id), product_id=product.id, is_active=True).first()
            if variation is None:
                return jsonify({'error': 'The selected product variation is not available.'}), 400
            if quantity > variation.stock_quantity:
                return jsonify({'error': f"Only {variation.stock_quantity} units of {variation.name} are available."}), 400
        unit_price = float(variation.selling_price if variation is not None else product.selling_price)
        line_total = unit_price * quantity
        subtotal += line_total
        prepared_items.append({
            'product': product,
            'quantity': quantity,
            'unit_price': unit_price,
            'line_total': line_total,
            'variation': variation,
        })

    discount = 0.0

    # --- Delivery location and fee (calculated server-side, never trusted from client) ---
    destination_id = payload.get('destination_id')
    destination = None
    zone = None
    if destination_id is None:
        return jsonify({'error': 'Select a recognized delivery landmark.'}), 400
    try:
        destination = db.session.get(DeliveryDestination, int(destination_id))
    except (TypeError, ValueError):
        destination = None
    if destination is None or not destination.is_active:
        return jsonify({'error': 'Selected delivery landmark is not recognized or is unavailable.'}), 400
    zone = destination.zone
    if zone is None or not zone.is_active:
        return jsonify({'error': 'Selected delivery landmark is not in an active delivery zone.'}), 400
    delivery_fee = float(
        destination.fee_kes if destination.fee_kes is not None else zone.fee_kes
    )

    delivery_zone = zone.name
    destination_name = destination.name
    destination_type = destination.type
    destination_address = destination.address
    additional_location_details = str(payload.get('additional_location_details') or customer.get('instructions') or '')
    building_location_details = str(
        payload.get('building_location_details')
        or customer.get('building_location_details')
        or ''
    ).strip()
    dispatch_hub = zone.dispatch_hub or ''
    delivery_area = str(payload.get('delivery_area') or customer.get('location') or (zone.name if zone else 'Nairobi') or 'Nairobi')

    total = round(subtotal + delivery_fee - discount, 2)

    order_time = datetime.utcnow()
    temporary_order_number = f'TMP-{uuid4().hex}'
    order = Order(
        order_number=temporary_order_number,
        tracking_number=temporary_order_number,
        idempotency_key=idempotency_key or None,
        customer_name=name,
        customer_phone=phone,
        customer_email=email,
        delivery_area=delivery_area,
        delivery_address=destination_address,
        delivery_zone=delivery_zone,
        destination_name=destination_name,
        destination_type=destination_type,
        destination_address=destination_address,
        additional_location_details=additional_location_details,
        building_location_details=building_location_details,
        dispatch_hub=dispatch_hub,
        source='ONLINE',
        subtotal=subtotal,
        discount=discount,
        delivery_fee=delivery_fee,
        total=total,
        order_status='PENDING_CONFIRMATION',
        payment_status='PENDING',
        whatsapp_status='PENDING',
        created_at=order_time,
    )
    db.session.add(order)
    db.session.flush()
    order.order_number = f"PF-{order_time.strftime('%Y%m%d')}-{order.id:05d}"
    order.tracking_number = f"PAZ-{order_time.strftime('%Y%m%d')}-{order.id:06d}"
    db.session.add(OrderStatusUpdate(
        order_id=order.id,
        status='PENDING_CONFIRMATION',
        note='Order received',
    ))
    db.session.add_all([
        LegalAcceptance(
            session_hash=session_hash,
            order_id=order.id,
            consent_type='privacy',
            policy_version=PRIVACY_VERSION,
        ),
        LegalAcceptance(
            session_hash=session_hash,
            order_id=order.id,
            consent_type='fish_bone_safety',
            policy_version='1.0',
        ),
    ])

    if loyalty_points:
        try:
            apply_points_to_order(rewards_customer, order, loyalty_points)
        except LoyaltyRedemptionError as error:
            db.session.rollback()
            return jsonify({'error': str(error)}), 400

    for item in prepared_items:
        product = item['product']
        quantity = item['quantity']
        product_update = db.session.execute(
            update(Product)
            .where(
                Product.id == product.id,
                Product.is_available.is_(True),
                Product.stock_quantity >= quantity,
            )
            .values(stock_quantity=Product.stock_quantity - quantity)
            .returning(Product.stock_quantity)
            .execution_options(synchronize_session=False)
        )
        stock_after = product_update.scalar_one_or_none()
        if stock_after is None:
            db.session.rollback()
            return jsonify({'error': f"Stock for {product.name} changed. Please review your cart and try again."}), 409

        variation = item['variation']
        if variation is not None:
            variation_update = db.session.execute(
                update(ProductVariation)
                .where(
                    ProductVariation.id == variation.id,
                    ProductVariation.product_id == product.id,
                    ProductVariation.is_active.is_(True),
                    ProductVariation.stock_quantity >= quantity,
                )
                .values(stock_quantity=ProductVariation.stock_quantity - quantity)
                .returning(ProductVariation.stock_quantity)
                .execution_options(synchronize_session=False)
            )
            if variation_update.scalar_one_or_none() is None:
                db.session.rollback()
                return jsonify({'error': f"Stock for {variation.name} changed. Please review your cart and try again."}), 409

        db.session.add(OrderItem(
            order_id=order.id,
            product_id=product.id,
            product_name=product.name,
            quantity=quantity,
            unit_price=item['unit_price'],
            total_price=item['line_total'],
            variation_id=variation.id if variation else None,
            variation_name=variation.name if variation else None,
        ))
        db.session.add(StockMovement(
            product_id=product.id,
            product_sku=product.sku,
            product_name=product.name,
            movement_type='sale',
            quantity_before=stock_after + quantity,
            quantity_changed=-quantity,
            quantity_after=stock_after,
            reason='online-order',
            reference_type='order',
            reference_id=str(order.id),
            user_id='customer',
        ))

    if use_prepaid_balance:
        wallet = WalletAccount.query.filter_by(
            customer_id=rewards_customer.id,
        ).with_for_update().first()
        if wallet is None or float(wallet.balance or 0) <= 0:
            db.session.rollback()
            return jsonify({'error': 'No available prepaid balance was found.'}), 400
        wallet_payment = min(round(float(wallet.balance), 2), round(float(order.total), 2))
        if wallet_payment <= 0:
            db.session.rollback()
            return jsonify({'error': 'There is no amount remaining to pay from your prepaid account.'}), 400
        wallet.balance = round(float(wallet.balance) - wallet_payment, 2)
        wallet.total_spent = round(float(wallet.total_spent or 0) + wallet_payment, 2)
        wallet.updated_at = datetime.utcnow()
        wallet_transaction = WalletTransaction(
            account_id=wallet.id,
            transaction_type='purchase_deduction',
            amount=-wallet_payment,
            balance_after=wallet.balance,
            reference_type='order',
            reference_id=str(order.id),
            description=f'Prepaid payment for order {order.order_number}',
            status='completed',
        )
        db.session.add(wallet_transaction)
        db.session.flush()
        db.session.add(OrderPaymentVerification(
            order_id=order.id,
            payment_method='Prepaid Account',
            payment_reference=f'WALLET-{wallet_transaction.id}',
            amount=wallet_payment,
            verification_source='wallet_ledger',
            note='Confirmed from the customer prepaid wallet ledger.',
        ))
        order.payment_status = 'PAID' if wallet_payment >= round(float(order.total), 2) else 'PARTIALLY_PAID'

    db.session.commit()
    try:
        notify_order_created(order)
    except Exception:
        db.session.rollback()
        current_app.logger.exception(
            'order_notification_dispatch_failed order_id=%s order_number=%s',
            order.id,
            order.order_number,
        )
    return jsonify({'order': Order.query.get(order.id).to_dict()}), 201


@orders_bp.post('/pos/sales')
def create_pos_sale():
    payload = request.get_json(silent=True) or {}
    items = payload.get('items', [])
    if not items:
        return jsonify({'error': 'Sale must include at least one item.'}), 400

    subtotal = 0.0
    prepared_items = []
    for item in items:
        product_id = item.get('product_id')
        product = Product.query.get(product_id) if product_id else None
        if product is None:
            return jsonify({'error': f"Product not found: {item.get('product_name', 'unknown')}"}), 400
        quantity = int(item.get('quantity', 0) or 0)
        if quantity <= 0:
            return jsonify({'error': 'Item quantity must be greater than zero.'}), 400
        if quantity > product.stock_quantity:
            return jsonify({'error': f"Only {product.stock_quantity} units of {product.name} are available."}), 400
        unit_price = float(item.get('price', product.selling_price))
        line_total = unit_price * quantity
        subtotal += line_total
        prepared_items.append({'product': product, 'quantity': quantity, 'unit_price': unit_price, 'line_total': line_total})

    sale = Sale(
        receipt_number=next_receipt_number(),
        cashier_id=str(payload.get('cashier_id') or 'cashier'),
        source='POS',
        subtotal=subtotal,
        discount=float(payload.get('discount', 0) or 0),
        total=float(payload.get('total', subtotal) or subtotal),
        payment_method=str(payload.get('payment_method') or 'Cash'),
        payment_reference=str(payload.get('payment_reference') or ''),
        sale_status='COMPLETED',
    )
    db.session.add(sale)
    db.session.flush()

    for item in prepared_items:
        product = item['product']
        db.session.add(SaleItem(
            sale_id=sale.id,
            product_id=product.id,
            product_name=product.name,
            quantity=item['quantity'],
            unit_price=item['unit_price'],
            total_price=item['line_total'],
        ))
        before_stock = product.stock_quantity
        product.stock_quantity = max(0, before_stock - item['quantity'])
        db.session.add(StockMovement(
            product_id=product.id,
            product_sku=product.sku,
            product_name=product.name,
            movement_type='sale',
            quantity_before=before_stock,
            quantity_changed=-item['quantity'],
            quantity_after=product.stock_quantity,
            reason='pos-sale',
            reference_type='sale',
            reference_id=str(sale.id),
            user_id=str(payload.get('cashier_id') or 'cashier'),
        ))

    db.session.commit()
    return jsonify({'sale': Sale.query.get(sale.id).to_dict()}), 201


@orders_bp.get('/orders')
def list_orders():
    if not require_admin():
        return jsonify({'error': 'Unauthorized'}), 401
    orders = [order.to_dict(include_admin_details=True) for order in Order.query.options(
        joinedload(Order.items),
        joinedload(Order.status_updates),
        joinedload(Order.payment_verifications),
    ).order_by(Order.created_at.desc()).all()]
    return jsonify({'orders': orders})


@orders_bp.get('/orders/latest')
def latest_orders():
    if not require_admin():
        return jsonify({'error': 'Unauthorized'}), 401

    raw_after_id = request.args.get('after_id')
    after_id = None
    if raw_after_id is not None:
        try:
            after_id = int(raw_after_id)
        except ValueError:
            return jsonify({'error': 'after_id must be a non-negative integer.'}), 400
        if after_id < 0:
            return jsonify({'error': 'after_id must be a non-negative integer.'}), 400

    latest_order_id = db.session.query(db.func.max(Order.id)).scalar()
    new_orders_count = Order.query.filter(Order.id > after_id).count() if after_id is not None else 0
    return jsonify({
        'latestOrderId': latest_order_id,
        'newOrdersCount': new_orders_count,
    })


@orders_bp.get('/orders/tracking/<tracking_number>')
def track_order(tracking_number):
    normalized = tracking_number.strip().upper()
    order = Order.query.filter(
        db.func.upper(Order.tracking_number) == normalized
    ).first()
    if order is None:
        order = Order.query.filter(db.func.upper(Order.order_number) == normalized).first()
    if order is None:
        return jsonify({'error': 'No order was found for that tracking number.'}), 404

    return jsonify({'order': {
        'tracking_number': order.tracking_number or order.order_number,
        'order_number': order.order_number,
        'order_date': order.created_at.isoformat() if order.created_at else None,
        'status': order.order_status,
        'payment_status': order.payment_status,
        'total': float(order.total),
        'delivery_area': order.delivery_area,
        'items': [item.to_dict() for item in order.items],
        'status_history': [update.to_dict() for update in sorted(order.status_updates, key=lambda item: item.created_at or datetime.min)],
    }})


@orders_bp.get('/sales')
def list_sales():
    if not require_admin():
        return jsonify({'error': 'Unauthorized'}), 401
    sales = [sale.to_dict() for sale in Sale.query.options(joinedload(Sale.items)).order_by(Sale.created_at.desc()).all()]
    return jsonify({'sales': sales})
