from datetime import datetime, timedelta

from flask import Blueprint, Response, current_app, jsonify, request, stream_with_context
from sqlalchemy.orm import joinedload

from app.business_reset import (
    _verify_backup,
    business_reset_run_payload,
    execute_business_reset,
    prepare_business_reset,
)
from app.extensions import db
from app.models import (
    BusinessResetBackupChunk,
    BusinessResetRun,
    Order,
    OrderItem,
    OrderStatusUpdate,
    Product,
    Sale,
    SaleItem,
    StockMovement,
    WhatsAppMessage,
)
from app.routes.auth import get_authenticated_admin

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


@admin_bp.before_request
def guard_admin():
    if request.method == 'OPTIONS':
        return None
    if request.path.startswith('/api/admin/') and request.path not in {'/api/admin/content/hero'}:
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
    orders = [order.to_dict() for order in Order.query.options(joinedload(Order.items), joinedload(Order.status_updates)).order_by(Order.created_at.desc()).all()]
    return jsonify({'orders': orders})


@admin_bp.put('/orders/<int:order_id>/status')
def update_order_status(order_id):
    order = Order.query.get_or_404(order_id)
    payload = request.get_json(silent=True) or {}
    order.order_status = payload.get('status', order.order_status)
    order.whatsapp_status = payload.get('whatsapp_status', order.whatsapp_status)
    if 'payment_status' in payload:
        return jsonify({'error': 'Payment status must not be changed without a verified payment record.'}), 400
    db.session.add(OrderStatusUpdate(
        order_id=order.id,
        status=order.order_status,
        note=str(payload.get('note') or ''),
    ))
    db.session.commit()
    return jsonify({'order': order.to_dict()})


@admin_bp.delete('/orders/<int:order_id>')
def cancel_order(order_id):
    order = Order.query.get_or_404(order_id)
    order.order_status = 'CANCELLED'
    order.payment_status = 'CANCELLED'
    db.session.commit()
    return jsonify({'deleted': True, 'order': order.to_dict()})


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
    completed_sales = Sale.query.filter_by(sale_status='COMPLETED').all()
    completed_orders = Order.query.filter(Order.order_status.notin_(['CANCELLED', 'PENDING_CONFIRMATION', 'PENDING'])).all()
    now = datetime.utcnow()
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    week_start = day_start - timedelta(days=(day_start.weekday() + 1) % 7)
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    total_online = sum(float(order.total) for order in completed_orders)
    total_pos = sum(float(sale.total) for sale in completed_sales)
    best_selling = {}
    for item in OrderItem.query.all():
        best_selling[item.product_name] = best_selling.get(item.product_name, 0) + item.quantity
    for item in SaleItem.query.all():
        best_selling[item.product_name] = best_selling.get(item.product_name, 0) + item.quantity

    report = {
        'total_sales': total_online + total_pos,
        'total_online_orders': len(completed_orders),
        'total_pos_sales': len(completed_sales),
        'daily_sales': sum(float(sale.total) for sale in completed_sales if sale.created_at and sale.created_at >= day_start) + sum(float(order.total) for order in completed_orders if order.created_at and order.created_at >= day_start),
        'weekly_sales': sum(float(sale.total) for sale in completed_sales if sale.created_at and sale.created_at >= week_start) + sum(float(order.total) for order in completed_orders if order.created_at and order.created_at >= week_start),
        'monthly_sales': sum(float(sale.total) for sale in completed_sales if sale.created_at and sale.created_at >= month_start) + sum(float(order.total) for order in completed_orders if order.created_at and order.created_at >= month_start),
        'best_selling_products': sorted(best_selling.items(), key=lambda pair: pair[1], reverse=True)[:5],
        'current_stock_levels': {product.name: product.stock_quantity for product in Product.query.order_by(Product.name).all()},
        'total_products': Product.query.count(),
    }
    return jsonify({'report': report})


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


@admin_bp.post('/overview/clear-test-orders')
def admin_clear_test_orders():
    admin = get_authenticated_admin()
    if admin is None:
        return jsonify({'error': 'Unauthorized'}), 401
    payload = request.get_json(silent=True) or {}
    confirmation = payload.get('confirmation')
    if confirmation != 'CLEAR TEST ORDERS':
        return jsonify({'error': 'Please confirm with "CLEAR TEST ORDERS".'}), 400
    
    # Delete orders that are clearly test orders (e.g., specific order numbers or status)
    # For safety, only delete orders with status PENDING_CONFIRMATION or CANCELLED that have test-like patterns
    test_orders = Order.query.filter(
        Order.order_status.in_(['PENDING_CONFIRMATION', 'CANCELLED']),
        Order.order_number.like('TEST-%')
    ).all()
    
    deleted_count = 0
    for order in test_orders:
        OrderItem.query.filter_by(order_id=order.id).delete()
        OrderStatusUpdate.query.filter_by(order_id=order.id).delete()
        WhatsAppMessage.query.filter_by(order_id=order.id).delete()
        db.session.delete(order)
        deleted_count += 1
    
    db.session.commit()
    return jsonify({'deleted_count': deleted_count, 'message': f'Cleared {deleted_count} test orders.'}), 200


@admin_bp.post('/overview/clear-test-activity')
def admin_clear_test_activity():
    admin = get_authenticated_admin()
    if admin is None:
        return jsonify({'error': 'Unauthorized'}), 401
    payload = request.get_json(silent=True) or {}
    confirmation = payload.get('confirmation')
    if confirmation != 'CLEAR TEST ACTIVITY':
        return jsonify({'error': 'Please confirm with "CLEAR TEST ACTIVITY".'}), 400
    
    # Clear WhatsApp messages that are not linked to real orders
    deleted_whatsapp = WhatsAppMessage.query.filter(WhatsAppMessage.order_id.is_(None)).delete()
    
    # Clear stock movements that are manual adjustments (likely test data)
    deleted_movements = StockMovement.query.filter(StockMovement.reference_type == 'manual').delete()
    
    db.session.commit()
    return jsonify({
        'deleted_whatsapp': deleted_whatsapp,
        'deleted_movements': deleted_movements,
        'message': f'Cleared {deleted_whatsapp} unlinked WhatsApp messages and {deleted_movements} manual stock movements.'
    }), 200


@admin_bp.post('/overview/reset-test-stats')
def admin_reset_test_stats():
    admin = get_authenticated_admin()
    if admin is None:
        return jsonify({'error': 'Unauthorized'}), 401
    payload = request.get_json(silent=True) or {}
    confirmation = payload.get('confirmation')
    if confirmation != 'RESET TEST STATS':
        return jsonify({'error': 'Please confirm with "RESET TEST STATS".'}), 400
    
    # Reset product stock to default for products that look like test data
    # This is a conservative operation - only reset stock for products with specific test patterns
    test_products = Product.query.filter(
        Product.name.like('%Test%')
    ).all()
    
    reset_count = 0
    for product in test_products:
        product.stock_quantity = 0
        reset_count += 1
    
    # Also reset variation stock for test products
    test_variation_count = 0
    for product in test_products:
        for variation in product.variations:
            variation.stock_quantity = 0
            test_variation_count += 1
    
    db.session.commit()
    return jsonify({
        'reset_products': reset_count,
        'reset_variations': test_variation_count,
        'message': f'Reset stock for {reset_count} test products and {test_variation_count} variations.'
    }), 200
