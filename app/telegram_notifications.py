import json
import logging
import os
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


logger = logging.getLogger(__name__)


def telegram_is_enabled():
    return (
        str(os.getenv('TELEGRAM_ENABLED', 'false')).strip().lower() in {'1', 'true', 'yes', 'on'}
        and bool(os.getenv('TELEGRAM_BOT_TOKEN', '').strip())
        and bool(os.getenv('TELEGRAM_CHAT_ID', '').strip())
    )


def _delivery_location(order):
    location = (
        order.destination_name
        or order.delivery_zone
        or order.delivery_address
        or order.delivery_area
        or ''
    )
    details = order.additional_location_details or order.building_location_details or ''
    if details:
        return f"{location} - {details}" if location else details
    return location or 'Not provided'


def format_new_order_message(order):
    payment_methods = [
        verification.payment_method
        for verification in getattr(order, 'payment_verifications', [])
        if getattr(verification, 'payment_method', None)
    ]
    payment_method = payment_methods[0] if payment_methods else 'Not specified'
    item_lines = [
        (
            f"- {item.product_name}: {item.quantity} x "
            f"KSh {float(item.unit_price or 0):,.2f}"
        )
        for item in order.items
    ]
    return (
        "PAZURI FISH — NEW ORDER\n"
        f"- Order Number: {order.order_number}\n"
        f"- Customer Name: {order.customer_name or 'Not provided'}\n"
        f"- Customer Phone: {order.customer_phone or 'Not provided'}\n"
        f"- Delivery Location: {_delivery_location(order)}\n"
        "- Ordered Products:\n"
        f"{chr(10).join(item_lines) if item_lines else '- No item details available'}\n"
        f"- Subtotal: KSh {float(order.subtotal or 0):,.2f}\n"
        f"- Delivery Fee: KSh {float(order.delivery_fee or 0):,.2f}\n"
        f"- Total Amount: KSh {float(order.total or 0):,.2f}\n"
        f"- Payment Method: {payment_method}\n"
        f"- Payment Status: {str(order.payment_status or 'PENDING').upper()}\n"
        f"- Order Creation Date and Time: {order.created_at.isoformat() if order.created_at else 'Not available'}"
    )


def format_payment_confirmation_message(order):
    return (
        "PAZURI FISH — PAYMENT CONFIRMED\n"
        f"- Order Number: {order.order_number}\n"
        f"- Customer Name: {order.customer_name or 'Not provided'}\n"
        f"- Customer Phone: {order.customer_phone or 'Not provided'}\n"
        f"- Total Amount: KSh {float(order.total or 0):,.2f}\n"
        f"- Payment Status: PAID\n"
    )


def send_telegram_message(text):
    if not telegram_is_enabled():
        raise RuntimeError('Telegram notifications are disabled or incomplete.')

    token = os.getenv('TELEGRAM_BOT_TOKEN', '').strip()
    chat_id = os.getenv('TELEGRAM_CHAT_ID', '').strip()
    request = Request(
        f'https://api.telegram.org/bot{token}/sendMessage',
        data=json.dumps({
            'chat_id': chat_id,
            'text': text,
            'disable_web_page_preview': True,
        }).encode('utf-8'),
        headers={'Content-Type': 'application/json'},
        method='POST',
    )
    try:
        with urlopen(request, timeout=5) as response:
            if response.status < 200 or response.status >= 300:
                raise RuntimeError(f'Telegram API returned HTTP {response.status}.')
    except HTTPError as error:
        raise RuntimeError(f'Telegram API returned HTTP {error.code}.') from error
    except URLError as error:
        raise RuntimeError('Telegram API could not be reached.') from error
