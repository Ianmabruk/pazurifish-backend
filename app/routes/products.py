import json
import hashlib
import math
import re
import uuid
from datetime import datetime
from sqlalchemy.exc import IntegrityError

from flask import Blueprint, jsonify, request
from sqlalchemy import func, or_
from sqlalchemy.orm import joinedload

from app.business_reset import bulk_delete_products, process_media_cleanup_jobs
from app.category_names import canonical_category_name
from app.extensions import db
from app.media_uploads import ImageUploadError, upload_image_file
from app.models import Category, Product, ProductSpecification, ProductVariation
from app.routes.auth import get_authenticated_admin

products_bp = Blueprint('products', __name__, url_prefix='/api')


def parse_weight_grams(name: str) -> int:
    import re
    match = re.fullmatch(r'\s*(\d+(?:\.\d+)?)\s*(g|kg)\s*', str(name).strip(), re.IGNORECASE)
    if not match:
        raise ValueError('Each weight option must use a value and unit, such as 200g or 1.1kg.')
    amount = float(match.group(1))
    grams = amount * (1000 if match.group(2).casefold() == 'kg' else 1)
    if not math.isfinite(grams) or not grams.is_integer() or grams < 200 or grams % 100 != 0:
        raise ValueError('Weight options must be at least 200g and increase in 100g increments.')
    return int(grams)


def sync_product_variations(product: Product, payload: dict):
    if 'variations' not in payload:
        return
    variations = payload.get('variations')
    if isinstance(variations, str):
        try:
            variations = json.loads(variations)
        except (TypeError, ValueError):
            variations = None
    if not isinstance(variations, list):
        raise ValueError('variations must be a list.')
    seen_ids = set()
    weight_grams = set()
    names = set()
    default_count = 0
    for index, variation_payload in enumerate(variations):
        if not isinstance(variation_payload, dict):
            raise ValueError('Each variation must be an object.')
        name = str(variation_payload.get('name') or variation_payload.get('size_label') or '').strip()
        if not name:
            raise ValueError('Each variation requires a name.')
        if product.unit == 'kg':
            normalized_grams = parse_weight_grams(name)
            if normalized_grams in weight_grams:
                raise ValueError('Variation names must be unique.')
            weight_grams.add(normalized_grams)
        else:
            normalized_name = name.casefold()
            if normalized_name in names:
                raise ValueError('Variation names must be unique.')
            names.add(normalized_name)
        price = float(variation_payload.get('selling_price') if variation_payload.get('selling_price') is not None else variation_payload.get('price') or 0)
        stock_value = variation_payload.get('stock_quantity') or 0
        if isinstance(stock_value, bool) or (isinstance(stock_value, float) and not stock_value.is_integer()):
            raise ValueError('Variation stock must be a whole number.')
        stock = int(stock_value)
        if not math.isfinite(price) or price <= 0 or stock < 0:
            raise ValueError('Variation prices must be positive and stock cannot be negative.')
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
        is_default = bool(variation_payload.get('is_default', False))
        if is_default and not variation.is_active:
            raise ValueError('The default weight option must be enabled.')
        if is_default:
            default_count += 1
        variation.is_default = is_default
        variation.display_order = int(variation_payload.get('display_order', index) or index)
        db.session.flush()
        seen_ids.add(variation.id)
    if default_count > 1:
        raise ValueError('Only one variation can be the default.')
    if variations and not any(bool(variation_payload.get('is_active', True)) for variation_payload in variations):
        raise ValueError('At least one weight option must be enabled.')
    if variations and default_count == 0:
        first_active = next((variation_payload for variation_payload in variations if variation_payload.get('is_active', True)), None)
        if first_active:
            first_name = str(first_active.get('name') or first_active.get('size_label') or '').strip().casefold()
            for existing in ProductVariation.query.filter_by(product_id=product.id).all():
                existing.is_default = existing.name.strip().casefold() == first_name
    for existing in ProductVariation.query.filter_by(product_id=product.id).all():
        if existing.id not in seen_ids:
            existing.is_active = False


def sync_product_specifications(product: Product, payload: dict):
    if 'specifications_data' not in payload and 'selected_specifications' not in payload:
        return

    specifications_data = payload.get('specifications_data', [])
    if isinstance(specifications_data, str):
        try:
            specifications_data = json.loads(specifications_data)
        except (TypeError, ValueError):
            specifications_data = []

    if not isinstance(specifications_data, list):
        specifications_data = []

    if not specifications_data:
        selected_specifications = payload.get('selected_specifications', [])
        if isinstance(selected_specifications, str):
            try:
                selected_specifications = json.loads(selected_specifications)
            except (TypeError, ValueError):
                selected_specifications = []
        if isinstance(selected_specifications, list):
            specifications_data = [
                {
                    'label': str(item).strip(),
                    'quantity_value': 1,
                    'unit': canonical_unit(payload.get('unit') or product.unit),
                    'pricing_type': 'calculated',
                    'price': float(product.selling_price or 0),
                    'is_price_overridden': False,
                    'is_available': True,
                    'sort_order': index,
                }
                for index, item in enumerate(selected_specifications)
                if isinstance(item, (str, int, float)) and str(item).strip()
            ]

    ProductSpecification.query.filter_by(product_id=product.id).delete(synchronize_session=False)

    for index, item in enumerate(specifications_data):
        if not isinstance(item, dict):
            continue
        label = str(item.get('label') or '').strip()
        if not label:
            continue
        value = str(item.get('value') or '').strip()
        try:
            quantity_value = float(item.get('quantity_value', 1) or 1)
            raw_unit = str(item.get('unit') or payload.get('unit') or product.unit or 'kg').strip()
            unit = canonical_unit(raw_unit) if raw_unit.lower() not in {'', 'text'} else 'kg'
            price = float(item.get('price', 0) or 0)
        except (TypeError, ValueError):
            continue
        if quantity_value < 0 or price < 0:
            continue
        db.session.add(ProductSpecification(
            product_id=product.id,
            label=label,
            value=value,
            quantity_value=quantity_value,
            unit=unit,
            pricing_type=str(item.get('pricing_type') or 'calculated'),
            price=price,
            is_price_overridden=bool(item.get('is_price_overridden', False)),
            is_available=bool(item.get('is_available', True)),
            sort_order=int(item.get('sort_order', index) if str(item.get('sort_order', index)).isdigit() else index),
        ))
    db.session.flush()
    product.specifications = json.dumps([
        spec.to_dict()
        for spec in ProductSpecification.query.filter_by(product_id=product.id).order_by(ProductSpecification.sort_order.asc()).all()
        if spec.is_available
    ])


def generate_product_sku() -> str:
    existing_numbers = []
    for (sku,) in Product.query.with_entities(Product.sku).all():
        suffix = str(sku or '').upper().removeprefix('PAZURI-')
        if suffix.isdigit():
            existing_numbers.append(int(suffix))
    next_number = max(existing_numbers, default=0) + 1
    while next_number < 1000000:
        sku = f"PAZURI-{next_number:04d}"
        if not Product.query.filter_by(sku=sku).first():
            return sku
        next_number += 1
    raise ValueError('No available PAZURI SKU identifiers.')


def canonical_unit(unit: str) -> str:
    normalized = str(unit or '').strip().lower()
    if normalized in {'kilogram', 'kilograms', 'kg', 'per kg'}:
        return 'kg'
    if normalized in {'piece', 'pieces', 'pcs', 'pc', 'per piece', 'pack', 'packs', 'per pack', 'piece(s)'}:
        return 'pcs'
    if normalized in {'milliliter', 'milliliters', 'ml', 'per ml'}:
        return 'ml'
    raise ValueError('Unit must be one of kg, pcs, or ml.')


def payload_bool(payload: dict, key: str, default: bool = False) -> bool:
    value = payload.get(key, default)
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {'1', 'true', 'yes', 'on'}
    return bool(value)


def resolve_product_category(name: str, category_id=None) -> Category:
    requested_name = ' '.join(str(name or '').split())
    canonical_name = canonical_category_name(requested_name).strip()
    if not requested_name:
        raise ValueError('Select a product category.')

    if category_id not in (None, ''):
        if isinstance(category_id, bool):
            raise ValueError('Select an existing product category.')
        try:
            category_id = int(category_id)
        except (TypeError, ValueError):
            raise ValueError('Select an existing product category.')
        category = db.session.get(Category, category_id)
        if category is None or not category.is_active:
            raise ValueError('The selected category is no longer available. Refresh the category list and try again.')
        if requested_name:
            if ' '.join(category.name.split()).casefold() != requested_name.casefold():
                raise ValueError('The selected category does not match the category name.')
        return category

    exact_matches = [
        category
        for category in Category.query.filter_by(is_active=True).all()
        if ' '.join(category.name.split()).casefold() == requested_name.casefold()
    ]
    if len(exact_matches) == 1:
        return exact_matches[0]
    matching_categories = [
        category
        for category in Category.query.filter_by(is_active=True).all()
        if canonical_category_name(category.name).strip().casefold() == canonical_name.casefold()
    ]
    if len(matching_categories) != 1:
        raise ValueError('The selected category is missing or ambiguous. Refresh the category list and try again.')
    return matching_categories[0]


def make_product(payload: dict) -> Product:
    name = str(payload.get('name') or '').strip()
    category_record = resolve_product_category(payload.get('category') or '', payload.get('category_id'))
    category = category_record.name
    unit = canonical_unit(payload.get('unit') or '')
    if not name or not category or not unit:
        raise ValueError('Product name, category, and unit are required.')
    try:
        selling_price = float(payload.get('selling_price'))
        stock_value = payload.get('stock_quantity') or 0
        minimum_stock_value = payload.get('minimum_stock') or 0
        if any(isinstance(value, bool) or (isinstance(value, float) and not value.is_integer()) for value in (stock_value, minimum_stock_value)):
            raise ValueError
        stock_quantity = int(stock_value)
        minimum_stock = int(minimum_stock_value)
        cost_price = float(payload.get('cost_price') or 0)
    except (TypeError, ValueError):
        raise ValueError('Product price and stock values must be valid numbers.')
    if not all(math.isfinite(value) for value in (selling_price, cost_price)) or selling_price < 0 or cost_price < 0 or stock_quantity < 0 or minimum_stock < 0:
        raise ValueError('Product price and stock values cannot be negative.')
    try:
        discount_price = float(payload['discount_price']) if payload.get('discount_price') not in (None, '') else None
    except (TypeError, ValueError):
        raise ValueError('Discount price must be a valid number.')
    if discount_price is not None and (not math.isfinite(discount_price) or discount_price < 0):
        raise ValueError('Discount price cannot be negative.')
    status = str(payload.get('status') or 'Active')
    serving_sizes = payload.get('serving_sizes', [])
    if isinstance(serving_sizes, str):
        try:
            serving_sizes = json.loads(serving_sizes)
        except ValueError:
            serving_sizes = []
    # New pricing system: specifications with per-quantity pricing
    selected_specifications = payload.get('selected_specifications', [])
    if isinstance(selected_specifications, str):
        try:
            selected_specifications = json.loads(selected_specifications)
        except ValueError:
            selected_specifications = []
    
    # Build specifications from the new system
    specifications_data = payload.get('specifications_data', [])
    if isinstance(specifications_data, str):
        try:
            specifications_data = json.loads(specifications_data)
        except ValueError:
            specifications_data = []
    
    # Initialize specifications list from selected_specifications if specifications_data is empty
    if not specifications_data and isinstance(selected_specifications, list):
        # Convert old format to new format
        specs = []
        for item in selected_specifications:
            if isinstance(item, dict):
                specs.append({
                    'label': item.get('label', str(item)),
                    'quantity_value': float(item.get('quantity_value', 1)),
                    'unit': item.get('unit', 'kg'),
                    'pricing_type': item.get('pricing_type', 'calculated'),
                    'price': float(item.get('price', 0)),
                    'is_price_overridden': bool(item.get('is_price_overridden', False)),
                    'is_available': bool(item.get('is_available', True)),
                    'sort_order': int(item.get('sort_order', 0)),
                })
            else:
                specs.append({'label': str(item), 'quantity_value': 1, 'unit': 'kg', 'pricing_type': 'calculated', 'price': 0, 'is_price_overridden': False, 'is_available': True, 'sort_order': 0})
        specifications_data = specs
    
    # Build the specifications text for backward compatibility
    specifications_text_parts = []
    for spec in specifications_data:
        if isinstance(spec, dict):
            label = str(spec.get('label', '')).strip()
            qty = spec.get('quantity_value', 1)
            unit = spec.get('unit', 'kg')
            price = spec.get('price', 0)
            specifications_text_parts.append(f'{label} ({qty} {unit}): KSh {price}')
        else:
            specifications_text_parts.append(str(item).strip())
    specifications_text = ', '.join(specifications_text_parts) if specifications_text_parts else ''
    
    return Product(
        sku=generate_product_sku(),
        name=name,
        description=str(payload.get('description') or ''),
        specifications=specifications_text,
        category=category,
        category_id=category_record.id,
        selling_price=selling_price,
        cost_price=cost_price,
        unit=unit,
        image_url=str(payload.get('image_url') or payload.get('image') or ''),
        stock_quantity=stock_quantity,
        minimum_stock=minimum_stock,
        is_available=payload_bool(payload, 'is_available', True) and status.lower() != 'archived',
        featured=payload_bool(payload, 'featured'),
        status=status,
        discount_price=discount_price,
        serving_sizes=json.dumps(serving_sizes if isinstance(serving_sizes, list) else []),
    )


@products_bp.get('/products')
def get_products():
    page = max(request.args.get('page', 1, type=int), 1)
    per_page = min(max(request.args.get('per_page', 24, type=int), 1), 48)
    query = Product.query.filter_by(is_available=True).options(
        joinedload(Product.variations),
        joinedload(Product.specifications_records),
    )
    category = request.args.get('category', '').strip()
    category_id = request.args.get('category_id', '').strip()
    search = request.args.get('search', '').strip()
    category_record = None
    if category_id:
        try:
            resolved_category_id = int(category_id)
        except (TypeError, ValueError):
            return jsonify({'error': 'Category ID must be an integer.'}), 400
        category_record = db.session.get(Category, resolved_category_id)
        if category_record is None or not category_record.is_active:
            return jsonify({'error': 'Category not found.'}), 404
        query = query.filter(Product.category_id == category_record.id)
    elif category:
        category_slug = category.lower().strip().replace(' ', '-')
        category_record = next(
            (
                item for item in Category.query.filter_by(is_active=True).all()
                if (
                    item.slug and item.slug.lower() == category.lower()
                )
                or (
                    re.sub(r'[^a-z0-9]+', '-', item.name.lower()).strip('-') == category_slug
                )
                or item.name.lower() == category.lower()
                or canonical_category_name(item.name).lower() == canonical_category_name(category).lower()
            ),
            None,
        )
        if category_record is None:
            return jsonify({'error': 'Category not found.'}), 404
        query = query.filter(
            or_(
                Product.category_id == category_record.id,
                db.func.lower(Product.category) == category_record.name.lower(),
            )
        )
    if search:
        pattern = f'%{search.lower()}%'
        query = query.filter(db.func.lower(Product.name).like(pattern))
    pagination = query.order_by(Product.featured.desc(), Product.name.asc()).paginate(page=page, per_page=per_page, error_out=False)
    data = {
        'products': [product.to_dict() for product in pagination.items],
        'total': pagination.total,
        'pages': pagination.pages,
        'page': pagination.page,
        'per_page': pagination.per_page,
    }
    response = jsonify(data)
    # Cache for 5 minutes with ETag support
    response.headers['Cache-Control'] = 'public, max-age=30, must-revalidate'
    payload_hash = hashlib.sha256(json.dumps(data, sort_keys=True, separators=(',', ':')).encode('utf-8')).hexdigest()
    etag = f'"{payload_hash}"'
    response.headers['ETag'] = etag
    if request.headers.get('If-None-Match') == etag:
        response = jsonify({})
        response.status_code = 304
        response.headers['ETag'] = etag
        response.headers['Cache-Control'] = 'public, max-age=30, must-revalidate'
    return response


@products_bp.get('/products/<int:product_id>')
def get_product(product_id):
    product = Product.query.options(
        joinedload(Product.variations),
        joinedload(Product.specifications_records),
    ).filter_by(id=product_id).first_or_404()
    return jsonify({'product': product.to_dict()})


def manage_product(product_id):
    admin = get_authenticated_admin()
    if admin is None:
        return jsonify({'error': 'Unauthorized'}), 401

    product = db.session.get(Product, product_id)
    if request.method == 'DELETE':
        if product is None:
            return jsonify({'error': 'Product not found.', 'id': product_id}), 404
        result, status = bulk_delete_products(
            [product_id],
            'DELETE PRODUCTS PERMANENTLY',
        )
        if status != 200:
            return jsonify(result), status
        if result.get('deleted_count') != 1 or result.get('deleted_ids') != [product_id]:
            return jsonify({
                'deleted': False,
                'id': product_id,
                'error': 'Product was not deleted; it may already have been removed.',
            }), 404
        return jsonify({
            'deleted': True,
            'id': product_id,
            'media_cleanup': result.get('media_cleanup', {}),
        })
    if product is None:
        return jsonify({'error': 'Product not found.', 'id': product_id}), 404

    is_multipart = request.mimetype == 'multipart/form-data'
    payload = request.form.to_dict() if is_multipart else (request.get_json(silent=True) or {})
    image = request.files.get('image') if is_multipart else None
    uploaded_image_url = None
    product.name = payload.get('name', product.name)
    product.description = payload.get('description', product.description)
    product.specifications = payload.get('specifications', product.specifications)
    try:
        category_record = resolve_product_category(
            payload.get('category', product.category),
            payload.get('category_id', product.category_id),
        )
    except ValueError as error:
        db.session.rollback()
        return jsonify({'error': str(error)}), 400
    product.category = category_record.name
    product.category_id = category_record.id
    try:
        if 'selling_price' in payload:
            product.selling_price = float(payload['selling_price'])
        if 'cost_price' in payload:
            product.cost_price = float(payload['cost_price'])
        if 'stock_quantity' in payload:
            if isinstance(payload['stock_quantity'], bool) or (isinstance(payload['stock_quantity'], float) and not payload['stock_quantity'].is_integer()):
                raise ValueError
            product.stock_quantity = int(payload['stock_quantity'])
        if 'minimum_stock' in payload:
            if isinstance(payload['minimum_stock'], bool) or (isinstance(payload['minimum_stock'], float) and not payload['minimum_stock'].is_integer()):
                raise ValueError
            product.minimum_stock = int(payload['minimum_stock'])
    except (TypeError, ValueError):
        db.session.rollback()
        return jsonify({'error': 'Product price and stock values must be valid numbers.'}), 400
    if not all(math.isfinite(value) for value in (product.selling_price, product.cost_price or 0)) or min(product.selling_price, product.cost_price or 0, product.stock_quantity, product.minimum_stock) < 0:
        db.session.rollback()
        return jsonify({'error': 'Product price and stock values cannot be negative.'}), 400
    if image is not None and image.filename:
        try:
            uploaded_image_url = upload_image_file(image, image_type='product', folder='pazuri-website/products')
        except ImageUploadError as error:
            db.session.rollback()
            return jsonify({'error': str(error)}), error.status_code
    if 'unit' in payload:
        try:
            product.unit = canonical_unit(payload['unit'])
        except ValueError as error:
            db.session.rollback()
            return jsonify({'error': str(error)}), 400
    else:
        try:
            product.unit = canonical_unit(product.unit)
        except ValueError:
            product.unit = 'pcs'
    if uploaded_image_url:
        product.image_url = uploaded_image_url
    elif 'image_url' in payload:
        product.image_url = str(payload['image_url'] or '')
    elif 'image' in payload:
        product.image_url = str(payload['image'] or '')
    product.is_available = payload_bool(payload, 'is_available', product.is_available)
    if 'featured' in payload:
        product.featured = payload_bool(payload, 'featured')
    if 'status' in payload:
        product.status = str(payload['status'])
    if product.status.lower() == 'archived':
        product.is_available = False
    if 'discount_price' in payload:
        try:
            product.discount_price = float(payload['discount_price']) if payload.get('discount_price') not in (None, '') else None
        except (TypeError, ValueError):
            db.session.rollback()
            return jsonify({'error': 'Discount price must be a valid number.'}), 400
        if product.discount_price is not None and (not math.isfinite(product.discount_price) or product.discount_price < 0):
            db.session.rollback()
            return jsonify({'error': 'Discount price cannot be negative.'}), 400
    if 'serving_sizes' in payload:
        sizes = payload['serving_sizes']
        if isinstance(sizes, str):
            try:
                sizes = json.loads(sizes)
            except ValueError:
                sizes = []
        product.serving_sizes = json.dumps(sizes if isinstance(sizes, list) else [])
    # selected_specifications is kept for backward compatibility but specifications_data
    # takes precedence for the new pricing system. No explicit action needed here
    # as specifications_data is already handled above.
    try:
        sync_product_variations(product, payload)
        sync_product_specifications(product, payload)
        db.session.commit()
    except ValueError as error:
        db.session.rollback()
        return jsonify({'error': str(error)}), 400
    return jsonify({'product': product.to_dict()})


@products_bp.get('/admin/products')
def admin_products():
    admin = get_authenticated_admin()
    if admin is None:
        return jsonify({'error': 'Unauthorized'}), 401
    products = [product.to_dict() for product in Product.query.options(
        joinedload(Product.variations),
        joinedload(Product.specifications_records),
    ).order_by(Product.name.asc()).all()]
    return jsonify({'products': products})


@products_bp.get('/admin/products/next-sku')
def next_product_sku():
    admin = get_authenticated_admin()
    if admin is None:
        return jsonify({'error': 'Unauthorized'}), 401
    try:
        return jsonify({'sku': generate_product_sku()})
    except ValueError as error:
        return jsonify({'error': str(error)}), 409


@products_bp.post('/admin/products')
def admin_create_product():
    admin = get_authenticated_admin()
    if admin is None:
        return jsonify({'error': 'Unauthorized'}), 401
    is_multipart = request.mimetype == 'multipart/form-data'
    payload = request.form.to_dict() if is_multipart else (request.get_json(silent=True) or {})
    idempotency_key = (
        request.headers.get('Idempotency-Key')
        or payload.get('idempotency_key')
        or ''
    ).strip()
    if len(idempotency_key) > 100:
        return jsonify({'error': 'The product request key is too long.'}), 400
    if idempotency_key:
        existing_product = Product.query.filter_by(idempotency_key=idempotency_key).first()
        if existing_product is not None:
            return jsonify({'product': existing_product.to_dict()}), 200

    image = request.files.get('image') if is_multipart else None
    if image is None or not image.filename:
        return jsonify({'error': 'Please select a product image.'}), 400
    required = {'name', 'category', 'selling_price', 'unit'}
    missing = sorted(required.difference(payload.keys()))
    if missing:
        return jsonify({'error': f'Missing required fields: {missing}'}), 400
    try:
        product = make_product(payload)
    except ValueError as error:
        return jsonify({'error': str(error)}), 400
    try:
        product.image_url = upload_image_file(image, image_type='product', folder='pazuri-website/products')
    except ImageUploadError as error:
        return jsonify({'error': str(error)}), error.status_code
    product.idempotency_key = idempotency_key or None
    db.session.add(product)
    try:
        db.session.flush()
        sync_product_variations(product, payload)
        sync_product_specifications(product, payload)
        db.session.commit()
    except (IntegrityError, ValueError) as error:
        db.session.rollback()
        if isinstance(error, ValueError):
            return jsonify({'error': str(error)}), 400
        if idempotency_key:
            existing_product = Product.query.filter_by(idempotency_key=idempotency_key).first()
            if existing_product is not None:
                return jsonify({'product': existing_product.to_dict()}), 200
        return jsonify({'error': 'A product with this SKU already exists'}), 409
    return jsonify({'product': product.to_dict()}), 201


@products_bp.route('/admin/products/<int:product_id>', methods=['PUT', 'DELETE'])
def admin_manage_product(product_id):
    return manage_product(product_id)


@products_bp.route('/products/<int:product_id>', methods=['DELETE'])
def delete_product(product_id):
    """Public-facing DELETE endpoint that requires admin auth (for frontend compatibility)."""
    return manage_product(product_id)


@products_bp.post('/admin/products/bulk-delete')
def admin_bulk_delete_products():
    admin = get_authenticated_admin()
    if admin is None:
        return jsonify({'error': 'Unauthorized'}), 401
    payload = request.get_json(silent=True) or {}
    result, status = bulk_delete_products(payload.get('product_ids'), payload.get('confirmation'))
    return jsonify(result), status


@products_bp.post('/admin/products/clear-all')
def admin_clear_all_products():
    admin = get_authenticated_admin()
    if admin is None:
        return jsonify({'error': 'Unauthorized'}), 401
    payload = request.get_json(silent=True) or {}
    confirmation = payload.get('confirmation')
    if confirmation != 'CLEAR ALL PRODUCTS':
        return jsonify({'error': 'Please confirm with "CLEAR ALL PRODUCTS".'}), 400
    
    # Get all product IDs
    product_ids = [p.id for p in Product.query.with_entities(Product.id).all()]
    if not product_ids:
        return jsonify({'deleted_count': 0, 'deleted_ids': [], 'message': 'No products to delete.'}), 200
    
    result, status = bulk_delete_products(product_ids, 'DELETE PRODUCTS PERMANENTLY')
    if status != 200:
        return jsonify(result), status
    
    result['message'] = f'All {result["deleted_count"]} products permanently deleted.'
    return jsonify(result), 200


@products_bp.post('/admin/products/media-cleanup/retry')
def retry_product_media_cleanup():
    if get_authenticated_admin() is None:
        return jsonify({'error': 'Unauthorized'}), 401
    result = process_media_cleanup_jobs(limit=20)
    return jsonify(result)


# Specification management endpoints
@products_bp.get('/admin/products/<int:product_id>/specifications')
def get_product_specifications(product_id):
    admin = get_authenticated_admin()
    if admin is None:
        return jsonify({'error': 'Unauthorized'}), 401
    product = db.session.get(Product, product_id)
    if product is None:
        return jsonify({'error': 'Product not found'}), 404
    specs = ProductSpecification.query.filter_by(product_id=product.id).order_by(ProductSpecification.sort_order.asc()).all()
    return jsonify({'specifications': [spec.to_dict() for spec in specs]})


@products_bp.post('/admin/products/<int:product_id>/specifications')
def add_product_specification(product_id):
    admin = get_authenticated_admin()
    if admin is None:
        return jsonify({'error': 'Unauthorized'}), 401
    product = db.session.get(Product, product_id)
    if product is None:
        return jsonify({'error': 'Product not found'}), 404
    payload = request.get_json(silent=True) or {}
    label = str(payload.get('label') or '').strip()
    value = str(payload.get('value') or '').strip()
    quantity_value = float(payload.get('quantity_value') or 1)
    unit = str(payload.get('unit') or 'kg').lower()
    pricing_type = str(payload.get('pricing_type') or 'calculated')
    price = float(payload.get('price') or 0)
    is_price_overridden = bool(payload.get('is_price_overridden', False))
    is_available = bool(payload.get('is_available', True))
    sort_order = int(payload.get('sort_order') or 0)
    
    if not label:
        return jsonify({'error': 'Specification label is required'}), 400
    if quantity_value <= 0:
        return jsonify({'error': 'Quantity value must be positive'}), 400
    if unit not in ('kg', 'pcs', 'ml', 'l'):
        return jsonify({'error': 'Invalid unit. Must be kg, pcs, ml, or l'}), 400
    if price < 0:
        return jsonify({'error': 'Price cannot be negative'}), 400
    
    # Check for duplicate quantity/unit combination
    existing = ProductSpecification.query.filter_by(
        product_id=product.id,
        quantity_value=quantity_value,
        unit=unit
    ).first()
    if existing and not existing.is_price_overridden:
        return jsonify({'error': 'A specification with this quantity and unit already exists. Override it instead.'}), 400
    
    spec = ProductSpecification(
        product_id=product.id,
        label=label,
        value=value,
        quantity_value=quantity_value,
        unit=unit,
        pricing_type=pricing_type,
        price=price,
        is_price_overridden=is_price_overridden,
        is_available=is_available,
        sort_order=sort_order
    )
    db.session.add(spec)
    try:
        db.session.commit()
    except ValueError as error:
        db.session.rollback()
        return jsonify({'error': str(error)}), 400
    return jsonify({'specification': spec.to_dict()})


@products_bp.put('/admin/products/<int:product_id>/specifications/<int:spec_id>')
def update_product_specification(product_id, spec_id):
    admin = get_authenticated_admin()
    if admin is None:
        return jsonify({'error': 'Unauthorized'}), 401
    product = db.session.get(Product, product_id)
    if product is None:
        return jsonify({'error': 'Product not found'}), 404
    spec = ProductSpecification.query.filter_by(id=spec_id, product_id=product.id).first()
    if spec is None:
        return jsonify({'error': 'Specification not found'}), 404
    payload = request.get_json(silent=True) or {}
    label = str(payload.get('label') or spec.label).strip()
    value = str(payload.get('value', spec.value) or '').strip()
    quantity_value = float(payload.get('quantity_value', spec.quantity_value))
    unit = str(payload.get('unit', spec.unit) or 'kg').lower()
    pricing_type = str(payload.get('pricing_type', spec.pricing_type) or 'calculated')
    price = float(payload.get('price', spec.price) or 0)
    is_price_overridden = bool(payload.get('is_price_overridden', spec.is_price_overridden))
    is_available = bool(payload.get('is_available', spec.is_available))
    sort_order = int(payload.get('sort_order', spec.sort_order) or 0)
    
    if not label:
        return jsonify({'error': 'Specification label is required'}), 400
    if quantity_value <= 0:
        return jsonify({'error': 'Quantity value must be positive'}), 400
    if unit not in ('kg', 'pcs', 'ml', 'l'):
        return jsonify({'error': 'Invalid unit. Must be kg, pcs, ml, or l'}), 400
    if price < 0:
        return jsonify({'error': 'Price cannot be negative'}), 400
    
    spec.label = label
    spec.value = value
    spec.quantity_value = quantity_value
    spec.unit = unit
    spec.pricing_type = pricing_type
    spec.price = price
    spec.is_price_overridden = is_price_overridden
    spec.is_available = is_available
    spec.sort_order = sort_order
    
    try:
        db.session.commit()
    except ValueError as error:
        db.session.rollback()
        return jsonify({'error': str(error)}), 400
    return jsonify({'specification': spec.to_dict()})


@products_bp.delete('/admin/products/<int:product_id>/specifications/<int:spec_id>')
def delete_product_specification(product_id, spec_id):
    admin = get_authenticated_admin()
    if admin is None:
        return jsonify({'error': 'Unauthorized'}), 401
    product = db.session.get(Product, product_id)
    if product is None:
        return jsonify({'error': 'Product not found'}), 404
    spec = ProductSpecification.query.filter_by(id=spec_id, product_id=product.id).first()
    if spec is None:
        return jsonify({'error': 'Specification not found'}), 404
    try:
        db.session.delete(spec)
        db.session.commit()
    except ValueError as error:
        db.session.rollback()
        return jsonify({'error': str(error)}), 400
    return jsonify({'success': True})
