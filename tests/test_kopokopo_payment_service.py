import os
import hashlib
import hmac
from datetime import datetime, timedelta

import pytest
from flask import Flask
from sqlalchemy import event

os.environ['DATABASE_URL'] = 'sqlite:///:memory:'
os.environ.setdefault('ADMIN_ALLOWED_EMAILS', 'ian@gmail.com')

from app import db
from app.models import AdminSetting, Customer, Order, RechargeRequest, WalletAccount, WalletTransaction
from app.payments.kopokopo import routes as kopokopo_routes
from app.payments.kopokopo.config import KopokopoConfig
from app.payments.kopokopo.models import KopokopoPayment
from app.payments.kopokopo.routes import kopokopo_bp
from app.payments.kopokopo.polling import PaymentPollingService
from app.payments.kopokopo.service import (
    KopokopoPaymentService,
    PaymentStatus,
    payment_amount_matches_order,
)
from app.payments.kopokopo.webhook import _process_webhook_event
from app.wallet_recharges import RechargeVerificationError, process_verified_recharge


def make_config():
    return KopokopoConfig(
        environment='production',
        base_url='https://api.kopokopo.com',
        client_id='test-client-id',
        client_secret='test-client-secret',
        api_key='test-api-key',
        till_number='123456',
        token_url='https://api.kopokopo.com/oauth/token',
    )


class StubClient:
    def __init__(self):
        self.calls = []

    def post(self, path, **kwargs):
        self.calls.append((path, kwargs))
        return {'location': 'https://api.kopokopo.com/api/v2/incoming_payments/payment-1'}


def test_stk_request_sends_kes_units_and_stable_idempotency_key():
    client = StubClient()
    service = KopokopoPaymentService(client=client, config=make_config())

    first = service.initiate_incoming_payment(
        amount=12345,
        phone_number='0712345678',
        reference='order_42',
        callback_url='https://pazurifish.com/webhook',
        metadata={'reference': 'untrusted-reference'},
    )
    second = service.initiate_incoming_payment(
        amount=12345,
        phone_number='0712345678',
        reference='order_42',
        callback_url='https://pazurifish.com/webhook',
    )

    first_payload = client.calls[0][1]['json_data']
    assert first_payload['amount'] == {'currency': 'KES', 'value': 123.45}
    assert first_payload['metadata']['reference'] == 'order_42'
    assert client.calls[0][1]['idempotency_key'] == client.calls[1][1]['idempotency_key']
    assert first.payment_id == second.payment_id == 'payment-1'
    assert first.status == second.status == 'pending'


def test_provider_failed_status_stays_failed_and_uses_merchant_reference():
    service = KopokopoPaymentService(client=StubClient(), config=make_config())

    status = service._parse_payment_status({
        'data': {
            'id': 'payment-2',
            'attributes': {
                'status': 'Failed',
                'metadata': {'reference': 'order_43'},
                'event': {
                    'resource': None,
                    'errors': ['The initiator information is invalid.'],
                },
            },
        },
    })

    assert status.status == 'failed'
    assert status.reference == 'order_43'
    assert status.failure_reason == 'The initiator information is invalid.'


def test_success_status_converts_kes_amount_to_minor_units():
    service = KopokopoPaymentService(client=StubClient(), config=make_config())

    status = service._parse_payment_status({
        'data': {
            'id': 'payment-3',
            'attributes': {
                'status': 'Success',
                'metadata': {'reference': 'order_44'},
                'event': {
                    'resource': {
                        'amount': '123.45',
                        'currency': 'KES',
                        'reference': 'provider-reference',
                    },
                },
            },
        },
    })

    assert status.status == 'completed'
    assert status.amount == 12345
    assert status.currency == 'KES'
    assert status.reference == 'order_44'
    assert payment_amount_matches_order(status, 123.45)
    assert not payment_amount_matches_order(status, 123.46)


def test_webhook_signature_uses_kopokopo_oauth_client_secret():
    service = KopokopoPaymentService(client=StubClient(), config=make_config())
    payload = b'{"id":"event-test"}'
    client_secret_signature = hmac.new(
        b'test-client-secret',
        payload,
        hashlib.sha256,
    ).hexdigest()
    legacy_api_key_signature = hmac.new(
        b'test-api-key',
        payload,
        hashlib.sha256,
    ).hexdigest()

    assert service.verify_webhook_signature(payload, client_secret_signature)
    assert not service.verify_webhook_signature(payload, legacy_api_key_signature)


@pytest.fixture
def payment_client(monkeypatch):
    app = Flask('kopokopo-payment-test')
    app.config.update(
        TESTING=True,
        SQLALCHEMY_DATABASE_URI='sqlite:///:memory:',
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        SECRET_KEY='test-only',
    )
    db.init_app(app)
    app.register_blueprint(kopokopo_bp)
    with app.app_context():
        db.create_all()
        order = Order(
            order_number='PF-TEST-ORDER',
            customer_phone='+254712345678',
            total=123.45,
            payment_status='PENDING',
        )
        db.session.add(order)
        db.session.flush()
        db.session.add(KopokopoPayment(
            id=1,
            payment_id='payment-existing',
            reference=f'order_{order.id}',
            order_id=order.id,
            amount=12345,
            currency='KES',
            phone_number='+254712345678',
            till_number='123456',
            status='pending',
            created_at=datetime.utcnow(),
        ))
        db.session.commit()
        order_id = order.id

    def fail_if_new_payment_is_requested():
        raise AssertionError('An active payment must be reused, not initiated again.')

    monkeypatch.setattr(
        kopokopo_routes,
        'get_kopokopo_payment_service',
        fail_if_new_payment_is_requested,
    )
    yield app, app.test_client(), order_id
    with app.app_context():
        db.session.remove()


def test_repeated_initiation_reuses_active_payment(payment_client):
    app, client, order_id = payment_client
    with app.app_context():
        db.session.add_all([
            AdminSetting(key='ordering_enabled', value='false'),
            AdminSetting(key='shop_status_override', value='CLOSED'),
        ])
        db.session.commit()

    response = client.post('/api/payments/kopokopo/initiate', json={
        'order_id': order_id,
        'phone_number': '+254712345678',
        'amount': 12345,
        'callback_url': 'https://pazurifish.test/webhook',
    })

    assert response.status_code == 200
    assert response.get_json() == {
        'success': True,
        'duplicate': True,
        'payment': {
            'payment_id': 'payment-existing',
            'status': 'pending',
            'reference': f'order_{order_id}',
            'amount': 12345,
        },
    }


@pytest.mark.parametrize(
    ('reported_amount', 'expected_order_status'),
    [(12345, 'PAID'), (12344, 'PENDING')],
)
def test_polling_only_marks_an_order_paid_for_exact_kes_amount(
    payment_client,
    reported_amount,
    expected_order_status,
):
    app, _, order_id = payment_client
    with app.app_context():
        payment = KopokopoPayment.query.filter_by(order_id=order_id).first()
        order = Order.query.get(order_id)
        status = PaymentStatus(
            payment_id=payment.payment_id,
            status='completed',
            amount=reported_amount,
            phone_number='+254712345678',
            till_number='123456',
            reference=f'order_{order_id}',
            metadata={'reference': f'order_{order_id}'},
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
            currency='KES',
        )

        PaymentPollingService(service=object(), app=app)._update_payment_from_status(payment, status)
        db.session.refresh(order)

        assert order.payment_status == expected_order_status


def test_polling_selects_only_recent_pending_payments(payment_client):
    app, _, _ = payment_client
    with app.app_context():
        db.session.add(KopokopoPayment(
            id=2,
            payment_id='payment-expired',
            reference='order-expired',
            order_id=None,
            amount=12345,
            currency='KES',
            phone_number='+254712345678',
            till_number='123456',
            status='pending',
            created_at=datetime.utcnow() - timedelta(
                seconds=PaymentPollingService.MAX_POLL_WINDOW + 1
            ),
        ))
        db.session.commit()

        service = PaymentPollingService(service=object(), app=app)
        pending = service._get_pending_payments_for_polling()

        assert [payment.payment_id for payment in pending] == ['payment-existing']


def test_webhook_amount_mismatch_does_not_mark_order_paid(payment_client):
    app, _, order_id = payment_client
    with app.app_context():
        payment = KopokopoPayment.query.filter_by(order_id=order_id).first()
        order = Order.query.get(order_id)
        status = PaymentStatus(
            payment_id=payment.payment_id,
            status='completed',
            amount=12344,
            phone_number='+254712345678',
            till_number='123456',
            reference=f'order_{order_id}',
            metadata={'reference': f'order_{order_id}'},
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
            currency='KES',
        )

        _process_webhook_event({
            'event_type': 'Incoming Payment Request',
            'event_id': 'event-1',
            'payment': status,
        })
        db.session.refresh(order)

        assert order.payment_status == 'PENDING'


@pytest.mark.parametrize(
    ('reported_amount', 'expected_recharge_status'),
    [(5000, 'approved'), (4999, 'failed')],
)
def test_polling_commits_only_verified_recharge_amounts(
    payment_client,
    reported_amount,
    expected_recharge_status,
):
    app, _, _ = payment_client
    with app.app_context():
        customer = Customer(full_name='Recharge Customer', phone='+254712345679')
        db.session.add(customer)
        db.session.flush()
        recharge = RechargeRequest(
            customer_id=customer.id,
            amount=50,
            payment_reference='recharge_1',
            status='pending',
        )
        db.session.add(recharge)
        db.session.flush()
        recharge.payment_reference = f'recharge_{recharge.id}'
        payment = KopokopoPayment(
            id=3,
            payment_id=f'payment-recharge-{reported_amount}',
            reference=recharge.payment_reference,
            order_id=None,
            amount=reported_amount,
            currency='KES',
            phone_number=customer.phone,
            till_number='123456',
            status='pending',
        )
        db.session.add(payment)
        db.session.commit()
        recharge_id = recharge.id

        status = PaymentStatus(
            payment_id=payment.payment_id,
            status='completed',
            amount=reported_amount,
            phone_number=customer.phone,
            till_number='123456',
            reference=recharge.payment_reference,
            metadata={'receipt_number': 'receipt-test'},
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
            currency='KES',
        )
        PaymentPollingService(service=object(), app=app)._update_payment_from_status(payment, status)
        db.session.expire_all()

        recharge = db.session.get(RechargeRequest, recharge_id)
        assert recharge.status == expected_recharge_status
        if expected_recharge_status == 'approved':
            assert recharge.provider_receipt_number == 'receipt-test'
            wallet = WalletAccount.query.filter_by(customer_id=recharge.customer_id).one()
            assert wallet.balance == 50
            assert wallet.total_deposited == 50
            assert WalletTransaction.query.filter_by(reference_id=str(recharge_id)).count() == 1
        else:
            assert WalletAccount.query.filter_by(customer_id=recharge.customer_id).first() is None
        assert KopokopoPayment.query.filter_by(payment_id=payment.payment_id).one().status == 'completed'


@pytest.mark.parametrize(
    ('reported_amount', 'should_credit'),
    [(5000, True), (4999, False)],
)
def test_webhook_automatically_credits_only_exact_verified_recharge_payment(
    payment_client,
    reported_amount,
    should_credit,
):
    app, _, _ = payment_client
    with app.app_context():
        customer = Customer(full_name='Webhook Recharge Customer', phone='+254712345680')
        db.session.add(customer)
        db.session.flush()
        recharge = RechargeRequest(
            customer_id=customer.id,
            amount=50,
            payment_reference='recharge_1',
            status='pending',
        )
        db.session.add(recharge)
        db.session.flush()
        recharge.payment_reference = f'recharge_{recharge.id}'
        payment = KopokopoPayment(
            id=4,
            payment_id=f'webhook-recharge-{reported_amount}',
            reference=recharge.payment_reference,
            order_id=None,
            amount=reported_amount,
            currency='KES',
            phone_number=customer.phone,
            till_number='123456',
            status='pending',
        )
        db.session.add(payment)
        db.session.commit()
        recharge_id = recharge.id

        status = PaymentStatus(
            payment_id=payment.payment_id,
            status='completed',
            amount=reported_amount,
            phone_number=customer.phone,
            till_number='123456',
            reference=recharge.payment_reference,
            metadata={'receipt_number': 'receipt-test'},
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
            currency='KES',
        )
        event = {
            'event_type': 'Incoming Payment Request',
            'event_id': f'event-recharge-{reported_amount}',
            'payment': status,
        }
        if should_credit:
            _process_webhook_event(event)
        else:
            with pytest.raises(RechargeVerificationError):
                _process_webhook_event(event)
        recharge = db.session.get(RechargeRequest, recharge_id)
        assert recharge.status == ('approved' if should_credit else 'pending')
        assert recharge.provider_receipt_number == ('receipt-test' if should_credit else None)
        assert recharge.approved_by is None
        wallet = WalletAccount.query.filter_by(customer_id=recharge.customer_id).first()
        assert (wallet.balance if wallet else 0) == (50 if should_credit else 0)
        assert WalletTransaction.query.filter_by(reference_id=str(recharge_id)).count() == int(should_credit)


def test_verified_recharge_credit_is_idempotent(payment_client):
    app, _, _ = payment_client
    with app.app_context():
        customer = Customer(full_name='Idempotent Recharge Customer', phone='+254712345681')
        db.session.add(customer)
        db.session.flush()
        recharge = RechargeRequest(
            customer_id=customer.id,
            amount=50,
            payment_reference='recharge_1',
            status='pending',
        )
        db.session.add(recharge)
        db.session.flush()
        recharge.payment_reference = f'recharge_{recharge.id}'
        payment = KopokopoPayment(
            payment_id='payment-idempotent-recharge',
            id=5,
            reference=recharge.payment_reference,
            amount=5000,
            currency='KES',
            phone_number=customer.phone,
            till_number='123456',
            status='pending',
        )
        db.session.add(payment)
        db.session.commit()
        status = PaymentStatus(
            payment_id=payment.payment_id,
            status='completed',
            amount=5000,
            phone_number=customer.phone,
            till_number='123456',
            reference=recharge.payment_reference,
            metadata={'recharge_id': recharge.id, 'customer_id': customer.id},
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
            currency='KES',
        )

        _, _, first_credit = process_verified_recharge(status, 'test')
        _, _, duplicate_credit = process_verified_recharge(status, 'test')

        wallet = WalletAccount.query.filter_by(customer_id=customer.id).one()
        assert first_credit is True
        assert duplicate_credit is False
        assert wallet.balance == 50
        assert wallet.total_deposited == 50
        assert WalletTransaction.query.filter_by(reference_id=str(recharge.id)).count() == 1


def test_failed_wallet_ledger_insert_rolls_back_recharge_credit(payment_client):
    app, _, _ = payment_client
    with app.app_context():
        customer = Customer(full_name='Rollback Recharge Customer', phone='+254712345682')
        db.session.add(customer)
        db.session.flush()
        recharge = RechargeRequest(
            customer_id=customer.id,
            amount=50,
            payment_reference='recharge_1',
            status='pending',
        )
        db.session.add(recharge)
        db.session.flush()
        recharge.payment_reference = f'recharge_{recharge.id}'
        payment = KopokopoPayment(
            id=6,
            payment_id='payment-rollback-recharge',
            reference=recharge.payment_reference,
            amount=5000,
            currency='KES',
            phone_number=customer.phone,
            till_number='123456',
            status='pending',
        )
        db.session.add(payment)
        db.session.commit()
        status = PaymentStatus(
            payment_id=payment.payment_id,
            status='completed',
            amount=5000,
            phone_number=customer.phone,
            till_number='123456',
            reference=recharge.payment_reference,
            metadata={'recharge_id': recharge.id, 'customer_id': customer.id},
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
            currency='KES',
        )

        def fail_ledger_insert(mapper, connection, ledger_entry):
            raise RuntimeError('simulated wallet ledger failure')

        event.listen(WalletTransaction, 'before_insert', fail_ledger_insert)
        try:
            with pytest.raises(RuntimeError, match='simulated wallet ledger failure'):
                process_verified_recharge(status, 'test')
        finally:
            event.remove(WalletTransaction, 'before_insert', fail_ledger_insert)
            db.session.rollback()

        recharge = db.session.get(RechargeRequest, recharge.id)
        wallet = WalletAccount.query.filter_by(customer_id=customer.id).first()
        assert recharge.status == 'pending'
        assert wallet is None
        assert WalletTransaction.query.filter_by(reference_id=str(recharge.id)).count() == 0
