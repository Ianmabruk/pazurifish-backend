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
    'shop_status_override': 'AUTO',
    'website_announcement': '',
    'social_media': '{}',
    'currency': 'KES',
    'delivery_fee': '0',
}


def settings_dict():
    values = {setting.key: setting.value for setting in AdminSetting.query.all()}
    return {key: values.get(key, default) for key, default in DEFAULT_SETTINGS.items()}


@settings_bp.get('/settings')
def public_settings():
    return jsonify({'settings': settings_dict()})


@settings_bp.get('/business-hours')
def public_business_hours():
    return jsonify({'business_hours': business_hours_status()})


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
