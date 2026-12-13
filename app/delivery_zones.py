import math
from dataclasses import dataclass
from typing import Optional

from flask import current_app


MILES_TO_KM = 1.609344
EARTH_RADIUS_KM = 6371.0


@dataclass
class ShopCoordinates:
    latitude: float
    longitude: float
    address: str


@dataclass
class DeliveryZoneResult:
    distance_km: float
    distance_miles: float
    zone_number: int
    delivery_fee: int
    currency: str
    shop_coordinates: ShopCoordinates
    within_max_radius: bool
    max_radius_miles: float


def get_shop_coordinates() -> ShopCoordinates:
    """Get shop coordinates from admin settings."""
    from app.models import AdminSetting
    
    lat_setting = AdminSetting.query.filter_by(key='shop_latitude').first()
    lon_setting = AdminSetting.query.filter_by(key='shop_longitude').first()
    addr_setting = AdminSetting.query.filter_by(key='shop_address').first()
    
    latitude = float(lat_setting.value) if lat_setting else -1.3678
    longitude = float(lon_setting.value) if lon_setting else 36.7306
    address = addr_setting.value if addr_setting else 'Soleri Apartments, Shop No. 3, Maboko Road, Langata, Nairobi'
    
    return ShopCoordinates(latitude=latitude, longitude=longitude, address=address)


def get_delivery_config() -> dict:
    """Get delivery zone configuration from admin settings."""
    from app.models import AdminSetting
    
    def get_float(key: str, default: float) -> float:
        setting = AdminSetting.query.filter_by(key=key).first()
        return float(setting.value) if setting else default
    
    def get_int(key: str, default: int) -> int:
        setting = AdminSetting.query.filter_by(key=key).first()
        return int(setting.value) if setting else default
    
    return {
        'interval_miles': get_float('delivery_zone_interval_miles', 2.0),
        'price_per_interval': get_int('delivery_zone_price_per_interval', 100),
        'max_radius_miles': get_float('delivery_max_radius_miles', 12.0),
    }


def haversine_distance(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """
    Calculate the great-circle distance between two points on Earth using the Haversine formula.
    Returns distance in kilometers.
    """
    lat1_rad = math.radians(lat1)
    lon1_rad = math.radians(lon1)
    lat2_rad = math.radians(lat2)
    lon2_rad = math.radians(lon2)
    
    dlat = lat2_rad - lat1_rad
    dlon = lon2_rad - lon1_rad
    
    a = math.sin(dlat / 2) ** 2 + math.cos(lat1_rad) * math.cos(lat2_rad) * math.sin(dlon / 2) ** 2
    c = 2 * math.asin(math.sqrt(a))
    
    return EARTH_RADIUS_KM * c


def calculate_delivery_zone(customer_lat: float, customer_lon: float) -> DeliveryZoneResult:
    """
    Calculate the delivery zone and fee for a customer location.
    
    Uses straight-line (geodesic) distance from the shop.
    Zones are concentric circles with configurable interval (default 2 miles).
    Price = CEIL(distance_in_miles / interval) * price_per_interval
    """
    shop = get_shop_coordinates()
    config = get_delivery_config()
    
    distance_km = haversine_distance(shop.latitude, shop.longitude, customer_lat, customer_lon)
    distance_miles = distance_km / MILES_TO_KM
    
    interval_miles = config['interval_miles']
    price_per_interval = config['price_per_interval']
    max_radius_miles = config['max_radius_miles']
    
    # Calculate zone: CEIL(distance_miles / interval_miles)
    # Zone 1: 0-2 miles, Zone 2: 2-4 miles, etc.
    if distance_miles <= 0:
        zone_number = 1
    else:
        zone_number = math.ceil(distance_miles / interval_miles)
    
    # Check if within max radius
    within_max_radius = distance_miles <= max_radius_miles
    
    if not within_max_radius:
        delivery_fee = 0
        zone_number = 0
    else:
        delivery_fee = zone_number * price_per_interval
    
    return DeliveryZoneResult(
        distance_km=round(distance_km, 3),
        distance_miles=round(distance_miles, 3),
        zone_number=zone_number,
        delivery_fee=delivery_fee,
        currency='KES',
        shop_coordinates=shop,
        within_max_radius=within_max_radius,
        max_radius_miles=max_radius_miles,
    )


def get_zone_boundaries() -> list:
    """Get the radius boundaries for all zones for map visualization."""
    config = get_delivery_config()
    interval_miles = config['interval_miles']
    max_radius_miles = config['max_radius_miles']
    
    num_zones = math.ceil(max_radius_miles / interval_miles)
    boundaries = []
    for i in range(1, num_zones + 1):
        boundaries.append({
            'zone': i,
            'inner_radius_miles': (i - 1) * interval_miles,
            'outer_radius_miles': i * interval_miles,
            'fee': i * config['price_per_interval'],
        })
    return boundaries