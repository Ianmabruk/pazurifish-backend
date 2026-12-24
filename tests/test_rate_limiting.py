import os
from datetime import datetime, timedelta, timezone
from multiprocessing import Pool
from uuid import uuid4

import pytest
from flask import Flask, jsonify
from sqlalchemy import inspect
from sqlalchemy.exc import OperationalError

os.environ['DATABASE_URL'] = 'sqlite:///:memory:'

import app as app_module
from app.extensions import db, limiter
from app.models import RateLimitBucket
from app.rate_limiting import parse_rate_limits
from app.config import configure_trusted_proxy


def _make_limiter_app(
    database_url,
    *,
    secret='rate-limit-test-secret',
    endpoint_limit='2 per minute',
    register_customer_routes=False,
    register_payment_routes=False,
):
    test_app = Flask(f'rate_limit_test_{uuid4().hex}')
    test_app.config.update(
        SQLALCHEMY_DATABASE_URI=database_url,
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        SECRET_KEY=secret,
        RATELIMIT_DEFAULT='1000 per day;1000 per hour',
        RATELIMIT_HEADERS_ENABLED=True,
        SQLALCHEMY_ENGINE_OPTIONS=(
            {'connect_args': {'timeout': 30}}
            if database_url.startswith('sqlite:')
            else {}
        ),
    )
    db.init_app(test_app)
    limiter.init_app(test_app)

    if register_customer_routes:
        from app.routes.customer_auth import customer_auth_bp
        from app.routes.wallet import wallet_bp

        test_app.register_blueprint(customer_auth_bp)
        test_app.register_blueprint(wallet_bp)
    if register_payment_routes:
        from app.payments.kopokopo.routes import kopokopo_bp

        test_app.register_blueprint(kopokopo_bp)

    def probe():
        return jsonify({'ok': True})

    if endpoint_limit:
        probe = limiter.limit(
            endpoint_limit,
            scope='rate-limit-test-probe',
        )(probe)
    test_app.add_url_rule('/api/probe', view_func=probe, methods=['GET', 'POST'])

    with test_app.app_context():
        RateLimitBucket.__table__.create(db.engine, checkfirst=True)
        if register_customer_routes:
            db.create_all()
    return test_app


def _process_postgres_requests(args):
    database_url, secret, request_count = args
    test_app = _make_limiter_app(
        database_url,
        secret=secret,
        endpoint_limit='23 per minute',
    )
    statuses = []
    with test_app.test_client() as client:
        for _ in range(request_count):
            statuses.append(client.get('/api/probe').status_code)
    return statuses


def test_rate_limit_parser_supports_existing_default_and_endpoint_forms():
    assert parse_rate_limits('200 per day;50 per hour') == (
        parse_rate_limits('200 per day')[0],
        parse_rate_limits('50 per hour')[0],
    )
    assert parse_rate_limits('5 per 15 minutes')[0].period_seconds == 900


def test_rate_limit_parser_rejects_malformed_configuration():
    with pytest.raises(ValueError):
        parse_rate_limits('5 requests every minute')


def test_general_api_limiter_cannot_be_disabled(tmp_path):
    test_app = Flask('missing_general_rate_limit')
    test_app.config.update(
        SQLALCHEMY_DATABASE_URI=f'sqlite:///{tmp_path / "no-limits.sqlite"}',
        SECRET_KEY='test-secret',
        RATELIMIT_DEFAULT='',
    )
    db.init_app(test_app)

    with pytest.raises(RuntimeError, match='general API limits enabled'):
        limiter.init_app(test_app)


def test_render_proxy_client_ip_is_trusted_once(monkeypatch):
    test_app = Flask('trusted_proxy_test')
    monkeypatch.setattr('app.config._is_render_runtime', lambda: True)
    configure_trusted_proxy(test_app)

    @test_app.get('/remote-address')
    def remote_address():
        from flask import request

        return {'remote_addr': request.remote_addr}

    response = test_app.test_client().get(
        '/remote-address',
        headers={'X-Forwarded-For': '198.51.100.24'},
    )

    assert response.get_json() == {'remote_addr': '198.51.100.24'}


def test_production_app_starts_without_external_rate_limit_storage(monkeypatch):
    monkeypatch.delenv('REDIS_URL', raising=False)
    monkeypatch.delenv('RATELIMIT_STORAGE_URI', raising=False)
    monkeypatch.setenv('RATELIMIT_DEFAULT', '200 per day;50 per hour')
    monkeypatch.setattr(app_module, '_is_production_runtime', lambda: True)
    monkeypatch.setattr(
        app_module,
        'validate_kopokopo_production_config',
        lambda: None,
    )

    from app.payments.kopokopo import polling

    monkeypatch.setattr(polling, 'start_payment_polling', lambda flask_app: None)
    production_app = app_module.create_app()

    with production_app.app_context():
        assert production_app.extensions['limiter'] is limiter
        assert inspect(db.engine).has_table('rate_limit_buckets')


def test_request_counters_are_shared_across_app_instances(tmp_path):
    database_url = f'sqlite:///{tmp_path / "shared-rate-limits.sqlite"}'
    first_app = _make_limiter_app(database_url)
    second_app = _make_limiter_app(database_url)

    assert first_app.test_client().get('/api/probe').status_code == 200
    assert second_app.test_client().get('/api/probe').status_code == 200
    response = first_app.test_client().get('/api/probe')

    assert response.status_code == 429
    assert response.headers['Retry-After']
    assert response.get_json() == {
        'error': 'Too many requests. Please retry later.'
    }


def test_database_failure_fails_closed_with_temporary_service_error(
    tmp_path,
    monkeypatch,
):
    test_app = _make_limiter_app(
        f'sqlite:///{tmp_path / "database-failure.sqlite"}'
    )
    with test_app.app_context():
        engine = db.engine

        def unavailable():
            raise OperationalError(
                'rate limiter database unavailable',
                {},
                Exception('database unavailable'),
            )

        monkeypatch.setattr(engine, 'begin', unavailable)

    response = test_app.test_client().get('/api/probe')

    assert response.status_code == 503
    assert response.headers['Retry-After'] == '5'
    assert response.get_json() == {
        'error': 'Service temporarily unavailable. Please retry shortly.'
    }


def test_expired_rate_limit_rows_are_cleaned_up(tmp_path, monkeypatch):
    test_app = _make_limiter_app(
        f'sqlite:///{tmp_path / "expired-rate-limits.sqlite"}'
    )
    expired_key = 'e' * 64
    with test_app.app_context():
        db.session.add(RateLimitBucket(
            bucket_key=expired_key,
            window_start=datetime.now(timezone.utc) - timedelta(days=2),
            hit_count=1,
            expires_at=datetime.now(timezone.utc) - timedelta(seconds=1),
        ))
        db.session.commit()
        monkeypatch.setattr(limiter, '_last_cleanup_attempt', 0.0)

    assert test_app.test_client().get('/api/probe').status_code == 200

    with test_app.app_context():
        assert db.session.get(RateLimitBucket, expired_key) is None


def test_signup_login_and_checkout_endpoints_are_rate_limited(tmp_path, monkeypatch):
    monkeypatch.setenv('TURNSTILE_SECRET_KEY', '')
    test_app = _make_limiter_app(
        f'sqlite:///{tmp_path / "customer-rate-limits.sqlite"}',
        endpoint_limit=None,
        register_customer_routes=True,
    )
    client = test_app.test_client()

    signup_statuses = []
    for index in range(6):
        signup_statuses.append(client.post(
            '/api/customer/register',
            json={'phone': f'07123456{index:02d}'},
        ).status_code)
    assert 429 not in signup_statuses[:5]
    assert signup_statuses[5] == 429

    login_statuses = []
    for index in range(6):
        login_client = test_app.test_client()
        login_statuses.append(login_client.post(
            '/api/customer/login',
            json={'phone': '0711111111', 'pin': '1234'},
            environ_base={'REMOTE_ADDR': f'198.51.100.{index + 1}'},
        ).status_code)
    assert login_statuses[:5] == [401] * 5
    assert login_statuses[5] == 429

    otp_statuses = [
        client.post(
            '/api/customer/email-verification/confirm',
            json={'phone': '0712222222', 'code': '000000'},
        ).status_code
        for _ in range(6)
    ]
    assert 429 not in otp_statuses[:5]
    assert otp_statuses[5] == 429

    checkout_statuses = [
        client.post(
            '/api/customer/checkout/start',
            headers={'Authorization': 'Bearer invalid-token'},
            json={},
        ).status_code
        for _ in range(21)
    ]
    assert checkout_statuses[:20] == [401] * 20
    assert checkout_statuses[20] == 429

    recharge_statuses = [
        client.post('/api/wallet/recharge/mpesa/initiate', json={}).status_code
        for _ in range(11)
    ]
    assert recharge_statuses[:10] == [401] * 10
    assert recharge_statuses[10] == 429

    payment_app = _make_limiter_app(
        f'sqlite:///{tmp_path / "payment-rate-limits.sqlite"}',
        endpoint_limit=None,
        register_payment_routes=True,
    )
    payment_client = payment_app.test_client()
    payment_statuses = [
        payment_client.post(
            '/api/payments/kopokopo/initiate',
            json={},
        ).status_code
        for _ in range(11)
    ]
    assert payment_statuses[:10] == [400] * 10
    assert payment_statuses[10] == 429

    with test_app.app_context():
        assert db.session.query(RateLimitBucket).filter(
            RateLimitBucket.strikes > 0
        ).count() >= 1


@pytest.mark.skipif(
    not os.getenv('RATE_LIMIT_TEST_DATABASE_URL'),
    reason='Set RATE_LIMIT_TEST_DATABASE_URL to run PostgreSQL worker tests.',
)
def test_production_app_starts_with_postgresql_only(monkeypatch):
    database_url = os.environ['RATE_LIMIT_TEST_DATABASE_URL']
    monkeypatch.setattr(
        app_module.Config,
        'SQLALCHEMY_DATABASE_URI',
        database_url,
    )
    monkeypatch.setattr(app_module, '_is_production_runtime', lambda: True)
    monkeypatch.setattr(
        app_module,
        'validate_kopokopo_production_config',
        lambda: None,
    )
    monkeypatch.setenv('RATELIMIT_DEFAULT', '200 per day;50 per hour')

    from app.payments.kopokopo import polling

    monkeypatch.setattr(polling, 'start_payment_polling', lambda flask_app: None)
    production_app = app_module.create_app()

    with production_app.app_context():
        assert inspect(db.engine).has_table('rate_limit_buckets')
        assert production_app.config['RATELIMIT_DEFAULT'] == '200 per day;50 per hour'


@pytest.mark.skipif(
    not os.getenv('RATE_LIMIT_TEST_DATABASE_URL'),
    reason='Set RATE_LIMIT_TEST_DATABASE_URL to run PostgreSQL worker tests.',
)
def test_postgres_counters_are_shared_across_worker_processes():
    database_url = os.environ['RATE_LIMIT_TEST_DATABASE_URL']
    secret = uuid4().hex
    setup_app = _make_limiter_app(
        database_url,
        secret=secret,
        endpoint_limit='23 per minute',
    )
    with setup_app.app_context():
        assert inspect(db.engine).has_table('rate_limit_buckets')
        expired_key = 'f' * 64
        db.session.add(RateLimitBucket(
            bucket_key=expired_key,
            window_start=datetime.now(timezone.utc) - timedelta(days=2),
            hit_count=1,
            expires_at=datetime.now(timezone.utc) - timedelta(seconds=1),
        ))
        db.session.commit()
        limiter._last_cleanup_attempt = 0.0

    with Pool(processes=2) as workers:
        batches = workers.map(
            _process_postgres_requests,
            [(database_url, secret, 40), (database_url, secret, 40)],
        )
    statuses = [status for batch in batches for status in batch]

    assert statuses.count(200) == 23
    assert statuses.count(429) == 57
    assert 503 not in statuses
    with setup_app.app_context():
        assert db.session.get(RateLimitBucket, expired_key) is None
