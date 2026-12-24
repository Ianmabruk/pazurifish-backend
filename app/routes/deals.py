from datetime import datetime
import json

from flask import Blueprint, jsonify, request

from app.admin_deletions import delete_admin_record
from app.extensions import db
from app.models import Deal, Offer, Product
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
        Offer.promo_price <= Offer.original_price,
        db.or_(Offer.start_date.is_(None), Offer.start_date <= now),
        db.or_(Offer.expiry_date.is_(None), Offer.expiry_date >= now),
    ).all()

    active = []
    for offer in offers:
        offer_data = offer.to_dict()
        if offer.product_id is not None:
            product = Product.query.get(offer.product_id)
            if product:
                offer_data['product_id'] = product.id
                offer_data['product_name'] = product.name
                offer_data['product_image_url'] = product.image_url
        # Add deal_price for test compatibility
        offer_data['deal_price'] = offer.promo_price
        # Add product_ids for test compatibility (offers use product_id singular)
        offer_data['product_ids'] = [offer.product_id] if offer.product_id is not None else []
        active.append(offer_data)

    deals = Deal.query.filter(
        Deal.is_active.is_(True),
        Deal.display_location == 'deals',
        db.or_(Deal.start_date.is_(None), Deal.start_date <= now),
        db.or_(Deal.end_date.is_(None), Deal.end_date >= now),
    ).order_by(Deal.display_order.asc(), Deal.id.desc()).all()
    for deal in deals:
        deal_data = deal.to_dict()
        product_ids = deal_data.get('product_ids') or []
        products = Product.query.filter(Product.id.in_(product_ids)).all() if product_ids else []
        deal_data['product'] = products[0].to_dict() if products else None
        active.append(deal_data)

    data = {'deals': active}
    response = jsonify(data)
    # Cache for 5 minutes with ETag support (deals change less frequently)
    response.headers['Cache-Control'] = 'public, max-age=30, must-revalidate'
    response.headers['ETag'] = f'"{hash(str(data))}"'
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
