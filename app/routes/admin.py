from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation

from flask import Blueprint, Response, current_app, jsonify, request, stream_with_context
from sqlalchemy import or_
from sqlalchemy.orm import joinedload
from sqlalchemy.exc import IntegrityError

from app.business_reset import (
    _verify_backup,
    business_reset_run_payload,
    execute_business_reset,
    prepare_business_reset,
)
from app.extensions import db
from app.models import (
    AnalyticsEvent,
    BusinessResetBackupChunk,
    BusinessResetRun,
    Category,
    Customer,
    CustomerActivityEvent,
    LoyaltyAccount,
    LoyaltySettings,
    LoyaltyTransaction,
    Order,
    OrderItem,
    OrderPaymentVerification,
    OrderStatusUpdate,
    OverviewBaseline,
    Product,
    get_cdn_url,
    Sale,
    StockMovement,
    WalletAccount,
)
from app.routes.auth import get_authenticated_admin
from app.routes.wallet import calculate_loyalty_points
from app.phone_numbers import normalize_kenyan_phone

admin_bp = Blueprint('admin', __name__, url_prefix='/api/admin')


def require_admin():
    auth = request.headers.get('Authorization', '')
    if not auth.startswith('Bearer '):
        current_app.logger.warning(
            'admin_authentication_failed path=%s reason=missing_bearer_token',
            request.path,
        )
        return False
    return get_authenticated_admin() is not None


@admin_bp.post('/analytics/events')
def track_public_admin_analytics():
    payload = request.get_json(silent=True) or {}
    event_type = str(payload.get('event_type') or 'page_view').strip().lower()[:50]
    visitor_id = str(payload.get('visitor_id') or '').strip()[:80]
    path = str(payload.get('path') or '/').strip()[:255]
    page_title = str(payload.get('page_title') or '').strip()[:255]
    if not visitor_id:
        return jsonify({'error': 'A visitor identifier is required.'}), 400
    allowed = {
        'page_view', 'homepage_view', 'shop_view', 'category_view',
        'product_view', 'menu_view', 'account_view', 'loyalty_view',
        'checkout_start', 'customer_activity',
    }
    if event_type not in allowed:
        event_type = 'customer_activity'

    customer_id = None
    auth = request.headers.get('Authorization', '')
    if auth.startswith('Bearer '):
        token = auth.split(' ', 1)[1].strip()
        from app.routes.customer_auth import get_customer_from_token
        customer = get_customer_from_token(token)
        if customer is not None:
            customer_id = customer.id

    event = AnalyticsEvent(
        event_type=event_type,
        visitor_id=visitor_id,
        customer_id=customer_id,
        country='Kenya',
        path=path,
        page_title=page_title,
    )
    db.session.add(event)
    db.session.commit()
    return jsonify({'tracked': True}), 201


@admin_bp.post('/analytics/reset')
def reset_admin_analytics():
    if not require_admin():
        return jsonify({'error': 'Unauthorized'}), 401
    AnalyticsEvent.query.delete()
    baseline = db.session.get(OverviewBaseline, 1)
    if baseline is None:
        db.session.add(OverviewBaseline(id=1, created_at=datetime.utcnow()))
    else:
        baseline.created_at = datetime.utcnow()
    db.session.commit()
    return jsonify({'reset': True, 'baseline_at': datetime.utcnow().isoformat()})


@admin_bp.get('/analytics/report')
def get_admin_analytics_report():
    if not require_admin():
        return jsonify({'error': 'Unauthorized'}), 401
    baseline = initialize_overview_baseline()
    start = baseline.created_at
    overview = build_overview_report()

    events = AnalyticsEvent.query.filter(
        AnalyticsEvent.created_at >= start,
    ).all()
    unique_visitors = len({event.visitor_id for event in events if event.visitor_id})
    unique_customers = len({
        event.customer_id for event in events
        if event.customer_id is not None
    })
    day_start = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    chart = []
    for offset in range(6, -1, -1):
        chart_day = day_start - timedelta(days=offset)
        count = sum(
            1 for event in events
            if event.created_at is not None
            and chart_day <= event.created_at < chart_day + timedelta(days=1)
        )
        chart.append({'date': chart_day.date().isoformat(), 'visitors': count})

    return jsonify({
        'overview': overview,
        'visitor_analytics': {
            'unique_visitors': unique_visitors,
            'registered_customers': unique_customers,
            'customer_activity_events': len(events),
            'returning_visitors': max(
                0,
                len([
                    visitor_id for visitor_id in {
                        event.visitor_id for event in events
                    }
                    if sum(1 for event in events if event.visitor_id == visitor_id) > 1
                ]),
            ),
            'chart': chart,
            'location': {'country': 'Kenya', 'visitors': unique_visitors},
        },
    })


@admin_bp.get('/analytics/customer-activity')
def get_customer_activity_analytics():
    if not require_admin():
        return jsonify({'error': 'Unauthorized'}), 401

    page = max(request.args.get('page', 1, type=int), 1)
    per_page = min(max(request.args.get('per_page', 20, type=int), 1), 100)
    search = str(request.args.get('search') or '').strip().lower()

    query = Customer.query
    if search:
        pattern = f'%{search}%'
        query = query.filter(
            or_(
                db.func.lower(Customer.full_name).like(pattern),
                db.func.lower(db.func.coalesce(Customer.phone, '')).like(pattern),
                db.func.lower(db.func.coalesce(Customer.email, '')).like(pattern),
            )
        )

    pagination = query.order_by(Customer.created_at.desc(), Customer.id.desc()).paginate(
        page=page,
        per_page=per_page,
        error_out=False,
    )

    rows = []
    for customer in pagination.items:
        activity_events = CustomerActivityEvent.query.filter_by(customer_id=customer.id).all()
        login_events = [
            event for event in activity_events
            if event.event_type == 'login' and event.success
        ]
        checkout_events = [
            event for event in activity_events
            if event.event_type == 'checkout_start'
        ]
        registration_event = next(
            (event for event in activity_events if event.event_type == 'registration'),
            None,
        )

        normalized_phone = normalize_kenyan_phone(customer.phone)
        phone_variants = {
            customer.phone,
            normalized_phone,
            f'+{normalized_phone}' if normalized_phone else '',
            f'0{normalized_phone[3:]}' if normalized_phone and len(normalized_phone) >= 4 else '',
        }
        phone_variants.discard('')
        customer_orders = Order.query.filter(Order.customer_phone.in_(list(phone_variants))).all()
        last_order = max(
            (order.created_at for order in customer_orders if order.created_at),
            default=None,
        )

        event_dates = [event.created_at for event in activity_events if event.created_at]
        if last_order is not None:
            event_dates.append(last_order)
        last_activity = max(event_dates, default=None)

        rows.append({
            'customer_id': customer.id,
            'customer_name': customer.full_name,
            'phone': customer.phone,
            'email': customer.email,
            'registration_date': customer.created_at.isoformat() if customer.created_at else None,
            'first_time_signup': bool(registration_event is not None),
            'prepaid_account': bool(WalletAccount.query.filter_by(customer_id=customer.id).first()),
            'loyalty_account': bool(LoyaltyAccount.query.filter_by(customer_id=customer.id).first()),
            'total_login_count': len(login_events),
            'last_login': max(
                (event.created_at for event in login_events if event.created_at),
                default=None,
            ).isoformat() if login_events and max(
                (event.created_at for event in login_events if event.created_at),
                default=None,
            ) else None,
            'total_checkout_visits': len(checkout_events),
            'total_orders': len(customer_orders),
            'last_activity': last_activity.isoformat() if last_activity else None,
            'account_status': 'Active' if customer.is_active else 'Inactive',
        })

    return jsonify({
        'customers': rows,
        'total': pagination.total,
        'pages': pagination.pages,
        'page': pagination.page,
        'per_page': pagination.per_page,
    })


def initialize_overview_baseline():
    baseline = db.session.get(OverviewBaseline, 1)
    if baseline is not None:
        return baseline

    db.session.add(OverviewBaseline(id=1))
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        baseline = db.session.get(OverviewBaseline, 1)
        if baseline is None:
            raise
        return baseline
    return db.session.get(OverviewBaseline, 1)


def build_overview_report():
    baseline = initialize_overview_baseline()
    start = baseline.created_at
    now = datetime.utcnow()
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    week_start = day_start - timedelta(days=day_start.weekday())
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    previous_week_start = week_start - timedelta(days=7)
    cancelled_states = {'CANCELLED', 'CANCELED'}
    pending_states = {'PENDING', 'PENDING_CONFIRMATION', 'AWAITING_PAYMENT'}
    test_sources = {'TEST', 'DEMO', 'SANDBOX'}

    orders = Order.query.options(
        joinedload(Order.items),
        joinedload(Order.payment_verifications),
    ).filter(
        Order.created_at >= start,
    ).order_by(Order.created_at.desc()).all()
    orders = [
        order for order in orders
        if str(order.source or '').upper() not in test_sources
        and not str(order.order_number or '').upper().startswith(('TEST-', 'DEMO-', 'SANDBOX-'))
        and not str(order.idempotency_key or '').upper().startswith(('TEST-', 'DEMO-', 'SANDBOX-'))
    ]
    sales = Sale.query.options(joinedload(Sale.items)).filter(
        Sale.created_at >= start,
        Sale.sale_status == 'COMPLETED',
    ).all()
    sales = [
        sale for sale in sales
        if str(sale.source or '').upper() not in test_sources
        and not str(sale.receipt_number or '').upper().startswith(('TEST-', 'DEMO-', 'SANDBOX-'))
        and not str(sale.payment_reference or '').upper().startswith(('TEST-', 'DEMO-', 'SANDBOX-'))
    ]
    seen_sale_references = set()
    deduplicated_sales = []
    for sale in sales:
        reference = str(sale.payment_reference or '').strip().upper()
        if reference and reference in seen_sale_references:
            continue
        if reference:
            seen_sale_references.add(reference)
        deduplicated_sales.append(sale)
    sales = deduplicated_sales

    verified_payment_totals = {
        order.id: round(sum(float(payment.amount or 0) for payment in order.payment_verifications), 2)
        for order in orders
    }
    paid_orders = [
        order for order in orders
        if verified_payment_totals.get(order.id, 0) >= round(float(order.total or 0), 2)
        and float(order.total or 0) > 0
    ]
    revenue_entries = [
        (order.created_at, verified_payment_totals[order.id], order.items)
        for order in orders
        if verified_payment_totals.get(order.id, 0) > 0
    ] + [
        (sale.created_at, float(sale.total or 0), sale.items)
        for sale in sales
    ]
    total_revenue = sum(amount for _, amount, _ in revenue_entries)

    def revenue_between(period_start, period_end=None):
        return sum(
            amount for created_at, amount, _ in revenue_entries
            if created_at is not None
            and created_at >= period_start
            and (period_end is None or created_at < period_end)
        )

    current_week_revenue = revenue_between(week_start, week_start + timedelta(days=7))
    previous_week_revenue = revenue_between(previous_week_start, week_start)
    sales_growth = (
        ((current_week_revenue - previous_week_revenue) / previous_week_revenue) * 100
        if previous_week_revenue > 0 else 0
    )
    completed_orders = [
        order for order in orders
        if str(order.order_status or '').upper() in {'COMPLETED', 'DELIVERED'}
    ]
    cancelled_orders = [
        order for order in orders
        if str(order.order_status or '').upper() in cancelled_states
    ]
    pending_orders = [
        order for order in orders
        if str(order.order_status or '').upper() in pending_states
        or str(order.payment_status or '').upper() in pending_states
    ]

    customer_phones = {
        str(phone).strip()
        for phone in (
            [customer.phone for customer in Customer.query.filter(Customer.created_at >= start).all()]
            + [order.customer_phone for order in orders]
        )
        if phone and str(phone).strip()
    }
    product_totals = {}
    for _, _, items in revenue_entries:
        for item in items:
            product_totals[item.product_name] = product_totals.get(item.product_name, 0) + int(item.quantity or 0)
    top_products = sorted(product_totals.items(), key=lambda item: (-item[1], item[0]))[:5]

    category_totals = {
        'Raw Fish Butchery': {'units': 0, 'revenue': 0.0},
        'Cooked Fish and Kraft Kitchen': {'units': 0, 'revenue': 0.0},
        'Combos and Snacks': {'units': 0, 'revenue': 0.0},
        'Others': {'units': 0, 'revenue': 0.0},
    }
    for order in orders:
        for item in order.items:
            if not item.product_id:
                continue
            product = db.session.get(Product, item.product_id)
            source_category = str(product.category if product and product.category else '').strip()
            normalized = 'Others'
            if source_category.lower() in {'raw fish butchery', 'fish butchery', 'raw fish'}:
                normalized = 'Raw Fish Butchery'
            elif 'cooked' in source_category.lower() or 'kraft' in source_category.lower():
                normalized = 'Cooked Fish and Kraft Kitchen'
            elif 'combo' in source_category.lower() or 'snack' in source_category.lower():
                normalized = 'Combos and Snacks'
            category_totals[normalized]['units'] += int(item.quantity or 0)
            category_totals[normalized]['revenue'] += float(item.total_price or 0)

    recent_orders = [{
        'order_number': order.order_number,
        'customer_name': order.customer_name or 'Customer',
        'total': float(order.total or 0),
        'order_status': order.order_status,
        'payment_status': order.payment_status,
        'created_at': order.created_at.isoformat() if order.created_at else None,
    } for order in orders[:5]]
    recent_activity = [{
        'order_number': update.order.order_number if update.order else '',
        'status': update.status,
        'note': update.note or '',
        'created_at': update.created_at.isoformat() if update.created_at else None,
    } for update in OrderStatusUpdate.query.join(Order).filter(
        Order.created_at >= start,
        OrderStatusUpdate.created_at >= start,
    ).order_by(OrderStatusUpdate.created_at.desc()).limit(10).all()]
    chart = []
    for offset in range(6, -1, -1):
        chart_day = day_start - timedelta(days=offset)
        chart.append({
            'date': chart_day.date().isoformat(),
            'revenue': revenue_between(chart_day, chart_day + timedelta(days=1)),
        })

    return {
        'baseline_at': start.isoformat(),
        'generated_at': now.isoformat(),
        'currency': 'KES',
        'total_revenue': total_revenue,
        'total_sales': total_revenue,
        'confirmed_revenue': total_revenue,
        'completed_sales_count': len(completed_orders) + len(sales),
        'completed_sales_total': sum(float(order.total or 0) for order in completed_orders)
        + sum(float(sale.total or 0) for sale in sales),
        'total_orders': len(orders),
        'verified_online_orders': len(paid_orders),
        'partially_paid_online_orders': sum(
            0 < verified_payment_totals.get(order.id, 0) < round(float(order.total or 0), 2)
            for order in orders
        ),
        'total_pos_sales': len(sales),
        'total_products_sold': sum(quantity for quantity in product_totals.values()),
        'total_customers': len(customer_phones),
        'pending_orders': len(pending_orders),
        'completed_orders': len(completed_orders),
        'cancelled_orders': len(cancelled_orders),
        'average_order_value': total_revenue / len(revenue_entries) if revenue_entries else 0,
        'daily_revenue': revenue_between(day_start),
        'weekly_revenue': revenue_between(week_start),
        'monthly_revenue': revenue_between(month_start),
        'sales_growth_percent': sales_growth,
        'recent_activity': recent_activity,
        'recent_orders': recent_orders,
        'sales_chart': chart,
        'top_selling_products': [
            {'product_name': name, 'quantity_sold': quantity}
            for name, quantity in top_products
        ],
        'category_sales': [
            {'category': name, 'units': values['units'], 'revenue': round(values['revenue'], 2)}
            for name, values in category_totals.items()
        ],
    }


@admin_bp.before_request
def guard_admin():
    if request.method == 'OPTIONS':
        return None
    if request.path.startswith('/api/admin/') and request.path not in {
        '/api/admin/content/hero',
        '/api/admin/analytics/events',
    }:
        if not require_admin():
            return jsonify({'error': 'Unauthorized'}), 401


@admin_bp.post('/business-reset/prepare')
def prepare_admin_business_reset():
    admin = get_authenticated_admin()
    if admin is None:
        return jsonify({'error': 'Unauthorized'}), 401
    payload = request.get_json(silent=True) or {}
    result, status = prepare_business_reset(
        admin,
        payload.get('request_id'),
        payload.get('inventory_reset', False),
    )
    return jsonify(result), status


@admin_bp.get('/business-reset/<run_id>')
def get_admin_business_reset(run_id):
    admin = get_authenticated_admin()
    if admin is None:
        return jsonify({'error': 'Unauthorized'}), 401
    run = BusinessResetRun.query.filter_by(id=run_id, admin_id=admin.id).first()
    if run is None:
        return jsonify({'error': 'Reset preparation not found.'}), 404
    return jsonify({'run': business_reset_run_payload(run)})


@admin_bp.post('/business-reset/<run_id>/execute')
def execute_admin_business_reset(run_id):
    admin = get_authenticated_admin()
    if admin is None:
        return jsonify({'error': 'Unauthorized'}), 401
    payload = request.get_json(silent=True) or {}
    result, status = execute_business_reset(admin, run_id, payload.get('confirmation'))
    return jsonify(result), status


@admin_bp.get('/business-reset/<run_id>/backup')
def download_admin_business_reset_backup(run_id):
    admin = get_authenticated_admin()
    if admin is None:
        return jsonify({'error': 'Unauthorized'}), 401
    run = BusinessResetRun.query.filter_by(id=run_id, admin_id=admin.id).first()
    if run is None or not run.backup_sha256:
        return jsonify({'error': 'Verified reset backup not found.'}), 404
    try:
        if not _verify_backup(run.id, run.backup_sha256):
            return jsonify({'error': 'Stored backup verification failed.'}), 500
    except Exception:
        current_app.logger.exception('Could not verify requested business reset backup')
        return jsonify({'error': 'Stored backup verification failed.'}), 500

    def iter_backup_chunks():
        chunks = db.session.query(BusinessResetBackupChunk.data).filter_by(
            run_id=run.id
        ).order_by(BusinessResetBackupChunk.chunk_index).yield_per(10)
        for (chunk,) in chunks:
            yield bytes(chunk)

    response = Response(
        stream_with_context(iter_backup_chunks()),
        mimetype='application/gzip',
        headers={
            'Content-Disposition': f'attachment; filename="pazuri-business-reset-{run.id}.jsonl.gz"',
            'Cache-Control': 'no-store',
            'X-Content-Type-Options': 'nosniff',
        },
    )
    return response


@admin_bp.get('/orders')
def admin_orders():
    orders = [order.to_dict(include_admin_details=True) for order in Order.query.options(
        joinedload(Order.items),
        joinedload(Order.status_updates),
        joinedload(Order.payment_verifications),
    ).order_by(Order.created_at.desc()).all()]
    return jsonify({'orders': orders})


@admin_bp.get('/orders/<int:order_id>')
def admin_order_detail(order_id):
    if get_authenticated_admin() is None:
        return jsonify({'error': 'Unauthorized'}), 401
    order = Order.query.options(
        joinedload(Order.items),
        joinedload(Order.status_updates),
        joinedload(Order.payment_verifications),
    ).filter_by(id=order_id).first()
    if order is None:
        return jsonify({'error': 'Order not found.'}), 404

    payload = order.to_dict(include_admin_details=True)
    product_ids = [
        item.product_id for item in order.items
        if item.product_id is not None
    ]
    products = {
        product.id: product
        for product in Product.query.filter(Product.id.in_(product_ids)).all()
    } if product_ids else {}
    payload['items'] = [
        {
            **item.to_dict(),
            'product_image_url': get_cdn_url(products[item.product_id].image_url or '') if item.product_id in products else '',
            'product_unit': products[item.product_id].unit if item.product_id in products else '',
        }
        for item in order.items
    ]
    phone = normalize_kenyan_phone(order.customer_phone)
    phone_variants = [order.customer_phone, phone, f'+{phone}', f'0{phone[3:]}' ] if phone else [order.customer_phone]
    customer = Customer.query.filter(Customer.phone.in_(phone_variants)).first()
    payload['customer_email'] = customer.email if customer and customer.email else ''
    response = jsonify({'order': payload})
    response.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
    return response


@admin_bp.get('/overview')
def admin_overview():
    response = jsonify({'overview': build_overview_report()})
    response.headers['Cache-Control'] = 'no-store, max-age=0'
    return response


@admin_bp.put('/orders/<int:order_id>/status')
def update_order_status(order_id):
    order = Order.query.get_or_404(order_id)
    payload = request.get_json(silent=True) or {}
    if 'payment_status' in payload:
        return jsonify({'error': 'Payment status must not be changed without a verified payment record.'}), 400
    allowed_statuses = {
        'PENDING_CONFIRMATION',
        'ACCEPTED',
        'PROCESSING',
        'PREPARING',
        'READY',
        'DISPATCHED',
        'OUT_FOR_DELIVERY',
        'DELIVERED',
        'COMPLETED',
        'CANCELLED',
    }
    next_status = str(payload.get('status') or '').strip().upper()
    if next_status not in allowed_statuses:
        return jsonify({'error': 'Choose a supported fulfillment status.'}), 400
    admin = get_authenticated_admin()
    note = str(payload.get('note') or '').strip()
    if len(note) > 500:
        return jsonify({'error': 'Status note must be 500 characters or fewer.'}), 400
    order.order_status = next_status
    if 'whatsapp_status' in payload:
        order.whatsapp_status = str(payload['whatsapp_status'])
    db.session.add(OrderStatusUpdate(
        order_id=order.id,
        status=order.order_status,
        note=note,
        admin_id=admin.id,
    ))
    db.session.commit()
    return jsonify({'order': order.to_dict(include_admin_details=True)})


@admin_bp.post('/orders/<int:order_id>/payments/verify')
def verify_order_payment(order_id):
    admin = get_authenticated_admin()
    order = Order.query.filter_by(id=order_id).with_for_update().first()
    if order is None:
        return jsonify({'error': 'Order not found.'}), 404
    if str(order.order_status or '').upper() in {'CANCELLED', 'CANCELED'}:
        return jsonify({'error': 'A cancelled order cannot receive a payment verification.'}), 400

    payload = request.get_json(silent=True) or {}
    payment_method = str(payload.get('payment_method') or '').strip()
    if payment_method not in {'M-Pesa', 'Cash', 'Card'}:
        return jsonify({'error': 'Choose M-Pesa, Cash, or Card.'}), 400
    reference = str(payload.get('payment_reference') or '').strip().upper() or None
    if payment_method == 'M-Pesa' and not reference:
        return jsonify({'error': 'An M-Pesa transaction reference is required.'}), 400
    if payload.get('confirm_receipt') is not True:
        return jsonify({'error': 'Confirm that the payment was received before approving it.'}), 400
    note = str(payload.get('note') or '').strip()
    if len(note) > 500:
        return jsonify({'error': 'Payment note must be 500 characters or fewer.'}), 400
    try:
        amount = Decimal(str(payload.get('amount')))
        amount = amount.quantize(Decimal('0.01'))
    except (InvalidOperation, TypeError, ValueError):
        return jsonify({'error': 'Enter a valid payment amount.'}), 400
    if amount <= 0:
        return jsonify({'error': 'Payment amount must be greater than zero.'}), 400

    previous_reference = None
    if reference:
        previous_reference = OrderPaymentVerification.query.filter_by(payment_reference=reference).first()
    if previous_reference is not None:
        return jsonify({'error': 'This payment reference has already been recorded.'}), 409

    amount_paid = sum(float(payment.amount or 0) for payment in order.payment_verifications)
    amount_due = max(0.0, round(float(order.total or 0) - amount_paid, 2))
    if amount_due <= 0:
        return jsonify({'error': 'This order is already fully paid.'}), 409
    if amount > Decimal(str(amount_due)):
        return jsonify({'error': f'Payment cannot exceed the remaining balance of KSh {amount_due:,.2f}.'}), 400

    verification = OrderPaymentVerification(
        order_id=order.id,
        payment_method=payment_method,
        payment_reference=reference,
        amount=float(amount),
        verification_source='manual_admin',
        note=note,
        verified_by=admin.id,
    )
    db.session.add(verification)
    new_amount_paid = round(amount_paid + float(amount), 2)
    was_fully_paid = amount_paid >= round(float(order.total or 0), 2)
    will_be_fully_paid = new_amount_paid >= round(float(order.total or 0), 2)
    order.payment_status = 'PAID' if will_be_fully_paid else 'PARTIALLY_PAID'
    db.session.add(OrderStatusUpdate(
        order_id=order.id,
        status=order.order_status,
        note=f'Payment verified: KSh {float(amount):,.2f} via {payment_method}.',
        admin_id=admin.id,
    ))

    # Award loyalty points when order becomes fully paid
    if not was_fully_paid and will_be_fully_paid:
        # Find the customer by phone
        customer = Customer.query.filter_by(phone=normalize_kenyan_phone(order.customer_phone)).first()
        if customer and customer.is_active:
            loyalty_account = LoyaltyAccount.query.filter_by(customer_id=customer.id).with_for_update().first()
            if loyalty_account and loyalty_account.is_active:
                points_earned = calculate_loyalty_points(float(order.total or 0))
                if points_earned > 0:
                    # Check if points already awarded for this order
                    existing = LoyaltyTransaction.query.filter_by(
                        account_id=loyalty_account.id,
                        reference_type='order',
                        reference_id=str(order.id),
                        transaction_type='earned',
                    ).first()
                    if not existing:
                        loyalty_account.available_points += points_earned
                        loyalty_account.total_earned += points_earned
                        loyalty_account.last_activity_at = datetime.utcnow()

                        loyalty_tx = LoyaltyTransaction(
                            account_id=loyalty_account.id,
                            transaction_type='earned',
                            points=points_earned,
                            balance_after=loyalty_account.available_points,
                            reference_type='order',
                            reference_id=str(order.id),
                            description=f'Earned {points_earned} points from order {order.order_number}',
                            order_amount=float(order.total or 0),
                        )
                        db.session.add(loyalty_tx)

    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify({'error': 'This payment reference has already been recorded.'}), 409
    return jsonify({
        'payment': verification.to_dict(),
        'order': order.to_dict(include_admin_details=True),
    })


@admin_bp.delete('/orders/<int:order_id>')
def cancel_order(order_id):
    order = Order.query.get_or_404(order_id)
    admin = get_authenticated_admin()
    
    # Check if order was paid with wallet and refund if needed
    wallet_payments = OrderPaymentVerification.query.filter_by(
        order_id=order.id,
        payment_method='Account Balance',
        verification_source='wallet_atomic'
    ).all()
    
    if wallet_payments:
        # Find the wallet transaction and refund
        for payment in wallet_payments:
            # Check if already refunded
            existing_refund = WalletTransaction.query.filter_by(
                reference_type='order_refund',
                reference_id=str(order.id)
            ).first()
            if not existing_refund:
                # Get wallet and refund
                customer = Customer.query.filter_by(phone=normalize_kenyan_phone(order.customer_phone)).first()
                if customer:
                    wallet = WalletAccount.query.filter_by(customer_id=customer.id).with_for_update().first()
                    if wallet:
                        refund_amount = float(payment.amount or 0)
                        wallet.balance = round(float(wallet.balance or 0) + refund_amount, 2)
                        wallet.updated_at = datetime.utcnow()
                        
                        db.session.add(WalletTransaction(
                            account_id=wallet.id,
                            transaction_type='refund',
                            amount=refund_amount,
                            balance_after=wallet.balance,
                            reference_type='order_refund',
                            reference_id=str(order.id),
                            description=f'Refund for cancelled order {order.order_number}',
                            status='completed',
                            admin_id=admin.id,
                        ))
                        
                        # Also create a reversal payment verification
                        db.session.add(OrderPaymentVerification(
                            order_id=order.id,
                            payment_method='Account Balance Refund',
                            payment_reference=f'REFUND-{order.id}',
                            amount=-refund_amount,
                            verification_source='wallet_atomic',
                            note=f'Wallet refund for cancelled order {order.order_number}',
                            verified_by=admin.id,
                        ))
    
    order.order_status = 'CANCELLED'
    db.session.add(OrderStatusUpdate(
        order_id=order.id,
        status='CANCELLED',
        note='Order cancelled by administrator.',
        admin_id=admin.id,
    ))
    db.session.commit()
    return jsonify({'deleted': True, 'order': order.to_dict(include_admin_details=True)})


@admin_bp.get('/inventory')
def list_inventory():
    products = [product.to_dict() for product in Product.query.order_by(Product.name).all()]
    return jsonify({'products': products})


@admin_bp.post('/inventory/adjustments')
def adjust_inventory():
    payload = request.get_json(silent=True) or {}
    product_id = payload.get('product_id')
    quantity_change = int(payload.get('quantity_change', 0))
    reason = payload.get('reason', 'manual-adjustment')
    product = Product.query.get_or_404(product_id)
    before = product.stock_quantity
    product.stock_quantity += quantity_change
    product.stock_quantity = max(0, product.stock_quantity)
    product.updated_at = datetime.utcnow()
    movement = StockMovement(
        product_id=product.id,
        product_sku=product.sku,
        product_name=product.name,
        movement_type='adjustment' if quantity_change >= 0 else 'removal',
        quantity_before=before,
        quantity_changed=quantity_change,
        quantity_after=product.stock_quantity,
        reason=reason,
        reference_type='inventory-adjustment',
        reference_id=str(product.id),
        user_id='admin',
    )
    db.session.add(movement)
    db.session.commit()
    return jsonify({'product': product.to_dict(), 'movement': {
        'product_id': product.id,
        'quantity_changed': quantity_change,
        'quantity_after': product.stock_quantity,
    }})


@admin_bp.get('/inventory/movements')
def inventory_movements():
    movements = []
    for movement in StockMovement.query.order_by(StockMovement.created_at.desc()).all():
        movements.append({
            'id': movement.id,
            'product_id': movement.product_id,
            'product_sku': movement.product_sku,
            'product_name': movement.product_name,
            'movement_type': movement.movement_type,
            'quantity_before': movement.quantity_before,
            'quantity_changed': movement.quantity_changed,
            'quantity_after': movement.quantity_after,
            'reason': movement.reason,
            'created_at': movement.created_at.isoformat() if movement.created_at else None,
        })
    return jsonify({'movements': movements})


@admin_bp.get('/inventory/low-stock')
def low_stock():
    products = [product.to_dict() for product in Product.query.filter(Product.stock_quantity <= Product.minimum_stock).all()]
    return jsonify({'products': products})


@admin_bp.get('/sales')
def admin_sales():
    sales = [sale.to_dict() for sale in Sale.query.options(joinedload(Sale.items)).order_by(Sale.created_at.desc()).all()]
    return jsonify({'sales': sales})


@admin_bp.get('/reports/sales')
def sales_report():
    overview = build_overview_report()
    response = jsonify({'report': {
        'total_sales': overview['total_sales'],
        'total_online_orders': overview['verified_online_orders'],
        'total_pos_sales': overview['total_pos_sales'],
        'daily_sales': overview['daily_revenue'],
        'weekly_sales': overview['weekly_revenue'],
        'monthly_sales': overview['monthly_revenue'],
        'best_selling_products': [
            [item['product_name'], item['quantity_sold']]
            for item in overview['top_selling_products']
        ],
        'current_stock_levels': {
            product.name: product.stock_quantity
            for product in Product.query.order_by(Product.name).all()
        },
        'total_products': Product.query.count(),
    }})
    response.headers['Cache-Control'] = 'no-store, max-age=0'
    return response


@admin_bp.get('/reports/inventory')
def inventory_report():
    total_value = sum(float(product.selling_price * product.stock_quantity) for product in Product.query.all())
    return jsonify({'report': {'total_inventory_value': total_value}})


@admin_bp.get('/reports/products')
def product_report():
    products = [product.to_dict() for product in Product.query.all()]
    return jsonify({'products': products})


@admin_bp.get('/reports/payment-methods')
def payment_report():
    cash = sum(float(sale.total) for sale in Sale.query.filter_by(payment_method='Cash').all())
    mpesa = sum(float(sale.total) for sale in Sale.query.filter_by(payment_method='M-Pesa').all())
    card = sum(float(sale.total) for sale in Sale.query.filter_by(payment_method='Card').all())
    return jsonify({'report': {'cash': cash, 'mpesa': mpesa, 'card': card, 'other': 0}})
