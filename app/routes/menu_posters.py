import json
import math
from urllib.parse import urlsplit

from flask import Blueprint, jsonify, request
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models import AdminSetting, MenuPoster
from app.routes.auth import get_authenticated_admin


menu_posters_bp = Blueprint('menu_posters', __name__, url_prefix='/api')


def _admin_required():
    if get_authenticated_admin() is None:
        return jsonify({'error': 'Unauthorized'}), 401
    return None


def _safe_image_url(value):
    image_url = str(value or '').strip()
    if not image_url or len(image_url) > 1000:
        return None
    if image_url.startswith('/') and not image_url.startswith('//'):
        if '\\' in image_url or '..' in image_url.split('/'):
            return None
        return image_url
    parsed = urlsplit(image_url)
    if parsed.scheme not in {'http', 'https'} or not parsed.netloc:
        return None
    return image_url


def _validated_fields(payload, current=None):
    current = current or {}
    title = str(payload.get('title', current.get('title', '')) or '').strip()
    category = str(payload.get('category', current.get('category', 'Menu')) or '').strip()
    description = str(payload.get('description', current.get('description', '')) or '').strip()
    image_url = _safe_image_url(payload.get('image_url', current.get('image_url', '')))

    raw_price = payload.get('price', current.get('price'))
    if isinstance(raw_price, bool):
        return None, 'Price must be a positive number.'
    try:
        price = float(raw_price)
    except (TypeError, ValueError):
        return None, 'Price must be a positive number.'
    if not math.isfinite(price) or price <= 0:
        return None, 'Price must be a positive number.'
    if not title or len(title) > 200:
        return None, 'Title is required and must be 200 characters or fewer.'
    if not category or len(category) > 100:
        return None, 'Category is required and must be 100 characters or fewer.'
    if len(description) > 500:
        return None, 'Description must be 500 characters or fewer.'
    if image_url is None:
        return None, 'Provide a valid image URL.'

    is_published = payload.get('is_published', current.get('is_published', False))
    if not isinstance(is_published, bool):
        return None, 'Publication status must be a boolean.'
    raw_order = payload.get('display_order', current.get('display_order', 0))
    if isinstance(raw_order, bool) or not isinstance(raw_order, int) or raw_order < 0:
        return None, 'Display order must be a non-negative integer.'
    return {
        'title': title,
        'category': category,
        'description': description,
        'image_url': image_url,
        'price': price,
        'is_published': is_published,
        'display_order': raw_order,
    }, None


@menu_posters_bp.get('/menu/posters')
def list_public_menu_posters():
    posters = MenuPoster.query.filter_by(
        is_published=True,
        is_deleted=False,
    ).order_by(MenuPoster.display_order.asc(), MenuPoster.id.asc()).all()
    return jsonify({'posters': [poster.to_dict(use_cdn=True) for poster in posters]})


@menu_posters_bp.get('/admin/menu/posters')
def list_admin_menu_posters():
    unauthorized = _admin_required()
    if unauthorized:
        return unauthorized
    posters = MenuPoster.query.filter_by(is_deleted=False).order_by(
        MenuPoster.display_order.asc(),
        MenuPoster.id.asc(),
    ).all()
    return jsonify({'posters': [poster.to_dict() for poster in posters]})


@menu_posters_bp.post('/admin/menu/posters')
def create_menu_poster():
    unauthorized = _admin_required()
    if unauthorized:
        return unauthorized
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({'error': 'A poster object is required.'}), 400
    fields, error = _validated_fields(payload)
    if error:
        return jsonify({'error': error}), 400
    poster = MenuPoster(**fields, source_type='upload')
    db.session.add(poster)
    db.session.commit()
    return jsonify({'poster': poster.to_dict()}), 201


@menu_posters_bp.post('/admin/menu/posters/import-featured')
def import_featured_menu_poster():
    unauthorized = _admin_required()
    if unauthorized:
        return unauthorized
    payload = request.get_json(silent=True)
    featured_id = payload.get('featured_menu_id') if isinstance(payload, dict) else None
    if isinstance(featured_id, bool) or not isinstance(featured_id, int) or featured_id <= 0:
        return jsonify({'error': 'A valid Featured Menu entry is required.'}), 400

    setting = AdminSetting.query.filter_by(key='featured_menu_config').first()
    try:
        config = json.loads(setting.value) if setting and setting.value else {}
    except (TypeError, ValueError):
        return jsonify({'error': 'Featured Menu configuration is unavailable.'}), 503
    items = config.get('items') if isinstance(config, dict) else None
    featured_item = next(
        (
            item for item in items
            if isinstance(item, dict) and item.get('id') == featured_id
        ),
        None,
    ) if isinstance(items, list) else None
    if not featured_item or featured_item.get('visible') is False:
        return jsonify({'error': 'That Featured Menu entry is unavailable for import.'}), 404

    image_url = _safe_image_url(featured_item.get('image_url'))
    title = str(featured_item.get('name') or '').strip()
    try:
        price = float(featured_item.get('price'))
    except (TypeError, ValueError):
        price = 0
    if not image_url or not title or not math.isfinite(price) or price <= 0:
        return jsonify({'error': 'The Featured Menu entry needs an image, title, and positive price.'}), 400

    existing = MenuPoster.query.filter_by(
        source_type='featured_menu',
        source_featured_menu_id=featured_id,
    ).first()
    if existing:
        if not existing.is_deleted:
            return jsonify({'error': 'That Featured Menu entry has already been imported.', 'poster': existing.to_dict()}), 409
        existing.title = title[:200]
        existing.category = str(featured_item.get('category') or 'Featured Menu').strip()[:100] or 'Featured Menu'
        existing.description = str(featured_item.get('description') or '').strip()[:500]
        existing.image_url = image_url
        existing.price = price
        existing.is_deleted = False
        existing.is_published = True
        last_order = db.session.query(db.func.max(MenuPoster.display_order)).filter_by(is_deleted=False).scalar()
        existing.display_order = (last_order or 0) + 1
        db.session.commit()
        return jsonify({'poster': existing.to_dict(), 'restored': True}), 201

    last_order = db.session.query(db.func.max(MenuPoster.display_order)).filter_by(is_deleted=False).scalar()
    poster = MenuPoster(
        title=title[:200],
        category=str(featured_item.get('category') or 'Featured Menu').strip()[:100] or 'Featured Menu',
        description=str(featured_item.get('description') or '').strip()[:500],
        image_url=image_url,
        price=price,
        source_type='featured_menu',
        source_featured_menu_id=featured_id,
        is_published=True,
        display_order=(last_order or 0) + 1,
    )
    db.session.add(poster)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify({'error': 'That Featured Menu entry has already been imported.'}), 409
    return jsonify({'poster': poster.to_dict()}), 201


@menu_posters_bp.put('/admin/menu/posters/reorder')
def reorder_menu_posters():
    unauthorized = _admin_required()
    if unauthorized:
        return unauthorized
    payload = request.get_json(silent=True)
    poster_ids = payload.get('poster_ids') if isinstance(payload, dict) else None
    if not isinstance(poster_ids, list) or any(
        isinstance(poster_id, bool) or not isinstance(poster_id, int) or poster_id <= 0
        for poster_id in poster_ids
    ):
        return jsonify({'error': 'Poster order must be a list of valid poster IDs.'}), 400
    if len(set(poster_ids)) != len(poster_ids):
        return jsonify({'error': 'Poster order cannot contain duplicate IDs.'}), 400

    posters = MenuPoster.query.filter_by(is_deleted=False).all()
    if set(poster_ids) != {poster.id for poster in posters}:
        return jsonify({'error': 'Poster order must include every active poster exactly once.'}), 400
    poster_by_id = {poster.id: poster for poster in posters}
    for order, poster_id in enumerate(poster_ids):
        poster_by_id[poster_id].display_order = order
    db.session.commit()
    return jsonify({'posters': [
        poster.to_dict()
        for poster in sorted(posters, key=lambda item: (item.display_order, item.id))
    ]})


@menu_posters_bp.put('/admin/menu/posters/<int:poster_id>')
def update_menu_poster(poster_id):
    unauthorized = _admin_required()
    if unauthorized:
        return unauthorized
    poster = MenuPoster.query.filter_by(id=poster_id, is_deleted=False).first()
    if poster is None:
        return jsonify({'error': 'Menu poster not found.'}), 404
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({'error': 'A poster object is required.'}), 400
    current = poster.to_dict()
    fields, error = _validated_fields(payload, current)
    if error:
        return jsonify({'error': error}), 400
    for key, value in fields.items():
        setattr(poster, key, value)
    db.session.commit()
    return jsonify({'poster': poster.to_dict()})


@menu_posters_bp.delete('/admin/menu/posters/<int:poster_id>')
def delete_menu_poster(poster_id):
    unauthorized = _admin_required()
    if unauthorized:
        return unauthorized
    poster = MenuPoster.query.filter_by(id=poster_id, is_deleted=False).first()
    if poster is None:
        return jsonify({'error': 'Menu poster not found.'}), 404
    poster.is_published = False
    poster.is_deleted = True
    db.session.commit()
    return jsonify({'deleted': True})
