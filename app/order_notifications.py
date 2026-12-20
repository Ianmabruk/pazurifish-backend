import json
import os
import smtplib
from datetime import datetime
from email.message import EmailMessage
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from uuid import uuid4

from flask import current_app
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models import AdminPushSubscription, AdminSetting, Order, OrderNotificationDelivery
from app.telegram_notifications import (
    format_new_order_message,
    format_payment_confirmation_message,
    send_telegram_message,
    telegram_is_enabled,
)


def _setting(key, default=''):
    setting = AdminSetting.query.filter_by(key=key).first()
    return setting.value if setting is not None else default


def _delivery(order, channel, recipient, event_key):
    existing = OrderNotificationDelivery.query.filter_by(event_key=event_key).first()
    if existing is not None:
        return existing
    delivery = OrderNotificationDelivery(
        order_id=order.id,
        order_number=order.order_number,
        channel=channel,
        recipient=recipient,
        event_key=event_key,
        status='pending',
    )
    db.session.add(delivery)
    try:
        db.session.commit()
        return delivery
    except IntegrityError:
        db.session.rollback()
        return OrderNotificationDelivery.query.filter_by(event_key=event_key).first()


def _record_result(delivery, error=None):
    delivery.attempt_count += 1
    delivery.status = 'failed' if error else 'sent'
    delivery.error_message = error or ''
    delivery.sent_at = None if error else datetime.utcnow()
    db.session.commit()


def _public_order_payload(order):
    payment_status = str(order.payment_status or 'PENDING').upper()
    item_summary = ', '.join(
        f'{item.quantity} x {item.product_name}'
        for item in order.items[:5]
    )
    if len(order.items) > 5:
        item_summary += f', and {len(order.items) - 5} more'
    return {
        'title': 'New Pazuri Fish order',
        'body': (
            f'{order.customer_name} · {order.customer_phone} · '
            f'{item_summary} · KSh {float(order.total or 0):,.0f}'
        )[:240],
        'url': f'/admin?order={order.order_number}',
        'order_number': order.order_number,
        'customer_name': order.customer_name,
        'customer_phone': order.customer_phone,
        'items': item_summary,
        'location_instructions': order.additional_location_details or '',
        'created_at': order.created_at.isoformat() if order.created_at else None,
        'total': float(order.total or 0),
        'payment_status': payment_status,
    }


def _send_push(subscription, payload):
    private_key = os.getenv('VAPID_PRIVATE_KEY', '').strip()
    subject = os.getenv('VAPID_CLAIMS_EMAIL', '').strip()
    if not private_key or not subject:
        raise RuntimeError('Web Push VAPID credentials are not configured.')
    from pywebpush import WebPushException, webpush

    try:
        webpush(
            subscription_info={
                'endpoint': subscription.endpoint,
                'keys': {
                    'p256dh': subscription.p256dh_key,
                    'auth': subscription.auth_key,
                },
            },
            data=json.dumps(payload),
            vapid_private_key=private_key,
            vapid_claims={'sub': f'mailto:{subject}'},
            ttl=60,
        )
    except WebPushException as error:
        response = getattr(error, 'response', None)
        status_code = getattr(response, 'status_code', None)
        if status_code in {404, 410}:
            db.session.delete(subscription)
            db.session.commit()
        if status_code:
            raise RuntimeError(f'Push provider returned HTTP {status_code}.') from error
        raise RuntimeError('Push provider could not deliver the notification.') from error


def _send_email(order, payload):
    recipient = os.getenv('ORDER_NOTIFICATION_EMAIL', '').strip()
    username = os.getenv('MAIL_USERNAME', '').strip()
    password = os.getenv('MAIL_PASSWORD', '')
    server = os.getenv('MAIL_SERVER', '').strip()
    if not recipient:
        raise RuntimeError('Order notification email recipient is not configured.')
    if not username or not password or not server:
        raise RuntimeError('SMTP credentials are not configured.')

    message = EmailMessage()
    message['Subject'] = f"New Pazuri Fish order {order.order_number}"
    message['From'] = os.getenv('MAIL_FROM', username).strip()
    message['To'] = recipient
    item_lines = '\n'.join(
        f"- {item.quantity} x {item.product_name} — KSh {float(item.total_price or 0):,.2f}"
        for item in order.items
    )
    message.set_content(
        f"New order received: {order.order_number}\n"
        f"Customer: {order.customer_name}\n"
        f"Mobile: {order.customer_phone}\n"
        f"Items:\n{item_lines or '- No item details available'}\n"
        f"Total: KSh {float(order.total or 0):,.0f}\n"
        f"Order status: {str(order.order_status or 'PENDING_CONFIRMATION').upper()}\n"
        f"Payment status: {str(order.payment_status or 'PENDING').upper()}\n"
        f"Location / instructions: {order.additional_location_details or 'Not provided'}\n"
        f"Order date: {order.created_at.isoformat() if order.created_at else 'Not available'}\n"
    )

    port = int(os.getenv('MAIL_PORT', '587'))
    timeout = 5
    with smtplib.SMTP(server, port, timeout=timeout) as smtp:
        smtp.starttls()
        smtp.login(username, password)
        smtp.send_message(message)


def _send_whatsapp(order):
    token = os.getenv('WHATSAPP_ACCESS_TOKEN', '').strip()
    phone_number_id = os.getenv('WHATSAPP_PHONE_NUMBER_ID', '').strip()
    recipient = os.getenv('WHATSAPP_ADMIN_NUMBER', '').strip()
    template = os.getenv('WHATSAPP_ORDER_TEMPLATE', '').strip()
    language = os.getenv('WHATSAPP_TEMPLATE_LANGUAGE', 'en').strip()
    api_version = os.getenv('WHATSAPP_API_VERSION', '').strip()
    if not all((token, phone_number_id, recipient, template, api_version)):
        raise RuntimeError('WhatsApp order notification credentials or approved template are not configured.')

    body = {
        'messaging_product': 'whatsapp',
        'to': recipient,
        'type': 'template',
        'template': {
            'name': template,
            'language': {'code': language},
            'components': [{
                'type': 'body',
                'parameters': [
                    {'type': 'text', 'text': order.order_number},
                    {'type': 'text', 'text': f"KSh {float(order.total or 0):,.0f}"},
                    {'type': 'text', 'text': str(order.payment_status or 'PENDING').upper()},
                ],
            }],
        },
    }
    request = Request(
        f'https://graph.facebook.com/{api_version}/{phone_number_id}/messages',
        data=json.dumps(body).encode('utf-8'),
        headers={
            'Authorization': f'Bearer {token}',
            'Content-Type': 'application/json',
        },
        method='POST',
    )
    try:
        with urlopen(request, timeout=5) as response:
            if response.status < 200 or response.status >= 300:
                raise RuntimeError(f'WhatsApp provider returned HTTP {response.status}.')
    except HTTPError as error:
        raise RuntimeError(f'WhatsApp provider returned HTTP {error.code}.') from error
    except URLError as error:
        raise RuntimeError('WhatsApp provider could not be reached.') from error


def _attempt(delivery, send):
    try:
        send()
        _record_result(delivery)
    except Exception as error:
        current_app.logger.warning(
            'order_notification_failed id=%s channel=%s error_type=%s',
            delivery.id,
            delivery.channel,
            type(error).__name__,
        )
        try:
            _record_result(delivery, f'{delivery.channel} delivery failed: {type(error).__name__}.')
        except Exception:
            db.session.rollback()
            current_app.logger.exception('order_notification_status_update_failed id=%s', delivery.id)


def _mark_failed(delivery, reason):
    try:
        _record_result(delivery, reason)
    except Exception:
        db.session.rollback()
        current_app.logger.exception('order_notification_status_update_failed id=%s', delivery.id)


def notify_order_created(order):
    payload = _public_order_payload(order)
    channels_configured = False

    if str(_setting('push_notifications_enabled', 'false')).lower() == 'true':
        channels_configured = True
        subscriptions = AdminPushSubscription.query.order_by(AdminPushSubscription.id.asc()).all()
        if not subscriptions:
            delivery = _delivery(order, 'push', 'No subscribed admin devices', f'order:{order.id}:push:none')
            if delivery is not None and delivery.status != 'sent':
                _mark_failed(delivery, 'No admin devices are subscribed.')
        for subscription in subscriptions:
            delivery = _delivery(
                order,
                'push',
                f'device:{subscription.id}',
                f'order:{order.id}:push:{subscription.id}',
            )
            if delivery is None or delivery.status == 'sent':
                continue
            _attempt(delivery, lambda item=subscription: _send_push(item, payload))

    if os.getenv('ORDER_NOTIFICATION_EMAIL', '').strip():
        channels_configured = True
        delivery = _delivery(order, 'email', os.getenv('ORDER_NOTIFICATION_EMAIL', '').strip(), f'order:{order.id}:email')
        if delivery is not None and delivery.status != 'sent':
            _attempt(delivery, lambda: _send_email(order, payload))

    if os.getenv('WHATSAPP_ADMIN_NUMBER', '').strip():
        channels_configured = True
        delivery = _delivery(order, 'whatsapp', os.getenv('WHATSAPP_ADMIN_NUMBER', '').strip(), f'order:{order.id}:whatsapp')
        if delivery is not None and delivery.status != 'sent':
            _attempt(delivery, lambda: _send_whatsapp(order))

    if telegram_is_enabled():
        channels_configured = True
        chat_id = os.getenv('TELEGRAM_CHAT_ID', '').strip()
        delivery = _delivery(order, 'telegram', chat_id, f'order:{order.id}:telegram:new')
        if delivery is not None and delivery.status != 'sent':
            _attempt(delivery, lambda: send_telegram_message(format_new_order_message(order)))

    if not channels_configured:
        delivery = _delivery(order, 'push', 'No configured notification channel', f'order:{order.id}:unconfigured')
        if delivery is not None and delivery.status != 'sent':
            _mark_failed(delivery, 'No order notification channel is configured.')


def send_test_push(subscription):
    _send_push(subscription, {
        'title': 'Pazuri Fish test notification',
        'body': 'This device is ready to receive new order notifications.',
        'url': '/admin',
        'test': True,
    })


def notify_payment_confirmed(order):
    if not telegram_is_enabled():
        return
    chat_id = os.getenv('TELEGRAM_CHAT_ID', '').strip()
    delivery = _delivery(order, 'telegram', chat_id, f'order:{order.id}:telegram:paid')
    if delivery is not None and delivery.status != 'sent':
        _attempt(delivery, lambda: send_telegram_message(format_payment_confirmation_message(order)))


def retry_delivery(delivery):
    order = db.session.get(Order, delivery.order_id)
    if order is None:
        raise ValueError('The order linked to this notification no longer exists.')
    if delivery.channel == 'push':
        device_id = delivery.recipient.removeprefix('device:')
        if not device_id.isdigit():
            raise ValueError('This notification has no registered device recipient.')
        subscription = db.session.get(AdminPushSubscription, int(device_id))
        if subscription is None:
            raise ValueError('The target device subscription no longer exists.')
        _send_push(subscription, _public_order_payload(order))
    elif delivery.channel == 'email':
        _send_email(order, _public_order_payload(order))
    elif delivery.channel == 'whatsapp':
        _send_whatsapp(order)
    elif delivery.channel == 'telegram':
        if 'paid' in delivery.event_key:
            _send = lambda: send_telegram_message(format_payment_confirmation_message(order))
        else:
            _send = lambda: send_telegram_message(format_new_order_message(order))
        _send()
    else:
        raise ValueError('This notification channel cannot be retried.')
    _record_result(delivery)
