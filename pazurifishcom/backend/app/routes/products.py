import json
import math

from flask import Blueprint, jsonify, request

from app.extensions import db
from app.models import Product
from app.routes.auth import get_authenticated_admin

products_bp = Blueprint('products', __name__, url_prefix='/api')


def parse_non_negative_number(value, field_name, integer=False, allow_none=False):
    if allow_none and value in (None, ''):
        return None
    if isinstance(value, bool):
        raise ValueError(f'{field_name} must be a non-negative number.')
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError) as error:
        raise ValueError(f'{field_name} must be a non-negative number.') from error
    if not math.isfinite(number) or number < 0:
        raise ValueError(f'{field_name} must be a non-negative number.')
    if integer and not number.is_integer():
        raise ValueError(f'{field_name} must be a whole number.')
    return int(number) if integer else number


@products_bp.get('/products')
def get_products():
    category_aliases = {
        'Raw Fish Butchery': 'Fish Butchery',
        'Fish & Craft Kitchen': 'Kitchen',
        'Others': 'Drinks',
    }
    page = max(request.args.get('page', 1, type=int), 1)
    per_page = min(max(request.args.get('per_page', 100, type=int), 1), 100)
    query = Product.query.filter_by(is_available=True)
    category = request.args.get('category', '').strip()
    search = request.args.get('search', '').strip()
    if category:
        query = query.filter(db.func.lower(Product.category) == category.lower())
    if search:
        query = query.filter(db.func.lower(Product.name).like(f'%{search.lower()}%'))
    pagination = query.order_by(Product.featured.desc(), Product.name.asc()).paginate(
        page=page, per_page=per_page, error_out=False
    )
    products = []
    for product in pagination.items:
        product_data = product.to_dict()
        product_data['category'] = category_aliases.get(product_data['category'], product_data['category'])
        products.append(product_data)
    return jsonify({
        'products': products,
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

    try:
        selling_price = parse_non_negative_number(payload['selling_price'], 'selling_price')
        cost_price = parse_non_negative_number(payload.get('cost_price') if payload.get('cost_price') not in (None, '') else 0, 'cost_price')
        stock_quantity = parse_non_negative_number(payload.get('stock_quantity') if payload.get('stock_quantity') not in (None, '') else 0, 'stock_quantity', integer=True)
        minimum_stock = parse_non_negative_number(payload.get('minimum_stock') if payload.get('minimum_stock') not in (None, '') else 0, 'minimum_stock', integer=True)
        discount_price = parse_non_negative_number(payload.get('discount_price'), 'discount_price', allow_none=True)
    except ValueError as error:
        return jsonify({'error': str(error)}), 400

    sku = payload.get('sku') or f"PF-{Product.query.count() + 1:04d}"
    if Product.query.filter_by(sku=sku).first():
        return jsonify({'error': 'A product with this SKU already exists.'}), 409

    product = Product(
        sku=sku,
        name=payload['name'],
        description=payload['description'],
        specifications=payload.get('specifications', ''),
        category=payload['category'],
        selling_price=selling_price,
        cost_price=cost_price,
        unit=payload['unit'],
        image_url=payload.get('image_url') or payload.get('image') or '',
        stock_quantity=stock_quantity,
        minimum_stock=minimum_stock,
        is_available=bool(payload.get('is_available', True)),
        featured=bool(payload.get('featured', False)),
        status=str(payload.get('status', 'Active')),
        discount_price=discount_price,
        serving_sizes=json.dumps(payload.get('serving_sizes', []) if isinstance(payload.get('serving_sizes', []), list) else []),
    )
    db.session.add(product)
    db.session.commit()
    return jsonify({'product': product.to_dict()}), 201


@products_bp.route('/products/<int:product_id>', methods=['PUT', 'DELETE'])
def manage_product(product_id):
    admin = get_authenticated_admin()
    if admin is None:
        return jsonify({'error': 'Unauthorized'}), 401

    product = Product.query.get_or_404(product_id)
    if request.method == 'DELETE':
        db.session.delete(product)
        db.session.commit()
        return jsonify({'deleted': True, 'id': product_id})

    payload = request.get_json(silent=True) or {}
    numeric_updates = {}
    numeric_fields = (
        ('selling_price', False, False),
        ('cost_price', False, False),
        ('stock_quantity', True, False),
        ('minimum_stock', True, False),
        ('discount_price', False, True),
    )
    try:
        for field_name, integer, allow_none in numeric_fields:
            if field_name in payload:
                current = payload[field_name]
                if current is None and not allow_none:
                    return jsonify({'error': f'{field_name} must be a non-negative number.'}), 400
                numeric_updates[field_name] = parse_non_negative_number(
                    current,
                    field_name,
                    integer=integer,
                    allow_none=allow_none,
                )
    except ValueError as error:
        return jsonify({'error': str(error)}), 400

    if 'sku' in payload and payload['sku'] != product.sku:
        if not payload['sku'] or Product.query.filter_by(sku=payload['sku']).first():
            return jsonify({'error': 'A product with this SKU already exists.'}), 409

    product.name = payload.get('name', product.name)
    product.description = payload.get('description', product.description)
    product.specifications = payload.get('specifications', product.specifications)
    product.category = payload.get('category', product.category)
    for field_name, value in numeric_updates.items():
        setattr(product, field_name, value)
    product.unit = payload.get('unit', product.unit)
    product.image_url = payload.get('image_url') or payload.get('image') or product.image_url
    product.is_available = bool(payload.get('is_available', product.is_available))
    if 'featured' in payload:
        product.featured = bool(payload['featured'])
    if 'status' in payload:
        product.status = str(payload['status'])
    if 'serving_sizes' in payload:
        sizes = payload['serving_sizes']
        product.serving_sizes = json.dumps(sizes if isinstance(sizes, list) else [])
    if 'sku' in payload:
        product.sku = payload['sku']
    db.session.commit()
    return jsonify({'product': product.to_dict()})


@products_bp.get('/admin/products')
def admin_products():
    admin = get_authenticated_admin()
    if admin is None:
        return jsonify({'error': 'Unauthorized'}), 401
    products = [product.to_dict() for product in Product.query.order_by(Product.name.asc()).all()]
    return jsonify({'products': products})
