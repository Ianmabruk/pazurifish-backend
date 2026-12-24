import os
import secrets
from flask import jsonify, request
import requests

TURNSTILE_VERIFY_URL = 'https://challenges.cloudflare.com/turnstile/v0/siteverify'


def verify_turnstile_token(token: str, action: str | None = None) -> tuple[bool, str]:
    secret = os.getenv('TURNSTILE_SECRET_KEY', '').strip()
    if not secret:
        return True, 'Turnstile is not configured'

    supplied_token = str(token or '').strip()
    if not supplied_token:
        return False, 'Complete the security check and try again.'

    try:
        response = requests.post(
            TURNSTILE_VERIFY_URL,
            json={
                'secret': secret,
                'response': supplied_token,
                'remoteip': request.remote_addr,
                'idempotency_key': supplied_token,
            },
            timeout=(3, 5),
        )
        payload = response.json()
    except (requests.RequestException, ValueError):
        return False, 'The security check is temporarily unavailable.'

    if not response.ok or payload.get('success') is not True:
        return False, 'The security check failed or expired.'

    expected_hostname = os.getenv('TURNSTILE_EXPECTED_HOSTNAME', '').strip()
    hostname = str(payload.get('hostname') or '').strip()
    if expected_hostname and hostname and hostname != expected_hostname:
        return False, 'The security check is invalid for this website.'

    if action:
        returned_action = str(payload.get('action') or '').strip()
        if returned_action and returned_action != action:
            return False, 'The security check action is invalid.'

    return True, ''


def turnstile_required(payload: dict, action: str = 'register') -> tuple[bool, str]:
    secret = os.getenv('TURNSTILE_SECRET_KEY', '').strip()
    is_production = os.getenv('FLASK_ENV', '').strip().lower() == 'production' or bool(os.getenv('RENDER'))
    if is_production and not secret:
        return False, 'Registration security is temporarily unavailable.'
    if not secret:
        return True, ''
    return verify_turnstile_token(str(payload.get('turnstile_token') or ''), action)


def request_correlation_id() -> str:
    supplied = str(request.headers.get('X-Request-ID') or '').strip()
    return supplied[:128] if supplied else secrets.token_hex(16)
