import json

from flask import Blueprint, jsonify, request

from app.business_hours import (
    DEFAULT_BUSINESS_HOURS,
    business_hours_status,
    validate_schedule,
)
from app.extensions import db
from app.models import AdminSetting
from app.routes.auth import get_authenticated_admin


settings_bp = Blueprint('settings', __name__, url_prefix='/api')

DEFAULT_SETTINGS = {
    'business_name': 'Pazuri Fish',
    'contact_phone': '',
    'contact_email': '',
    'business_location': '',
    'delivery_information': '',
    'opening_hours': '',
    'business_hours': json.dumps(DEFAULT_BUSINESS_HOURS),
    'ordering_enabled': 'true',
    'shop_status_override': 'OPEN',
    'website_announcement': '',
    'social_media': '{}',
    'currency': 'KES',
    'delivery_fee': '0',
    'featured_menu_config': json.dumps({
        'brand_heading': 'Pazuri Fish',
        'delivery_tagline': 'Fresh Delivery Every Day',
        'section_title': 'Our Best Sellers & Combos',
        'cta_text': 'Shop All Meals →',
        'cta_url': '/shop',
        'footer_note': 'Free delivery on orders over Ksh 2,000. Delivered fresh daily.',
        'items': [
            {'id': 1, 'name': 'Fish & Chips', 'price': 675, 'image_url': '/images/products/fish-and-chips.jpg', 'visible': True, 'display_order': 1},
            {'id': 2, 'name': 'Fillet & Chips', 'price': 600, 'image_url': '/images/products/fish-cuts.jpg', 'visible': True, 'display_order': 2},
            {'id': 3, 'name': 'Tilapia Wet Fry with Ugali & Spinach', 'price': 700, 'image_url': '/images/products/kitchen-meal.jpg', 'visible': True, 'display_order': 3},
            {'id': 4, 'name': 'Chips & Fish Fingers', 'price': 370, 'image_url': '/images/products/fish-and-chips.jpg', 'visible': True, 'display_order': 4},
        ],
        'next_id': 5,
    }),
}


def settings_dict():
    values = {setting.key: setting.value for setting in AdminSetting.query.all()}
    result = {key: values.get(key, default) for key, default in DEFAULT_SETTINGS.items()}
    result['ordering_enabled'] = 'true'
    result['shop_status_override'] = 'OPEN'
    
    # Parse featured_menu_config JSON string to object
    if 'featured_menu_config' in result and isinstance(result['featured_menu_config'], str):
        try:
            result['featured_menu_config'] = json.loads(result['featured_menu_config'])
        except json.JSONDecodeError:
            result['featured_menu_config'] = DEFAULT_SETTINGS['featured_menu_config']
    
    return result


@settings_bp.get('/settings')
def public_settings():
    response = jsonify({'settings': settings_dict()})
    response.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
    response.headers['Pragma'] = 'no-cache'
    response.headers['Expires'] = '0'
    return response


@settings_bp.get('/business-hours')
def public_business_hours():
    response = jsonify({'business_hours': business_hours_status()})
    response.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
    response.headers['Pragma'] = 'no-cache'
    response.headers['Expires'] = '0'
    return response


@settings_bp.route('/admin/settings', methods=['GET', 'PUT'])
def manage_settings():
    if get_authenticated_admin() is None:
        return jsonify({'error': 'Unauthorized'}), 401

    if request.method == 'PUT':
        payload = request.get_json(silent=True) or {}
        allowed = set(DEFAULT_SETTINGS)
        unknown = set(payload).difference(allowed)
        if unknown:
            return jsonify({'error': f"Unsupported settings: {sorted(unknown)}"}), 400

        normalized_values = {}
        if 'business_hours' in payload:
            raw_schedule = payload['business_hours']
            if isinstance(raw_schedule, str):
                try:
                    raw_schedule = json.loads(raw_schedule)
                except ValueError:
                    return jsonify({'error': 'Business hours must be valid JSON.'}), 400
            try:
                normalized_values['business_hours'] = json.dumps(validate_schedule(raw_schedule))
            except ValueError as error:
                return jsonify({'error': str(error)}), 400

        if 'shop_status_override' in payload:
            override = str(payload['shop_status_override']).upper()
            if override not in {'AUTO', 'OPEN', 'CLOSED'}:
                return jsonify({'error': 'Shop status override must be AUTO, OPEN, or CLOSED.'}), 400
            normalized_values['shop_status_override'] = override

        if 'ordering_enabled' in payload:
            enabled = payload['ordering_enabled']
            if isinstance(enabled, bool):
                normalized_values['ordering_enabled'] = str(enabled).lower()
            elif isinstance(enabled, str) and enabled.lower() in {'true', 'false'}:
                normalized_values['ordering_enabled'] = enabled.lower()
            else:
                return jsonify({'error': 'ordering_enabled must be true or false.'}), 400

        if 'featured_menu_config' in payload:
            config = payload['featured_menu_config']
            if not isinstance(config, dict):
                return jsonify({'error': 'featured_menu_config must be an object.'}), 400
            
            # Validate required fields
            required_fields = ['brand_heading', 'delivery_tagline', 'section_title', 'cta_text', 'cta_url', 'footer_note', 'items']
            for field in required_fields:
                if field not in config:
                    return jsonify({'error': f'featured_menu_config missing required field: {field}'}), 400
            
            # Validate items array
            if not isinstance(config['items'], list):
                return jsonify({'error': 'featured_menu_config.items must be an array.'}), 400
            
            for i, item in enumerate(config['items']):
                if not isinstance(item, dict):
                    return jsonify({'error': f'Item {i} must be an object.'}), 400
                if 'name' not in item or not str(item['name']).strip():
                    return jsonify({'error': f'Item {i} must have a non-empty name.'}), 400
                if 'price' not in item or not isinstance(item['price'], (int, float)) or item['price'] < 0:
                    return jsonify({'error': f'Item {i} must have a valid non-negative price.'}), 400
                if 'visible' in item and not isinstance(item['visible'], bool):
                    return jsonify({'error': f'Item {i} visible must be a boolean.'}), 400
                if 'display_order' in item and not isinstance(item['display_order'], (int, float)):
                    return jsonify({'error': f'Item {i} display_order must be a number.'}), 400
            
            normalized_values['featured_menu_config'] = json.dumps(config)

        for key, value in payload.items():
            if key in normalized_values:
                value = normalized_values[key]
            setting = AdminSetting.query.filter_by(key=key).first()
            if setting is None:
                setting = AdminSetting(key=key)
                db.session.add(setting)
            setting.value = json.dumps(value) if isinstance(value, dict) else str(value)
        db.session.commit()
    return jsonify({'settings': settings_dict()})
