from datetime import datetime
import json

from flask import Blueprint, jsonify, request

from app.admin_deletions import delete_admin_record
from app.extensions import db
from app.models import Deal, Offer
from app.routes.auth import get_authenticated_admin


deals_bp = Blueprint('deals', __name__, url_prefix='/api')


def parse_datetime(value):
    if not value:
        return None
    parsed = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    if parsed.tzinfo is not None:
        parsed = parsed.replace(tzinfo=None)
    return parsed


@deals_bp.get('/deals')
def public_deals():
    now = datetime.utcnow()
    offers = Offer.query.filter(
        Offer.is_published.is_(True),
        Offer.display_location == 'deals',
        db.func.trim(Offer.title) != '',
        Offer.original_price > 0,
        Offer.promo_price >= 0,
        Offer.promo_price < Offer.original_price,
        db.or_(Offer.start_date.is_(None), Offer.start_date <= now),
        db.or_(Offer.expiry_date.is_(None), Offer.expiry_date >= now),
    ).order_by(Offer.created_at.desc(), Offer.id.desc()).all()
    deals = []
    for display_order, offer in enumerate(offers):
        original_price = float(offer.original_price or 0)
        deal_price = float(offer.promo_price or 0)
        discount_amount = original_price - deal_price
        discount_percentage = round(discount_amount / original_price * 100, 2)
        deals.append({
            'id': offer.id,
            'title': offer.title,
            'description': offer.description or '',
            'image_url': offer.image_url or '',
            'deal_type': 'promotion',
            'product_ids': [offer.product_id] if offer.product_id else [],
            'original_price': original_price,
            'deal_price': deal_price,
            'discount_amount': discount_amount,
            'discount_percentage': discount_percentage,
            'discount_info': offer.badge or '',
            'start_date': offer.start_date.isoformat() if offer.start_date else None,
            'end_date': offer.expiry_date.isoformat() if offer.expiry_date else None,
            'is_active': True,
            'is_featured': False,
            'display_order': display_order,
            'display_location': 'deals',
            'created_at': offer.created_at.isoformat() if offer.created_at else None,
            'updated_at': None,
        })
    response = jsonify({'deals': deals})
    response.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
    response.headers['Pragma'] = 'no-cache'
    response.headers['Expires'] = '0'
    return response


@deals_bp.route('/admin/deals', methods=['GET', 'POST'])
def manage_deals():
    if get_authenticated_admin() is None:
        return jsonify({'error': 'Unauthorized'}), 401

    if request.method == 'POST':
        payload = request.get_json(silent=True) or {}
        display_location = str(payload.get('display_location') or 'deals').strip()
        if display_location not in {'offers', 'deals'}:
            return jsonify({'error': 'Display location must be Offers or Deals of the Week.'}), 400
        title = str(payload.get('title') or '').strip()
        if not title:
            return jsonify({'error': 'Deal title is required.'}), 400
        original_price = float(payload.get('original_price') or 0)
        deal_price = float(payload.get('deal_price') or 0)
        if original_price < 0 or deal_price < 0 or deal_price > original_price:
            return jsonify({'error': 'Discounted price must be between zero and the original price.'}), 400
        discount_amount = max(0.0, original_price - deal_price)
        discount_percentage = round(discount_amount / original_price * 100, 2) if original_price > 0 else 0.0
        product_ids = payload.get('product_ids') or []
        if not isinstance(product_ids, list):
            return jsonify({'error': 'product_ids must be a list.'}), 400
        deal = Deal(
            title=title,
            description=str(payload.get('description') or ''),
            image_url=str(payload.get('image_url') or ''),
            deal_type=str(payload.get('deal_type') or 'bundle'),
            original_price=original_price,
            deal_price=deal_price,
            discount_info=str(payload.get('discount_info') or f'Save KSh {discount_amount:,.2f} ({discount_percentage:g}% off)'),
            product_ids=json.dumps([int(product_id) for product_id in product_ids]),
            start_date=parse_datetime(payload.get('start_date')),
            end_date=parse_datetime(payload.get('end_date')),
            is_active=bool(payload.get('is_active', True)),
            is_featured=bool(payload.get('is_featured', False)),
            display_order=int(payload.get('display_order') or 0),
            display_location=display_location,
        )
        db.session.add(deal)
        db.session.commit()
        return jsonify({'deal': deal.to_dict()}), 201

    deals = Deal.query.order_by(Deal.display_order.asc(), Deal.id.desc()).all()
    return jsonify({'deals': [deal.to_dict() for deal in deals]})


@deals_bp.route('/admin/deals/<int:deal_id>', methods=['PUT', 'DELETE'])
def manage_deal(deal_id):
    if get_authenticated_admin() is None:
        return jsonify({'error': 'Unauthorized'}), 401

    deal = Deal.query.get_or_404(deal_id)
    if request.method == 'DELETE':
        return delete_admin_record(deal, 'deal', deal_id, (deal.image_url, deal.description))

    payload = request.get_json(silent=True) or {}
    for field in ('title', 'description', 'image_url', 'deal_type', 'discount_info'):
        if field in payload:
            setattr(deal, field, str(payload[field]).strip() if field == 'title' else str(payload[field]))
    if 'original_price' in payload:
        deal.original_price = float(payload.get('original_price') or 0)
    if 'deal_price' in payload:
        deal.deal_price = float(payload.get('deal_price') or 0)
    if deal.original_price < 0 or deal.deal_price < 0 or deal.deal_price > deal.original_price:
        db.session.rollback()
        return jsonify({'error': 'Discounted price must be between zero and the original price.'}), 400
    discount_amount = max(0.0, float(deal.original_price or 0) - float(deal.deal_price or 0))
    discount_percentage = round(discount_amount / float(deal.original_price) * 100, 2) if float(deal.original_price or 0) > 0 else 0.0
    deal.discount_info = f'Save KSh {discount_amount:,.2f} ({discount_percentage:g}% off)'
    if 'product_ids' in payload:
        product_ids = payload.get('product_ids') or []
        if not isinstance(product_ids, list):
            return jsonify({'error': 'product_ids must be a list.'}), 400
        deal.product_ids = json.dumps([int(product_id) for product_id in product_ids])
    if 'start_date' in payload:
        deal.start_date = parse_datetime(payload.get('start_date'))
    if 'end_date' in payload:
        deal.end_date = parse_datetime(payload.get('end_date'))
    if 'is_active' in payload:
        deal.is_active = bool(payload['is_active'])
    if 'is_featured' in payload:
        deal.is_featured = bool(payload['is_featured'])
    if 'display_order' in payload:
        deal.display_order = int(payload['display_order'] or 0)
    if 'display_location' in payload:
        display_location = str(payload.get('display_location') or '').strip()
        if display_location not in {'offers', 'deals'}:
            return jsonify({'error': 'Display location must be Offers or Deals of the Week.'}), 400
        deal.display_location = display_location
    db.session.commit()
    return jsonify({'deal': deal.to_dict()})
