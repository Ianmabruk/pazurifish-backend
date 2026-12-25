import hashlib
import hmac
import re
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Callable

from flask import Blueprint, current_app, g, jsonify, request
from sqlalchemy import case, delete, select, text, update
from sqlalchemy.exc import SQLAlchemyError


_LIMIT_PART = re.compile(
    r'^\s*(\d+)\s+per\s+(?:(\d+)\s+)?(second|minute|hour|day)s?\s*$',
    re.IGNORECASE,
)
_PERIOD_SECONDS = {
    'second': 1,
    'minute': 60,
    'hour': 60 * 60,
    'day': 24 * 60 * 60,
}
_CLEANUP_LOCK_ID = 0x50415A555249
_CLEANUP_BATCH_SIZE = 1000
_STRIKE_RETENTION = timedelta(days=7)
_ESCALATION_SECONDS = (60, 300, 1800, 7200, 86400)


@dataclass(frozen=True)
class Rate:
    limit: int
    period_seconds: int


@dataclass(frozen=True)
class RuleBinding:
    rates: tuple[Rate, ...]
    key_func: Callable[[], str | None]
    scope: str
    escalate: bool = False


class RateLimitStoreUnavailable(Exception):
    pass


def parse_rate_limits(value: str) -> tuple[Rate, ...]:
    rates = []
    for part in str(value or '').split(';'):
        match = _LIMIT_PART.fullmatch(part)
        if match is None:
            raise ValueError('Rate limits must use forms such as "5 per 15 minutes".')
        limit = int(match.group(1))
        multiple = int(match.group(2) or 1)
        period_seconds = multiple * _PERIOD_SECONDS[match.group(3).lower()]
        if limit < 1 or period_seconds < 1:
            raise ValueError('Rate limits must be positive.')
        rates.append(Rate(limit, period_seconds))
    if not rates:
        raise ValueError('At least one rate limit is required.')
    return tuple(rates)


def client_ip_key() -> str:
    return request.remote_addr or 'unknown'


def _request_payload() -> dict:
    payload = request.get_json(silent=True)
    return payload if isinstance(payload, dict) else {}


def _identity_value(fields: tuple[str, ...]) -> str | None:
    payload = _request_payload()
    for field in fields:
        value = str(payload.get(field) or '').strip()
        if not value and field in {'phone', 'phone_number', 'mobile', 'customer_phone'}:
            customer = payload.get('customer')
            if isinstance(customer, dict):
                value = str(
                    customer.get('phone')
                    or customer.get('mobile')
                    or customer.get('customer_phone')
                    or ''
                ).strip()
        if not value:
            continue
        if field in {'phone', 'phone_number', 'mobile', 'customer_phone'}:
            from app.phone_numbers import normalize_kenyan_phone

            value = normalize_kenyan_phone(value)
            if not value:
                continue
            return f'phone:{value}'
        if field in {'email', 'username'}:
            value = value.casefold()[:254]
            return f'email:{value}'
        return f'{field}:{value[:120]}'
    return None


def phone_identity_key() -> str | None:
    return _identity_value(('phone', 'phone_number', 'mobile', 'customer_phone'))


def email_identity_key() -> str | None:
    return _identity_value(('email',))


def token_or_phone_identity_key() -> str | None:
    identity = phone_identity_key()
    if identity:
        return identity
    authorization = request.headers.get('Authorization', '')
    if authorization.startswith('Bearer '):
        token = authorization.split(' ', 1)[1].strip()
        if token:
            return f'token:{token[:512]}'
    return None


def order_identity_key() -> str | None:
    payload = _request_payload()
    order_id = payload.get('order_id')
    if isinstance(order_id, int) and not isinstance(order_id, bool) and order_id > 0:
        return f'order:{order_id}'
    return None


class PostgresRateLimiter:
    def __init__(self):
        self._blueprint_rules: dict[str, dict[str, RuleBinding]] = {}
        self._cleanup_lock = threading.Lock()
        self._last_cleanup_attempt = 0.0
        self._parsed_limits: dict[str, tuple[Rate, ...]] = {}

    def init_app(self, app):
        default = app.config.get('RATELIMIT_DEFAULT', '')
        if not str(default).strip():
            raise RuntimeError('RATELIMIT_DEFAULT must keep general API limits enabled.')
        self._parse_configured_limits(default)
        try:
            float(app.config.get('RATELIMIT_CLEANUP_INTERVAL_SECONDS', 900))
        except (TypeError, ValueError) as error:
            raise RuntimeError(
                'RATELIMIT_CLEANUP_INTERVAL_SECONDS must be numeric.'
            ) from error
        app.extensions['limiter'] = self
        app.before_request(self._before_request)
        app.after_request(self._after_request)

    def limit(
        self,
        limit_value: str,
        *,
        key_func: Callable[[], str | None] | None = None,
        scope: str | None = None,
        escalate: bool = False,
    ):
        rates = parse_rate_limits(limit_value)
        identity_func = key_func or client_ip_key
        identity_name = getattr(identity_func, '__qualname__', 'custom-key')

        def decorate(target):
            if isinstance(target, Blueprint):
                binding_scope = scope or f'{target.name}:{limit_value}:{identity_name}'
                self._blueprint_rules.setdefault(target.name, {})[binding_scope] = RuleBinding(
                    rates,
                    identity_func,
                    binding_scope,
                    escalate,
                )
                return target

            binding_scope = scope or (
                f'{target.__module__}:{target.__qualname__}:'
                f'{limit_value}:{identity_name}'
            )
            binding = RuleBinding(rates, identity_func, binding_scope, escalate)
            current = list(getattr(target, '__pazuri_rate_limits__', ()))
            current = [item for item in current if item.scope != binding_scope]
            current.append(binding)
            target.__pazuri_rate_limits__ = tuple(current)
            return target

        return decorate

    def _parse_configured_limits(self, value: str) -> tuple[Rate, ...]:
        if value not in self._parsed_limits:
            self._parsed_limits[value] = parse_rate_limits(value)
        return self._parsed_limits[value]

    def _bindings_for_request(self):
        endpoint = request.endpoint or 'unmatched'
        default = current_app.config.get('RATELIMIT_DEFAULT', '')
        is_provider_webhook = request.path == '/api/payments/kopokopo/webhook' or (
            request.path.startswith('/api/payments/kopokopo/webhook/')
        )
        if default and not is_provider_webhook:
            yield RuleBinding(
                self._parse_configured_limits(default),
                client_ip_key,
                'default',
            )

        blueprint = request.blueprint
        if blueprint:
            yield from self._blueprint_rules.get(blueprint, {}).values()

        view = current_app.view_functions.get(request.endpoint or '')
        if view is not None:
            yield from getattr(view, '__pazuri_rate_limits__', ())

    @staticmethod
    def _utc(value: datetime | None) -> datetime | None:
        if value is not None and value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value

    def _build_buckets(self, now: datetime):
        secret = current_app.config.get('SECRET_KEY')
        if not secret:
            raise RateLimitStoreUnavailable()
        secret_bytes = secret if isinstance(secret, bytes) else str(secret).encode()
        endpoint = request.endpoint or 'unmatched'
        buckets = {}

        for binding in self._bindings_for_request():
            identity = binding.key_func()
            if identity is None:
                continue
            identity = str(identity)
            for index, rate in enumerate(binding.rates):
                scope = f'{binding.scope}:{endpoint}:{index}'
                material = (
                    f'{scope}\0{rate.limit}\0{rate.period_seconds}\0{identity}'
                ).encode()
                key = hmac.new(secret_bytes, material, hashlib.sha256).hexdigest()
                timestamp = int(now.timestamp())
                window_start = datetime.fromtimestamp(
                    timestamp - timestamp % rate.period_seconds,
                    tz=timezone.utc,
                )
                retention = _STRIKE_RETENTION if binding.escalate else timedelta(days=1)
                expires_at = max(
                    window_start + timedelta(seconds=rate.period_seconds) + timedelta(days=1),
                    now + retention,
                )
                buckets[key] = {
                    'bucket_key': key,
                    'window_start': window_start,
                    'hit_count': 1,
                    'strikes': 0,
                    'expires_at': expires_at,
                    'rate': rate,
                    'escalate': binding.escalate,
                    'window_end': window_start + timedelta(seconds=rate.period_seconds),
                }
        return list(buckets.values())

    @staticmethod
    def _insert_for_dialect(dialect):
        if dialect == 'postgresql':
            from sqlalchemy.dialects.postgresql import insert
        elif dialect == 'sqlite':
            from sqlalchemy.dialects.sqlite import insert
        else:
            raise RateLimitStoreUnavailable()
        return insert

    def _should_cleanup(self) -> bool:
        interval = max(
            60.0,
            float(current_app.config.get('RATELIMIT_CLEANUP_INTERVAL_SECONDS', 900)),
        )
        now = time.monotonic()
        with self._cleanup_lock:
            if now - self._last_cleanup_attempt < interval:
                return False
            self._last_cleanup_attempt = now
            return True

    def _cleanup_expired(self, connection, RateLimitBucket, now: datetime) -> None:
        dialect = connection.dialect.name
        if dialect == 'postgresql':
            acquired = connection.scalar(
                text('SELECT pg_try_advisory_xact_lock(:lock_id)'),
                {'lock_id': _CLEANUP_LOCK_ID},
            )
            if not acquired:
                return
        cleanup_now = now
        if dialect != 'postgresql' and cleanup_now.tzinfo is not None:
            cleanup_now = cleanup_now.replace(tzinfo=None)

        expired_query = (
            select(RateLimitBucket.bucket_key)
            .where(RateLimitBucket.expires_at <= cleanup_now)
            .order_by(RateLimitBucket.expires_at)
            .limit(_CLEANUP_BATCH_SIZE)
        )
        if dialect == 'postgresql':
            expired_query = expired_query.with_for_update(skip_locked=True)
        expired_keys = connection.execute(expired_query).scalars().all()
        if expired_keys:
            connection.execute(
                delete(RateLimitBucket).where(
                    RateLimitBucket.bucket_key.in_(expired_keys)
                )
            )

    def _consume(self, now: datetime):
        from app.extensions import db
        from app.models import RateLimitBucket

        buckets = self._build_buckets(now)
        if not buckets:
            return None
        insert = self._insert_for_dialect(db.engine.dialect.name)
        insert_values = [
            {
                'bucket_key': item['bucket_key'],
                'window_start': item['window_start'],
                'hit_count': item['hit_count'],
                'strikes': item['strikes'],
                'expires_at': item['expires_at'],
            }
            for item in buckets
        ]
        statement = insert(RateLimitBucket).values(insert_values)
        updated_hits = (
            RateLimitBucket.hit_count + 1
        )
        statement = statement.on_conflict_do_update(
            index_elements=[RateLimitBucket.bucket_key],
            set_={
                'hit_count': (
                    case(
                        (
                            RateLimitBucket.window_start
                            == statement.excluded.window_start,
                            updated_hits,
                        ),
                        else_=1,
                    )
                ),
                'window_start': statement.excluded.window_start,
                'expires_at': statement.excluded.expires_at,
            },
        ).returning(
            RateLimitBucket.bucket_key,
            RateLimitBucket.hit_count,
            RateLimitBucket.strikes,
            RateLimitBucket.last_violation_window,
            RateLimitBucket.blocked_until,
        )

        exceeded = []
        with db.engine.begin() as connection:
            rows = connection.execute(statement).mappings().all()
            rows_by_key = {row['bucket_key']: row for row in rows}

            for item in buckets:
                row = rows_by_key[item['bucket_key']]
                hit_count = int(row['hit_count'])
                blocked_until = self._utc(row['blocked_until'])
                if hit_count > item['rate'].limit and item['escalate']:
                    last_violation = self._utc(row['last_violation_window'])
                    if last_violation != item['window_start']:
                        strikes = int(row['strikes'] or 0)
                        if last_violation is None or last_violation < now - _STRIKE_RETENTION:
                            strikes = 0
                        strikes += 1
                        cooldown = _ESCALATION_SECONDS[
                            min(strikes - 1, len(_ESCALATION_SECONDS) - 1)
                        ]
                        next_block = now + timedelta(seconds=cooldown)
                        if blocked_until is not None and blocked_until > next_block:
                            next_block = blocked_until
                        connection.execute(
                            update(RateLimitBucket)
                            .where(RateLimitBucket.bucket_key == item['bucket_key'])
                            .values(
                                strikes=strikes,
                                last_violation_window=item['window_start'],
                                blocked_until=next_block,
                                expires_at=now + _STRIKE_RETENTION,
                            )
                        )
                        blocked_until = next_block

                if hit_count > item['rate'].limit or (
                    blocked_until is not None and blocked_until > now
                ):
                    retry_after = max(
                        1,
                        int((item['window_end'] - now).total_seconds()),
                    )
                    if blocked_until is not None and blocked_until > now:
                        retry_after = max(
                            retry_after,
                            int((blocked_until - now).total_seconds()),
                        )
                    exceeded.append((item, hit_count, retry_after))

            if self._should_cleanup():
                self._cleanup_expired(connection, RateLimitBucket, now)

        if not exceeded:
            tightest = min(
                (
                    (
                        max(0, item['rate'].limit - rows_by_key[item['bucket_key']]['hit_count']),
                        item['rate'].limit,
                        item['window_end'],
                    )
                    for item in buckets
                ),
                key=lambda values: values[0],
            )
            return {
                'limited': False,
                'limit': tightest[1],
                'remaining': tightest[0],
                'reset': int(tightest[2].timestamp()),
            }

        retry_after = max(item[2] for item in exceeded)
        limited = min(exceeded, key=lambda item: item[2])
        return {
            'limited': True,
            'limit': limited[0]['rate'].limit,
            'remaining': 0,
            'reset': int(now.timestamp()) + retry_after,
            'retry_after': retry_after,
        }

    def _before_request(self):
        if (
            not request.path.startswith('/api/')
            or request.path.startswith('/api/health')
            or request.method == 'OPTIONS'
        ):
            return None

        try:
            result = self._consume(datetime.now(timezone.utc))
        except (SQLAlchemyError, RateLimitStoreUnavailable) as error:
            current_app.logger.error(
                'rate_limit_backend_unavailable endpoint=%s error_type=%s',
                request.endpoint or 'unmatched',
                type(error).__name__,
            )
            response = jsonify({
                'error': 'Service temporarily unavailable. Please retry shortly.'
            })
            response.status_code = 503
            response.headers['Retry-After'] = '5'
            return response

        if result is None:
            return None
        g.pazuri_rate_limit_headers = result
        if not result['limited']:
            return None

        response = jsonify({'error': 'Too many requests. Please retry later.'})
        response.status_code = 429
        response.headers['Retry-After'] = str(result['retry_after'])
        return response

    @staticmethod
    def _after_request(response):
        if not current_app.config.get('RATELIMIT_HEADERS_ENABLED', True):
            return response
        values = getattr(g, 'pazuri_rate_limit_headers', None)
        if values is not None:
            response.headers.setdefault('X-RateLimit-Limit', str(values['limit']))
            response.headers.setdefault(
                'X-RateLimit-Remaining',
                str(values['remaining']),
            )
            response.headers.setdefault('X-RateLimit-Reset', str(values['reset']))
        return response
