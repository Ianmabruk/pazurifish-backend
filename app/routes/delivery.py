import math
import os

from flask import Blueprint, jsonify, request

from app.extensions import db
from app.models import DeliveryDestination, DeliveryZone, AdminSetting
from app.routes.auth import get_authenticated_admin
from app.delivery_service import (
    calculate_delivery_zone,
    get_shop_coordinates,
    get_zone_boundaries,
    get_delivery_config,
    search_locations,
    get_location_details,
    ShopCoordinates,
    LocationSuggestion,
)
from app.google_maps import GoogleMapsError

delivery_bp = Blueprint('delivery', __name__, url_prefix='/api')


def _admin_required():
    admin = get_authenticated_admin()
    if admin is None:
        return jsonify({'error': 'Unauthorized'}), 401
    return None


def _validated_coordinates(payload):
    latitude = payload.get('latitude')
    longitude = payload.get('longitude')
    if latitude is None and longitude is None:
        return None, None
    if isinstance(latitude, bool) or isinstance(longitude, bool):
        raise ValueError('Latitude and longitude must be valid coordinates.')
    try:
        latitude = float(latitude)
        longitude = float(longitude)
    except (TypeError, ValueError):
        raise ValueError('Latitude and longitude must be valid coordinates.')
    if not math.isfinite(latitude) or not math.isfinite(longitude) or not (-90 <= latitude <= 90) or not (-180 <= longitude <= 180):
        raise ValueError('Latitude and longitude are outside valid coordinate ranges.')
    return latitude, longitude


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


# ---------- Location Search (Autocomplete) ----------


@delivery_bp.get('/delivery/search')
def delivery_search():
    """Search for locations using autocomplete."""
    query = request.args.get('q', '').strip()
    if not query or len(query) < 2:
        return jsonify({'suggestions': []})
    
    limit = request.args.get('limit', 10, type=int)
    limit = min(max(limit, 1), 20)
    
    try:
        suggestions = search_locations(query, limit)
    except GoogleMapsError as error:
        return jsonify({'error': error.message, 'code': error.provider_status}), error.status_code

    return jsonify({
        'suggestions': [
            {
                'place_id': s.place_id,
                'display_name': s.display_name,
                'latitude': s.latitude,
                'longitude': s.longitude,
                'address_type': s.address_type,
                'importance': s.importance,
            }
            for s in suggestions
        ]
    })


@delivery_bp.get('/delivery/location/<place_id>')
def delivery_location_details(place_id):
    """Get detailed location information from place_id."""
    try:
        location = get_location_details(place_id)
    except GoogleMapsError as error:
        return jsonify({'error': error.message, 'code': error.provider_status}), error.status_code
    if not location:
        return jsonify({'error': 'Location not found'}), 404
    
    return jsonify({
        'place_id': location.place_id,
        'display_name': location.display_name,
        'latitude': location.latitude,
        'longitude': location.longitude,
        'address_type': location.address_type,
        'importance': location.importance,
    })


# ---------- Circular GPS Delivery Zones ----------


@delivery_bp.post('/delivery/calculate')
def delivery_calculate():
    """Calculate delivery zone and fee from customer GPS coordinates."""
    payload = request.get_json(silent=True) or {}
    
    try:
        latitude = float(payload.get('latitude'))
        longitude = float(payload.get('longitude'))
    except (TypeError, ValueError):
        return jsonify({'error': 'Valid latitude and longitude are required.'}), 400
    
    if not (-90 <= latitude <= 90) or not (-180 <= longitude <= 180):
        return jsonify({'error': 'Invalid coordinates.'}), 400
    
    destination_name = str(payload.get('destination_name') or '').strip()
    destination_address = str(payload.get('destination_address') or '').strip()
    
    try:
        result = calculate_delivery_zone(
            latitude,
            longitude,
            destination_name=destination_name,
            destination_address=destination_address,
            use_driving_distance=True,
        )
    except GoogleMapsError as error:
        return jsonify({'error': error.message, 'code': error.provider_status}), error.status_code
    
    return jsonify({
        'success': result.within_max_radius,
        'distance_km': result.distance_km,
        'distance_miles': result.distance_miles,
        'duration': result.duration,
        'route': {
            'description': result.route_description,
            'encoded_polyline': result.encoded_polyline,
        },
        'zone_number': result.zone_number,
        'delivery_fee': result.delivery_fee,
        'currency': result.currency,
        'within_max_radius': result.within_max_radius,
        'max_radius_miles': result.max_radius_miles,
        'error': (
            None if result.within_max_radius
            else f'Delivery location is outside the current delivery area (max {result.max_radius_miles:g} miles from shop).'
        ),
        'shop_coordinates': {
            'latitude': result.shop_coordinates.latitude,
            'longitude': result.shop_coordinates.longitude,
            'address': result.shop_coordinates.address,
        },
        'destination_name': result.destination_name,
        'destination_address': result.destination_address,
    })


@delivery_bp.get('/delivery/google-maps/status')
def google_maps_status():
    return jsonify({
        'configured': bool(os.getenv('GOOGLE_MAPS_API_KEY', '').strip()),
        'provider': 'Google Maps Platform',
    })


@delivery_bp.get('/delivery/zones/circular')
def delivery_circular_zones():
    """Get circular zone boundaries for map visualization."""
    boundaries = get_zone_boundaries()
    shop = get_shop_coordinates()
    config = get_delivery_config()
    
    return jsonify({
        'shop_coordinates': {
            'latitude': shop.latitude,
            'longitude': shop.longitude,
            'address': shop.address,
        },
        'zone_boundaries': boundaries,
        'config': {
            'interval_miles': config['interval_miles'],
            'price_per_interval': config['price_per_interval'],
        },
    })


@delivery_bp.get('/delivery/shop-coordinates')
def delivery_shop_coordinates():
    """Get shop coordinates for frontend map initialization."""
    shop = get_shop_coordinates()
    return jsonify({
        'latitude': shop.latitude,
        'longitude': shop.longitude,
        'address': shop.address,
    })


# ---------- Admin management for circular zones ----------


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
    try:
        latitude, longitude = _validated_coordinates(payload)
    except ValueError as error:
        return jsonify({'error': str(error)}), 400
    if latitude is None or longitude is None:
        return jsonify({'error': 'Select a location on Google Maps before saving this destination.'}), 400
    dtype = str(payload.get('type') or 'apartment').strip()
    corridor = str(payload.get('corridor') or '').strip()
    destination = DeliveryDestination(
        zone_id=zone.id,
        name=name,
        type=dtype,
        corridor=corridor,
        address=str(payload.get('address') or '').strip(),
        latitude=latitude,
        longitude=longitude,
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
    if 'latitude' in payload or 'longitude' in payload:
        try:
            latitude, longitude = _validated_coordinates(payload)
        except ValueError as error:
            return jsonify({'error': str(error)}), 400
        if latitude is None or longitude is None:
            return jsonify({'error': 'Latitude and longitude must be supplied together.'}), 400
        destination.latitude = latitude
        destination.longitude = longitude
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


# ---------- Admin management for circular zone configuration ----------


@delivery_bp.get('/admin/delivery/circular-config')
def admin_get_circular_config():
    error = _admin_required()
    if error:
        return error
    config = get_delivery_config()
    shop = get_shop_coordinates()
    boundaries = get_zone_boundaries()
    return jsonify({
        'config': config,
        'shop_coordinates': {
            'latitude': shop.latitude,
            'longitude': shop.longitude,
            'address': shop.address,
        },
        'zone_boundaries': boundaries,
    })


@delivery_bp.put('/admin/delivery/circular-config')
def admin_update_circular_config():
    error = _admin_required()
    if error:
        return error
    payload = request.get_json(silent=True) or {}
    
    if 'interval_miles' in payload:
        try:
            interval = float(payload.get('interval_miles'))
        except (TypeError, ValueError):
            return jsonify({'error': 'Interval must be a valid number.'}), 400
        if interval <= 0:
            return jsonify({'error': 'Interval must be positive.'}), 400
        setting = AdminSetting.query.filter_by(key='delivery_zone_interval_miles').first()
        if setting:
            setting.value = str(interval)
        else:
            setting = AdminSetting(key='delivery_zone_interval_miles', value=str(interval))
            db.session.add(setting)
    
    if 'price_per_interval' in payload:
        try:
            price = int(payload.get('price_per_interval'))
        except (TypeError, ValueError):
            return jsonify({'error': 'Price per interval must be a valid integer.'}), 400
        if price < 0:
            return jsonify({'error': 'Price cannot be negative.'}), 400
        setting = AdminSetting.query.filter_by(key='delivery_zone_price_per_interval').first()
        if setting:
            setting.value = str(price)
        else:
            setting = AdminSetting(key='delivery_zone_price_per_interval', value=str(price))
            db.session.add(setting)

    if 'max_radius_miles' in payload:
        try:
            max_radius = float(payload.get('max_radius_miles'))
        except (TypeError, ValueError):
            return jsonify({'error': 'Maximum radius must be a valid number.'}), 400
        if not math.isfinite(max_radius) or max_radius <= 0:
            return jsonify({'error': 'Maximum radius must be positive.'}), 400
        setting = AdminSetting.query.filter_by(key='delivery_zone_max_radius_miles').first()
        if setting:
            setting.value = str(max_radius)
        else:
            db.session.add(AdminSetting(
                key='delivery_zone_max_radius_miles',
                value=str(max_radius),
            ))
    
    if 'shop_latitude' in payload:
        try:
            lat = float(payload.get('shop_latitude'))
        except (TypeError, ValueError):
            return jsonify({'error': 'Shop latitude must be a valid number.'}), 400
        if not (-90 <= lat <= 90):
            return jsonify({'error': 'Invalid latitude.'}), 400
        setting = AdminSetting.query.filter_by(key='shop_latitude').first()
        if setting:
            setting.value = str(lat)
        else:
            setting = AdminSetting(key='shop_latitude', value=str(lat))
            db.session.add(setting)
    
    if 'shop_longitude' in payload:
        try:
            lon = float(payload.get('shop_longitude'))
        except (TypeError, ValueError):
            return jsonify({'error': 'Shop longitude must be a valid number.'}), 400
        if not (-180 <= lon <= 180):
            return jsonify({'error': 'Invalid longitude.'}), 400
        setting = AdminSetting.query.filter_by(key='shop_longitude').first()
        if setting:
            setting.value = str(lon)
        else:
            setting = AdminSetting(key='shop_longitude', value=str(lon))
            db.session.add(setting)
    
    if 'shop_address' in payload:
        address = str(payload.get('shop_address') or '').strip()
        setting = AdminSetting.query.filter_by(key='shop_address').first()
        if setting:
            setting.value = address
        else:
            setting = AdminSetting(key='shop_address', value=address)
            db.session.add(setting)
    
    db.session.commit()
    return jsonify({'message': 'Circular delivery configuration updated.'})


@delivery_bp.get('/admin/delivery/test-distance')
def admin_test_distance():
    """Test distance calculation for verification."""
    error = _admin_required()
    if error:
        return error
    
    try:
        lat = float(request.args.get('latitude', 0))
        lon = float(request.args.get('longitude', 0))
    except (TypeError, ValueError):
        return jsonify({'error': 'Valid latitude and longitude query parameters required.'}), 400
    
    destination_name = request.args.get('destination_name', '')
    destination_address = request.args.get('destination_address', '')
    use_driving = request.args.get('use_driving', 'true').lower() == 'true'
    
    result = calculate_delivery_zone(
        lat, lon,
        destination_name=destination_name,
        destination_address=destination_address,
        use_driving_distance=use_driving
    )
    return jsonify({
        'success': True,
        'distance_km': result.distance_km,
        'distance_miles': result.distance_miles,
        'zone_number': result.zone_number,
        'delivery_fee': result.delivery_fee,
        'currency': result.currency,
        'within_max_radius': result.within_max_radius,
        'max_radius_miles': result.max_radius_miles,
        'shop_coordinates': {
            'latitude': result.shop_coordinates.latitude,
            'longitude': result.shop_coordinates.longitude,
            'address': result.shop_coordinates.address,
        },
        'destination_name': result.destination_name,
        'destination_address': result.destination_address,
        'used_driving_distance': use_driving and result.distance_km is not None,
    })
