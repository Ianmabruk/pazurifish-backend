from datetime import datetime

from flask import Blueprint, jsonify, request

from app.admin_deletions import delete_admin_record
from app.extensions import db
from app.models import Deal, Offer, Product
from app.routes.auth import get_authenticated_admin

offers_bp = Blueprint('offers', __name__, url_prefix='/api')


@offers_bp.get('/offers')
def list_offers():
    now = datetime.utcnow()
    offers = Offer.query.filter(
        Offer.is_published.is_(True),
        Offer.display_location == 'offers',
    ).all()
    active = []
    for offer in offers:
        if offer.start_date and offer.start_date > now:
            continue
        if offer.expiry_date and offer.expiry_date < now:
            continue
        offer_data = offer.to_dict()
        if offer.product_id is not None:
            product = Product.query.get(offer.product_id)
            if product:
                offer_data['product_id'] = product.id
                offer_data['product_name'] = product.name
                offer_data['product_image_url'] = product.image_url
        active.append(offer_data)

    deal_promotions = Deal.query.filter(
        Deal.is_active.is_(True),
        Deal.display_location == 'offers',
        db.or_(Deal.start_date.is_(None), Deal.start_date <= now),
        db.or_(Deal.end_date.is_(None), Deal.end_date >= now),
    ).order_by(Deal.display_order.asc(), Deal.id.desc()).all()
    for deal in deal_promotions:
        product_ids = deal.to_dict()['product_ids']
        product = Product.query.get(product_ids[0]) if product_ids else None
        active.append({
            'id': -deal.id,
            'title': deal.title,
            'description': deal.description or '',
            'image_url': deal.image_url,
            'badge': 'DEAL',
            'discount_type': 'amount',
            'discount_value': deal.to_dict()['discount_percentage'],
            'original_price': float(deal.original_price or 0),
            'promo_price': float(deal.deal_price or 0),
            'product_id': product.id if product else None,
            'product_name': product.name if product else None,
            'product_image_url': product.image_url if product else None,
            'product': product.to_dict() if product else None,
            'start_date': deal.start_date.isoformat() if deal.start_date else None,
            'expiry_date': deal.end_date.isoformat() if deal.end_date else None,
            'cta_label': 'Shop Deal',
            'cta_url': '#deals',
            'display_location': 'offers',
            'is_published': True,
        })
    data = {'offers': active}
    response = jsonify(data)
    # Cache for 5 minutes with ETag support
    response.headers['Cache-Control'] = 'public, max-age=30, must-revalidate'
    response.headers['ETag'] = f'"{hash(str(data))}"'
    return response


@offers_bp.route('/admin/offers', methods=['GET', 'POST'])
def admin_offers():
    if get_authenticated_admin() is None:
        return jsonify({'error': 'Unauthorized'}), 401

    if request.method == 'POST':
        payload = request.get_json(silent=True) or {}
        display_location = str(payload.get('display_location') or 'offers').strip()
        if display_location not in {'offers', 'deals'}:
            return jsonify({'error': 'Display location must be Offers or Deals of the Week.'}), 400
        product_id = payload.get('product_id')
        if product_id and Product.query.get(product_id) is None:
            return jsonify({'error': 'Product not found.'}), 404

        offer = Offer(
            product_id=product_id,
            title=payload.get('title', 'New Offer'),
            description=payload.get('description', ''),
            image_url=payload.get('image_url'),
            badge=payload.get('badge', 'OFFER'),
            discount_type=payload.get('discount_type', 'percentage'),
            discount_value=float(payload.get('discount_value', 0) or 0),
            original_price=float(payload.get('original_price', 0) or 0),
            promo_price=float(payload.get('promo_price', 0) or 0),
            start_date=datetime.fromisoformat(payload['start_date']) if payload.get('start_date') else None,
            expiry_date=datetime.fromisoformat(payload['expiry_date']) if payload.get('expiry_date') else None,
            cta_label=payload.get('cta_label', 'Shop Offers'),
            cta_url=payload.get('cta_url', '#offers'),
            display_location=display_location,
            is_published=bool(payload.get('is_published', True)),
        )
        db.session.add(offer)
        db.session.commit()
        return jsonify({'offer': offer.to_dict()}), 201

    offers = [offer.to_dict() for offer in Offer.query.order_by(Offer.id.desc()).all()]
    return jsonify({'offers': offers})


@offers_bp.route('/admin/offers/<int:offer_id>', methods=['PUT', 'DELETE'])
def manage_offer(offer_id):
    if get_authenticated_admin() is None:
        return jsonify({'error': 'Unauthorized'}), 401

    offer = Offer.query.get_or_404(offer_id)
    if request.method == 'PUT':
        payload = request.get_json(silent=True) or {}
        if payload.get('product_id') and Product.query.get(payload['product_id']) is None:
            return jsonify({'error': 'Product not found.'}), 404
        if 'display_location' in payload:
            display_location = str(payload.get('display_location') or '').strip()
            if display_location not in {'offers', 'deals'}:
                return jsonify({'error': 'Display location must be Offers or Deals of the Week.'}), 400
            offer.display_location = display_location
        offer.product_id = payload.get('product_id', offer.product_id)
        offer.title = payload.get('title', offer.title)
        offer.description = payload.get('description', offer.description)
        offer.image_url = payload.get('image_url', offer.image_url)
        offer.badge = payload.get('badge', offer.badge)
        offer.discount_type = payload.get('discount_type', offer.discount_type)
        offer.discount_value = float(payload.get('discount_value', offer.discount_value) or 0)
        offer.original_price = float(payload.get('original_price', offer.original_price) or 0)
        offer.promo_price = float(payload.get('promo_price', offer.promo_price) or 0)
        offer.cta_label = payload.get('cta_label', offer.cta_label)
        offer.cta_url = payload.get('cta_url', offer.cta_url)
        if payload.get('start_date'):
            offer.start_date = datetime.fromisoformat(payload['start_date'])
        if payload.get('expiry_date'):
            offer.expiry_date = datetime.fromisoformat(payload['expiry_date'])
        offer.is_published = payload.get('is_published', offer.is_published)
        db.session.commit()
        return jsonify({'offer': offer.to_dict()})

    return delete_admin_record(offer, 'offer', offer_id, (offer.image_url, offer.description))
