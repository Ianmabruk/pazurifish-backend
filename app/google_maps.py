import os
from typing import Any

import requests


GOOGLE_API_TIMEOUT = 10
PLACES_AUTOCOMPLETE_URL = 'https://places.googleapis.com/v1/places:autocomplete'
PLACES_DETAILS_URL = 'https://places.googleapis.com/v1/places'
ROUTES_URL = 'https://routes.googleapis.com/directions/v2:computeRoutes'


class GoogleMapsError(Exception):
    def __init__(self, message: str, status_code: int = 502, provider_status: str = ''):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.provider_status = provider_status


def _api_key() -> str:
    key = os.getenv('GOOGLE_MAPS_API_KEY', '').strip()
    if not key:
        raise GoogleMapsError(
            'Google Maps is not configured. Set GOOGLE_MAPS_API_KEY in the backend environment.',
            503,
            'MISSING_API_KEY',
        )
    return key


def _google_request(method: str, url: str, *, field_mask: str, **kwargs: Any) -> dict:
    headers = {
        'X-Goog-Api-Key': _api_key(),
        'X-Goog-FieldMask': field_mask,
    }
    headers.update(kwargs.pop('headers', {}))
    try:
        response = requests.request(
            method,
            url,
            headers=headers,
            timeout=GOOGLE_API_TIMEOUT,
            **kwargs,
        )
    except requests.RequestException as error:
        raise GoogleMapsError('Google Maps could not be reached. Please try again.', 503, 'NETWORK_ERROR') from error

    try:
        payload = response.json()
    except ValueError as error:
        raise GoogleMapsError('Google Maps returned an unreadable response.', 502, 'INVALID_RESPONSE') from error

    if response.ok:
        return payload

    provider_status = str(payload.get('error', {}).get('status') or '')
    if response.status_code == 429 or provider_status in {'RESOURCE_EXHAUSTED', 'OVER_QUERY_LIMIT'}:
        raise GoogleMapsError('Google Maps request quota has been exceeded.', 429, provider_status)
    if provider_status in {'PERMISSION_DENIED', 'REQUEST_DENIED', 'INVALID_ARGUMENT'}:
        raise GoogleMapsError(
            'Google Maps rejected the request. Check API enablement, key restrictions, and billing.',
            502,
            provider_status,
        )
    raise GoogleMapsError('Google Maps could not complete the request.', 502, provider_status)


def autocomplete(query: str, limit: int = 10) -> list[dict]:
    payload = _google_request(
        'POST',
        PLACES_AUTOCOMPLETE_URL,
        field_mask='suggestions.placePrediction.placeId,suggestions.placePrediction.text.text,suggestions.placePrediction.types',
        json={
            'input': query,
            'includedRegionCodes': ['ke'],
            'languageCode': 'en',
        },
    )
    suggestions = []
    for suggestion in payload.get('suggestions', [])[:limit]:
        prediction = suggestion.get('placePrediction') or {}
        place_id = prediction.get('placeId')
        display_name = (prediction.get('text') or {}).get('text')
        if place_id and display_name:
            suggestions.append({
                'place_id': place_id,
                'display_name': display_name,
                'latitude': None,
                'longitude': None,
                'address_type': ', '.join(prediction.get('types') or []),
                'importance': 0,
            })
    return suggestions


def place_details(place_id: str) -> dict:
    if not place_id or '/' in place_id:
        raise GoogleMapsError('A valid Google place ID is required.', 400, 'INVALID_PLACE_ID')
    payload = _google_request(
        'GET',
        f'{PLACES_DETAILS_URL}/{requests.utils.quote(place_id, safe="")}',
        field_mask='id,displayName,formattedAddress,location,types',
    )
    location = payload.get('location') or {}
    try:
        latitude = float(location['latitude'])
        longitude = float(location['longitude'])
    except (KeyError, TypeError, ValueError) as error:
        raise GoogleMapsError('Google Maps did not return coordinates for this location.', 422, 'INVALID_LOCATION') from error
    if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
        raise GoogleMapsError('Google Maps returned invalid coordinates.', 422, 'INVALID_LOCATION')
    return {
        'place_id': payload.get('id', place_id),
        'display_name': (payload.get('displayName') or {}).get('text') or payload.get('formattedAddress', ''),
        'address': payload.get('formattedAddress', ''),
        'latitude': latitude,
        'longitude': longitude,
        'address_type': ', '.join(payload.get('types') or []),
        'importance': 0,
    }


def driving_route(origin: dict, destination: dict) -> dict:
    payload = _google_request(
        'POST',
        ROUTES_URL,
        field_mask='routes.distanceMeters,routes.duration,routes.description,routes.polyline.encodedPolyline',
        json={
            'origin': {'location': {'latLng': {'latitude': origin['latitude'], 'longitude': origin['longitude']}}},
            'destination': {'location': {'latLng': {'latitude': destination['latitude'], 'longitude': destination['longitude']}}},
            'travelMode': 'DRIVE',
            'routingPreference': 'TRAFFIC_UNAWARE',
            'units': 'METRIC',
        },
    )
    routes = payload.get('routes') or []
    if not routes:
        raise GoogleMapsError('Google Maps found no driving route to this destination.', 422, 'NO_ROUTE')
    route = routes[0]
    try:
        distance_meters = float(route['distanceMeters'])
        duration = str(route['duration'])
    except (KeyError, TypeError, ValueError) as error:
        raise GoogleMapsError('Google Maps returned incomplete route information.', 502, 'INVALID_ROUTE') from error
    return {
        'distance_meters': distance_meters,
        'duration': duration,
        'description': route.get('description', ''),
        'encoded_polyline': (route.get('polyline') or {}).get('encodedPolyline', ''),
    }
