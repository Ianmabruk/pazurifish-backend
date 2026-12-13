import requests
import math
from dataclasses import dataclass
from typing import Optional, List, Dict, Any
from functools import lru_cache
import time

from flask import current_app


MILES_TO_KM = 1.609344
EARTH_RADIUS_KM = 6371.0

# OSRM API configuration
OSRM_BASE_URL = "http://router.project-osrm.org"
OSRM_TIMEOUT = 10  # seconds

# Nominatim API configuration (for geocoding/autocomplete)
NOMINATIM_BASE_URL = "https://nominatim.openstreetmap.org"
NOMINATIM_TIMEOUT = 10  # seconds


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
    destination_name: str = ""
    destination_address: str = ""


@dataclass
class LocationSuggestion:
    place_id: str
    display_name: str
    latitude: float
    longitude: float
    address_type: str
    importance: float


def get_shop_coordinates() -> ShopCoordinates:
    """Get shop coordinates from admin settings."""
    from app.models import AdminSetting
    
    lat_setting = AdminSetting.query.filter_by(key='shop_latitude').first()
    lon_setting = AdminSetting.query.filter_by(key='shop_longitude').first()
    addr_setting = AdminSetting.query.filter_by(key='shop_address').first()
    
    latitude = float(lat_setting.value) if lat_setting else -1.3251934
    longitude = float(lon_setting.value) if lon_setting else 36.7794828
    address = addr_setting.value if addr_setting else 'Soleria Apartments, Langata, Nairobi, Kenya'
    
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


def get_driving_distance_km(shop_lat: float, shop_lon: float, dest_lat: float, dest_lon: float) -> Optional[float]:
    """
    Get driving distance in kilometers using OSRM API.
    Returns None if the API fails.
    """
    url = f"{OSRM_BASE_URL}/route/v1/driving/{shop_lon},{shop_lat};{dest_lon},{dest_lat}"
    params = {'overview': 'false', 'steps': 'false'}
    
    try:
        response = requests.get(url, params=params, timeout=OSRM_TIMEOUT)
        if response.status_code == 200:
            data = response.json()
            if data.get('code') == 'Ok' and data.get('routes'):
                route = data['routes'][0]
                distance_m = route['distance']
                return distance_m / 1000  # Convert to km
    except Exception:
        pass
    return None


def search_locations(query: str, limit: int = 10) -> List[LocationSuggestion]:
    """
    Search for locations using OpenStreetMap Nominatim API.
    Returns a list of location suggestions.
    """
    url = f"{NOMINATIM_BASE_URL}/search"
    params = {
        'q': query,
        'format': 'json',
        'limit': limit,
        'countrycodes': 'ke',  # Kenya only
        'addressdetails': 1,
        'extratags': 1,
        'namedetails': 1,
    }
    headers = {
        'User-Agent': 'Pazuri Fish Delivery App (pazurifish.com)',
        'Accept': 'application/json',
    }
    
    try:
        response = requests.get(url, params=params, headers=headers, timeout=NOMINATIM_TIMEOUT)
        if response.status_code == 200:
            data = response.json()
            suggestions = []
            for item in data:
                lat = float(item.get('lat', 0))
                lon = float(item.get('lon', 0))
                if lat == 0 and lon == 0:
                    continue
                suggestions.append(LocationSuggestion(
                    place_id=str(item.get('place_id', '')),
                    display_name=item.get('display_name', ''),
                    latitude=lat,
                    longitude=lon,
                    address_type=item.get('type', ''),
                    importance=float(item.get('importance', 0)),
                ))
            return suggestions
    except Exception:
        pass
    return []


def get_location_details(place_id: str) -> Optional[LocationSuggestion]:
    """
    Get detailed location information from place_id using Nominatim.
    """
    url = f"{NOMINATIM_BASE_URL}/details"
    params = {
        'place_id': place_id,
        'format': 'json',
    }
    headers = {
        'User-Agent': 'Pazuri Fish Delivery App (pazurifish.com)',
        'Accept': 'application/json',
    }
    
    try:
        response = requests.get(url, params=params, headers=headers, timeout=NOMINATIM_TIMEOUT)
        if response.status_code == 200:
            data = response.json()
            lat = float(data.get('lat', 0))
            lon = float(data.get('lon', 0))
            if lat == 0 and lon == 0:
                return None
            return LocationSuggestion(
                place_id=str(data.get('place_id', '')),
                display_name=data.get('display_name', ''),
                latitude=lat,
                longitude=lon,
                address_type=data.get('type', ''),
                importance=float(data.get('importance', 0)),
            )
    except Exception:
        pass
    return None


def calculate_delivery_zone(
    customer_lat: float, 
    customer_lon: float,
    destination_name: str = "",
    destination_address: str = "",
    use_driving_distance: bool = True
) -> DeliveryZoneResult:
    """
    Calculate the delivery zone and fee for a customer location.
    
    Uses driving distance (via OSRM) from the shop by default.
    Falls back to straight-line (Haversine) distance if driving distance fails.
    
    Zones are based on driving distance with configurable interval (default 2 miles).
    Price = CEIL(distance_in_miles / interval) * price_per_interval
    """
    shop = get_shop_coordinates()
    config = get_delivery_config()
    
    distance_km = None
    used_driving_distance = False
    
    if use_driving_distance:
        distance_km = get_driving_distance_km(
            shop.latitude, shop.longitude, customer_lat, customer_lon
        )
        used_driving_distance = distance_km is not None
    
    # Fallback to straight-line distance if driving distance fails
    if distance_km is None:
        distance_km = haversine_distance(shop.latitude, shop.longitude, customer_lat, customer_lon)
        used_driving_distance = False
    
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
        destination_name=destination_name,
        destination_address=destination_address,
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