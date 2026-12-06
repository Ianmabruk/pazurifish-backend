import json
from datetime import datetime
from sqlalchemy.exc import IntegrityError

from flask import Blueprint, jsonify, request

from app.business_reset import bulk_delete_products, process_media_cleanup_jobs
from app.extensions import db
from app.models import Product, ProductVariation
from app.routes.auth import get_authenticated_admin

products_bp = Blueprint('products', __name__, url_prefix='/api')


def sync_product_variations(product: Product, payload: dict):
    if 'variations' not in payload:
        return
    variations = payload.get('variations')
    if not isinstance(variations, list):
        raise ValueError('variations must be a list.')
    seen_ids = set()
    for index, variation_payload in enumerate(variations):
        if not isinstance(variation_payload, dict):
            raise ValueError('Each variation must be an object.')
        name = str(variation_payload.get('name') or variation_payload.get('size_label') or '').strip()
        if not name:
            raise ValueError('Each variation requires a name.')
        price = float(variation_payload.get('selling_price') if variation_payload.get('selling_price') is not None else variation_payload.get('price') or 0)
        stock = max(0, int(variation_payload.get('stock_quantity') or 0))
        if price < 0:
            raise ValueError('Variation prices cannot be negative.')
        variation_id = variation_payload.get('id')
        variation = ProductVariation.query.filter_by(id=int(variation_id), product_id=product.id).first() if variation_id else None
        if variation is None:
            variation = ProductVariation(product_id=product.id)
            db.session.add(variation)
        variation.name = name
        variation.size_label = str(variation_payload.get('size_label') or name)
        variation.selling_price = price
        variation.stock_quantity = stock
        variation.is_active = bool(variation_payload.get('is_active', True))
        variation.display_order = int(variation_payload.get('display_order', index) or index)
        db.session.flush()
        seen_ids.add(variation.id)
    for existing in ProductVariation.query.filter_by(product_id=product.id).all():
        if existing.id not in seen_ids:
            existing.is_active = False


@products_bp.get('/products')
def get_products():
    page = max(request.args.get('page', 1, type=int), 1)
    per_page = min(max(request.args.get('per_page', 100, type=int), 1), 100)
    query = Product.query.filter_by(is_available=True)
    category = request.args.get('category', '').strip()
    search = request.args.get('search', '').strip()
    if category:
        query = query.filter(db.func.lower(Product.category) == category.lower())
    if search:
        pattern = f'%{search.lower()}%'
        query = query.filter(db.func.lower(Product.name).like(pattern))
    pagination = query.order_by(Product.featured.desc(), Product.name.asc()).paginate(page=page, per_page=per_page, error_out=False)
    return jsonify({
        'products': [product.to_dict() for product in pagination.items],
        'total': pagination.total,
        'pages': pagination.pages,
        'page': pagination.page,
        'per_page': pagination.per_page,
    })


@products_bp.get('/products/<int:product_id>')
def get_product(product_id):
    product = Product.query.get_or_404(product_id)
    return jsonify({'product': product.to_dict()})


@products_bp.post('/products')
def create_product():
    auth_user = get_authenticated_admin()
    if auth_user is None:
        return jsonify({'error': 'Unauthorized'}), 401

    payload = request.get_json(silent=True) or {}
    required = {'name', 'description', 'category', 'selling_price', 'unit'}
    missing = sorted(required.difference(payload.keys()))

    if missing:
        return jsonify({'error': f'Missing required fields: {missing}'}), 400

    product = Product(
        sku=payload.get('sku') or f"PF-{Product.query.count() + 1:04d}",
        name=payload['name'],
        description=payload['description'],
        specifications=payload.get('specifications', ''),
        category=payload['category'],
        selling_price=float(payload['selling_price']),
        cost_price=float(payload.get('cost_price', 0) or 0),
        unit=payload['unit'],
        image_url=payload.get('image_url') or payload.get('image') or '',
        stock_quantity=int(payload.get('stock_quantity', 0) or 0),
        minimum_stock=int(payload.get('minimum_stock', 0) or 0),
        is_available=bool(payload.get('is_available', True)),
        featured=bool(payload.get('featured', False)),
        status=str(payload.get('status', 'Active')),
        discount_price=float(payload['discount_price']) if payload.get('discount_price') not in (None, '') else None,
        serving_sizes=json.dumps(payload.get('serving_sizes', []) if isinstance(payload.get('serving_sizes', []), list) else []),
    )
    db.session.add(product)
    try:
        db.session.flush()
        sync_product_variations(product, payload)
        db.session.commit()
    except (IntegrityError, ValueError) as error:
        db.session.rollback()
        if isinstance(error, ValueError):
            return jsonify({'error': str(error)}), 400
        return jsonify({'error': 'A product with this SKU already exists'}), 409
    return jsonify({'product': product.to_dict()}), 201


@products_bp.route('/products/<int:product_id>', methods=['PUT', 'DELETE'])
def manage_product(product_id):
    admin = get_authenticated_admin()
    if admin is None:
        return jsonify({'error': 'Unauthorized'}), 401

    product = Product.query.get_or_404(product_id)
    if request.method == 'DELETE':
        product.is_available = False
        product.status = 'Deleted'
        product.updated_at = datetime.utcnow()
        db.session.commit()
        return jsonify({'deleted': True, 'id': product_id})

    payload = request.get_json(silent=True) or {}
    product.name = payload.get('name', product.name)
    product.description = payload.get('description', product.description)
    product.specifications = payload.get('specifications', product.specifications)
    product.category = payload.get('category', product.category)
    product.selling_price = float(payload.get('selling_price', product.selling_price) or product.selling_price)
    product.cost_price = float(payload.get('cost_price', product.cost_price) or product.cost_price)
    product.unit = payload.get('unit', product.unit)
    product.image_url = payload.get('image_url') or payload.get('image') or product.image_url
    product.stock_quantity = int(payload.get('stock_quantity', product.stock_quantity) or product.stock_quantity)
    product.minimum_stock = int(payload.get('minimum_stock', product.minimum_stock) or product.minimum_stock)
    product.is_available = bool(payload.get('is_available', product.is_available))
    if 'featured' in payload:
        product.featured = bool(payload['featured'])
    if 'status' in payload:
        product.status = str(payload['status'])
    if 'discount_price' in payload:
        product.discount_price = float(payload['discount_price']) if payload.get('discount_price') not in (None, '') else None
    if 'serving_sizes' in payload:
        sizes = payload['serving_sizes']
        product.serving_sizes = json.dumps(sizes if isinstance(sizes, list) else [])
    product.sku = payload.get('sku', product.sku)
    try:
        sync_product_variations(product, payload)
        db.session.commit()
    except ValueError as error:
        db.session.rollback()
        return jsonify({'error': str(error)}), 400
    return jsonify({'product': product.to_dict()})


@products_bp.post('/admin/products/bulk-delete')
def admin_bulk_delete_products():
    admin = get_authenticated_admin()
    if admin is None:
        return jsonify({'error': 'Unauthorized'}), 401
    payload = request.get_json(silent=True) or {}
    result, status = bulk_delete_products(payload.get('product_ids'), payload.get('confirmation'))
    return jsonify(result), status


@products_bp.post('/admin/products/media-cleanup/retry')
def retry_product_media_cleanup():
    if get_authenticated_admin() is None:
        return jsonify({'error': 'Unauthorized'}), 401
    result = process_media_cleanup_jobs(limit=20)
    return jsonify(result)


@products_bp.get('/admin/products')
def admin_products():
    admin = get_authenticated_admin()
    if admin is None:
        return jsonify({'error': 'Unauthorized'}), 401
    products = [product.to_dict() for product in Product.query.order_by(Product.name.asc()).all()]
    return jsonify({'products': products})


@products_bp.post('/admin/products')
def admin_create_product():
    admin = get_authenticated_admin()
    if admin is None:
        return jsonify({'error': 'Unauthorized'}), 401
    payload = request.get_json(silent=True) or {}
    required = {'name', 'description', 'category', 'selling_price', 'unit'}
    missing = sorted(required.difference(payload.keys()))
    if missing:
        return jsonify({'error': f'Missing required fields: {missing}'}), 400
    product = Product(
        sku=payload.get('sku') or f"PF-{Product.query.count() + 1:04d}",
        name=payload['name'],
        description=payload['description'],
        specifications=payload.get('specifications', ''),
        category=payload['category'],
        selling_price=float(payload['selling_price']),
        cost_price=float(payload.get('cost_price', 0) or 0),
        unit=payload['unit'],
        image_url=payload.get('image_url') or payload.get('image') or '',
        stock_quantity=int(payload.get('stock_quantity', 0) or 0),
        minimum_stock=int(payload.get('minimum_stock', 0) or 0),
        is_available=bool(payload.get('is_available', True)),
        featured=bool(payload.get('featured', False)),
        status=str(payload.get('status', 'Active')),
        discount_price=float(payload['discount_price']) if payload.get('discount_price') not in (None, '') else None,
        serving_sizes=json.dumps(payload.get('serving_sizes', []) if isinstance(payload.get('serving_sizes', []), list) else []),
    )
    db.session.add(product)
    try:
        db.session.flush()
        sync_product_variations(product, payload)
        db.session.commit()
    except (IntegrityError, ValueError) as error:
        db.session.rollback()
        if isinstance(error, ValueError):
            return jsonify({'error': str(error)}), 400
        return jsonify({'error': 'A product with this SKU already exists'}), 409
    return jsonify({'product': product.to_dict()}), 201


@products_bp.route('/admin/products/<int:product_id>', methods=['PUT', 'DELETE'])
def admin_manage_product(product_id):
    admin = get_authenticated_admin()
    if admin is None:
        return jsonify({'error': 'Unauthorized'}), 401
    product = Product.query.get_or_404(product_id)
    if request.method == 'DELETE':
        product.is_available = False
        product.status = 'Deleted'
        product.updated_at = datetime.utcnow()
        db.session.commit()
        return jsonify({'deleted': True, 'id': product_id})
    payload = request.get_json(silent=True) or {}
    product.name = payload.get('name', product.name)
    product.description = payload.get('description', product.description)
    product.specifications = payload.get('specifications', product.specifications)
    product.category = payload.get('category', product.category)
    product.selling_price = float(payload.get('selling_price', product.selling_price) or product.selling_price)
    product.cost_price = float(payload.get('cost_price', product.cost_price) or product.cost_price)
    product.unit = payload.get('unit', product.unit)
    product.image_url = payload.get('image_url') or payload.get('image') or product.image_url
    product.stock_quantity = int(payload.get('stock_quantity', product.stock_quantity) or product.stock_quantity)
    product.minimum_stock = int(payload.get('minimum_stock', product.minimum_stock) or product.minimum_stock)
    product.is_available = bool(payload.get('is_available', product.is_available))
    if 'featured' in payload:
        product.featured = bool(payload['featured'])
    if 'status' in payload:
        product.status = str(payload['status'])
    if 'discount_price' in payload:
        product.discount_price = float(payload['discount_price']) if payload.get('discount_price') not in (None, '') else None
    if 'serving_sizes' in payload:
        sizes = payload['serving_sizes']
        product.serving_sizes = json.dumps(sizes if isinstance(sizes, list) else [])
    product.sku = payload.get('sku', product.sku)
    try:
        sync_product_variations(product, payload)
        db.session.commit()
    except ValueError as error:
        db.session.rollback()
        return jsonify({'error': str(error)}), 400
    return jsonify({'product': product.to_dict()})
