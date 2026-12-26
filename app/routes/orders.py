from datetime import datetime
from uuid import uuid4

from flask import Blueprint, current_app, jsonify, request
from sqlalchemy import text, update
from sqlalchemy.orm import joinedload

from app.extensions import db
from app.extensions import limiter
from app.customer_sessions import customer_for_token
from app.rate_limiting import phone_identity_key
from app.google_maps import GoogleMapsError
from app.models import (
    Customer,
    CustomerActivityEvent,
    DeliveryDestination,
    DeliveryZone,
    LegalAcceptance,
    MenuPoster,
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
from app.routes.auth import get_authenticated_admin
from app.routes.legal import (
    PRIVACY_VERSION,
    _session_hash,
)
from app.phone_numbers import normalize_kenyan_phone
from app.delivery_service import calculate_delivery_zone, get_shop_coordinates
from app.loyalty_redemptions import customer_from_request

orders_bp = Blueprint('orders', __name__, url_prefix='/api')


def next_receipt_number():
    count = Sale.query.count() + 1
    return f"POS-{datetime.utcnow().strftime('%Y%m%d')}-{count:05d}"


def require_admin():
    return get_authenticated_admin() is not None


@orders_bp.post('/orders')
@limiter.limit('30 per minute', escalate=True, scope='create-order-ip')
@limiter.limit(
    '20 per hour',
    key_func=phone_identity_key,
    escalate=True,
    scope='create-order-phone',
)
def create_order():
    payload = request.get_json(silent=True) or {}
    items = payload.get('items', [])
    customer = payload.get('customer', {}) or {}
    if not items:
        return jsonify({'error': 'Order must include at least one item.'}), 400

    session_hash = _session_hash(payload.get('session_id'))
    if session_hash is None:
        return jsonify({'error': 'A valid browser session identifier is required.'}), 400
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

    name = str(customer.get('name') or customer.get('full_name') or '').strip()
    phone = str(customer.get('phone') or customer.get('mobile') or '').strip()
    if not name or not phone:
        return jsonify({'error': 'Customer name and phone are required.'}), 400
    if len(name) < 2 or not any(character.isalpha() for character in name):
        return jsonify({'error': 'Enter a meaningful full name.'}), 400
    phone = normalize_kenyan_phone(phone)
    if not phone:
        return jsonify({'error': 'Enter a valid Kenyan mobile number.'}), 400
    subtotal = 0.0
    prepared_items = []
    for item in items:
        if not isinstance(item, dict):
            return jsonify({'error': 'Order items must be objects.'}), 400
        poster_id = item.get('poster_id')
        if poster_id is not None:
            if item.get('product_id') is not None:
                return jsonify({'error': 'An order item cannot be both a product and a menu poster.'}), 400
            if isinstance(poster_id, bool) or isinstance(item.get('quantity'), bool):
                return jsonify({'error': 'Menu poster and quantity must be valid integers.'}), 400
            try:
                poster_id = int(poster_id)
                quantity = int(item.get('quantity', 0) or 0)
            except (TypeError, ValueError):
                return jsonify({'error': 'Menu poster and quantity must be valid integers.'}), 400
            if poster_id <= 0 or quantity <= 0:
                return jsonify({'error': 'Menu poster and quantity must be greater than zero.'}), 400
            poster = MenuPoster.query.filter_by(
                id=poster_id,
                is_published=True,
                is_deleted=False,
            ).first()
            if poster is None:
                return jsonify({'error': 'The selected menu poster is no longer available.'}), 400
            unit_price = float(poster.price)
            line_total = unit_price * quantity
            subtotal += line_total
            prepared_items.append({
                'product': None,
                'poster': poster,
                'quantity': quantity,
                'unit_price': unit_price,
                'line_total': line_total,
                'variation': None,
            })
            continue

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
            if isinstance(variation_id, bool):
                return jsonify({'error': 'The selected product variation is invalid.'}), 400
            try:
                variation_id = int(variation_id)
            except (TypeError, ValueError):
                return jsonify({'error': 'The selected product variation is invalid.'}), 400
            variation = ProductVariation.query.filter_by(id=variation_id, product_id=product.id, is_active=True).first()
            if variation is None:
                return jsonify({'error': 'The selected product variation is not available.'}), 400
            if quantity > variation.stock_quantity:
                return jsonify({'error': f"Only {variation.stock_quantity} units of {variation.name} are available."}), 400
        elif str(product.unit).casefold() == 'kg':
            active_variations = ProductVariation.query.filter_by(
                product_id=product.id,
                is_active=True,
            ).count()
            if active_variations:
                return jsonify({'error': 'Select an available weight for this product.'}), 400
        unit_price = float(variation.selling_price if variation is not None else product.selling_price)
        line_total = unit_price * quantity
        subtotal += line_total
        prepared_items.append({
            'product': product,
            'poster': None,
            'quantity': quantity,
            'unit_price': unit_price,
            'line_total': line_total,
            'variation': variation,
        })

    discount = 0.0

    # --- Delivery location and fee (calculated server-side, never trusted from client) ---
    # Support both legacy destination_id and new GPS coordinates
    destination_id = payload.get('destination_id')
    customer_lat = payload.get('latitude')
    customer_lon = payload.get('longitude')
    
    destination = None
    zone = None
    delivery_fee = 0.0
    delivery_zone = ''
    destination_name = ''
    destination_type = ''
    destination_address = ''
    dispatch_hub = ''
    delivery_area = ''
    customer_distance_km = None
    customer_distance_miles = None
    customer_zone_number = None
    shop_latitude = None
    shop_longitude = None
    
    if customer_lat is not None and customer_lon is not None:
        # GPS-based delivery fee calculation
        try:
            customer_lat = float(customer_lat)
            customer_lon = float(customer_lon)
        except (TypeError, ValueError):
            return jsonify({'error': 'Invalid coordinates provided.'}), 400
        
        if not (-90 <= customer_lat <= 90) or not (-180 <= customer_lon <= 180):
            return jsonify({'error': 'Invalid coordinates.'}), 400
        
        try:
            delivery_result = calculate_delivery_zone(
                customer_lat,
                customer_lon,
                destination_name=str(payload.get('destination_name') or '').strip(),
                destination_address=str(payload.get('destination_address') or customer.get('instructions') or '').strip(),
                use_driving_distance=True,
            )
        except GoogleMapsError as error:
            return jsonify({'error': error.message, 'code': error.provider_status}), error.status_code
        
        if not delivery_result.within_max_radius:
            return jsonify({
                'error': f'Delivery location is outside the current delivery area (max {delivery_result.max_radius_miles} miles from shop).',
                'distance_miles': delivery_result.distance_miles,
                'max_radius_miles': delivery_result.max_radius_miles,
            }), 400
        
        delivery_fee = float(delivery_result.delivery_fee)
        delivery_zone = f"Zone {delivery_result.zone_number}"
        customer_distance_km = delivery_result.distance_km
        customer_distance_miles = delivery_result.distance_miles
        customer_zone_number = delivery_result.zone_number
        shop_latitude = delivery_result.shop_coordinates.latitude
        shop_longitude = delivery_result.shop_coordinates.longitude
        
        # Use customer-provided destination name and address from frontend
        destination_name = str(payload.get('destination_name') or '').strip()
        destination_address = str(payload.get('destination_address') or '').strip()
        
        # Fallback to additional_location_details or instructions if not provided
        if not destination_address:
            destination_address = str(payload.get('additional_location_details') or customer.get('instructions') or '').strip()
        if not destination_address:
            destination_address = f"GPS: {customer_lat:.6f}, {customer_lon:.6f}"
        if not destination_name:
            destination_name = destination_address
        
        destination_type = 'gps'
        delivery_area = f"Zone {delivery_result.zone_number} ({delivery_result.distance_miles:.1f} miles)"
        dispatch_hub = ''
        
    elif destination_id is not None:
        # Legacy destination-based delivery fee
        try:
            destination = db.session.get(DeliveryDestination, int(destination_id))
        except (TypeError, ValueError):
            destination = None
        if destination is None or not destination.is_active:
            return jsonify({'error': 'Selected delivery landmark is not recognized or is unavailable.'}), 400
        zone = destination.zone
        if zone is None or not zone.is_active:
            return jsonify({'error': 'Selected delivery landmark is not in an active delivery zone.'}), 400
        
        # If destination has coordinates, calculate driving distance for zone/fee
        if destination.latitude is not None and destination.longitude is not None:
            try:
                delivery_result = calculate_delivery_zone(
                    destination.latitude,
                    destination.longitude,
                    destination_name=destination.name,
                    destination_address=destination.address,
                    use_driving_distance=True,
                )
            except GoogleMapsError as error:
                return jsonify({'error': error.message, 'code': error.provider_status}), error.status_code
            
            if not delivery_result.within_max_radius:
                return jsonify({
                    'error': f'Delivery location is outside the current delivery area (max {delivery_result.max_radius_miles} miles from shop).',
                    'distance_miles': delivery_result.distance_miles,
                    'max_radius_miles': delivery_result.max_radius_miles,
                }), 400
            
            delivery_fee = float(delivery_result.delivery_fee)
            delivery_zone = f"Zone {delivery_result.zone_number}"
            customer_distance_km = delivery_result.distance_km
            customer_distance_miles = delivery_result.distance_miles
            customer_zone_number = delivery_result.zone_number
            shop_latitude = delivery_result.shop_coordinates.latitude
            shop_longitude = delivery_result.shop_coordinates.longitude
        else:
            # Fallback to zone-based fee
            delivery_fee = float(
                destination.fee_kes if destination.fee_kes is not None else zone.fee_kes
            )
            delivery_zone = zone.name
            customer_distance_km = None
            customer_distance_miles = None
            customer_zone_number = None
        
        destination_name = destination.name
        destination_type = destination.type
        destination_address = destination.address
        dispatch_hub = zone.dispatch_hub or ''
        delivery_area = str(payload.get('delivery_area') or customer.get('location') or zone.name)
    
    else:
        # No delivery location specified
        delivery_fee = 0.0
        delivery_zone = ''
        destination_name = ''
        destination_type = ''
        destination_address = ''
        dispatch_hub = ''
        delivery_area = ''
    
    additional_location_details = str(payload.get('additional_location_details') or customer.get('instructions') or '').strip()
    building_location_details = str(
        payload.get('building_location_details')
        or customer.get('building_location_details')
        or ''
    ).strip()
    if destination is not None:
        additional_location_details = additional_location_details or destination.name
    
    total = round(subtotal + delivery_fee - discount, 2)
    use_prepaid_balance = payload.get('use_prepaid_balance') is True
    prepaid_amount = payload.get('prepaid_amount')
    if prepaid_amount is not None:
        try:
            prepaid_amount = float(prepaid_amount)
        except (TypeError, ValueError):
            prepaid_amount = None
    prepaid_customer = None
    prepaid_wallet = None
    if use_prepaid_balance:
        prepaid_customer = customer_from_request()
        if prepaid_customer is None or not prepaid_customer.is_active:
            return jsonify({'error': 'Sign in to use your prepaid account.'}), 401
        if normalize_kenyan_phone(prepaid_customer.phone) != phone:
            return jsonify({'error': 'The prepaid account mobile number must match the checkout phone number.'}), 403
        prepaid_wallet = WalletAccount.query.filter_by(customer_id=prepaid_customer.id).with_for_update().first()
        if prepaid_wallet is None:
            return jsonify({'error': 'No prepaid account is available for this customer.'}), 404

        # Determine amount to deduct from wallet
        wallet_balance = float(prepaid_wallet.balance or 0)
        if wallet_balance < total:
            return jsonify({
                'error': 'Your account balance is insufficient for this purchase. Recharge your account or choose direct M-Pesa payment.',
                'available_balance': wallet_balance,
                'order_total': total,
            }), 402
        wallet_deduction = total

        if wallet_deduction <= 0:
            return jsonify({'error': 'No wallet balance available for deduction.'}), 400

    order_time = datetime.utcnow()
    temporary_order_number = f'TMP-{uuid4().hex}'
    order = Order(
        order_number=temporary_order_number,
        tracking_number=temporary_order_number,
        idempotency_key=idempotency_key or None,
        customer_name=name,
        customer_phone=phone,
        customer_email='',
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
        customer_latitude=customer_lat if 'customer_lat' in locals() else None,
        customer_longitude=customer_lon if 'customer_lon' in locals() else None,
        shop_latitude=shop_latitude,
        shop_longitude=shop_longitude,
        distance_km=customer_distance_km,
        distance_miles=customer_distance_miles,
        delivery_zone_number=customer_zone_number,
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

    for item in prepared_items:
        product = item['product']
        quantity = item['quantity']
        poster = item.get('poster')
        if poster is not None:
            db.session.add(OrderItem(
                order_id=order.id,
                menu_poster_id=poster.id,
                product_name=poster.title,
                quantity=quantity,
                unit_price=item['unit_price'],
                total_price=item['line_total'],
            ))
            continue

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

    if use_prepaid_balance and prepaid_wallet is not None:
        wallet_balance_before = float(prepaid_wallet.balance or 0)
        prepaid_wallet.balance = round(wallet_balance_before - wallet_deduction, 2)
        prepaid_wallet.total_spent = round(float(prepaid_wallet.total_spent or 0) + wallet_deduction, 2)
        prepaid_wallet.updated_at = datetime.utcnow()

        remaining_after_wallet = round(total - wallet_deduction, 2)
        order.payment_status = 'PAID'
        order.paid_at = datetime.utcnow()
        order.order_status = 'PENDING_CONFIRMATION'

        payment_reference = f"wallet_order_{order.id}"
        db.session.add(OrderPaymentVerification(
            order_id=order.id,
            payment_method='Account Balance',
            payment_reference=payment_reference,
            amount=wallet_deduction,
            verification_source='wallet_atomic',
            note=f'Paid using prepaid account balance. Remaining: {remaining_after_wallet}',
        ))
        db.session.add(WalletTransaction(
            account_id=prepaid_wallet.id,
            transaction_type='purchase_deduction',
            amount=-wallet_deduction,
            balance_before=wallet_balance_before,
            balance_after=prepaid_wallet.balance,
            reference_type='order',
            reference_id=str(order.id),
            description=f'Purchase payment for order {order.order_number}',
            status='completed',
        ))

    db.session.commit()
    checkout_customer = None
    auth_header = request.headers.get('Authorization', '')
    if auth_header.startswith('Bearer '):
        checkout_token = auth_header.split(' ', 1)[1].strip()
        checkout_customer = customer_for_token(checkout_token)
    if checkout_customer is None:
        phone_variants = {phone, f'+{phone}', f'0{phone[3:]}' if len(phone) >= 4 else ''}
        phone_variants.discard('')
        checkout_customer = Customer.query.filter(Customer.phone.in_(list(phone_variants))).first()
    if checkout_customer is not None:
        event_key = f'checkout-complete:{order.id}'
        existing_checkout_event = CustomerActivityEvent.query.filter_by(event_key=event_key).first()
        if existing_checkout_event is None:
            db.session.add(CustomerActivityEvent(
                customer_id=checkout_customer.id,
                event_type='checkout_complete',
                event_key=event_key,
                session_id=str(payload.get('session_id') or '')[:120] or None,
                order_id=order.id,
                success=True,
            ))
            db.session.commit()
    order_response = Order.query.get(order.id).to_dict()
    try:
        notify_order_created(order)
    except Exception:
        current_app.logger.exception(
            'order_notification_dispatch_failed order_id=%s order_number=%s',
            order.id,
            order.order_number,
        )
    return jsonify({'order': order_response}), 201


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
