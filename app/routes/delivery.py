from flask import Blueprint, jsonify, request

from app.extensions import db
from app.models import DeliveryDestination, DeliveryZone
from app.routes.auth import get_authenticated_admin

delivery_bp = Blueprint('delivery', __name__, url_prefix='/api')


def _admin_required():
    admin = get_authenticated_admin()
    if admin is None:
        return jsonify({'error': 'Unauthorized'}), 401
    return None


@delivery_bp.get('/delivery/zones')
def list_delivery_zones():
    zones = [
        zone.to_dict() for zone in DeliveryZone.query.filter_by(is_active=True).order_by(DeliveryZone.id.asc()).all()
    ]
    return jsonify({'zones': zones})


@delivery_bp.get('/delivery/destinations')
def list_delivery_destinations():
    zone_id = request.args.get('zone_id', type=int)
    query = DeliveryDestination.query.filter_by(is_active=True)
    if zone_id is not None:
        query = query.filter_by(zone_id=zone_id)
    search = (request.args.get('q') or '').strip()
    # "Town" is a customer-facing synonym for the CBD corridor.
    town_synonym = search.lower() == 'town'
    if search:
        pattern = f'%{search.lower()}%'
        conditions = [
            db.func.lower(DeliveryDestination.name).like(pattern),
            db.func.lower(DeliveryDestination.corridor).like(pattern),
            db.func.lower(DeliveryDestination.address).like(pattern),
            db.func.lower(DeliveryDestination.type).like(pattern),
        ]
        if town_synonym:
            conditions.append(db.func.lower(DeliveryDestination.corridor).like('%cbd%'))
        query = query.filter(db.or_(*conditions))
    destinations = [
        destination.to_dict() for destination in query.order_by(DeliveryDestination.name.asc()).all()
    ]
    return jsonify({'destinations': destinations})


@delivery_bp.get('/delivery/price')
def delivery_price():
    destination_id = request.args.get('destination_id', type=int)
    zone_id = request.args.get('zone_id', type=int)

    destination = None
    if destination_id is not None:
        destination = db.session.get(DeliveryDestination, destination_id)
        if destination is None or not destination.is_active:
            return jsonify({'error': 'Destination not found.'}), 404
        zone = destination.zone
    elif zone_id is not None:
        zone = db.session.get(DeliveryZone, zone_id)
        if zone is None or not zone.is_active:
            return jsonify({'error': 'Zone not found.'}), 404
        if zone.code == 'zone-3':
            return jsonify({'error': 'Select a delivery landmark to calculate the correct Zone 3 tier fee.'}), 400
    else:
        return jsonify({'error': 'destination_id or zone_id is required.'}), 400

    if not zone.is_active:
        return jsonify({'error': 'Delivery zone is not active.'}), 400

    return jsonify({
        'zone_id': zone.id,
        'zone_name': zone.name,
        'fee_kes': float(
            destination.fee_kes
            if destination and destination.fee_kes is not None
            else zone.fee_kes
        ),
        'dispatch_hub': zone.dispatch_hub,
        'destination_id': destination.id if destination else None,
        'destination_name': destination.name if destination else None,
        'destination_type': destination.type if destination else None,
        'destination_address': destination.address if destination else None,
    })


# ---------- Admin management ----------


@delivery_bp.get('/admin/delivery/zones')
def admin_list_zones():
    error = _admin_required()
    if error:
        return error
    zones = [zone.to_dict() for zone in DeliveryZone.query.order_by(DeliveryZone.id.asc()).all()]
    return jsonify({'zones': zones})


@delivery_bp.post('/admin/delivery/zones')
def admin_create_zone():
    error = _admin_required()
    if error:
        return error
    payload = request.get_json(silent=True) or {}
    name = str(payload.get('name') or '').strip()
    if not name:
        return jsonify({'error': 'Zone name is required.'}), 400
    try:
        fee = float(payload.get('fee_kes', 0) or 0)
        minimum_order = float(payload.get('minimum_order_amount', 0) or 0)
    except (TypeError, ValueError):
        return jsonify({'error': 'Delivery fee must be a valid number.'}), 400
    if fee < 0 or minimum_order < 0:
        return jsonify({'error': 'Delivery fee and minimum order cannot be negative.'}), 400
    zone = DeliveryZone(
        name=name,
        fee_kes=fee,
        minimum_order_amount=minimum_order,
        dispatch_hub=str(payload.get('dispatch_hub') or '').strip(),
        is_active=bool(payload.get('is_active', True)),
    )
    db.session.add(zone)
    db.session.commit()
    return jsonify({'zone': zone.to_dict()}), 201


@delivery_bp.put('/admin/delivery/zones/<int:zone_id>')
def admin_update_zone(zone_id):
    error = _admin_required()
    if error:
        return error
    zone = db.session.get(DeliveryZone, zone_id)
    if zone is None:
        return jsonify({'error': 'Zone not found.'}), 404
    payload = request.get_json(silent=True) or {}
    if 'name' in payload:
        name = str(payload.get('name') or '').strip()
        if not name:
            return jsonify({'error': 'Zone name is required.'}), 400
        zone.name = name
    if 'fee_kes' in payload:
        try:
            fee = float(payload.get('fee_kes') or 0)
        except (TypeError, ValueError):
            return jsonify({'error': 'Delivery fee must be a valid number.'}), 400
        if fee < 0:
            return jsonify({'error': 'Delivery fee cannot be negative.'}), 400
        zone.fee_kes = fee
    if 'dispatch_hub' in payload:
        zone.dispatch_hub = str(payload.get('dispatch_hub') or '').strip()
    if 'minimum_order_amount' in payload:
        try:
            minimum_order = float(payload.get('minimum_order_amount') or 0)
        except (TypeError, ValueError):
            return jsonify({'error': 'Minimum order must be a valid number.'}), 400
        if minimum_order < 0:
            return jsonify({'error': 'Minimum order cannot be negative.'}), 400
        zone.minimum_order_amount = minimum_order
    if 'is_active' in payload:
        zone.is_active = bool(payload.get('is_active'))
    db.session.commit()
    return jsonify({'zone': zone.to_dict()})


@delivery_bp.delete('/admin/delivery/zones/<int:zone_id>')
def admin_delete_zone(zone_id):
    error = _admin_required()
    if error:
        return error
    zone = db.session.get(DeliveryZone, zone_id)
    if zone is None:
        return jsonify({'error': 'Zone not found.'}), 404
    db.session.delete(zone)
    db.session.commit()
    return jsonify({'deleted': True, 'id': zone_id})


@delivery_bp.get('/admin/delivery/destinations')
def admin_list_destinations():
    error = _admin_required()
    if error:
        return error
    zone_id = request.args.get('zone_id', type=int)
    query = DeliveryDestination.query
    if zone_id is not None:
        query = query.filter_by(zone_id=zone_id)
    destinations = [
        destination.to_dict() for destination in query.order_by(DeliveryDestination.name.asc()).all()
    ]
    return jsonify({'destinations': destinations})


@delivery_bp.post('/admin/delivery/destinations')
def admin_create_destination():
    error = _admin_required()
    if error:
        return error
    payload = request.get_json(silent=True) or {}
    zone_id = payload.get('zone_id')
    zone = db.session.get(DeliveryZone, zone_id) if zone_id is not None else None
    if zone is None:
        return jsonify({'error': 'A valid zone is required.'}), 400
    name = str(payload.get('name') or '').strip()
    if not name:
        return jsonify({'error': 'Destination name is required.'}), 400
    dtype = str(payload.get('type') or 'apartment').strip()
    corridor = str(payload.get('corridor') or '').strip()
    destination = DeliveryDestination(
        zone_id=zone.id,
        name=name,
        type=dtype,
        corridor=corridor,
        address=str(payload.get('address') or '').strip(),
        latitude=payload.get('latitude'),
        longitude=payload.get('longitude'),
        is_active=bool(payload.get('is_active', True)),
    )
    db.session.add(destination)
    db.session.commit()
    return jsonify({'destination': destination.to_dict()}), 201


@delivery_bp.put('/admin/delivery/destinations/<int:destination_id>')
def admin_update_destination(destination_id):
    error = _admin_required()
    if error:
        return error
    destination = db.session.get(DeliveryDestination, destination_id)
    if destination is None:
        return jsonify({'error': 'Destination not found.'}), 404
    payload = request.get_json(silent=True) or {}
    if 'zone_id' in payload:
        zone = db.session.get(DeliveryZone, payload.get('zone_id'))
        if zone is None:
            return jsonify({'error': 'A valid zone is required.'}), 400
        destination.zone_id = zone.id
    if 'name' in payload:
        name = str(payload.get('name') or '').strip()
        if not name:
            return jsonify({'error': 'Destination name is required.'}), 400
        destination.name = name
    if 'type' in payload:
        destination.type = str(payload.get('type') or 'apartment').strip()
    if 'corridor' in payload:
        destination.corridor = str(payload.get('corridor') or '').strip()
    if 'address' in payload:
        destination.address = str(payload.get('address') or '').strip()
    if 'latitude' in payload:
        destination.latitude = payload.get('latitude')
    if 'longitude' in payload:
        destination.longitude = payload.get('longitude')
    if 'is_active' in payload:
        destination.is_active = bool(payload.get('is_active'))
    db.session.commit()
    return jsonify({'destination': destination.to_dict()})


@delivery_bp.delete('/admin/delivery/destinations/<int:destination_id>')
def admin_delete_destination(destination_id):
    error = _admin_required()
    if error:
        return error
    destination = db.session.get(DeliveryDestination, destination_id)
    if destination is None:
        return jsonify({'error': 'Destination not found.'}), 404
    db.session.delete(destination)
    db.session.commit()
    return jsonify({'deleted': True, 'id': destination_id})
