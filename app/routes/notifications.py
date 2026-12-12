import os
from datetime import datetime
from urllib.parse import urlparse

from flask import Blueprint, current_app, jsonify, request

from app.extensions import db
from app.models import AdminPushSubscription, AdminSetting, OrderNotificationDelivery
from app.order_notifications import retry_delivery, send_test_push
from app.routes.auth import get_authenticated_admin


notifications_bp = Blueprint('notifications', __name__, url_prefix='/api/admin/notifications')


def _admin():
    return get_authenticated_admin()


def _setting(key, default=''):
    setting = AdminSetting.query.filter_by(key=key).first()
    return setting.value if setting is not None else default


@notifications_bp.get('/settings')
def get_notification_settings():
    admin = _admin()
    if admin is None:
        return jsonify({'error': 'Unauthorized'}), 401
    return jsonify({
        'enabled': str(_setting('push_notifications_enabled', 'false')).lower() == 'true',
        'vapid_configured': bool(
            os.getenv('VAPID_PUBLIC_KEY', '').strip()
            and os.getenv('VAPID_PRIVATE_KEY', '').strip()
            and os.getenv('VAPID_CLAIMS_EMAIL', '').strip()
        ),
    })


@notifications_bp.put('/settings')
def update_notification_settings():
    admin = _admin()
    if admin is None:
        return jsonify({'error': 'Unauthorized'}), 401
    payload = request.get_json(silent=True) or {}
    enabled = payload.get('enabled')
    if not isinstance(enabled, bool):
        return jsonify({'error': 'enabled must be a boolean.'}), 400
    setting = AdminSetting.query.filter_by(key='push_notifications_enabled').first()
    if setting is None:
        setting = AdminSetting(key='push_notifications_enabled')
        db.session.add(setting)
    setting.value = str(enabled).lower()
    db.session.commit()
    return jsonify({'enabled': enabled})


@notifications_bp.get('/vapid-public-key')
def get_vapid_public_key():
    if _admin() is None:
        return jsonify({'error': 'Unauthorized'}), 401
    public_key = os.getenv('VAPID_PUBLIC_KEY', '').strip()
    if not public_key:
        return jsonify({'error': 'Web Push VAPID public key is not configured.'}), 503
    return jsonify({'public_key': public_key})


@notifications_bp.get('/devices')
def list_push_devices():
    admin = _admin()
    if admin is None:
        return jsonify({'error': 'Unauthorized'}), 401
    devices = AdminPushSubscription.query.filter_by(admin_id=admin.id).order_by(
        AdminPushSubscription.created_at.desc(),
    ).all()
    return jsonify({'devices': [{
        'id': device.id,
        'device_label': device.device_label,
        'created_at': device.created_at.isoformat() if device.created_at else None,
        'last_used_at': device.last_used_at.isoformat() if device.last_used_at else None,
    } for device in devices]})


@notifications_bp.post('/devices')
def register_push_device():
    admin = _admin()
    if admin is None:
        return jsonify({'error': 'Unauthorized'}), 401
    payload = request.get_json(silent=True) or {}
    subscription = payload.get('subscription')
    if not isinstance(subscription, dict):
        return jsonify({'error': 'A browser push subscription is required.'}), 400
    endpoint = str(subscription.get('endpoint') or '').strip()
    keys = subscription.get('keys') or {}
    p256dh_key = str(keys.get('p256dh') or '').strip()
    auth_key = str(keys.get('auth') or '').strip()
    parsed_endpoint = urlparse(endpoint)
    if parsed_endpoint.scheme != 'https' or not parsed_endpoint.netloc:
        return jsonify({'error': 'The push endpoint must be a valid HTTPS URL.'}), 400
    if not p256dh_key or not auth_key:
        return jsonify({'error': 'The push subscription is missing encryption keys.'}), 400

    device = AdminPushSubscription.query.filter_by(endpoint=endpoint).first()
    if device is None:
        device = AdminPushSubscription(endpoint=endpoint, admin_id=admin.id)
        db.session.add(device)
    device.admin_id = admin.id
    device.p256dh_key = p256dh_key
    device.auth_key = auth_key
    device.device_label = str(payload.get('device_label') or 'Administrator device').strip()[:200]
    device.last_used_at = datetime.utcnow()
    db.session.commit()
    return jsonify({'device': {
        'id': device.id,
        'device_label': device.device_label,
        'created_at': device.created_at.isoformat() if device.created_at else None,
    }}), 201


@notifications_bp.delete('/devices/<int:device_id>')
def delete_push_device(device_id):
    admin = _admin()
    if admin is None:
        return jsonify({'error': 'Unauthorized'}), 401
    device = AdminPushSubscription.query.filter_by(id=device_id, admin_id=admin.id).first()
    if device is None:
        return jsonify({'error': 'Push device not found.'}), 404
    db.session.delete(device)
    db.session.commit()
    return jsonify({'deleted': True, 'id': device_id})


@notifications_bp.post('/test')
def test_push_notification():
    admin = _admin()
    if admin is None:
        return jsonify({'error': 'Unauthorized'}), 401
    devices = AdminPushSubscription.query.filter_by(admin_id=admin.id).all()
    if not devices:
        return jsonify({'error': 'Register this device before sending a test notification.'}), 400

    sent = 0
    failures = []
    for device in devices:
        try:
            send_test_push(device)
            device.last_used_at = datetime.utcnow()
            sent += 1
        except Exception as error:
            current_app.logger.warning(
                'push_test_failed admin_id=%s device_id=%s error_type=%s',
                admin.id,
                device.id,
                type(error).__name__,
            )
            failures.append({'device_id': device.id, 'error': f'Push delivery failed: {type(error).__name__}.'})
    db.session.commit()
    return jsonify({'sent': sent, 'failures': failures}), 200


@notifications_bp.get('/history')
def notification_history():
    if _admin() is None:
        return jsonify({'error': 'Unauthorized'}), 401
    try:
        limit = int(request.args.get('limit', '50'))
    except ValueError:
        return jsonify({'error': 'limit must be an integer.'}), 400
    if limit < 1 or limit > 100:
        return jsonify({'error': 'limit must be between 1 and 100.'}), 400
    deliveries = OrderNotificationDelivery.query.order_by(
        OrderNotificationDelivery.created_at.desc(),
    ).limit(limit).all()
    return jsonify({'deliveries': [{
        'id': delivery.id,
        'channel': delivery.channel,
        'order_number': delivery.order_number,
        'created_at': delivery.created_at.isoformat() if delivery.created_at else None,
        'recipient': delivery.recipient,
        'status': delivery.status,
        'error_message': delivery.error_message or '',
        'attempt_count': delivery.attempt_count,
        'sent_at': delivery.sent_at.isoformat() if delivery.sent_at else None,
    } for delivery in deliveries]})


@notifications_bp.post('/history/<int:delivery_id>/retry')
def retry_notification(delivery_id):
    if _admin() is None:
        return jsonify({'error': 'Unauthorized'}), 401
    delivery = db.session.get(OrderNotificationDelivery, delivery_id)
    if delivery is None:
        return jsonify({'error': 'Notification delivery not found.'}), 404
    if delivery.status == 'sent':
        return jsonify({'error': 'This notification was already sent.'}), 409
    try:
        retry_delivery(delivery)
    except ValueError as error:
        delivery.status = 'failed'
        delivery.error_message = str(error)
        delivery.attempt_count += 1
        db.session.commit()
        return jsonify({'error': str(error)}), 400
    except Exception as error:
        db.session.rollback()
        delivery = db.session.get(OrderNotificationDelivery, delivery_id)
        if delivery is not None:
            delivery.status = 'failed'
            delivery.error_message = f'{delivery.channel} delivery failed: {type(error).__name__}.'
            delivery.attempt_count += 1
            db.session.commit()
        current_app.logger.warning(
            'order_notification_retry_failed delivery_id=%s error_type=%s',
            delivery_id,
            type(error).__name__,
        )
        return jsonify({'error': 'Notification delivery failed. Review the delivery history for details.'}), 502
    return jsonify({'delivery_id': delivery_id, 'status': 'sent'})
