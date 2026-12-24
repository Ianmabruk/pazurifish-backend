from flask import Blueprint, jsonify, request
from sqlalchemy import func
import re
from urllib.parse import urlparse

from app.admin_deletions import delete_admin_record
from app.extensions import db
from app.models import Category, Product
from app.routes.auth import get_authenticated_admin

categories_bp = Blueprint('categories', __name__, url_prefix='/api')


def generate_slug(name: str) -> str:
    slug = name.lower().strip()
    slug = re.sub(r'[^a-z0-9]+', '-', slug)
    slug = slug.strip('-')
    return slug


def ensure_unique_slug(base_slug: str, exclude_id: int = None) -> str:
    slug = base_slug
    counter = 1
    while True:
        query = Category.query.filter(func.lower(Category.slug) == slug.lower())
        if exclude_id:
            query = query.filter(Category.id != exclude_id)
        if not query.first():
            return slug
        counter += 1
        slug = f"{base_slug}-{counter}"


def _validated_image_url(value):
    if value is None:
        return ''
    if not isinstance(value, str):
        raise ValueError('Category image URL must be text.')
    image_url = value.strip()
    if not image_url:
        return ''
    if image_url.startswith('/images/') and '..' not in image_url.split('/'):
        return image_url
    parsed = urlparse(image_url)
    if parsed.scheme == 'https' and parsed.netloc:
        return image_url
    raise ValueError('Use a secure image URL or a permanent /images/ asset path.')


def _validated_display_order(value):
    if isinstance(value, bool):
        raise ValueError('Display order must be a non-negative integer.')
    try:
        display_order = int(value)
    except (TypeError, ValueError):
        raise ValueError('Display order must be a non-negative integer.')
    if display_order < 0 or str(value).strip() not in {str(display_order), f'+{display_order}'}:
        raise ValueError('Display order must be a non-negative integer.')
    return display_order


def _validated_boolean(payload, key, default=None):
    if key not in payload:
        return default
    value = payload[key]
    if not isinstance(value, bool):
        raise ValueError(f'{key} must be a boolean.')
    return value


def _category_name_exists(name, exclude_id=None):
    normalized_name = re.sub(r'\s+', ' ', name).strip().casefold()
    return any(
        category.id != exclude_id
        and re.sub(r'\s+', ' ', category.name).strip().casefold() == normalized_name
        for category in Category.query.all()
    )


@categories_bp.get('/categories')
def list_categories():
    categories = Category.query.filter_by(is_active=True).order_by(Category.display_order.asc(), Category.id.asc()).all()
    response = jsonify({'categories': [category.to_dict() for category in categories]})
    response.headers['Cache-Control'] = 'public, max-age=30, must-revalidate'
    response.headers['ETag'] = f'"categories-{hash(str([category.updated_at.isoformat() if category.updated_at else category.id for category in categories]))}"'
    return response


@categories_bp.get('/categories/homepage')
def homepage_categories():
    categories = Category.query.filter_by(is_active=True, show_on_homepage=True).order_by(Category.display_order.asc(), Category.id.asc()).all()
    response = jsonify({'categories': [category.to_dict() for category in categories]})
    response.headers['Cache-Control'] = 'public, max-age=30, must-revalidate'
    response.headers['ETag'] = f'"categories-homepage-{hash(str([category.updated_at.isoformat() if category.updated_at else category.id for category in categories]))}"'
    return response


@categories_bp.route('/admin/categories', methods=['GET', 'POST'])
def manage_categories():
    if get_authenticated_admin() is None:
        return jsonify({'error': 'Unauthorized'}), 401

    if request.method == 'POST':
        payload = request.get_json(silent=True) or {}
        name = re.sub(r'\s+', ' ', str(payload.get('name') or '')).strip()
        if not name:
            return jsonify({'error': 'Category name is required.'}), 400
        if _category_name_exists(name):
            return jsonify({'error': 'Category already exists.'}), 400
        base_slug = generate_slug(name)
        slug = ensure_unique_slug(base_slug)
        try:
            image_url = _validated_image_url(payload.get('image_url', ''))
            display_order = _validated_display_order(payload.get('display_order', 0))
            is_active = _validated_boolean(payload, 'is_active', True)
            show_on_homepage = _validated_boolean(payload, 'show_on_homepage', True)
        except ValueError as error:
            return jsonify({'error': str(error)}), 400
        category = Category(
            name=name,
            slug=slug,
            description=str(payload.get('description') or '').strip(),
            image_url=image_url,
            display_order=display_order,
            is_active=is_active,
            show_on_homepage=show_on_homepage,
        )
        db.session.add(category)
        db.session.commit()
        return jsonify({'category': category.to_dict()}), 201

    categories = Category.query.order_by(Category.display_order.asc(), Category.id.asc()).all()
    return jsonify({'categories': [category.to_dict() for category in categories]})


@categories_bp.route('/admin/categories/<int:category_id>', methods=['PUT', 'DELETE'])
def manage_category(category_id):
    if get_authenticated_admin() is None:
        return jsonify({'error': 'Unauthorized'}), 401

    category = Category.query.get_or_404(category_id)
    if request.method == 'DELETE':
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            payload = {}
        reassign_to_id = payload.get('reassign_to', request.args.get('reassign_to'))
        if reassign_to_id is not None:
            if isinstance(reassign_to_id, bool):
                return jsonify({'error': 'reassign_to must be a positive category ID.'}), 400
            try:
                reassign_to_id = int(reassign_to_id)
            except (TypeError, ValueError):
                return jsonify({'error': 'reassign_to must be a positive category ID.'}), 400
            if reassign_to_id <= 0 or reassign_to_id == category_id:
                return jsonify({'error': 'Choose a different, valid target category.'}), 400
        
        # Check if category has products
        product_count = Product.query.filter_by(category_id=category_id).count()
        if product_count > 0:
            if not reassign_to_id:
                return jsonify({
                    'error': f'Category has {product_count} product(s). Provide reassign_to category ID to reassign products before deletion.',
                    'product_count': product_count,
                    'requires_reassignment': True
                }), 409
            
            # Verify reassignment target exists
            target_category = db.session.get(Category, reassign_to_id)
            if not target_category:
                return jsonify({'error': 'Reassignment target category not found.'}), 404
            
            # Reassign products
            Product.query.filter_by(category_id=category_id).update(
                {Product.category_id: reassign_to_id, Product.category: target_category.name},
                synchronize_session=False,
            )
        
        return delete_admin_record(category, 'category', category_id, (category.image_url, category.description))

    payload = request.get_json(silent=True) or {}
    try:
        name = None
        if 'name' in payload:
            name = re.sub(r'\s+', ' ', str(payload['name'] or '')).strip()
            if not name:
                raise ValueError('Category name is required.')
            if _category_name_exists(name, exclude_id=category_id):
                raise ValueError('Category already exists.')
        image_url = _validated_image_url(payload['image_url']) if 'image_url' in payload else None
        display_order = _validated_display_order(payload['display_order']) if 'display_order' in payload else None
        is_active = _validated_boolean(payload, 'is_active') if 'is_active' in payload else None
        show_on_homepage = _validated_boolean(payload, 'show_on_homepage') if 'show_on_homepage' in payload else None
        description = str(payload.get('description') or '').strip() if 'description' in payload else None
    except ValueError as error:
        return jsonify({'error': str(error)}), 400

    if name is not None:
        category.name = name
        base_slug = generate_slug(name)
        category.slug = ensure_unique_slug(base_slug, exclude_id=category_id)
        Product.query.filter_by(category_id=category_id).update(
            {Product.category: name},
            synchronize_session=False,
        )
    if image_url is not None:
        category.image_url = image_url
    if description is not None:
        category.description = description
    if display_order is not None:
        category.display_order = display_order
    if is_active is not None:
        category.is_active = is_active
    if show_on_homepage is not None:
        category.show_on_homepage = show_on_homepage
    db.session.commit()
    return jsonify({'category': category.to_dict()})


@categories_bp.post('/admin/categories/clear-all')
def admin_clear_all_categories():
    admin = get_authenticated_admin()
    if admin is None:
        return jsonify({'error': 'Unauthorized'}), 401
    payload = request.get_json(silent=True) or {}
    confirmation = payload.get('confirmation')
    if confirmation != 'CLEAR ALL CATEGORIES':
        return jsonify({'error': 'Please confirm with "CLEAR ALL CATEGORIES".'}), 400
    
    category_ids = [c.id for c in Category.query.with_entities(Category.id).all()]
    if not category_ids:
        return jsonify({'deleted_count': 0, 'deleted_ids': [], 'message': 'No categories to delete.'}), 200
    
    # Check for products in categories
    products_with_categories = Product.query.filter(Product.category_id.in_(category_ids)).count()
    if products_with_categories > 0:
        return jsonify({
            'error': f'Cannot delete categories: {products_with_categories} product(s) are assigned to these categories. Reassign or delete products first.',
            'products_affected': products_with_categories
        }), 409
    
    Category.query.filter(Category.id.in_(category_ids)).delete(synchronize_session=False)
    db.session.commit()
    
    return jsonify({
        'deleted_count': len(category_ids),
        'deleted_ids': category_ids,
        'message': f'All {len(category_ids)} categories permanently deleted.'
    }), 200
