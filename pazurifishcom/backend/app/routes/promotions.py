from datetime import datetime
from flask import Blueprint, jsonify, request
from sqlalchemy import or_

from app.extensions import db
from app.models import Promotion
from app.routes.auth import get_authenticated_admin

promotions_bp = Blueprint('promotions', __name__, url_prefix='/api')


def _promo_to_dict(promo):
    return promo.to_dict()


@promotions_bp.get('/promotions')
def list_promotions():
    page = int(request.args.get('page', 1))
    per_page = int(request.args.get('per_page', 20))
    featured_only = request.args.get('featured', 'false').lower() == 'true'
    active_only = request.args.get('active', 'true').lower() == 'true'

    query = Promotion.query

    if featured_only:
        query = query.filter_by(is_featured=True)

    if active_only:
        now = datetime.utcnow()
        query = query.filter(
            Promotion.is_active == True,
            or_(Promotion.start_date.is_(None), Promotion.start_date <= now),
            or_(Promotion.end_date.is_(None), Promotion.end_date >= now)
        )

    query = query.order_by(Promotion.display_order.asc(), Promotion.created_at.desc())

    total = query.count()
    pages = (total + per_page - 1) // per_page
    promotions = query.offset((page - 1) * per_page).limit(per_page).all()

    return jsonify({
        'promotions': [p.to_dict() for p in promotions],
        'total': total,
        'pages': pages,
        'page': page,
        'per_page': per_page,
    })


@promotions_bp.get('/promotions/<int:promo_id>')
def get_promotion(promo_id):
    promo = Promotion.query.get_or_404(promo_id)
    return jsonify({'promotion': promo.to_dict()})


@promotions_bp.post('/promotions')
def create_promotion():
    if get_authenticated_admin() is None:
        return jsonify({'error': 'Unauthorized'}), 401

    payload = request.get_json(silent=True) or {}

    promo = Promotion(
        title=payload.get('title', ''),
        badge=payload.get('badge', 'PROMO'),
        description=payload.get('description', ''),
        image_url=payload.get('image_url', ''),
        discount_type=payload.get('discount_type', 'percentage'),
        discount_value=float(payload.get('discount_value', 0) or 0),
        original_price=float(payload.get('original_price', 0) or 0),
        promo_price=float(payload.get('promo_price', 0) or 0),
        start_date=datetime.fromisoformat(payload['start_date']) if payload.get('start_date') else None,
        end_date=datetime.fromisoformat(payload['end_date']) if payload.get('end_date') else None,
        product_ids=payload.get('product_ids', '[]'),
        category_ids=payload.get('category_ids', '[]'),
        display_order=int(payload.get('display_order', 0) or 0),
        cta_label=payload.get('cta_label', 'Shop Now'),
        cta_url=payload.get('cta_url', '#shop'),
        is_active=bool(payload.get('is_active', True)),
        is_featured=bool(payload.get('is_featured', False)),
    )
    db.session.add(promo)
    db.session.commit()

    return jsonify({'promotion': promo.to_dict()}), 201


@promotions_bp.put('/promotions/<int:promo_id>')
def update_promotion(promo_id):
    if get_authenticated_admin() is None:
        return jsonify({'error': 'Unauthorized'}), 401

    promo = Promotion.query.get_or_404(promo_id)
    payload = request.get_json(silent=True) or {}

    for key, value in payload.items():
        if key in ['start_date', 'end_date'] and value:
            setattr(promo, key, datetime.fromisoformat(value))
        elif key in ['discount_value', 'original_price', 'promo_price']:
            setattr(promo, key, float(value or 0))
        elif key == 'display_order':
            setattr(promo, key, int(value or 0))
        elif key in ['is_active', 'is_featured']:
            setattr(promo, key, bool(value))
        elif hasattr(promo, key):
            setattr(promo, key, value)

    promo.updated_at = datetime.utcnow()
    db.session.commit()

    return jsonify({'promotion': promo.to_dict()})


@promotions_bp.delete('/promotions/<int:promo_id>')
def delete_promotion(promo_id):
    if get_authenticated_admin() is None:
        return jsonify({'error': 'Unauthorized'}), 401

    promo = Promotion.query.get_or_404(promo_id)
    db.session.delete(promo)
    db.session.commit()

    return jsonify({'message': 'Promotion deleted'}), 200


# Admin routes (explicit /admin/promotions for frontend compatibility)
@promotions_bp.route('/admin/promotions', methods=['GET', 'POST'])
def admin_promotions():
    if get_authenticated_admin() is None:
        return jsonify({'error': 'Unauthorized'}), 401

    if request.method == 'POST':
        payload = request.get_json(silent=True) or {}

        promo = Promotion(
            title=payload.get('title', ''),
            badge=payload.get('badge', 'PROMO'),
            description=payload.get('description', ''),
            image_url=payload.get('image_url', ''),
            discount_type=payload.get('discount_type', 'percentage'),
            discount_value=float(payload.get('discount_value', 0) or 0),
            original_price=float(payload.get('original_price', 0) or 0),
            promo_price=float(payload.get('promo_price', 0) or 0),
            start_date=datetime.fromisoformat(payload['start_date']) if payload.get('start_date') else None,
            end_date=datetime.fromisoformat(payload['end_date']) if payload.get('end_date') else None,
            product_ids=payload.get('product_ids', '[]'),
            category_ids=payload.get('category_ids', '[]'),
            display_order=int(payload.get('display_order', 0) or 0),
            cta_label=payload.get('cta_label', 'Shop Now'),
            cta_url=payload.get('cta_url', '#shop'),
            is_active=bool(payload.get('is_active', True)),
            is_featured=bool(payload.get('is_featured', False)),
        )
        db.session.add(promo)
        db.session.commit()
        return jsonify({'promotion': promo.to_dict()}), 201

    # GET
    page = int(request.args.get('page', 1))
    per_page = int(request.args.get('per_page', 20))
    query = Promotion.query.order_by(Promotion.display_order.asc(), Promotion.created_at.desc())
    total = query.count()
    pages = (total + per_page - 1) // per_page
    promotions = query.offset((page - 1) * per_page).limit(per_page).all()
    return jsonify({
        'promotions': [p.to_dict() for p in promotions],
        'total': total,
        'pages': pages,
        'page': page,
        'per_page': per_page,
    })


@promotions_bp.route('/admin/promotions/<int:promo_id>', methods=['PUT', 'DELETE'])
def admin_promotion(promo_id):
    if get_authenticated_admin() is None:
        return jsonify({'error': 'Unauthorized'}), 401

    promo = Promotion.query.get_or_404(promo_id)

    if request.method == 'DELETE':
        db.session.delete(promo)
        db.session.commit()
        return jsonify({'deleted': True, 'id': promo_id})

    payload = request.get_json(silent=True) or {}
    for key, value in payload.items():
        if key in ['start_date', 'end_date'] and value:
            setattr(promo, key, datetime.fromisoformat(value))
        elif key in ['discount_value', 'original_price', 'promo_price']:
            setattr(promo, key, float(value or 0))
        elif key == 'display_order':
            setattr(promo, key, int(value or 0))
        elif key in ['is_active', 'is_featured']:
            setattr(promo, key, bool(value))
        elif hasattr(promo, key):
            setattr(promo, key, value)

    promo.updated_at = datetime.utcnow()
    db.session.commit()
    return jsonify({'promotion': promo.to_dict()})