import gzip
import hashlib
import hmac
import io
import json
import os
import sys
import time
from datetime import datetime, timedelta
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

from flask import abort
import pytest
from sqlalchemy import inspect, text
from sqlalchemy.exc import OperationalError
from zoneinfo import ZoneInfo

import requests
from PIL import Image

os.environ['DATABASE_URL'] = 'sqlite:///:memory:'
os.environ['PAZURI_AUTO_SEED_CATALOG'] = 'true'
os.environ['ADMIN_ALLOWED_EMAILS'] = 'ian@gmail.com,dickson@gmail.com,noah@gmail.com'

from app import create_app, ensure_schema_compatibility, migrate_fish_kraft_category_name
from app.business_hours import DEFAULT_BUSINESS_HOURS, business_hours_status
from app.category_names import (
    APPROVED_CATEGORY_NAMES,
    migrate_category_display_names,
    reconcile_approved_categories,
)
import app.business_reset as business_reset
import app.delivery_service as delivery_service
import app.order_notifications as order_notifications
import app.routes.orders as order_routes
import app.routes.products as product_routes
from app.config import Config, _normalize_database_url, _postgres_engine_options
import app.config as app_config
from app.payments.kopokopo.models import KopokopoPayment, KopokopoWebhookEvent
from app.payments.kopokopo.service import PaymentStatus
from app.extensions import db
from app.models import (
    AdminSetting,
    AdminPushSubscription,
    BlogArticle,
    BusinessResetBackupChunk,
    BusinessResetRun,
    Category,
    Customer,
    CustomerEmailVerification,
    Deal,
    HeroContent,
    LoyaltyAccount,
    LoyaltyRedemption,
    LoyaltySettings,
    LoyaltyTransaction,
    LegalAcceptance,
    Offer,
    Order,
    OrderItem,
    OrderNotificationDelivery,
    OrderPaymentVerification,
    OrderStatusUpdate,
    OverviewBaseline,
    PinResetRequest,
    Product,
    ProductVariation,
    ProductMediaCleanupJob,
    RechargeRequest,
    Sale,
    SaleItem,
    StockMovement,
    WalletAccount,
    WalletTransaction,
    WhatsAppMessage,
)


def valid_png_bytes():
    image = Image.new('RGB', (1, 1), color='white')
    stream = io.BytesIO()
    image.save(stream, format='PNG')
    return stream.getvalue()


def create_order(client, payload, headers=None):
    session_id = payload.setdefault('session_id', f'test-session-{uuid4()}')
    payload.setdefault('privacy_acknowledged', True)
    payload.setdefault('food_safety_acknowledged', True)
    client.post('/api/legal/session/accept', json={
        'session_id': session_id,
        'terms_version': '1.0',
        'accepted': True,
    })
    return client.post('/api/orders', json=payload, headers=headers)


def test_health_check():
    app = create_app()
    client = app.test_client()

    response = client.get('/api/health')
    assert response.status_code == 200
    assert response.get_json()['status'] == 'ok'


def test_postgres_config_requires_tls_and_bounds_connections():
    database_url = _normalize_database_url(
        'postgres://test-user:test-password@db.example:5432/pazuri'
    )
    assert database_url.startswith('postgresql+psycopg://')
    assert 'sslmode=require' in database_url

    verified_url = _normalize_database_url(
        'postgresql://test-user:test-password@db.example:5432/pazuri?sslmode=verify-full'
    )
    assert 'sslmode=verify-full' in verified_url
    with pytest.raises(ValueError, match='must require SSL'):
        _normalize_database_url(
            'postgresql://test-user:test-password@db.example:5432/pazuri?sslmode=disable'
        )

    options = _postgres_engine_options(database_url)
    assert options['pool_pre_ping'] is True
    assert options['pool_recycle'] == 300
    assert options['pool_size'] == 2
    assert options['max_overflow'] == 3
    assert options['pool_timeout'] == 30
    assert options['connect_args'] == {
        'connect_timeout': 10,
        'keepalives': 1,
        'keepalives_idle': 60,
        'keepalives_interval': 15,
        'keepalives_count': 3,
    }


def test_invalidated_database_errors_return_sanitized_503():
    app = create_app()
    def broken_connection():
        raise OperationalError(
            'SELECT 1',
            {},
            RuntimeError('sslv3 alert bad record mac DO_NOT_LEAK'),
            connection_invalidated=True,
        )

    app.add_url_rule('/api/test-database-disconnect', view_func=broken_connection)

    response = app.test_client().get('/api/test-database-disconnect')

    assert response.status_code == 503
    assert response.get_json() == {'error': 'Database temporarily unavailable.'}
    assert 'DO_NOT_LEAK' not in response.get_data(as_text=True)



def test_repeated_order_idempotency_key_does_not_decrement_stock_twice():
    app = create_app()
    client = app.test_client()
    destination = next(
        destination for destination in client.get('/api/delivery/destinations').get_json()['destinations']
        if destination['name'] == 'Langata Apartments'
    )
    with app.app_context():
        initial_stock = db.session.get(Product, 1).stock_quantity

    payload = {
        'idempotency_key': 'same-online-order',
        'items': [{'product_id': 1, 'quantity': 1, 'price': 1}],
        'destination_id': destination['id'],
        'customer': {'name': 'Jane', 'phone': '+254700000001', 'email': 'jane@example.com'},
    }
    created = create_order(client, payload)
    repeated = create_order(client, payload)

    assert created.status_code == 201
    assert repeated.status_code == 200
    assert repeated.get_json()['duplicate'] is True
    assert repeated.get_json()['order']['id'] == created.get_json()['order']['id']
    with app.app_context():
        assert Order.query.filter_by(idempotency_key='same-online-order').count() == 1
        assert db.session.get(Product, 1).stock_quantity == initial_stock - 1


def test_order_stock_conflict_rolls_back_prior_decrements():
    app = create_app()
    client = app.test_client()
    destination = next(
        destination for destination in client.get('/api/delivery/destinations').get_json()['destinations']
        if destination['name'] == 'Langata Apartments'
    )
    with app.app_context():
        product = db.session.get(Product, 1)
        product.stock_quantity = 1
        db.session.commit()

    response = create_order(client, {
        'items': [
            {'product_id': 1, 'quantity': 1},
            {'product_id': 1, 'quantity': 1},
        ],
        'destination_id': destination['id'],
        'customer': {'name': 'Jane', 'phone': '+254700000001', 'email': 'jane@example.com'},
    })

    assert response.status_code == 409
    with app.app_context():
        assert db.session.get(Product, 1).stock_quantity == 1
        assert Order.query.count() == 0


def test_zone_3_tier_fees_are_selected_from_recognized_landmark():
    app = create_app()
    client = app.test_client()
    zones = client.get('/api/delivery/zones').get_json()['zones']
    zone = next(zone for zone in zones if zone.get('code') == 'zone-3')
    destinations = client.get(
        f"/api/delivery/destinations?zone_id={zone['id']}"
    ).get_json()['destinations']
    by_name = {destination['name']: destination for destination in destinations}

    expected_fees = {
        'Pangani': 300,
        'Garden City Mall': 300,
        'Roysambu': 400,
        'TRM - Thika Road Mall': 400,
        'Kahawa West': 400,
        'Ruiru Town': 500,
        'Tatu City': 500,
        'Juja Town': 500,
    }
    for name, expected_fee in expected_fees.items():
        destination = by_name[name]
        assert destination['fee_kes'] == expected_fee
        price = client.get(f"/api/delivery/price?destination_id={destination['id']}")
        assert price.status_code == 200
        assert price.get_json()['fee_kes'] == expected_fee

    assert client.get('/api/delivery/price?destination_id=999999').status_code == 404
    assert client.get(f"/api/delivery/price?zone_id={zone['id']}").status_code == 400


def test_order_uses_destination_fee_and_rejects_unrecognized_location():
    app = create_app()
    client = app.test_client()
    destination = next(
        destination for destination in client.get('/api/delivery/destinations').get_json()['destinations']
        if destination['name'] == 'Roysambu'
    )
    payload = {
        'items': [{'product_id': 1, 'quantity': 1}],
        'destination_id': destination['id'],
        'delivery_fee': 1,
        'customer': {'name': 'Jane', 'phone': '+254700000001', 'email': 'jane@example.com'},
    }

    response = create_order(client, payload)
    assert response.status_code == 201
    assert response.get_json()['order']['delivery_fee'] == 400
    assert response.get_json()['order']['total'] == response.get_json()['order']['subtotal'] + 400

    payload['destination_id'] = 999999
    invalid = create_order(client, payload)
    assert invalid.status_code == 400
    assert 'landmark' in invalid.get_json()['error'].lower()


def test_gps_order_rejects_locations_beyond_configured_radius(monkeypatch):
    app = create_app()
    client = app.test_client()
    monkeypatch.setattr(
        delivery_service,
        'get_shop_coordinates',
        lambda: delivery_service.ShopCoordinates(0, 0, 'Test shop'),
    )
    monkeypatch.setattr(delivery_service, 'get_delivery_config', lambda: {
        'interval_miles': 2.0,
        'price_per_interval': 100,
        'max_radius_miles': 12.0,
    })
    monkeypatch.setattr(
        delivery_service,
        'driving_route',
        lambda *_args: {
            'distance_meters': 11.9 * delivery_service.MILES_TO_KM * 1000,
            'duration': '900s',
            'description': 'Test route',
            'encoded_polyline': '',
        },
    )

    in_range = client.post('/api/delivery/calculate', json={
        'latitude': 1,
        'longitude': 2,
    })
    assert in_range.status_code == 200
    assert in_range.get_json()['success'] is True
    assert in_range.get_json()['within_max_radius'] is True

    monkeypatch.setattr(
        delivery_service,
        'driving_route',
        lambda *_args: {
            'distance_meters': 13 * delivery_service.MILES_TO_KM * 1000,
            'duration': '900s',
            'description': 'Test route',
            'encoded_polyline': '',
        },
    )

    delivery_response = client.post('/api/delivery/calculate', json={
        'latitude': 1,
        'longitude': 2,
    })
    assert delivery_response.status_code == 200
    assert delivery_response.get_json()['success'] is False
    assert delivery_response.get_json()['max_radius_miles'] == 12.0

    response = create_order(client, {
        'items': [{'product_id': 1, 'quantity': 1}],
        'latitude': 1,
        'longitude': 2,
        'customer': {'name': 'Jane Doe', 'phone': '+254700000001'},
    })

    assert response.status_code == 400
    assert response.get_json()['max_radius_miles'] == 12.0
    with app.app_context():
        assert Order.query.count() == 0


def test_google_maps_endpoints_report_missing_configuration_without_leaking_credentials(monkeypatch):
    app = create_app()
    client = app.test_client()
    monkeypatch.delenv('GOOGLE_MAPS_API_KEY', raising=False)

    status = client.get('/api/delivery/google-maps/status')
    search = client.get('/api/delivery/search?q=Kilimani')
    route = client.post('/api/delivery/calculate', json={'latitude': -1.29, 'longitude': 36.78})

    assert status.get_json() == {'configured': False, 'provider': 'Google Maps Platform'}
    assert search.status_code == 503
    assert search.get_json()['code'] == 'MISSING_API_KEY'
    assert route.status_code == 503
    assert route.get_json()['code'] == 'MISSING_API_KEY'
    assert 'api_key' not in status.get_json()


def test_google_maps_search_and_route_response_are_server_proxied(monkeypatch):
    app = create_app()
    client = app.test_client()
    monkeypatch.setenv('GOOGLE_MAPS_API_KEY', 'test-key-not-returned')
    monkeypatch.setattr(delivery_service, 'autocomplete', lambda *_args: [{
        'place_id': 'google-place-123',
        'display_name': 'Kilimani, Nairobi, Kenya',
        'latitude': None,
        'longitude': None,
        'address_type': 'neighborhood',
        'importance': 0,
    }])
    monkeypatch.setattr(delivery_service, 'driving_route', lambda *_args: {
        'distance_meters': 12500,
        'duration': '1800s',
        'description': 'Via Ngong Road',
        'encoded_polyline': 'encoded-test-route',
    })

    search = client.get('/api/delivery/search?q=Kilimani')
    route = client.post('/api/delivery/calculate', json={
        'latitude': -1.29,
        'longitude': 36.78,
        'destination_name': 'Kilimani',
    })

    assert search.status_code == 200
    assert search.get_json()['suggestions'][0]['place_id'] == 'google-place-123'
    assert route.status_code == 200
    payload = route.get_json()
    assert payload['distance_km'] == 12.5
    assert payload['duration'] == '1800s'
    assert payload['route']['description'] == 'Via Ngong Road'
    assert 'test-key-not-returned' not in route.get_data(as_text=True)


def test_hero_and_offer_endpoints_expose_content():
    app = create_app()
    client = app.test_client()

    hero_response = client.get('/api/content/hero')
    offers_response = client.get('/api/offers')

    assert hero_response.status_code == 200
    assert 'hero' in hero_response.get_json()
    assert offers_response.status_code == 200
    assert isinstance(offers_response.get_json()['offers'], list)


def test_shop_categories_have_at_least_three_purchasable_products_and_hero_rotation():
    app = create_app()
    client = app.test_client()

    products = client.get('/api/products').get_json()['products']
    for category in ('Raw Fish Butchery', 'Cooked Fish & Kraft Kitchen', 'Combos & Snacks', 'Others'):
        category_products = [product for product in products if product['category'] == category]
        assert len(category_products) >= 1
        assert all(not product['demo_only'] for product in category_products)
        assert all(product['price'] > 0 and product['image_url'] and product['stock_quantity'] > 0 for product in category_products)
        assert len({product['id'] for product in category_products}) == len(category_products)

    slides = client.get('/api/content/hero').get_json()['slides']
    # No hardcoded hero images are seeded; CMS must supply hero content.
    assert slides == []

    # Upload hero images through the admin dashboard (CMS).
    os.environ['ADMIN_PROVISION_TOKEN'] = 'hero-cms-test-secret'
    provision = client.post(
        '/api/auth/provision-admin',
        headers={'X-Admin-Provision-Token': 'hero-cms-test-secret'},
        json={
            'email': 'ian@gmail.com',
            'password': 'ChangeMe123!',
            'full_name': 'Test Administrator',
        },
    )
    assert provision.status_code == 201
    login = client.post('/api/auth/login', json={
        'email': 'ian@gmail.com',
        'password': 'ChangeMe123!',
    })
    assert login.status_code == 200
    headers = {'Authorization': f"Bearer {login.get_json()['token']}"}

    uploaded = []
    for index in range(6):
        response = client.post('/api/admin/content/hero', headers=headers, json={
            'title': f'CMS Hero Slide {index + 1}',
            'subtitle': 'Fresh from Lake Victoria',
            'description': 'Admin-uploaded hero content.',
            'image_url': f'https://res.cloudinary.com/pazuri-test/image/upload/v1/cms-hero-{index}.jpg',
            'cta_label': 'Shop Now',
            'cta_url': '/shop',
            'sort_order': index,
            'is_published': True,
        })
        assert response.status_code == 201, response.get_json()
        uploaded.append(response.get_json()['slide'])

    # Public API returns the admin-uploaded images, ordered by admin configuration.
    slides = client.get('/api/content/hero').get_json()['slides']
    expected_order = sorted(uploaded, key=lambda slide: slide['sort_order'])
    assert len(slides) == 6
    assert [slide['image_url'] for slide in slides] == [slide['image_url'] for slide in expected_order]
    assert len({slide['image_url'] for slide in slides}) == 6


def test_seeded_category_products_can_be_ordered():
    app = create_app()
    client = app.test_client()
    destination = next(
        destination for destination in client.get('/api/delivery/destinations').get_json()['destinations']
        if destination['name'] == 'Langata Apartments'
    )
    product = next(
        product for product in client.get('/api/products').get_json()['products']
        if product['category'] == 'Combos & Snacks'
    )

    response = create_order(
        client,
        {
            'items': [{'product_id': product['id'], 'quantity': 1}],
            'destination_id': destination['id'],
            'customer': {'name': 'Jane Doe', 'phone': '+254700000001', 'email': 'jane@example.com'},
        },
    )

    assert response.status_code == 201
    assert response.get_json()['order']['items'][0]['product_name'] == product['name']


def test_admin_login_requires_valid_credentials():
    app = create_app()
    client = app.test_client()

    bad_response = client.post('/api/auth/login', json={'email': 'wrong@example.com', 'password': 'badpass'})
    assert bad_response.status_code == 403

    os.environ['ADMIN_PROVISION_TOKEN'] = 'test-provision-secret'
    provision = client.post('/api/auth/provision-admin', headers={'X-Admin-Provision-Token': 'test-provision-secret'}, json={
        'email': 'ian@gmail.com',
        'password': 'ChangeMe123!',
        'full_name': 'Ian',
    })
    assert provision.status_code == 201
    good_response = client.post('/api/auth/login', json={'email': 'ian@gmail.com', 'password': 'ChangeMe123!'})
    assert good_response.status_code == 200
    payload = good_response.get_json()
    assert 'token' in payload


def test_admin_approval_route_cannot_credit_recharges(monkeypatch):
    app = create_app()
    client = app.test_client()
    headers = _authorized_admin_headers(client, monkeypatch)
    with app.app_context():
        customer = Customer(full_name='Wallet Recharger', phone='254700000010')
        db.session.add(customer)
        db.session.flush()
        wallet = WalletAccount(
            customer_id=customer.id,
            balance=25,
            total_deposited=25,
            total_spent=0,
        )
        recharge = RechargeRequest(
            customer_id=customer.id,
            amount=50,
            payment_reference='RECHARGE-ONCE-TEST',
            status='awaiting_verification',
        )
        payment = KopokopoPayment(
            id=987654,
            payment_id='in-recharge-once-test',
            reference='RECHARGE-ONCE-TEST',
            amount=5000,
            currency='KES',
            phone_number='254700000010',
            till_number='123456',
            status='completed',
        )
        db.session.add_all([wallet, recharge, payment])
        db.session.commit()
        recharge_id = recharge.id
        wallet_id = wallet.id

    url = f'/api/wallet/admin/recharges/{recharge_id}/approve'
    approved = client.post(url, headers=headers, json={'admin_note': 'Verified', 'confirm_receipt': True})

    assert approved.status_code == 410
    with app.app_context():
        wallet = db.session.get(WalletAccount, wallet_id)
        assert wallet.balance == 25
        assert wallet.total_deposited == 25
        assert WalletTransaction.query.filter_by(reference_id=str(recharge_id)).count() == 0
        assert db.session.get(RechargeRequest, recharge_id).status == 'awaiting_verification'


def test_customer_status_poll_automatically_credits_verified_payment(monkeypatch):
    app = create_app()
    client = app.test_client()
    customer_token = 'customer-auto-recharge-token'
    with app.app_context():
        customer = Customer(
            full_name='Customer Recharge Poll',
            phone='254700000040',
            auth_token=customer_token,
            is_active=True,
        )
        db.session.add(customer)
        db.session.flush()
        recharge = RechargeRequest(
            customer_id=customer.id,
            amount=27.35,
            payment_reference='recharge_1',
            status='pending',
        )
        db.session.add(recharge)
        db.session.flush()
        recharge.payment_reference = f'recharge_{recharge.id}'
        payment = KopokopoPayment(
            payment_id='customer-poll-payment-1',
            reference=recharge.payment_reference,
            amount=2735,
            currency='KES',
            phone_number=customer.phone,
            till_number='123456',
            status='pending',
            payment_metadata={'recharge_id': recharge.id, 'customer_id': customer.id},
        )
        db.session.add(payment)
        db.session.commit()
        recharge_id = recharge.id
        provider_status = PaymentStatus(
            payment_id=payment.payment_id,
            status='completed',
            amount=2735,
            phone_number=customer.phone,
            till_number='123456',
            reference=recharge.payment_reference,
            metadata={'recharge_id': recharge.id, 'customer_id': customer.id, 'receipt_number': 'POLL-RECEIPT'},
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
            currency='KES',
        )

    monkeypatch.setattr(
        'app.routes.wallet.get_kopokopo_payment_service',
        lambda: SimpleNamespace(get_payment_status=lambda payment_id: provider_status),
    )
    headers = {'Authorization': f'Bearer {customer_token}'}
    first = client.get(f'/api/wallet/recharge/{recharge_id}/status', headers=headers)
    second = client.get(f'/api/wallet/recharge/{recharge_id}/status', headers=headers)

    assert first.status_code == second.status_code == 200
    assert first.get_json()['recharge']['status'] == 'approved'
    assert first.get_json()['payment']['status'] == 'completed'
    assert first.get_json()['wallet']['balance'] == 27.35
    with app.app_context():
        wallet = WalletAccount.query.filter_by(customer_id=customer.id).one()
        recharge = db.session.get(RechargeRequest, recharge_id)
        assert recharge.provider_receipt_number == 'POLL-RECEIPT'
        assert wallet.balance == 27.35
        assert WalletTransaction.query.filter_by(
            reference_id=str(recharge_id),
            transaction_type='recharge_approved',
        ).count() == 1


def test_successful_webhook_is_audited_and_duplicate_does_not_double_credit(monkeypatch):
    app = create_app()
    client = app.test_client()
    with app.app_context():
        customer = Customer(full_name='Webhook Auto Customer', phone='254700000041')
        db.session.add(customer)
        db.session.flush()
        recharge = RechargeRequest(
            customer_id=customer.id,
            amount=40,
            payment_reference='recharge_1',
            status='pending',
        )
        db.session.add(recharge)
        db.session.flush()
        recharge.payment_reference = f'recharge_{recharge.id}'
        payment = KopokopoPayment(
            payment_id='webhook-auto-payment-1',
            reference=recharge.payment_reference,
            amount=4000,
            currency='KES',
            phone_number=customer.phone,
            till_number='123456',
            status='pending',
            payment_metadata={'recharge_id': recharge.id, 'customer_id': customer.id},
        )
        db.session.add(payment)
        db.session.commit()
        recharge_id = recharge.id
        callback_payment = PaymentStatus(
            payment_id=payment.payment_id,
            status='processing',
            amount=4000,
            phone_number=customer.phone,
            till_number='123456',
            reference=recharge.payment_reference,
            metadata={'recharge_id': recharge.id, 'customer_id': customer.id},
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
            currency='KES',
        )
        provider_payment = PaymentStatus(
            payment_id=payment.payment_id,
            status='completed',
            amount=4000,
            phone_number=customer.phone,
            till_number='123456',
            reference=recharge.payment_reference,
            metadata={'recharge_id': recharge.id, 'customer_id': customer.id, 'receipt_number': 'WEBHOOK-RECEIPT'},
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
            currency='KES',
        )

    provider = SimpleNamespace(
        verify_webhook_signature=lambda raw, signature: True,
        parse_webhook_event=lambda payload: {
            'event_type': 'incoming_payment',
            'event_id': payload['id'],
            'payment': callback_payment,
        },
        get_payment_status=lambda payment_id: provider_payment,
    )
    monkeypatch.setattr(
        'app.payments.kopokopo.webhook.get_kopokopo_payment_service',
        lambda: provider,
    )
    payload = {'id': 'webhook-auto-event-1', 'topic': 'incoming_payment'}
    first = client.post('/api/payments/kopokopo/webhook', json=payload, headers={
        'X-KopoKopo-Signature': 'test-signature',
    })
    duplicate = client.post('/api/payments/kopokopo/webhook', json=payload, headers={
        'X-KopoKopo-Signature': 'test-signature',
    })

    assert first.status_code == 200
    assert duplicate.status_code == 200
    assert duplicate.get_json()['status'] == 'duplicate'
    admin_headers = _authorized_admin_headers(client, monkeypatch)
    dashboard = client.get(
        '/api/wallet/admin/recharges?search=webhook-auto-payment-1',
        headers=admin_headers,
    )
    assert dashboard.status_code == 200
    dashboard_recharge = dashboard.get_json()['recharges'][0]
    assert dashboard_recharge['payment_status'] == 'completed'
    assert dashboard_recharge['recharge_status'] == 'approved'
    assert dashboard_recharge['wallet_credit_status'] == 'completed'
    assert dashboard_recharge['transaction_reference'] == 'webhook-auto-payment-1'
    with app.app_context():
        recharge = db.session.get(RechargeRequest, recharge_id)
        wallet = WalletAccount.query.filter_by(customer_id=recharge.customer_id).one()
        webhook_event = KopokopoWebhookEvent.query.filter_by(event_id='webhook-auto-event-1').one()
        assert recharge.status == 'approved'
        assert wallet.balance == 40
        assert WalletTransaction.query.filter_by(reference_id=str(recharge_id)).count() == 1
        assert webhook_event.processed is True
        assert webhook_event.processing_error is None


def test_webhook_returns_retryable_error_when_recharge_attempt_is_not_persisted(monkeypatch):
    app = create_app()
    client = app.test_client()
    with app.app_context():
        customer = Customer(full_name='Webhook Retry Customer', phone='254700000042')
        db.session.add(customer)
        db.session.flush()
        recharge = RechargeRequest(
            customer_id=customer.id,
            amount=15,
            payment_reference='recharge_1',
            status='pending',
        )
        db.session.add(recharge)
        db.session.flush()
        recharge.payment_reference = f'recharge_{recharge.id}'
        db.session.commit()
        recharge_id = recharge.id
        callback_payment = PaymentStatus(
            payment_id='not-yet-persisted-payment',
            status='completed',
            amount=1500,
            phone_number=customer.phone,
            till_number='123456',
            reference=recharge.payment_reference,
            metadata={'recharge_id': recharge.id, 'customer_id': customer.id},
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
            currency='KES',
        )

    provider = SimpleNamespace(
        verify_webhook_signature=lambda raw, signature: True,
        parse_webhook_event=lambda payload: {
            'event_type': 'incoming_payment',
            'event_id': payload['id'],
            'payment': callback_payment,
        },
        get_payment_status=lambda payment_id: pytest.fail('Unknown attempts should not be queried.'),
    )
    monkeypatch.setattr(
        'app.payments.kopokopo.webhook.get_kopokopo_payment_service',
        lambda: provider,
    )
    response = client.post(
        '/api/payments/kopokopo/webhook',
        json={'id': 'webhook-retry-event', 'topic': 'incoming_payment'},
        headers={'X-KopoKopo-Signature': 'test-signature'},
    )

    assert response.status_code == 503
    with app.app_context():
        webhook_event = KopokopoWebhookEvent.query.filter_by(event_id='webhook-retry-event').one()
        recharge = db.session.get(RechargeRequest, recharge_id)
        assert webhook_event.processed is False
        assert webhook_event.processing_error
        assert recharge.status == 'pending'


def test_pending_and_failed_recharges_cannot_be_approved(monkeypatch):
    app = create_app()
    client = app.test_client()
    headers = _authorized_admin_headers(client, monkeypatch)
    with app.app_context():
        customer = Customer(full_name='Unverified Recharger', phone='254700000014')
        db.session.add(customer)
        db.session.flush()
        wallet = WalletAccount(
            customer_id=customer.id,
            balance=10,
            total_deposited=10,
            total_spent=0,
        )
        pending = RechargeRequest(
            customer_id=customer.id,
            amount=50,
            payment_reference='recharge-pending-test',
            status='pending',
        )
        failed = RechargeRequest(
            customer_id=customer.id,
            amount=75,
            payment_reference='recharge-failed-test',
            status='failed',
        )
        db.session.add_all([wallet, pending, failed])
        db.session.commit()
        recharge_ids = [pending.id, failed.id]
        wallet_id = wallet.id

    responses = [
        client.post(
            f'/api/wallet/admin/recharges/{recharge_id}/approve',
            headers=headers,
            json={'confirm_receipt': True},
        )
        for recharge_id in recharge_ids
    ]

    assert [response.status_code for response in responses] == [410, 410]
    with app.app_context():
        assert db.session.get(WalletAccount, wallet_id).balance == 10
        assert WalletTransaction.query.count() == 0


def test_wallet_summary_creates_persistent_wallet_for_existing_customer():
    app = create_app()
    client = app.test_client()
    token = 'legacy-customer-wallet-summary-token'

    with app.app_context():
        customer = Customer(
            full_name='Legacy Wallet Customer',
            phone='254700000011',
            auth_token=token,
            is_active=True,
        )
        db.session.add(customer)
        db.session.flush()
        db.session.add_all([
            RechargeRequest(
                customer_id=customer.id,
                amount=12,
                payment_reference='legacy-pending-recharge',
                status='pending',
            ),
            RechargeRequest(
                customer_id=customer.id,
                amount=25,
                payment_reference='legacy-mismatched-recharge',
                status='payment_mismatch',
            ),
        ])
        db.session.commit()
        customer_id = customer.id

    response = client.get(
        '/api/wallet/summary',
        headers={'Authorization': f'Bearer {token}'},
    )

    assert response.status_code == 200
    assert response.get_json()['wallet']['balance'] == 0
    assert response.get_json()['pending_recharge'] == 12
    with app.app_context():
        wallet = WalletAccount.query.filter_by(customer_id=customer_id).one()
        assert wallet.balance == 0


def test_customer_token_cannot_approve_recharge():
    app = create_app()
    client = app.test_client()
    token = 'customer-cannot-approve-token'

    with app.app_context():
        customer = Customer(
            full_name='Wallet Customer',
            phone='254700000012',
            auth_token=token,
            is_active=True,
        )
        db.session.add(customer)
        db.session.flush()
        recharge = RechargeRequest(
            customer_id=customer.id,
            amount=50,
            payment_reference='recharge_customer-auth-test',
            status='awaiting_verification',
        )
        db.session.add(recharge)
        db.session.commit()
        recharge_id = recharge.id

    response = client.post(
        f'/api/wallet/admin/recharges/{recharge_id}/approve',
        headers={'Authorization': f'Bearer {token}'},
        json={'confirm_receipt': True},
    )

    assert response.status_code == 401


def test_admin_recharge_dashboard_returns_separate_verified_statuses(monkeypatch):
    app = create_app()
    client = app.test_client()
    headers = _authorized_admin_headers(client, monkeypatch)
    with app.app_context():
        customer = Customer(full_name='Dashboard Customer', phone='254700000013')
        db.session.add(customer)
        db.session.flush()
        recharge = RechargeRequest(
            customer_id=customer.id,
            amount=50,
            payment_reference='recharge_dashboard-test',
            provider_transaction_ref='provider-dashboard-test',
            provider_receipt_number='receipt-dashboard-test',
            status='awaiting_verification',
        )
        payment = KopokopoPayment(
            id=987655,
            payment_id='payment-dashboard-test',
            reference='recharge_dashboard-test',
            amount=5000,
            currency='KES',
            phone_number=customer.phone,
            till_number='123456',
            status='completed',
        )
        db.session.add_all([recharge, payment])
        db.session.commit()

    response = client.get(
        '/api/wallet/admin/recharges?status=successful&search=provider-dashboard-test',
        headers=headers,
    )

    assert response.status_code == 200
    result = response.get_json()['recharges']
    assert len(result) == 1
    assert result[0]['payment_status'] == 'completed'
    assert result[0]['payment_verified'] is True
    assert result[0]['approval_status'] == 'pending'
    assert result[0]['provider_receipt_number'] == 'receipt-dashboard-test'


def test_latest_orders_requires_admin_and_reports_new_order_cursor(monkeypatch):
    app = create_app()
    client = app.test_client()

    unauthorized = client.get('/api/orders/latest')
    assert unauthorized.status_code == 401

    monkeypatch.setenv('ADMIN_PROVISION_TOKEN', 'order-alert-provision-secret')
    provision = client.post(
        '/api/auth/provision-admin',
        headers={'X-Admin-Provision-Token': 'order-alert-provision-secret'},
        json={
            'email': 'ian@gmail.com',
            'password': 'ChangeMe123!',
            'full_name': 'Ian',
        },
    )
    assert provision.status_code == 201
    login = client.post('/api/auth/login', json={
        'email': 'ian@gmail.com',
        'password': 'ChangeMe123!',
    })
    assert login.status_code == 200
    headers = {'Authorization': f"Bearer {login.get_json()['token']}"}

    with app.app_context():
        baseline_order = Order(order_number='PF-ORDER-ALERT-BASELINE')
        db.session.add(baseline_order)
        db.session.commit()
        baseline_id = baseline_order.id

    baseline = client.get('/api/orders/latest', headers=headers)
    assert baseline.status_code == 200
    assert baseline.get_json() == {
        'latestOrderId': baseline_id,
        'newOrdersCount': 0,
    }

    with app.app_context():
        new_order = Order(order_number='PF-ORDER-ALERT-NEW')
        db.session.add(new_order)
        db.session.commit()
        new_order_id = new_order.id

    updated = client.get(f'/api/orders/latest?after_id={baseline_id}', headers=headers)
    assert updated.status_code == 200
    assert updated.get_json() == {
        'latestOrderId': new_order_id,
        'newOrdersCount': 1,
    }

    invalid_cursor = client.get('/api/orders/latest?after_id=-1', headers=headers)
    assert invalid_cursor.status_code == 400


def test_category_name_slug_and_id_filters_return_the_same_products():
    app = create_app()
    client = app.test_client()

    with app.app_context():
        category = Category.query.filter_by(name='Raw Fish Butchery').first()
        if category is None:
            category = Category(
                name='Raw Fish Butchery',
                slug='raw-fish-butchery',
                is_active=True,
                show_on_homepage=True,
            )
            db.session.add(category)
            db.session.flush()
        db.session.add(Product(
            name='Category Filter Tilapia',
            description='Filtered by category.',
            category='Raw Fish Butchery',
            category_id=category.id,
            selling_price=500,
            unit='kg',
            stock_quantity=10,
            is_available=True,
        ))
        db.session.commit()
        category_id = category.id

    for query in (
        f'category_id={category_id}',
        'category=Raw%20Fish%20Butchery',
        'category=raw-fish-butchery',
    ):
        response = client.get(f'/api/products?{query}&per_page=100')
        assert response.status_code == 200
        products = response.get_json()['products']
        assert any(product['name'] == 'Category Filter Tilapia' for product in products)


def test_product_detail_endpoint_uses_database_id():
    app = create_app()
    client = app.test_client()

    response = client.get('/api/products/1')
    assert response.status_code == 200
    payload = response.get_json()['product']
    assert payload['id'] == 1
    assert 'name' in payload


def test_order_reduces_stock_and_blocks_over_quantity():
    app = create_app()
    client = app.test_client()
    destination = next(
        destination for destination in client.get('/api/delivery/destinations').get_json()['destinations']
        if destination['name'] == 'Langata Apartments'
    )

    product_response = client.get('/api/products/1')
    product_before = product_response.get_json()['product']['stock_quantity']

    order_response = create_order(
        client,
        {
            'items': [{'product_id': 1, 'quantity': 2, 'price': 650}],
            'destination_id': destination['id'],
            'customer': {'name': 'Jane Doe', 'phone': '+254700000001', 'email': 'jane@example.com'},
        },
    )
    assert order_response.status_code == 201

    updated_product = client.get('/api/products/1').get_json()['product']
    assert updated_product['stock_quantity'] == product_before - 2

    blocked_response = create_order(
        client,
        {
            'items': [{'product_id': 1, 'quantity': 999, 'price': 650}],
            'destination_id': destination['id'],
            'customer': {'name': 'Jane Doe', 'phone': '+254700000001', 'email': 'jane@example.com'},
        },
    )
    assert blocked_response.status_code == 400


def test_admin_sales_report_requires_authentication():
    app = create_app()
    client = app.test_client()

    response = client.get('/api/admin/reports/sales')
    assert response.status_code == 401


def test_admin_overview_uses_persistent_baseline_and_only_reports_eligible_activity(monkeypatch):
    app = create_app()
    client = app.test_client()
    monkeypatch.setenv('ADMIN_PROVISION_TOKEN', 'overview-provision-secret')
    provision = client.post(
        '/api/auth/provision-admin',
        headers={'X-Admin-Provision-Token': 'overview-provision-secret'},
        json={
            'email': 'ian@gmail.com',
            'password': 'ChangeMe123!',
            'full_name': 'Overview Administrator',
        },
    )
    assert provision.status_code == 201
    login = client.post('/api/auth/login', json={
        'email': 'ian@gmail.com',
        'password': 'ChangeMe123!',
    })
    headers = {'Authorization': f"Bearer {login.get_json()['token']}"}

    initial = client.get('/api/admin/overview', headers=headers)
    assert initial.status_code == 200
    initial_overview = initial.get_json()['overview']
    assert initial_overview['total_revenue'] == 0
    assert initial_overview['total_orders'] == 0
    assert initial_overview['total_products_sold'] == 0
    assert initial_overview['total_customers'] == 0
    assert initial_overview['recent_activity'] == []
    assert initial_overview['recent_orders'] == []
    assert initial_overview['top_selling_products'] == []
    assert all(day['revenue'] == 0 for day in initial_overview['sales_chart'])

    with app.app_context():
        baseline = db.session.get(OverviewBaseline, 1)
        assert baseline is not None
        baseline_at = baseline.created_at
        product = Product.query.first()
        product_id = product.id

        old_order = Order(
            order_number='PF-OVERVIEW-HISTORICAL',
            customer_name='Historical customer',
            customer_phone='+254700000010',
            source='ONLINE',
            total=900,
            order_status='COMPLETED',
            payment_status='PAID',
            created_at=baseline_at - timedelta(days=1),
        )
        pending_order = Order(
            order_number='PF-OVERVIEW-PENDING',
            customer_name='Pending customer',
            customer_phone='+254700000011',
            source='ONLINE',
            total=200,
            order_status='PENDING_CONFIRMATION',
            payment_status='PENDING',
        )
        failed_order = Order(
            order_number='PF-OVERVIEW-FAILED',
            customer_name='Failed customer',
            customer_phone='+254700000012',
            source='ONLINE',
            total=300,
            order_status='PENDING_CONFIRMATION',
            payment_status='FAILED',
        )
        paid_order = Order(
            order_number='PF-OVERVIEW-PAID',
            customer_name='Paid customer',
            customer_phone='+254700000013',
            source='ONLINE',
            total=120,
            order_status='COMPLETED',
            payment_status='SUCCESSFUL',
        )
        cancelled_order = Order(
            order_number='PF-OVERVIEW-CANCELLED',
            customer_name='Cancelled customer',
            customer_phone='+254700000014',
            source='ONLINE',
            total=70,
            order_status='CANCELLED',
            payment_status='PAID',
        )
        test_order = Order(
            order_number='TEST-PF-OVERVIEW',
            source='TEST',
            total=1000,
            order_status='COMPLETED',
            payment_status='PAID',
        )
        db.session.add_all([
            old_order, pending_order, failed_order, paid_order,
            cancelled_order, test_order,
        ])
        db.session.flush()
        db.session.add_all([
            OrderItem(
                order_id=old_order.id,
                product_id=product.id,
                product_name='Historical product',
                quantity=10,
                unit_price=90,
                total_price=900,
            ),
            OrderItem(
                order_id=paid_order.id,
                product_id=product.id,
                product_name=product.name,
                quantity=2,
                unit_price=60,
                total_price=120,
            ),
            OrderStatusUpdate(
                order_id=paid_order.id,
                status='COMPLETED',
                note='Verified order completed',
            ),
            OrderPaymentVerification(
                order_id=paid_order.id,
                payment_method='M-Pesa',
                payment_reference='MPESA-ORDER-VERIFIED-120',
                amount=120,
                verification_source='manual_admin',
                note='Verified against the official statement.',
            ),
        ])
        pos_sale = Sale(
            receipt_number='POS-OVERVIEW-PAID',
            source='POS',
            total=20,
            payment_method='M-Pesa',
            payment_reference='MPESA-UNIQUE-123',
            sale_status='COMPLETED',
        )
        db.session.add(pos_sale)
        db.session.flush()
        db.session.add(SaleItem(
            sale_id=pos_sale.id,
            product_id=product.id,
            product_name=product.name,
            quantity=1,
            unit_price=20,
            total_price=20,
        ))
        db.session.add(Sale(
            receipt_number='POS-OVERVIEW-DUPLICATE',
            source='POS',
            total=20,
            payment_method='M-Pesa',
            payment_reference='MPESA-UNIQUE-123',
            sale_status='COMPLETED',
        ))
        db.session.commit()

    response = client.get('/api/admin/overview', headers=headers)
    assert response.status_code == 200
    assert response.headers['Cache-Control'].startswith('no-store')
    overview = response.get_json()['overview']
    assert overview['total_orders'] == 4
    assert overview['total_customers'] == 4
    assert overview['total_revenue'] == 140
    assert overview['total_sales'] == 140
    assert overview['confirmed_revenue'] == 140
    assert overview['completed_sales_count'] == 2
    assert overview['completed_sales_total'] == 140
    assert overview['partially_paid_online_orders'] == 0
    assert overview['total_products_sold'] == 3
    assert overview['pending_orders'] == 2
    assert overview['completed_orders'] == 1
    assert overview['cancelled_orders'] == 1
    assert len(overview['recent_orders']) == 4
    assert overview['recent_activity'][0]['order_number'] == 'PF-OVERVIEW-PAID'
    assert overview['sales_chart'] and all(day['revenue'] >= 0 for day in overview['sales_chart'])

    repeated = client.get('/api/admin/overview', headers=headers).get_json()['overview']
    assert repeated['baseline_at'] == overview['baseline_at']
    with app.app_context():
        assert Order.query.filter_by(order_number='PF-OVERVIEW-HISTORICAL').count() == 1
        assert Product.query.filter_by(id=product_id).count() == 1


def test_overview_reporting_baseline_persists_after_application_restart(monkeypatch, tmp_path):
    database_path = tmp_path / 'overview-baseline.sqlite'
    monkeypatch.setattr(Config, 'SQLALCHEMY_DATABASE_URI', f'sqlite:///{database_path}')

    app = create_app()
    with app.app_context():
        initial_baseline = db.session.get(OverviewBaseline, 1)
        assert initial_baseline is not None
        initial_timestamp = initial_baseline.created_at

    restarted_app = create_app()
    with restarted_app.app_context():
        persisted_baseline = db.session.get(OverviewBaseline, 1)
        assert persisted_baseline is not None
        assert persisted_baseline.created_at == initial_timestamp


def test_existing_catalog_is_not_reconciled_again_on_app_restart(tmp_path, monkeypatch):
    database_path = tmp_path / 'existing-catalog.sqlite'
    monkeypatch.setattr(Config, 'SQLALCHEMY_DATABASE_URI', f'sqlite:///{database_path}')

    app = create_app()
    with app.app_context():
        kitchen = Category.query.filter_by(name='Cooked Fish & Kraft Kitchen').one()
        kitchen.display_order = 41
        kitchen.show_on_homepage = False
        product = Product(
            sku='TEST-LEGACY-KITCHEN-RESTART',
            name='Legacy Kitchen Product',
            description='Existing catalog record.',
            category='Kitchen',
            category_id=kitchen.id,
            selling_price=900,
            unit='per serving',
            stock_quantity=5,
            is_available=True,
            serving_sizes='[]',
        )
        db.session.add(product)
        db.session.commit()
        product_id = product.id
        kitchen_id = kitchen.id

    restarted_app = create_app()
    with restarted_app.app_context():
        kitchen = db.session.get(Category, kitchen_id)
        product = db.session.get(Product, product_id)
        assert kitchen is not None
        assert kitchen.name == 'Cooked Fish & Kraft Kitchen'
        assert kitchen.display_order == 41
        assert kitchen.show_on_homepage is False
        assert product is not None
        assert product.category == 'Kitchen'
        assert product.category_id == kitchen_id
        assert product.serving_sizes == '[]'


def test_admin_can_assign_kitchen_serving_sizes(monkeypatch):
    app = create_app()
    client = app.test_client()

    os.environ['ADMIN_PROVISION_TOKEN'] = 'test-provision-secret'
    client.post('/api/auth/provision-admin', headers={'X-Admin-Provision-Token': 'test-provision-secret'}, json={
        'email': 'ian@gmail.com',
        'password': 'ChangeMe123!',
    })
    login = client.post('/api/auth/login', json={
        'email': 'ian@gmail.com',
        'password': 'ChangeMe123!',
    })
    token = login.get_json()['token']
    headers = {'Authorization': f'Bearer {token}'}
    monkeypatch.setenv('CLOUDINARY_CLOUD_NAME', 'test-cloud')
    monkeypatch.setenv('CLOUDINARY_API_KEY', 'test-key')
    monkeypatch.setenv('CLOUDINARY_API_SECRET', 'test-secret')
    import cloudinary.uploader
    monkeypatch.setattr(cloudinary.uploader, 'upload', Mock(return_value={
        'secure_url': 'https://res.cloudinary.com/test/image/upload/kitchen.png',
    }))

    response = client.post('/api/admin/products', headers=headers, data={
        'sku': 'TEST-KITCHEN-1',
        'name': 'Test Family Meal',
        'description': 'A test kitchen menu item.',
        'category': 'Fish and Kraft Kitchen',
        'selling_price': '900',
        'unit': 'pcs',
        'stock_quantity': '5',
        'is_available': 'true',
        'featured': 'true',
        'status': 'Active',
        'selected_specifications': json.dumps(['Non-Spicy']),
        'serving_sizes': json.dumps(['2–3 People', '4–5 People']),
        'image': (io.BytesIO(valid_png_bytes()), 'kitchen.png'),
    }, content_type='multipart/form-data')
    assert response.status_code == 201
    product = response.get_json()['product']
    assert product['serving_sizes'] == ['2–3 People', '4–5 People']
    assert any('Non-Spicy' in spec['label'] for spec in product['specifications'])
    assert product['featured'] is True
    assert product['category'] == 'Cooked Fish & Kraft Kitchen'


def test_admin_product_creation_persists_without_description_and_generates_unique_sku(monkeypatch):
    app = create_app()
    client = app.test_client()

    os.environ['ADMIN_PROVISION_TOKEN'] = 'test-provision-secret'
    client.post('/api/auth/provision-admin', headers={'X-Admin-Provision-Token': 'test-provision-secret'}, json={
        'email': 'ian@gmail.com',
        'password': 'ChangeMe123!',
    })
    login = client.post('/api/auth/login', json={
        'email': 'ian@gmail.com',
        'password': 'ChangeMe123!',
    })
    headers = {'Authorization': f"Bearer {login.get_json()['token']}"}
    monkeypatch.setenv('CLOUDINARY_CLOUD_NAME', 'test-cloud')
    monkeypatch.setenv('CLOUDINARY_API_KEY', 'test-key')
    monkeypatch.setenv('CLOUDINARY_API_SECRET', 'test-secret')
    import cloudinary.uploader
    cloudinary_files = []
    upload_results = iter([
        {'secure_url': 'https://res.cloudinary.com/test/image/upload/product.png'},
        {'secure_url': 'https://res.cloudinary.com/test/image/upload/product-copy.png'},
        {'secure_url': 'https://res.cloudinary.com/test/image/upload/product-replacement.png'},
    ])

    def record_cloudinary_upload(image, **_kwargs):
        cloudinary_files.append(image[:12])
        return next(upload_results)

    cloudinary_upload = Mock(side_effect=record_cloudinary_upload)
    monkeypatch.setattr(cloudinary.uploader, 'upload', cloudinary_upload)
    product_data = {
        'sku': 'CLIENT-SUPPLIED-SKU',
        'name': 'Persistence Test Product',
        'category': 'Others',
        'selling_price': '125',
        'cost_price': '0',
        'unit': 'per pack',
        'stock_quantity': '2',
    }

    create_headers = {**headers, 'Idempotency-Key': 'product-create-test-001'}
    created = client.post('/api/admin/products', headers=create_headers, data={
        **product_data,
        'image': (io.BytesIO(valid_png_bytes()), 'product.png'),
    }, content_type='multipart/form-data')
    assert created.status_code == 201
    product = created.get_json()['product']
    assert product['description'] == ''
    assert product['sku'].startswith('PAZURI-')
    assert product['sku'] != product_data['sku']
    assert product['image_url'] == 'https://res.cloudinary.com/test/image/upload/product.png'
    cloudinary_upload.assert_called_once()
    assert cloudinary_files[0][:4] == b'RIFF'
    assert cloudinary_files[0][8:12] == b'WEBP'
    retry = client.post('/api/admin/products', headers=create_headers, json={
        'name': 'Persistence Test Product',
    })
    assert retry.status_code == 200
    assert retry.get_json()['product']['id'] == product['id']
    cloudinary_upload.assert_called_once()
    admin_list = client.get('/api/admin/products', headers=headers).get_json()['products']
    assert any(item['id'] == product['id'] and item['sku'] == product['sku'] for item in admin_list)
    assert client.get(f"/api/products/{product['id']}").get_json()['product']['sku'] == product['sku']

    second_created = client.post('/api/admin/products', headers=headers, data={
        **product_data,
        'image': (io.BytesIO(valid_png_bytes()), 'product.png'),
    }, content_type='multipart/form-data')
    assert second_created.status_code == 201
    second_product = second_created.get_json()['product']
    assert second_product['sku'] != product['sku']

    updated = client.put(f"/api/admin/products/{product['id']}", headers=headers, json={
        'sku': 'EDITED-SKU',
        'selling_price': 0,
        'cost_price': 0,
        'stock_quantity': 0,
        'status': 'Archived',
    })
    assert updated.status_code == 200
    updated_product = updated.get_json()['product']
    assert updated_product['sku'] == product['sku']
    assert updated_product['selling_price'] == 0
    assert updated_product['cost_price'] == 0
    assert updated_product['stock_quantity'] == 0
    assert updated_product['is_available'] is False
    replaced_image = client.put(
        f"/api/admin/products/{product['id']}",
        headers=headers,
        data={'image': (io.BytesIO(valid_png_bytes()), 'replacement.png')},
        content_type='multipart/form-data',
    )
    assert replaced_image.status_code == 200
    assert replaced_image.get_json()['product']['image_url'] == (
        'https://res.cloudinary.com/test/image/upload/product-replacement.png'
    )

    invalid = client.post('/api/admin/products', headers=headers, json={
        **product_data,
        'name': 'Invalid Price Product',
        'selling_price': 'not-a-number',
    })
    assert invalid.status_code == 400
    with app.app_context():
        assert Product.query.filter_by(name='Invalid Price Product').first() is None

    missing_image = client.post('/api/admin/products', headers=headers, json={
        **product_data,
        'name': 'Product Without Image',
    })
    assert missing_image.status_code == 400
    cloudinary_upload.side_effect = RuntimeError('Cloudinary unavailable')
    failed_upload = client.post('/api/admin/products', headers=headers, data={
        **product_data,
        'name': 'Product With Failed Upload',
        'image': (io.BytesIO(valid_png_bytes()), 'failed.png'),
    }, content_type='multipart/form-data')
    assert failed_upload.status_code == 502
    with app.app_context():
        assert Product.query.filter_by(name='Product Without Image').first() is None
        assert Product.query.filter_by(name='Product With Failed Upload').first() is None


def test_admin_product_create_and_edit_preserve_all_approved_categories(monkeypatch):
    app = create_app()
    client = app.test_client()
    os.environ['ADMIN_PROVISION_TOKEN'] = 'category-product-provision-secret'
    client.post(
        '/api/auth/provision-admin',
        headers={'X-Admin-Provision-Token': 'category-product-provision-secret'},
        json={'email': 'ian@gmail.com', 'password': 'ChangeMe123!'},
    )
    login = client.post('/api/auth/login', json={
        'email': 'ian@gmail.com',
        'password': 'ChangeMe123!',
    })
    assert login.status_code == 200
    headers = {'Authorization': f"Bearer {login.get_json()['token']}"}
    monkeypatch.setattr(
        product_routes,
        'upload_image_file',
        lambda image, *args, **kwargs: f'https://example.test/{image.filename}',
    )

    for index, category_name in enumerate(APPROVED_CATEGORY_NAMES):
        with app.app_context():
            category_id = Category.query.filter_by(name=category_name).one().id
        created = client.post('/api/admin/products', headers=headers, data={
            'name': f'Category assignment sample {index}',
            'category': category_name,
            'category_id': str(category_id),
            'selected_specifications': json.dumps(['Non-Spicy']) if category_name == 'Cooked Fish & Kraft Kitchen' else '[]',
            'selling_price': '100',
            'unit': 'kg',
            'stock_quantity': '2',
            'image': (io.BytesIO(b'test image bytes'), f'category-{index}.png'),
        }, content_type='multipart/form-data')
        assert created.status_code == 201
        product = created.get_json()['product']
        assert product['category'] == category_name
        assert product['category_id'] == category_id
        if category_name == 'Cooked Fish & Kraft Kitchen':
            assert product['serving_sizes'] == []
            assert any(
                'Non-Spicy' in spec['label']
                for spec in product['specifications']
            )
        matching_category_products = client.get(
            f'/api/products?category_id={category_id}&per_page=100',
        ).get_json()['products']
        assert any(item['id'] == product['id'] for item in matching_category_products)

        update_payload = {'category': category_name, 'category_id': category_id}
        if category_name == 'Cooked Fish & Kraft Kitchen':
            update_payload['selected_specifications'] = ['Non-Spicy']
        updated = client.put(
            f"/api/admin/products/{product['id']}",
            headers=headers,
            json=update_payload,
        )
        assert updated.status_code == 200
        updated_product = updated.get_json()['product']
        assert updated_product['category'] == category_name
        assert updated_product['category_id'] == category_id
        if category_name == 'Cooked Fish & Kraft Kitchen':
            assert updated_product['serving_sizes'] == []
            assert any(
                'Non-Spicy' in spec['label']
                for spec in updated_product['specifications']
            )

    with app.app_context():
        kitchen_id = Category.query.filter_by(name='Cooked Fish & Kraft Kitchen').one().id
        combos_id = Category.query.filter_by(name='Combos & Snacks').one().id
    kitchen_product = client.post('/api/admin/products', headers=headers, data={
        'name': 'Kitchen reassignment regression',
        'category': 'Cooked Fish & Kraft Kitchen',
        'category_id': str(kitchen_id),
        'selling_price': '100',
        'unit': 'pcs',
        'stock_quantity': '2',
        'image': (io.BytesIO(b'test image bytes'), 'kitchen-reassignment.png'),
    }, content_type='multipart/form-data')
    assert kitchen_product.status_code == 201
    kitchen_product_id = kitchen_product.get_json()['product']['id']
    reassigned = client.put(
        f'/api/admin/products/{kitchen_product_id}',
        headers=headers,
        json={'category': 'Combos & Snacks', 'category_id': combos_id},
    )
    assert reassigned.status_code == 200
    assert reassigned.get_json()['product']['category_id'] == combos_id
    assert all(
        item['id'] != kitchen_product_id
        for item in client.get(f'/api/products?category_id={kitchen_id}').get_json()['products']
    )
    assert any(
        item['id'] == kitchen_product_id
        for item in client.get(f'/api/products?category_id={combos_id}').get_json()['products']
    )

    with app.app_context():
        existing_product_count = Product.query.count()
    invalid_category = client.post('/api/admin/products', headers=headers, data={
        'name': 'Invalid category must not persist',
        'category': 'Cooked Fish & Kraft Kitchen',
        'category_id': '999999',
        'selling_price': '100',
        'unit': 'pcs',
        'image': (io.BytesIO(b'test image bytes'), 'invalid-category.png'),
    }, content_type='multipart/form-data')
    assert invalid_category.status_code == 400
    with app.app_context():
        assert Product.query.count() == existing_product_count

    invalid_image = client.post(
        '/api/admin/uploads',
        headers=headers,
        data={'file': (io.BytesIO(b'not an image'), 'fake.png')},
        content_type='multipart/form-data',
    )
    assert invalid_image.status_code == 400


def test_admin_blog_draft_publish_edit_and_unpublish_workflow():
    app = create_app()
    client = app.test_client()

    os.environ['ADMIN_PROVISION_TOKEN'] = 'test-provision-secret'
    client.post('/api/auth/provision-admin', headers={'X-Admin-Provision-Token': 'test-provision-secret'}, json={
        'email': 'ian@gmail.com',
        'password': 'ChangeMe123!',
    })
    login = client.post('/api/auth/login', json={
        'email': 'ian@gmail.com',
        'password': 'ChangeMe123!',
    })
    headers = {'Authorization': f"Bearer {login.get_json()['token']}"}

    draft = client.post('/api/admin/blog', headers=headers, json={'title': 'Workflow Journal'})
    assert draft.status_code == 201
    article = draft.get_json()['article']
    article_url = f"/api/admin/blog/{article['id']}"

    rejected_publish = client.put(article_url, headers=headers, json={'status': 'published'})
    assert rejected_publish.status_code == 400
    published = client.put(article_url, headers=headers, json={'content': 'A complete journal entry.', 'status': 'published'})
    assert published.status_code == 200
    slug = published.get_json()['article']['slug']
    assert client.get(f'/api/blog/{slug}').status_code == 200

    unpublished = client.put(article_url, headers=headers, json={'status': 'draft'})
    assert unpublished.status_code == 200
    assert client.get(f'/api/blog/{slug}').status_code == 404


def test_order_tracking_returns_sanitized_order_and_generated_tracking_number():
    app = create_app()
    client = app.test_client()
    destination = next(
        destination for destination in client.get('/api/delivery/destinations').get_json()['destinations']
        if destination['name'] == 'Langata Apartments'
    )
    created = create_order(client, {
        'idempotency_key': 'frontend-tracking-test',
        'items': [{'product_id': 1, 'quantity': 1, 'price': 650}],
        'destination_id': destination['id'],
        'customer': {'name': 'Private Customer', 'phone': '+254700000001', 'email': 'private@example.com'},
    })
    assert created.status_code == 201
    order = created.get_json()['order']
    tracking_number = order['tracking_number']
    assert tracking_number.startswith('PAZ-')

    tracked = client.get(f'/api/orders/tracking/{tracking_number}')
    assert tracked.status_code == 200
    payload = tracked.get_json()['order']
    assert payload['tracking_number'] == tracking_number
    assert 'customer_name' not in payload
    assert 'customer_phone' not in payload
    assert payload['items']


def test_blog_public_list_and_admin_authorization():
    app = create_app()
    client = app.test_client()

    public = client.get('/api/blog')
    assert public.status_code == 200
    assert 'articles' in public.get_json()

    unauthorized = client.post('/api/admin/blog', json={
        'title': 'Unauthorized article',
        'content': '<p>Should not be created</p>',
    })
    assert unauthorized.status_code == 401

    upload = client.post('/api/admin/blog/upload')
    assert upload.status_code == 401


def test_admin_can_create_edit_publish_and_delete_blog_article():
    app = create_app()
    client = app.test_client()
    os.environ['ADMIN_PROVISION_TOKEN'] = 'test-blog-provision'
    provision = client.post(
        '/api/auth/provision-admin',
        headers={'X-Admin-Provision-Token': 'test-blog-provision'},
        json={'email': 'ian@gmail.com', 'password': 'ChangeMe123!', 'full_name': 'Pazuri Administrator'},
    )
    assert provision.status_code in (201, 200)
    login = client.post('/api/auth/login', json={'email': 'ian@gmail.com', 'password': 'ChangeMe123!'})
    assert login.status_code == 200
    token = login.get_json()['token']
    headers = {'Authorization': f'Bearer {token}', 'Content-Type': 'application/json'}

    created = client.post('/api/admin/blog', headers=headers, json={
        'title': 'Benefits of Tilapia',
        'slug': 'benefits-of-tilapia',
        'short_description': 'A fresh seafood education article.',
        'content': '<h2>Nutrients</h2><p>Tilapia provides protein.</p>',
        'category': 'Fish Benefits',
        'status': 'draft',
    })
    assert created.status_code == 201
    article_id = created.get_json()['article']['id']

    edited = client.put(f'/api/admin/blog/{article_id}', headers=headers, json={
        'status': 'published',
        'title': 'Health Benefits of Tilapia',
    })
    assert edited.status_code == 200

    public_article = client.get('/api/blog/benefits-of-tilapia')
    assert public_article.status_code == 200

    deleted = client.delete(f'/api/admin/blog/{article_id}', headers=headers)
    assert deleted.status_code == 200
    assert client.get('/api/blog/benefits-of-tilapia').status_code == 404
    with app.app_context():
        assert db.session.get(BlogArticle, article_id) is None


def test_existing_loyalty_number_logs_in_through_register_endpoint():
    app = create_app()
    client = app.test_client()
    with app.app_context():
        customer = Customer(full_name='Existing Customer', phone='254712345678', pin_hash=None)
        db.session.add(customer)
        db.session.flush()
        from werkzeug.security import generate_password_hash
        customer.pin_hash = generate_password_hash('1234')
        db.session.commit()

    response = client.post('/api/customer/register', json={
        'full_name': 'Existing Customer',
        'phone': '0712345678',
        'pin': '1234',
        'confirm_pin': '1234',
    })
    assert response.status_code == 200
    assert response.get_json()['existing'] is True
    assert response.get_json()['token']


def test_loyalty_rules_use_floor_per_ksh100_and_ten_ksh_per_point():
    app = create_app()
    client = app.test_client()
    with app.app_context():
        settings = LoyaltySettings.query.first()
        if settings is None:
            settings = LoyaltySettings()
            db.session.add(settings)
            db.session.flush()
        settings.points_per_kes = 0.01
        settings.point_value_kes = 10.0
        db.session.commit()

    from app.routes.wallet import calculate_loyalty_points
    with app.app_context():
        assert calculate_loyalty_points(250) == 2
        assert calculate_loyalty_points(100) == 1
        assert calculate_loyalty_points(500) == 5


def test_weight_variations_are_persisted_and_validated(monkeypatch):
    app = create_app()
    client = app.test_client()
    headers = _authorized_admin_headers(client, monkeypatch)
    with app.app_context():
        product = Product.query.filter_by(unit='kg').first()
        if product is None:
            category = Category.query.filter_by(name='Raw Fish Butchery').first()
            product = Product(
                name='Weight test tilapia',
                description='Weight test',
                category='Raw Fish Butchery',
                category_id=category.id if category else None,
                selling_price=500,
                unit='kg',
                stock_quantity=20,
                is_available=True,
            )
            db.session.add(product)
            db.session.commit()
            product_id = product.id
        else:
            product_id = product.id

    response = client.put(
        f'/api/admin/products/{product_id}',
        headers=headers,
        json={
            'unit': 'kg',
            'variations': [
                {'name': '200g', 'selling_price': 150, 'stock_quantity': 8, 'is_active': True, 'is_default': True},
                {'name': '300g', 'selling_price': 220, 'stock_quantity': 7, 'is_active': True, 'is_default': False},
                {'name': '400g', 'selling_price': 290, 'stock_quantity': 6, 'is_active': True, 'is_default': False},
                {'name': '500g', 'selling_price': 350, 'stock_quantity': 5, 'is_active': True, 'is_default': False},
                {'name': '700g', 'selling_price': 480, 'stock_quantity': 4, 'is_active': True, 'is_default': False},
                {'name': '1kg', 'selling_price': 680, 'stock_quantity': 3, 'is_active': True, 'is_default': False},
                {'name': '1.1kg', 'selling_price': 740, 'stock_quantity': 2, 'is_active': True, 'is_default': False},
                {'name': '1.2kg', 'selling_price': 810, 'stock_quantity': 1, 'is_active': True, 'is_default': False},
            ],
        },
    )
    assert response.status_code == 200
    assert [item['name'] for item in response.get_json()['product']['variations']] == [
        '200g', '300g', '400g', '500g', '700g', '1kg', '1.1kg', '1.2kg',
    ]
    assert response.get_json()['product']['variations'][0]['is_default'] is True

    invalid_weight = client.put(
        f'/api/admin/products/{product_id}',
        headers=headers,
        json={'variations': [
            {'name': '100g', 'selling_price': 100, 'stock_quantity': 8, 'is_active': True, 'is_default': True},
        ]},
    )
    assert invalid_weight.status_code == 400
    assert '200g' in invalid_weight.get_json()['error']

    duplicate = client.put(
        f'/api/admin/products/{product_id}',
        headers=headers,
        json={'variations': [
            {'name': '500g', 'selling_price': 250, 'stock_quantity': 8, 'is_active': True, 'is_default': True},
            {'name': '500g', 'selling_price': 500, 'stock_quantity': 5, 'is_active': True, 'is_default': False},
        ]},
    )
    assert duplicate.status_code == 400
    assert 'unique' in duplicate.get_json()['error'].lower()


def test_product_variation_is_saved_in_order_items():
    app = create_app()
    client = app.test_client()
    with app.app_context():
        product = Product.query.filter_by(name='Fresh Whole Tilapia').first()
        if product is None:
            product = Product(
                sku='VAR-TEST',
                name='Fresh Whole Tilapia',
                description='Test fish',
                category='Fish Butchery',
                selling_price=650,
                stock_quantity=20,
            )
            db.session.add(product)
            db.session.flush()
        variation = ProductVariation(
            product_id=product.id,
            name='1 kg',
            size_label='1 kg',
            selling_price=700,
            stock_quantity=10,
            is_active=True,
        )
        db.session.add(variation)
        db.session.commit()
        variation_id = variation.id
        product_id = product.id
    destination = next(
        destination for destination in client.get('/api/delivery/destinations').get_json()['destinations']
        if destination['name'] == 'Langata Apartments'
    )

    response = create_order(client, {
        'items': [{'product_id': product_id, 'variation_id': variation_id, 'quantity': 2}],
        'destination_id': destination['id'],
        'customer': {'name': 'Variation Customer', 'phone': '0712345678', 'email': 'variation@example.com'},
    })
    assert response.status_code == 201
    order = response.get_json()['order']
    assert order['items'][0]['variation_id'] == variation_id
    assert order['items'][0]['variation_name'] == '1 kg'


def _authorized_admin_headers(client, monkeypatch):
    monkeypatch.setenv('ADMIN_PROVISION_TOKEN', 'business-reset-test-provision')
    provision = client.post(
        '/api/auth/provision-admin',
        headers={'X-Admin-Provision-Token': 'business-reset-test-provision'},
        json={
            'email': 'ian@gmail.com',
            'password': 'ChangeMe123!',
            'full_name': 'Test Administrator',
        },
    )
    assert provision.status_code == 201
    login = client.post('/api/auth/login', json={
        'email': 'ian@gmail.com',
        'password': 'ChangeMe123!',
    })
    assert login.status_code == 200
    return {'Authorization': f"Bearer {login.get_json()['token']}"}


def test_admin_hero_deletes_can_run_repeatedly_within_a_minute(monkeypatch):
    app = create_app()
    client = app.test_client()
    headers = _authorized_admin_headers(client, monkeypatch)

    with app.app_context():
        slides = [
            HeroContent(
                title=f'Delete rate-limit regression {index}',
                image_url=f'https://example.com/hero-{index}.jpg',
            )
            for index in range(6)
        ]
        db.session.add_all(slides)
        db.session.commit()
        slide_ids = [slide.id for slide in slides]

    for slide_id in slide_ids:
        deleted = client.delete(f'/api/admin/content/hero?id={slide_id}', headers=headers)
        assert deleted.status_code == 200
        assert deleted.get_json() == {'deleted': True, 'id': slide_id}

        refreshed = client.get('/api/admin/content/hero', headers=headers)
        assert refreshed.status_code == 200
        assert all(slide['id'] != slide_id for slide in refreshed.get_json()['slides'])
        with app.app_context():
            assert db.session.get(HeroContent, slide_id) is None


def test_admin_category_delete_reassigns_products_from_json_body(monkeypatch):
    app = create_app()
    client = app.test_client()
    headers = _authorized_admin_headers(client, monkeypatch)

    with app.app_context():
        source = Category(name='Delete source category', slug='delete-source-category')
        target = Category(name='Delete target category', slug='delete-target-category')
        db.session.add_all([source, target])
        db.session.flush()
        product = Product(
            name='Reassigned category product',
            description='',
            category=source.name,
            category_id=source.id,
            selling_price=100,
        )
        db.session.add(product)
        db.session.commit()
        source_id = source.id
        target_id = target.id
        product_id = product.id

    requires_reassignment = client.delete(
        f'/api/admin/categories/{source_id}',
        headers=headers,
    )
    assert requires_reassignment.status_code == 409
    assert requires_reassignment.get_json()['requires_reassignment'] is True

    deleted = client.delete(
        f'/api/admin/categories/{source_id}',
        headers=headers,
        json={'reassign_to': target_id},
    )
    assert deleted.status_code == 200
    assert deleted.get_json() == {'deleted': True, 'id': source_id}

    with app.app_context():
        assert db.session.get(Category, source_id) is None
        reassigned = db.session.get(Product, product_id)
        assert reassigned.category_id == target_id
        assert reassigned.category == 'Delete target category'


def test_category_crud_preserves_product_data_and_deleted_categories_stay_deleted(monkeypatch, tmp_path):
    database_path = tmp_path / 'category-crud.sqlite'
    monkeypatch.setattr(Config, 'SQLALCHEMY_DATABASE_URI', f'sqlite:///{database_path}')
    monkeypatch.setenv('PAZURI_AUTO_SEED_CATALOG', 'false')
    app = create_app()
    client = app.test_client()
    headers = _authorized_admin_headers(client, monkeypatch)

    existing_categories = client.get('/api/admin/categories', headers=headers)
    assert existing_categories.status_code == 200
    category = next(
        item for item in existing_categories.get_json()['categories']
        if item['name'] == 'Raw Fish Butchery'
    )
    category_id = category['id']

    with app.app_context():
        db.session.get(Category, category_id).name = 'Fish Butchery'
        db.session.commit()

    duplicate = client.post('/api/admin/categories', headers=headers, json={
        'name': 'Fish Butchery',
        'description': 'Fresh fish selection',
        'image_url': 'https://res.cloudinary.com/pazuri-test/image/upload/raw-fish.jpg',
        'display_order': 1,
    })
    assert duplicate.status_code == 400

    with app.app_context():
        product = Product(
            sku=f'CATEGORY-CRUD-{uuid4().hex[:8].upper()}',
            name='Category CRUD product',
            description='Keep this product record intact.',
            category='Fish Butchery',
            category_id=category_id,
            selling_price=750,
            stock_quantity=8,
            image_url='https://res.cloudinary.com/pazuri-test/image/upload/product.jpg',
        )
        db.session.add(product)
        db.session.commit()
        product_id = product.id
        existing_category = db.session.get(Category, category_id)
        original_category_description = existing_category.description
        original_category_image_url = existing_category.image_url

    invalid_image_update = client.put(
        f'/api/admin/categories/{category_id}',
        headers=headers,
        json={
            'description': 'This update must not be partially applied.',
            'image_url': '/tmp/category-preview.png',
        },
    )
    assert invalid_image_update.status_code == 400
    with app.app_context():
        unchanged_category = db.session.get(Category, category_id)
        assert unchanged_category.description == original_category_description
        assert unchanged_category.image_url == original_category_image_url

    updated = client.put(f'/api/admin/categories/{category_id}', headers=headers, json={
        'name': 'Raw Fish Butchery',
        'description': 'Updated raw fish category',
        'image_url': 'https://res.cloudinary.com/pazuri-test/image/upload/cooked-fish.jpg',
        'display_order': 2,
    })
    assert updated.status_code == 200
    assert updated.get_json()['category']['id'] == category_id
    assert updated.get_json()['category']['slug'] == 'raw-fish-butchery'
    with app.app_context():
        saved_product = db.session.get(Product, product_id)
        assert saved_product.category_id == category_id
        assert saved_product.category == 'Raw Fish Butchery'
        assert saved_product.description == 'Keep this product record intact.'
        assert saved_product.selling_price == 750
        assert saved_product.stock_quantity == 8
        assert saved_product.image_url.endswith('/product.jpg')
    updated_homepage = client.get('/api/categories/homepage').get_json()['categories']
    updated_public_category = next(item for item in updated_homepage if item['id'] == category_id)
    assert updated_public_category['name'] == 'Raw Fish Butchery'
    assert updated_public_category['image_url'].endswith('/cooked-fish.jpg')

    created_category = client.post('/api/admin/categories', headers=headers, json={
        'name': 'Seasonal Catch',
        'description': 'Seasonal offerings',
        'image_url': 'https://res.cloudinary.com/pazuri-test/image/upload/seasonal-catch.jpg',
        'display_order': 7,
    })
    assert created_category.status_code == 201
    seasonal = created_category.get_json()['category']
    assert seasonal['name'] == 'Seasonal Catch'
    assert seasonal['id'] > 0
    duplicate_created_category = client.post('/api/admin/categories', headers=headers, json={
        'name': '  Seasonal   Catch ',
        'description': 'Duplicate should not be created',
        'image_url': 'https://res.cloudinary.com/pazuri-test/image/upload/seasonal-catch.jpg',
        'display_order': 8,
    })
    assert duplicate_created_category.status_code == 400
    assert any(item['id'] == seasonal['id'] for item in client.get('/api/categories/homepage').get_json()['categories'])

    target_id = next(
        item['id'] for item in existing_categories.get_json()['categories']
        if item['name'] == 'Others'
    )
    rejected_delete = client.delete(f'/api/admin/categories/{category_id}', headers=headers)
    assert rejected_delete.status_code == 409
    deleted = client.delete(
        f'/api/admin/categories/{category_id}',
        headers=headers,
        json={'reassign_to': target_id},
    )
    assert deleted.status_code == 200
    with app.app_context():
        assert db.session.get(Category, category_id) is None
        reassigned = db.session.get(Product, product_id)
        assert reassigned.category_id == target_id
        assert reassigned.category == 'Others'
        assert reassigned.description == 'Keep this product record intact.'
        assert reassigned.selling_price == 750
        assert reassigned.stock_quantity == 8
        assert reassigned.image_url.endswith('/product.jpg')

    restarted_client = create_app().test_client()
    assert all(
        item['name'] != 'Raw Fish Butchery'
        for item in restarted_client.get('/api/categories').get_json()['categories']
    )


def test_legacy_category_name_migration_preserves_existing_ids_and_products(monkeypatch, tmp_path):
    database_path = tmp_path / 'category-name-migration.sqlite'
    monkeypatch.setattr(Config, 'SQLALCHEMY_DATABASE_URI', f'sqlite:///{database_path}')
    monkeypatch.setenv('PAZURI_AUTO_SEED_CATALOG', 'false')
    app = create_app()
    with app.app_context():
        category = Category.query.filter_by(name='Raw Fish Butchery').first()
        assert category is not None
        category.name = 'Fish Butchery'
        category.image_url = 'category.jpg'
        product = Product(
            sku=f'CATEGORY-MIGRATION-{uuid4().hex[:8].upper()}',
            name='Migration preservation product',
            description='Existing description',
            category='Fish Butchery',
            category_id=category.id,
            selling_price=425,
            stock_quantity=6,
            image_url='product.jpg',
        )
        db.session.add(product)
        db.session.commit()
        category_id = category.id
        product_id = product.id

        migrate_category_display_names(db)

        migrated_category = db.session.get(Category, category_id)
        migrated_product = db.session.get(Product, product_id)
        assert migrated_category.name == 'Raw Fish Butchery'
        assert migrated_category.image_url == 'category.jpg'
        assert migrated_product.category_id == category_id
        assert migrated_product.category == 'Raw Fish Butchery'
        assert migrated_product.description == 'Existing description'
        assert migrated_product.selling_price == 425
        assert migrated_product.stock_quantity == 6
        assert migrated_product.image_url == 'product.jpg'


def test_legacy_category_migration_skips_ambiguous_category_ids(monkeypatch, tmp_path):
    database_path = tmp_path / 'ambiguous-category-migration.sqlite'
    monkeypatch.setattr(Config, 'SQLALCHEMY_DATABASE_URI', f'sqlite:///{database_path}')
    monkeypatch.setenv('PAZURI_AUTO_SEED_CATALOG', 'false')
    app = create_app()
    with app.app_context():
        existing_category = Category.query.filter_by(name='Raw Fish Butchery').first()
        assert existing_category is not None
        legacy_category = Category(
            name='Fish Butchery',
            slug='fish-butchery-legacy',
            image_url='legacy-category.jpg',
        )
        db.session.add(legacy_category)
        db.session.flush()
        product = Product(
            sku=f'CATEGORY-AMBIGUOUS-{uuid4().hex[:8].upper()}',
            name='Ambiguous category product',
            description='Keep the existing category relationship.',
            category='Fish Butchery',
            category_id=legacy_category.id,
            selling_price=325,
            stock_quantity=2,
            image_url='legacy-product.jpg',
        )
        db.session.add(product)
        db.session.commit()
        existing_category_id = existing_category.id
        legacy_category_id = legacy_category.id
        product_id = product.id

        migrate_category_display_names(db)

        assert db.session.get(Category, existing_category_id).name == 'Raw Fish Butchery'
        assert db.session.get(Category, legacy_category_id).name == 'Fish Butchery'
        preserved_product = db.session.get(Product, product_id)
        assert preserved_product.category_id == legacy_category_id
        assert preserved_product.category == 'Fish Butchery'


def test_category_name_startup_migration_requires_explicit_opt_in(monkeypatch, tmp_path):
    database_path = tmp_path / 'category-migration-opt-in.sqlite'
    monkeypatch.setattr(Config, 'SQLALCHEMY_DATABASE_URI', f'sqlite:///{database_path}')
    monkeypatch.setenv('PAZURI_AUTO_SEED_CATALOG', 'false')
    monkeypatch.delenv('PAZURI_MIGRATE_CATEGORY_DISPLAY_NAMES', raising=False)
    app = create_app()
    with app.app_context():
        category = Category.query.filter_by(name='Raw Fish Butchery').first()
        assert category is not None
        category.name = 'Fish Butchery'
        db.session.commit()
        category_id = category.id

    restarted_app = create_app()
    with restarted_app.app_context():
        assert db.session.get(Category, category_id).name == 'Fish Butchery'

    monkeypatch.setenv('PAZURI_MIGRATE_CATEGORY_DISPLAY_NAMES', 'true')
    migrated_app = create_app()
    with migrated_app.app_context():
        assert db.session.get(Category, category_id).name == 'Raw Fish Butchery'


def test_admin_offer_and_deal_deletes_return_success_only_after_commit(monkeypatch):
    app = create_app()
    client = app.test_client()
    headers = _authorized_admin_headers(client, monkeypatch)

    with app.app_context():
        offer = Offer(title='Delete test offer', description='A test offer.')
        deal = Deal(title='Delete test deal', product_ids='[]')
        db.session.add_all([offer, deal])
        db.session.commit()
        offer_id = offer.id
        deal_id = deal.id

    for path, record_id in (
        (f'/api/admin/offers/{offer_id}', offer_id),
        (f'/api/admin/deals/{deal_id}', deal_id),
    ):
        response = client.delete(path, headers=headers)
        assert response.status_code == 200
        assert response.get_json() == {'deleted': True, 'id': record_id}

    with app.app_context():
        assert db.session.get(Offer, offer_id) is None
        assert db.session.get(Deal, deal_id) is None


def test_product_delete_remains_successful_when_post_commit_media_cleanup_fails(monkeypatch):
    app = create_app()
    client = app.test_client()
    headers = _authorized_admin_headers(client, monkeypatch)

    def fail_cleanup(_job_ids):
        raise RuntimeError('simulated cleanup queue outage')

    monkeypatch.setattr(business_reset, 'process_media_cleanup_jobs', fail_cleanup)
    with app.app_context():
        product = Product(
            name='Post-commit cleanup failure product',
            description='',
            category='Raw Fish Butchery',
            selling_price=250,
            image_url='https://res.cloudinary.com/test/image/upload/v123/pazuri-products/post-commit-failure.jpg',
        )
        db.session.add(product)
        db.session.commit()
        product_id = product.id

    response = client.post(
        '/api/admin/products/bulk-delete',
        headers=headers,
        json={'product_ids': [product_id], 'confirmation': 'DELETE PRODUCTS PERMANENTLY'},
    )
    assert response.status_code == 200
    assert response.get_json()['deleted_ids'] == [product_id]
    assert response.get_json()['media_cleanup'] == {'queued': 1, 'completed': 0, 'pending': 1}
    with app.app_context():
        assert db.session.get(Product, product_id) is None
        cleanup_job = ProductMediaCleanupJob.query.filter_by(
            public_id='pazuri-products/post-commit-failure',
        ).one()
        assert cleanup_job.status == 'pending'


def test_bulk_delete_counts_and_ids_persist_across_batches_and_reauthentication(monkeypatch):
    app = create_app()
    client = app.test_client()
    headers = _authorized_admin_headers(client, monkeypatch)

    with app.app_context():
        selected_products = [
            Product(
                name=f'Bulk stability selected {index}',
                description='Isolated bulk deletion regression record.',
                category='Bulk Stability Test',
                selling_price=100 + index,
            )
            for index in range(41)
        ]
        untouched_product = Product(
            name='Bulk stability untouched product',
            description='Must remain in the database.',
            category='Bulk Stability Test',
            selling_price=200,
        )
        db.session.add_all([*selected_products, untouched_product])
        db.session.commit()
        selected_ids = [product.id for product in selected_products]
        untouched_id = untouched_product.id

    processed_ids = set()
    for batch_size in (2, 3, 5, 10, 21):
        remaining_ids = [product_id for product_id in selected_ids if product_id not in processed_ids]
        batch = remaining_ids[:batch_size]
        assert len(batch) == batch_size
        assert len(set(batch)) == batch_size

        response = client.post(
            '/api/admin/products/bulk-delete',
            headers=headers,
            json={
                'product_ids': batch,
                'confirmation': 'DELETE PRODUCTS PERMANENTLY',
            },
        )
        assert response.status_code == 200
        result = response.get_json()
        assert result['deleted_count'] == batch_size
        assert sorted(result['deleted_ids']) == sorted(batch)
        assert len(result['deleted_ids']) == len(set(result['deleted_ids']))
        assert result['failed'] == []
        assert result['skipped_ids'] == []
        processed_ids.update(result['deleted_ids'])

        refreshed = client.get('/api/admin/products', headers=headers)
        assert refreshed.status_code == 200
        refreshed_ids = {product['id'] for product in refreshed.get_json()['products']}
        assert processed_ids.isdisjoint(refreshed_ids)
        assert untouched_id in refreshed_ids

    assert processed_ids == set(selected_ids)
    logout = client.post('/api/auth/logout', headers=headers)
    assert logout.status_code == 200
    login = client.post('/api/auth/login', json={
        'email': 'ian@gmail.com',
        'password': 'ChangeMe123!',
    })
    assert login.status_code == 200
    new_headers = {'Authorization': f"Bearer {login.get_json()['token']}"}
    after_login = client.get('/api/admin/products', headers=new_headers)
    assert after_login.status_code == 200
    persisted_ids = {product['id'] for product in after_login.get_json()['products']}
    assert processed_ids.isdisjoint(persisted_ids)
    assert untouched_id in persisted_ids

    with app.app_context():
        assert all(db.session.get(Product, product_id) is None for product_id in selected_ids)
        assert db.session.get(Product, untouched_id) is not None


def test_deleted_catalog_content_is_not_reseeded_after_application_restart(monkeypatch, tmp_path):
    database_path = tmp_path / 'deletion-persistence.sqlite'
    monkeypatch.setattr(Config, 'SQLALCHEMY_DATABASE_URI', f'sqlite:///{database_path}')
    monkeypatch.setenv('PAZURI_AUTO_SEED_CATALOG', 'true')

    app = create_app()
    client = app.test_client()
    headers = _authorized_admin_headers(client, monkeypatch)

    products = client.get('/api/admin/products', headers=headers)
    offers = client.get('/api/admin/offers', headers=headers)
    categories = client.get('/api/admin/categories', headers=headers)
    assert products.status_code == offers.status_code == categories.status_code == 200
    product_ids = [product['id'] for product in products.get_json()['products']]
    offer_ids = [offer['id'] for offer in offers.get_json()['offers']]
    category_ids = [category['id'] for category in categories.get_json()['categories']]
    assert product_ids and offer_ids and category_ids

    # No hardcoded hero slides are seeded; add hero content through the admin CMS.
    hero_uploaded = []
    for index in range(3):
        created = client.post('/api/admin/content/hero', headers=headers, json={
            'title': f'Persistence Hero Slide {index + 1}',
            'subtitle': 'Fresh from Lake Victoria',
            'image_url': f'https://res.cloudinary.com/pazuri-test/image/upload/v1/persistence-hero-{index}.jpg',
            'sort_order': index,
            'is_published': True,
        })
        assert created.status_code == 201, created.get_json()
        hero_uploaded.append(created.get_json()['slide']['id'])
    assert client.get('/api/admin/content/hero', headers=headers).get_json()['slides']

    clear_products = client.post(
        '/api/admin/products/clear-all',
        headers=headers,
        json={'confirmation': 'CLEAR ALL PRODUCTS'},
    )
    assert clear_products.status_code == 200
    assert clear_products.get_json()['deleted_count'] == len(product_ids)
    for hero_id in hero_uploaded:
        deleted = client.delete(
            f'/api/admin/content/hero?id={hero_id}',
            headers=headers,
        )
        assert deleted.status_code == 200
        payload = deleted.get_json()
        assert payload.get('deleted') is True
        assert payload.get('id') == hero_id
    for offer_id in offer_ids:
        deleted = client.delete(f'/api/admin/offers/{offer_id}', headers=headers)
        assert deleted.status_code == 200
        assert deleted.get_json() == {'deleted': True, 'id': offer_id}
    clear_categories = client.post(
        '/api/admin/categories/clear-all',
        headers=headers,
        json={'confirmation': 'CLEAR ALL CATEGORIES'},
    )
    assert clear_categories.status_code == 200
    assert clear_categories.get_json()['deleted_count'] == len(category_ids)

    assert client.post('/api/auth/logout', headers=headers).status_code == 200
    restarted_app = create_app()
    restarted_client = restarted_app.test_client()
    login = restarted_client.post('/api/auth/login', json={
        'email': 'ian@gmail.com',
        'password': 'ChangeMe123!',
    })
    assert login.status_code == 200
    restarted_headers = {'Authorization': f"Bearer {login.get_json()['token']}"}

    assert restarted_client.get('/api/admin/products', headers=restarted_headers).get_json()['products'] == []
    assert restarted_client.get('/api/admin/content/hero', headers=restarted_headers).get_json()['slides'] == []
    assert restarted_client.get('/api/admin/offers', headers=restarted_headers).get_json()['offers'] == []
    assert restarted_client.get('/api/admin/categories', headers=restarted_headers).get_json()['categories'] == []
    with restarted_app.app_context():
        assert Product.query.count() == 0
        assert HeroContent.query.count() == 0
        assert Offer.query.count() == 0
        assert Category.query.count() == 0


def test_http_exception_status_is_preserved_as_json():
    app = create_app()
    client = app.test_client()

    @app.get('/api/test-rate-limit-error')
    def trigger_rate_limit_error():
        abort(429, description='Request limit exceeded')

    response = client.get('/api/test-rate-limit-error')

    assert response.status_code == 429
    assert response.get_json() == {'error': 'Request limit exceeded'}


def test_individual_product_delete_requires_auth_and_returns_json(monkeypatch):
    app = create_app()
    client = app.test_client()

    with app.app_context():
        product = Product(
            name='Disposable Individual Delete Product',
            description='Disposable product deletion test.',
            category='Raw Fish Butchery',
            selling_price=250,
            stock_quantity=4,
        )
        db.session.add(product)
        db.session.flush()
        movement = StockMovement(
            product_id=product.id,
            product_sku=product.sku,
            product_name=product.name,
            movement_type='adjustment',
            quantity_before=3,
            quantity_changed=1,
            quantity_after=4,
        )
        db.session.add(movement)
        db.session.commit()
        product_id = product.id
        movement_id = movement.id

    unauthorized = client.delete(f'/api/admin/products/{product_id}')
    assert unauthorized.status_code == 401
    assert unauthorized.get_json()['error'] == 'Unauthorized'

    headers = _authorized_admin_headers(client, monkeypatch)
    nonexistent = client.delete('/api/admin/products/2147483647', headers=headers)
    assert nonexistent.status_code == 404
    assert nonexistent.get_json()['error'] == 'Product not found.'

    deleted = client.delete(f'/api/admin/products/{product_id}', headers=headers)
    assert deleted.status_code == 200
    assert deleted.get_json()['deleted'] is True
    assert deleted.get_json()['id'] == product_id

    with app.app_context():
        assert db.session.get(Product, product_id) is None
        saved_movement = db.session.get(StockMovement, movement_id)
        assert saved_movement is not None
        assert saved_movement.product_id is None
        assert saved_movement.product_sku.startswith('PF-')
        assert saved_movement.product_name == 'Disposable Individual Delete Product'

    deleted_again = client.delete(f'/api/admin/products/{product_id}', headers=headers)
    assert deleted_again.status_code == 404
    assert deleted_again.get_json()['error'] == 'Product not found.'


def test_individual_product_delete_does_not_report_success_if_a_race_removed_it(monkeypatch):
    app = create_app()
    client = app.test_client()
    headers = _authorized_admin_headers(client, monkeypatch)

    with app.app_context():
        product = Product(
            name='Concurrent delete regression product',
            description='Isolated race regression record.',
            category='Raw Fish Butchery',
            selling_price=250,
        )
        db.session.add(product)
        db.session.commit()
        product_id = product.id

    def product_was_deleted_by_another_admin(_product_ids, _confirmation):
        with app.app_context():
            raced_product = db.session.get(Product, product_id)
            db.session.delete(raced_product)
            db.session.commit()
        return {
            'deleted_count': 0,
            'deleted_ids': [],
            'skipped_ids': [product_id],
            'failed': [{'id': product_id, 'reason': 'Product does not exist.'}],
            'media_cleanup': {'queued': 0, 'completed': 0, 'pending': 0},
        }, 200

    monkeypatch.setattr(product_routes, 'bulk_delete_products', product_was_deleted_by_another_admin)
    response = client.delete(f'/api/admin/products/{product_id}', headers=headers)

    assert response.status_code == 404
    assert response.get_json() == {
        'deleted': False,
        'id': product_id,
        'error': 'Product was not deleted; it may already have been removed.',
    }
    with app.app_context():
        assert db.session.get(Product, product_id) is None


def test_admin_bulk_delete_preserves_history_and_shared_product_media(monkeypatch):
    app = create_app()
    client = app.test_client()
    headers = _authorized_admin_headers(client, monkeypatch)
    for key in ('CLOUDINARY_CLOUD_NAME', 'CLOUDINARY_API_KEY', 'CLOUDINARY_API_SECRET'):
        monkeypatch.delenv(key, raising=False)

    with app.app_context():
        unique_product = Product(
            name='Bulk Delete Unique Image',
            description='Product used in the deletion test.',
            category='Raw Fish Butchery',
            selling_price=600,
            stock_quantity=8,
            image_url='https://res.cloudinary.com/test/image/upload/v123/pazuri-products/unique.jpg',
        )
        shared_product = Product(
            name='Bulk Delete Shared Image',
            description='Product sharing its image.',
            category='Raw Fish Butchery',
            selling_price=400,
            stock_quantity=5,
            image_url='https://res.cloudinary.com/test/image/upload/v123/pazuri-products/shared.jpg',
        )
        remaining_product = Product(
            name='Bulk Delete Remaining Image Owner',
            description='Keeps the shared image in use.',
            category='Raw Fish Butchery',
            selling_price=300,
            stock_quantity=3,
            image_url='https://res.cloudinary.com/test/image/upload/v123/pazuri-products/shared.jpg',
        )
        db.session.add_all([unique_product, shared_product, remaining_product])
        db.session.flush()
        variation = ProductVariation(
            product_id=unique_product.id,
            name='Half kg',
            size_label='Half kg',
            selling_price=300,
            stock_quantity=2,
        )
        order = Order(order_number='BULK-DELETE-TEST-ORDER')
        sale = Sale(receipt_number='BULK-DELETE-TEST-SALE')
        db.session.add_all([variation, order, sale])
        db.session.flush()
        order_item = OrderItem(
            order_id=order.id,
            product_id=unique_product.id,
            product_name=unique_product.name,
            quantity=1,
            unit_price=600,
            total_price=600,
            variation_id=variation.id,
        )
        sale_item = SaleItem(
            sale_id=sale.id,
            product_id=unique_product.id,
            product_name=unique_product.name,
            quantity=1,
            unit_price=600,
            total_price=600,
        )
        movement = StockMovement(
            product_id=unique_product.id,
            movement_type='adjustment',
            quantity_before=9,
            quantity_changed=-1,
            quantity_after=8,
        )
        db.session.add_all([
            order_item,
            sale_item,
            movement,
            Offer(product_id=unique_product.id, title='Test offer', description='Test offer link'),
            Deal(title='Test deal', product_ids=json.dumps([unique_product.id, remaining_product.id])),
            BlogArticle(
                title='Test article',
                slug='bulk-delete-test-article',
                related_product_ids=json.dumps([unique_product.id, remaining_product.id]),
            ),
        ])
        db.session.flush()
        product_ids = [unique_product.id, shared_product.id]
        unique_sku = unique_product.sku
        unique_name = unique_product.name
        remaining_product_id = remaining_product.id
        order_item_id = order_item.id
        sale_item_id = sale_item.id
        movement_id = movement.id
        db.session.commit()

    assert client.post('/api/admin/products/bulk-delete', json={
        'product_ids': product_ids,
        'confirmation': 'DELETE PRODUCTS PERMANENTLY',
    }).status_code == 401
    wrong_confirmation = client.post('/api/admin/products/bulk-delete', headers=headers, json={
        'product_ids': product_ids,
        'confirmation': '',
    })
    assert wrong_confirmation.status_code == 400
    missing_confirmation = client.post('/api/admin/products/bulk-delete', headers=headers, json={
        'product_ids': product_ids,
    })
    assert missing_confirmation.status_code == 400
    rejected_ids = client.post('/api/admin/products/bulk-delete', headers=headers, json={
        'product_ids': [product_ids[0], 0],
        'confirmation': 'DELETE PRODUCTS PERMANENTLY',
    })
    assert rejected_ids.status_code == 400

    duplicate_ids = [product_ids[0], product_ids[0], product_ids[1]]
    response = client.post('/api/admin/products/bulk-delete', headers=headers, json={
        'product_ids': duplicate_ids,
        'confirmation': 'DELETE PRODUCTS PERMANENTLY',
    })
    assert response.status_code == 200
    assert response.get_json()['deleted_count'] == 2
    assert response.get_json()['media_cleanup'] == {'queued': 1, 'completed': 0, 'pending': 1}

    with app.app_context():
        assert Product.query.filter(Product.id.in_(product_ids)).count() == 0
        assert Product.query.get(remaining_product_id) is not None
        saved_order_item = db.session.get(OrderItem, order_item_id)
        assert saved_order_item.product_id is None
        assert saved_order_item.variation_id is None
        assert saved_order_item.variation_name == 'Half kg'
        assert db.session.get(SaleItem, sale_item_id).product_id is None
        saved_movement = db.session.get(StockMovement, movement_id)
        assert saved_movement is not None
        assert saved_movement.product_id is None
        assert saved_movement.product_sku == unique_sku
        assert saved_movement.product_name == unique_name
        assert Offer.query.filter_by(title='Test offer').first().product_id is None
        deal = Deal.query.filter_by(title='Test deal').first()
        assert json.loads(deal.product_ids) == [remaining_product_id]
        article = BlogArticle.query.filter_by(slug='bulk-delete-test-article').first()
        assert json.loads(article.related_product_ids) == [remaining_product_id]
        jobs = ProductMediaCleanupJob.query.all()
        assert len(jobs) == 1
        assert jobs[0].public_id == 'pazuri-products/unique'
        assert jobs[0].status == 'pending'


def test_admin_business_reset_requires_verified_backup_and_preserves_customer_ledgers(monkeypatch):
    app = create_app()
    client = app.test_client()
    headers = _authorized_admin_headers(client, monkeypatch)
    with app.app_context():
        customer = Customer(full_name='Reset Test Customer', phone='254700000019')
        db.session.add(customer)
        db.session.flush()
        loyalty_account = LoyaltyAccount(
            customer_id=customer.id,
            customer_name=customer.full_name,
            phone=customer.phone,
            available_points=23,
            total_earned=30,
            total_redeemed=7,
        )
        wallet_account = WalletAccount(
            customer_id=customer.id,
            balance=47.5,
            total_deposited=50,
            total_spent=2.5,
        )
        product = Product(
            name='Reset Inventory Test Product',
            description='Stock should be reset.',
            category='Combos',
            selling_price=900,
            stock_quantity=11,
        )
        db.session.add_all([loyalty_account, wallet_account, product])
        db.session.flush()
        loyalty_transaction = LoyaltyTransaction(
            account_id=loyalty_account.id,
            transaction_type='earned',
            points=30,
            balance_after=23,
            description='Preserved test ledger row',
        )
        wallet_transaction = WalletTransaction(
            account_id=wallet_account.id,
            transaction_type='deposit',
            amount=50,
            balance_after=47.5,
            description='Preserved test ledger row',
        )
        variation = ProductVariation(
            product_id=product.id,
            name='Large',
            size_label='Large',
            selling_price=900,
            stock_quantity=4,
        )
        order = Order(order_number='BUSINESS-RESET-TEST-ORDER')
        sale = Sale(receipt_number='BUSINESS-RESET-TEST-SALE')
        db.session.add_all([loyalty_transaction, wallet_transaction, variation, order, sale])
        db.session.flush()
        db.session.add_all([
            OrderItem(
                order_id=order.id,
                product_id=product.id,
                product_name=product.name,
                quantity=1,
                unit_price=900,
                total_price=900,
            ),
            OrderStatusUpdate(order_id=order.id, status='PENDING', note='Test status'),
            SaleItem(
                sale_id=sale.id,
                product_id=product.id,
                product_name=product.name,
                quantity=1,
                unit_price=900,
                total_price=900,
            ),
            StockMovement(
                product_id=product.id,
                movement_type='adjustment',
                quantity_before=10,
                quantity_changed=1,
                quantity_after=11,
            ),
            WhatsAppMessage(order_id=order.id, message_id='reset-linked-message'),
            WhatsAppMessage(order_id=None, message_id='reset-unlinked-message'),
            LoyaltyRedemption(
                account_id=loyalty_account.id,
                order_id=order.id,
                points_reserved=2,
                monetary_value=20,
                status='confirmed',
                expires_at=datetime.utcnow() + timedelta(days=1),
            ),
            RechargeRequest(customer_id=customer.id, amount=50, payment_reference='RESET-TEST-PAYMENT'),
        ])
        db.session.commit()
        product_id = product.id
        customer_id = customer.id
        loyalty_account_id = loyalty_account.id
        wallet_account_id = wallet_account.id

    prepared = client.post('/api/admin/business-reset/prepare', headers=headers, json={
        'request_id': 'business-reset-test-1',
        'inventory_reset': True,
    })
    assert prepared.status_code == 201
    run = prepared.get_json()['run']
    assert run['status'] == 'prepared'
    assert run['backup_sha256']
    assert run['confirmation_phrase'] == 'RESET BUSINESS DATA'
    assert run['row_counts']['wallet_transactions'] == 1

    download = client.get(f"/api/admin/business-reset/{run['id']}/backup", headers=headers)
    assert download.status_code == 200
    snapshot_rows = [
        json.loads(line)
        for line in gzip.decompress(download.data).decode('utf-8').splitlines()
    ]
    assert any(row.get('table') == 'orders' for row in snapshot_rows)
    assert any(row.get('table') == 'wallet_transactions' for row in snapshot_rows)

    rejected = client.post(f"/api/admin/business-reset/{run['id']}/execute", headers=headers, json={
        'confirmation': 'RESET',
    })
    assert rejected.status_code == 400
    with app.app_context():
        assert Order.query.filter_by(order_number='BUSINESS-RESET-TEST-ORDER').count() == 1

    executed = client.post(f"/api/admin/business-reset/{run['id']}/execute", headers=headers, json={
        'confirmation': 'RESET BUSINESS DATA',
    })
    assert executed.status_code == 200
    assert executed.get_json()['run']['status'] == 'completed'
    repeated = client.post(f"/api/admin/business-reset/{run['id']}/execute", headers=headers, json={
        'confirmation': 'RESET BUSINESS DATA',
    })
    assert repeated.status_code == 200
    assert repeated.get_json()['already_completed'] is True

    with app.app_context():
        assert Order.query.count() == 0
        assert OrderItem.query.count() == 0
        assert OrderStatusUpdate.query.count() == 0
        assert Sale.query.count() == 0
        assert SaleItem.query.count() == 0
        assert StockMovement.query.count() == 0
        assert WhatsAppMessage.query.filter_by(message_id='reset-linked-message').count() == 0
        assert WhatsAppMessage.query.filter_by(message_id='reset-unlinked-message').count() == 1
        redemption = LoyaltyRedemption.query.one()
        assert redemption.order_id is None
        assert LoyaltyAccount.query.get(loyalty_account_id).available_points == 23
        assert LoyaltyTransaction.query.count() == 1
        assert WalletAccount.query.get(wallet_account_id).balance == 47.5
        assert WalletTransaction.query.count() == 1
        assert RechargeRequest.query.count() == 1
        assert Customer.query.get(customer_id) is not None
        assert Product.query.get(product_id).stock_quantity == 0
        assert ProductVariation.query.filter_by(product_id=product_id).one().stock_quantity == 0
        assert BusinessResetRun.query.get(run['id']).status == 'completed'


def test_business_reset_rejects_stale_or_corrupt_backup_without_deleting_orders(monkeypatch):
    app = create_app()
    client = app.test_client()
    headers = _authorized_admin_headers(client, monkeypatch)
    with app.app_context():
        db.session.add(Order(order_number='BUSINESS-RESET-STALE-BASELINE'))
        db.session.commit()

    prepared = client.post('/api/admin/business-reset/prepare', headers=headers, json={
        'request_id': 'business-reset-stale-test',
        'inventory_reset': False,
    })
    assert prepared.status_code == 201
    run_id = prepared.get_json()['run']['id']
    with app.app_context():
        db.session.add(Order(order_number='BUSINESS-RESET-STALE-NEW'))
        db.session.commit()
    stale = client.post(f'/api/admin/business-reset/{run_id}/execute', headers=headers, json={
        'confirmation': 'RESET BUSINESS DATA',
    })
    assert stale.status_code == 409
    with app.app_context():
        assert Order.query.count() == 2
        assert BusinessResetRun.query.get(run_id).status == 'stale'

    corrupted = client.post('/api/admin/business-reset/prepare', headers=headers, json={
        'request_id': 'business-reset-corrupt-test',
        'inventory_reset': False,
    })
    assert corrupted.status_code == 201
    corrupt_run_id = corrupted.get_json()['run']['id']
    with app.app_context():
        chunk = BusinessResetBackupChunk.query.filter_by(run_id=corrupt_run_id).first()
        chunk.data = b'not a gzip backup'
        db.session.commit()
    rejected = client.post(
        f'/api/admin/business-reset/{corrupt_run_id}/execute',
        headers=headers,
        json={'confirmation': 'RESET BUSINESS DATA'},
    )
    assert rejected.status_code == 500
    with app.app_context():
        assert Order.query.count() == 2
        assert BusinessResetRun.query.get(corrupt_run_id).status == 'backup_failed'


def test_business_reset_preserves_inventory_when_option_is_off(monkeypatch):
    app = create_app()
    client = app.test_client()
    headers = _authorized_admin_headers(client, monkeypatch)
    with app.app_context():
        product = Product(
            name='Preserved Inventory Test Product',
            description='Stock remains unchanged when inventory reset is off.',
            category='Others',
            selling_price=250,
            stock_quantity=7,
        )
        db.session.add(product)
        db.session.flush()
        variation = ProductVariation(
            product_id=product.id,
            name='Pack',
            size_label='Pack',
            selling_price=250,
            stock_quantity=4,
        )
        db.session.add(variation)
        db.session.commit()
        product_id = product.id

    prepared = client.post('/api/admin/business-reset/prepare', headers=headers, json={
        'request_id': 'business-reset-inventory-preserved',
        'inventory_reset': False,
    })
    assert prepared.status_code == 201
    run_id = prepared.get_json()['run']['id']
    executed = client.post(f'/api/admin/business-reset/{run_id}/execute', headers=headers, json={
        'confirmation': 'RESET BUSINESS DATA',
    })
    assert executed.status_code == 200
    with app.app_context():
        assert Product.query.get(product_id).stock_quantity == 7
        assert ProductVariation.query.filter_by(product_id=product_id).one().stock_quantity == 4


def test_media_cleanup_rechecks_content_references_before_cloudinary_delete(monkeypatch):
    app = create_app()
    client = app.test_client()
    headers = _authorized_admin_headers(client, monkeypatch)
    monkeypatch.setenv('CLOUDINARY_CLOUD_NAME', 'test-cloud')
    monkeypatch.setenv('CLOUDINARY_API_KEY', 'test-key')
    monkeypatch.setenv('CLOUDINARY_API_SECRET', 'test-secret')
    cloudinary = ModuleType('cloudinary')
    cloudinary.__path__ = []
    cloudinary.config = Mock()
    uploader = ModuleType('cloudinary.uploader')
    uploader.destroy = Mock(return_value={'result': 'ok'})
    cloudinary.uploader = uploader
    monkeypatch.setitem(sys.modules, 'cloudinary', cloudinary)
    monkeypatch.setitem(sys.modules, 'cloudinary.uploader', uploader)

    with app.app_context():
        referenced_job = ProductMediaCleanupJob(public_id='pazuri-products/still-used')
        unreferenced_job = ProductMediaCleanupJob(public_id='pazuri-products/now-unused')
        db.session.add_all([
            referenced_job,
            unreferenced_job,
            AdminSetting(
                key='media-cleanup-test-reference',
                value='https://res.cloudinary.com/test/image/upload/v123/pazuri-products/still-used.jpg',
            ),
        ])
        db.session.commit()
        referenced_job_id = referenced_job.id
        unreferenced_job_id = unreferenced_job.id

    response = client.post('/api/admin/products/media-cleanup/retry', headers=headers, json={})
    assert response.status_code == 200
    assert response.get_json() == {'completed': 1, 'pending': 1}
    uploader.destroy.assert_called_once_with(
        'pazuri-products/now-unused',
        invalidate=True,
        resource_type='image',
    )
    with app.app_context():
        assert db.session.get(ProductMediaCleanupJob, referenced_job_id).status == 'pending'
        assert db.session.get(ProductMediaCleanupJob, referenced_job_id).last_error == 'Image is still referenced by product or site content.'
        assert db.session.get(ProductMediaCleanupJob, unreferenced_job_id).status == 'completed'


def test_business_hours_status_is_always_open_regardless_of_time_or_legacy_settings():
    config = {
        'schedule': DEFAULT_BUSINESS_HOURS,
        'ordering_enabled': False,
        'manual_status': 'CLOSED',
    }
    nairobi = ZoneInfo('Africa/Nairobi')

    for now in (
        datetime(2026, 12, 14, 5, 0, tzinfo=nairobi),
        datetime(2026, 12, 14, 23, 59, tzinfo=nairobi),
        datetime(2026, 12, 20, 3, 0, tzinfo=nairobi),
    ):
        status = business_hours_status(now, config)
        assert status['is_open'] is True
        assert status['can_order'] is True
        assert status['manual_status'] == 'OPEN'
        assert status['ordering_enabled'] is True
        assert status['next_open_at'] is None


def test_legacy_closed_settings_do_not_block_online_orders():
    app = create_app()
    client = app.test_client()
    with app.app_context():
        for key, value in (
            ('business_hours', json.dumps(DEFAULT_BUSINESS_HOURS)),
            ('ordering_enabled', 'false'),
            ('shop_status_override', 'CLOSED'),
        ):
            setting = AdminSetting.query.filter_by(key=key).first()
            if setting is None:
                setting = AdminSetting(key=key)
                db.session.add(setting)
            setting.value = value
        db.session.commit()

    response = create_order(client, {
        'items': [{'product_id': 1, 'quantity': 1}],
        'customer': {'name': 'Jane Doe', 'phone': '+254700000001'},
    })

    assert response.status_code == 201
    assert response.get_json()['order']['payment_status'] == 'PENDING'
    with app.app_context():
        assert Order.query.count() == 1


def test_admin_can_update_weekly_business_hours_and_manual_shop_status(monkeypatch):
    app = create_app()
    client = app.test_client()
    headers = _authorized_admin_headers(client, monkeypatch)
    schedule = {day: dict(hours) for day, hours in DEFAULT_BUSINESS_HOURS.items()}
    schedule['monday'] = {'open': '10:00', 'close': '18:00'}

    updated = client.put('/api/admin/settings', headers=headers, json={
        'business_hours': schedule,
        'ordering_enabled': False,
        'shop_status_override': 'CLOSED',
    })
    assert updated.status_code == 200
    assert updated.get_json()['settings']['shop_status_override'] == 'OPEN'
    assert updated.get_json()['settings']['ordering_enabled'] == 'true'
    response = client.get('/api/business-hours')
    status = response.get_json()['business_hours']
    assert response.headers['Cache-Control'].startswith('no-store')
    assert status['schedule'] == {}
    assert status['manual_status'] == 'OPEN'
    assert status['ordering_enabled'] is True
    assert status['is_open'] is True
    assert status['can_order'] is True
    public_settings_response = client.get('/api/settings')
    assert public_settings_response.headers['Cache-Control'].startswith('no-store')
    assert public_settings_response.get_json()['settings']['shop_status_override'] == 'OPEN'
    assert public_settings_response.get_json()['settings']['ordering_enabled'] == 'true'

    invalid = client.put('/api/admin/settings', headers=headers, json={
        'business_hours': {**schedule, 'monday': {'open': '20:00', 'close': '09:00'}},
    })
    assert invalid.status_code == 400
    assert 'Closing time' in invalid.get_json()['error']


def test_customer_order_history_is_authenticated_and_scoped_to_account():
    app = create_app()
    client = app.test_client()
    token = f'customer-orders-{uuid4()}'
    phone = '+254711111113'
    with app.app_context():
        db.session.add(Customer(
            full_name='Order History Customer',
            phone=phone,
            auth_token=token,
            is_active=True,
        ))
        db.session.add_all([
            Order(order_number='PF-ACCOUNT-1', customer_phone=phone, total=150, payment_status='PENDING'),
            Order(order_number='PF-OTHER-1', customer_phone='+254722222224', total=300, payment_status='PAID'),
        ])
        db.session.commit()

    unauthorized = client.get('/api/customer/orders')
    assert unauthorized.status_code == 401

    response = client.get('/api/customer/orders', headers={'Authorization': f'Bearer {token}'})
    assert response.status_code == 200
    orders = response.get_json()['orders']
    assert [order['order_number'] for order in orders] == ['PF-ACCOUNT-1']
    assert 'customer_phone' not in orders[0]


def test_notification_failure_does_not_fail_accepted_order(monkeypatch):
    app = create_app()
    client = app.test_client()
    with app.app_context():
        product = Product(
            sku=f'NOTICE-{uuid4().hex[:8].upper()}',
            name='Notification isolation test product',
            description='Test only',
            category='Fish Butchery',
            selling_price=50,
            stock_quantity=10,
            is_available=True,
        )
        db.session.add(product)
        db.session.commit()
        product_id = product.id
    def fail_notifications(_order):
        raise RuntimeError('provider unavailable')

    monkeypatch.setattr(order_routes, 'notify_order_created', fail_notifications)
    response = create_order(client, {
        'items': [{'product_id': product_id, 'quantity': 1}],
        'customer': {'name': 'Notification Test', 'phone': '0711111114'},
    })

    assert response.status_code == 201
    assert response.get_json()['order']['payment_status'] == 'PENDING'
    with app.app_context():
        assert Order.query.filter_by(customer_phone='254711111114').count() == 1


def test_order_notification_delivery_is_idempotent(monkeypatch):
    app = create_app()
    sent = []
    monkeypatch.setenv('ORDER_NOTIFICATION_EMAIL', 'orders@example.com')
    monkeypatch.setattr(order_notifications, '_send_email', lambda order, _payload: sent.append(order.order_number))
    with app.app_context():
        order = Order(
            order_number='PF-NOTIFICATION-1',
            customer_phone='+254711111115',
            total=1250,
            payment_status='PENDING',
        )
        db.session.add(order)
        db.session.commit()
        order_id = order.id
        order_notifications.notify_order_created(order)
        order_notifications.notify_order_created(db.session.get(Order, order_id))
        assert sent == ['PF-NOTIFICATION-1']
        delivery = OrderNotificationDelivery.query.filter_by(order_id=order_id, channel='email').one()
        assert delivery.status == 'sent'
        assert delivery.event_key == f'order:{order_id}:email'
        assert OrderNotificationDelivery.query.filter_by(
            event_key=f'order:{order_id}:unconfigured',
        ).one_or_none() is None


def test_notification_devices_require_admin_auth_and_keep_subscription_keys_private(monkeypatch):
    app = create_app()
    client = app.test_client()
    unauthorized = client.get('/api/admin/notifications/devices')
    assert unauthorized.status_code == 401

    headers = _authorized_admin_headers(client, monkeypatch)
    invalid = client.post('/api/admin/notifications/devices', headers=headers, json={
        'subscription': {
            'endpoint': f'http://push.example.test/{uuid4()}',
            'keys': {'p256dh': 'public-key', 'auth': 'auth-secret'},
        },
    })
    assert invalid.status_code == 400

    response = client.post('/api/admin/notifications/devices', headers=headers, json={
        'device_label': 'Test administrator device',
        'subscription': {
            'endpoint': f'https://push.example.test/{uuid4()}',
            'keys': {'p256dh': 'public-key', 'auth': 'auth-secret'},
        },
    })
    assert response.status_code == 201
    device_id = response.get_json()['device']['id']
    devices = client.get('/api/admin/notifications/devices', headers=headers).get_json()['devices']
    assert len(devices) == 1
    assert devices[0]['device_label'] == 'Test administrator device'
    assert 'endpoint' not in devices[0]
    assert 'p256dh_key' not in devices[0]
    assert 'auth_key' not in devices[0]

    deleted = client.delete(f'/api/admin/notifications/devices/{device_id}', headers=headers)
    assert deleted.status_code == 200


def test_admin_pin_recovery_emails_registered_customer_and_persists_only_hash(monkeypatch):
    app = create_app()
    client = app.test_client()
    headers = _authorized_admin_headers(client, monkeypatch)
    with app.app_context():
        customer = Customer(
            full_name='Recovery Customer',
            phone='+254712345678',
            email='recovery@example.test',
            is_active=True,
        )
        db.session.add(customer)
        db.session.commit()
        customer_id = customer.id

    unverified = client.post(
        '/api/admin/security/reset-requests',
        headers=headers,
        json={'phone': '+254712345678'},
    )
    assert unverified.status_code == 422
    with app.app_context():
        db.session.get(Customer, customer_id).email_verified_at = datetime.utcnow()
        db.session.commit()

    sent = {}

    class ResendStub:
        def send_customer_pin_recovery(self, **kwargs):
            sent.update(kwargs)
            return {'id': 'resend-message-123'}

    monkeypatch.setattr('app.routes.security.get_resend_service', lambda: ResendStub())
    response = client.post(
        '/api/admin/security/reset-requests',
        headers=headers,
        json={'phone': '712345678'},
    )

    assert response.status_code == 201
    result = response.get_json()
    assert result['delivery_status'] == 'accepted'
    assert result['recipient_email'] == 'r***@example.test'
    assert 'temporary_code' not in result
    assert sent['customer_email'] == 'recovery@example.test'
    assert len(sent['recovery_code']) == 6
    with app.app_context():
        reset = PinResetRequest.query.filter_by(customer_id=customer_id).one()
        assert reset.status == 'pending'
        assert reset.email_status == 'accepted'
        assert reset.email_provider_id == 'resend-message-123'
        assert reset.temporary_code_hash != sent['recovery_code']


def test_resend_pin_recovery_uses_existing_sender_and_registered_recipient(monkeypatch):
    from app.email_service import ResendEmailService

    sent = {}

    class ResendResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {'id': 'resend-recovery-message'}

    def fake_post(url, **kwargs):
        sent['url'] = url
        sent['payload'] = kwargs['json']
        sent['headers'] = kwargs['headers']
        return ResendResponse()

    monkeypatch.setattr('app.email_service.requests.post', fake_post)
    service = ResendEmailService(api_key='test-resend-key', from_email='Pazuri Fish <verified@example.test>')
    result = service.send_customer_pin_recovery(
        customer_email='registered@example.test',
        customer_name='<Customer>',
        recovery_code='123456',
        expires_at=datetime(2030, 1, 1),
    )

    assert result['id'] == 'resend-recovery-message'
    assert sent['url'] == ResendEmailService.API_URL
    assert sent['payload']['to'] == ['registered@example.test']
    assert sent['payload']['from'] == 'Pazuri Fish <verified@example.test>'
    assert '&lt;Customer&gt;' in sent['payload']['html']
    assert '123456' in sent['payload']['text']


def test_admin_pin_recovery_email_failure_preserves_existing_active_code(monkeypatch):
    app = create_app()
    client = app.test_client()
    headers = _authorized_admin_headers(client, monkeypatch)
    with app.app_context():
        customer = Customer(
            full_name='Recovery Customer',
            phone='0712345678',
            email='recovery@example.test',
            email_verified_at=datetime.utcnow(),
            is_active=True,
        )
        db.session.add(customer)
        db.session.flush()
        active_reset = PinResetRequest(
            customer_id=customer.id,
            phone='0712345678',
            temporary_code_hash='existing-hash',
            status='pending',
            email_status='accepted',
            expires_at=datetime.utcnow() + timedelta(minutes=10),
        )
        db.session.add(active_reset)
        db.session.commit()
        active_reset_id = active_reset.id

    class FailedResendStub:
        def send_customer_pin_recovery(self, **kwargs):
            from app.email_service import ResendEmailError
            raise ResendEmailError('provider unavailable')

    monkeypatch.setattr('app.routes.security.get_resend_service', lambda: FailedResendStub())
    response = client.post(
        '/api/admin/security/reset-requests',
        headers=headers,
        json={'phone': '0712345678'},
    )

    assert response.status_code == 502
    with app.app_context():
        assert db.session.get(PinResetRequest, active_reset_id).status == 'pending'
        failed_reset = PinResetRequest.query.filter_by(email_status='failed').one()
        assert failed_reset.status == 'rejected'


def test_customer_verifies_registered_email_before_pin_recovery(monkeypatch):
    app = create_app()
    client = app.test_client()
    with app.app_context():
        customer = Customer(
            full_name='Customer Reset',
            phone='254712345678',
            email='customer-reset@example.test',
            is_active=True,
        )
        db.session.add(customer)
        db.session.commit()
        customer_id = customer.id

    blocked_reset = client.post('/api/customer/pin-reset/request', json={'phone': '+254712345678'})
    assert blocked_reset.status_code == 202
    assert 'recovery_code' not in blocked_reset.get_json()
    with app.app_context():
        assert PinResetRequest.query.filter_by(customer_id=customer_id).count() == 0

    sent = {}

    class ResendStub:
        def send_customer_pin_recovery(self, **kwargs):
            sent['recovery'] = kwargs
            return {'id': 'resend-customer-reset'}

        def send_customer_email_verification(self, **kwargs):
            sent['verification'] = kwargs
            return {'id': 'resend-email-verification'}

    monkeypatch.setattr('app.routes.customer_auth.get_resend_service', lambda: ResendStub())
    verification_request = client.post(
        '/api/customer/email-verification/request',
        json={'phone': '+254 712 345 678'},
    )
    assert verification_request.status_code == 202
    assert 'code' not in verification_request.get_json()
    assert sent['verification']['customer_email'] == 'customer-reset@example.test'

    verified = client.post(
        '/api/customer/email-verification/confirm',
        json={
            'phone': '0712345678',
            'code': sent['verification']['verification_code'],
        },
    )
    assert verified.status_code == 200

    response = client.post('/api/customer/pin-reset/request', json={'phone': '+254 712 345 678'})

    assert response.status_code == 202
    assert 'request_id' not in response.get_json()
    assert sent['recovery']['customer_email'] == 'customer-reset@example.test'
    reset_complete = client.post(
        '/api/customer/pin-reset/confirm',
        json={
            'phone': '0712345678',
            'code': sent['recovery']['recovery_code'],
            'new_pin': '4826',
        },
    )
    assert reset_complete.status_code == 200
    replayed = client.post(
        '/api/customer/pin-reset/confirm',
        json={
            'phone': '0712345678',
            'code': sent['recovery']['recovery_code'],
            'new_pin': '1947',
        },
    )
    assert replayed.status_code == 400
    with app.app_context():
        from app.pin_security import verify_pin

        customer = db.session.get(Customer, customer_id)
        assert customer.email_verified_at is not None
        assert verify_pin(customer.pin_hash, '4826')
        verification = CustomerEmailVerification.query.filter_by(customer_id=customer_id).one()
        assert verification.status == 'verified'
        reset = PinResetRequest.query.filter_by(customer_id=customer_id).one()
        assert reset.status == 'completed'
        assert reset.email_status == 'accepted'
        assert reset.email_provider_id == 'resend-customer-reset'


def test_admin_loyalty_details_include_live_customer_profile(monkeypatch):
    app = create_app()
    client = app.test_client()
    headers = _authorized_admin_headers(client, monkeypatch)
    with app.app_context():
        customer = Customer(
            full_name='Loyalty Customer',
            phone='254711222333',
            email='loyalty@example.test',
            is_active=True,
        )
        db.session.add(customer)
        db.session.flush()
        account = LoyaltyAccount(
            customer_id=customer.id,
            customer_name=customer.full_name,
            phone=customer.phone,
            email=customer.email,
            available_points=42,
        )
        db.session.add(account)
        db.session.commit()
        account_id = account.id

    response = client.get(f'/api/loyalty/customers/{account_id}', headers=headers)

    assert response.status_code == 200
    data = response.get_json()
    assert data['customer'] == {
        'id': data['account']['customer_id'],
        'name': 'Loyalty Customer',
        'email': 'loyalty@example.test',
        'phone': '254711222333',
        'points_balance': 42,
        'created_at': data['customer']['created_at'],
        'status': 'active',
    }
    assert data['transactions'] == []
    assert data['redemptions'] == []
    assert data['orders'] == []
