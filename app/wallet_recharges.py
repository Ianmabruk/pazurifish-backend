from datetime import datetime
from decimal import Decimal

from sqlalchemy import update

from app.extensions import db
from app.models import Customer, RechargeRequest, WalletAccount, WalletTransaction
from app.payments.kopokopo.models import KopokopoPayment
from app.payments.kopokopo.service import PaymentStatus, payment_amount_matches_order
from app.phone_numbers import normalize_kenyan_phone


class RechargeVerificationError(ValueError):
    """A provider payment cannot be safely associated with a wallet recharge."""

    def __init__(self, message: str, *, retryable: bool = False):
        super().__init__(message)
        self.retryable = retryable


def process_verified_recharge(
    provider_payment: PaymentStatus,
    source: str,
    webhook_event=None,
) -> tuple[RechargeRequest, WalletAccount, bool]:
    """Atomically approve and credit a recharge backed by a verified KopoKopo result."""
    if provider_payment.status != 'completed':
        raise RechargeVerificationError('KopoKopo has not confirmed a successful payment.')

    reference = provider_payment.reference.strip()
    if not reference.startswith('recharge_'):
        raise RechargeVerificationError('Provider payment reference is not a wallet recharge.')
    try:
        recharge_id = int(reference.removeprefix('recharge_'))
    except ValueError as exc:
        raise RechargeVerificationError('Provider payment reference is invalid.') from exc

    local_payment = KopokopoPayment.query.filter_by(
        payment_id=provider_payment.payment_id,
    ).with_for_update().first()
    if not local_payment or local_payment.order_id is not None:
        raise RechargeVerificationError(
            'Provider payment does not match a known recharge attempt.',
            retryable=True,
        )
    if local_payment.reference != reference:
        raise RechargeVerificationError('Provider payment reference does not match the recharge attempt.')
    if provider_payment.payment_id != local_payment.payment_id:
        raise RechargeVerificationError('Provider payment ID does not match the recharge attempt.')

    recharge = RechargeRequest.query.filter_by(id=recharge_id).with_for_update().first()
    if not recharge or recharge.payment_reference != reference:
        raise RechargeVerificationError('Recharge request was not found for this provider reference.')

    metadata = provider_payment.metadata or {}
    metadata_recharge_id = metadata.get('recharge_id')
    if metadata_recharge_id is not None and str(metadata_recharge_id) != str(recharge.id):
        raise RechargeVerificationError('Provider payment metadata identifies a different recharge.')
    metadata_customer_id = metadata.get('customer_id')
    if metadata_customer_id is not None and str(metadata_customer_id) != str(recharge.customer_id):
        raise RechargeVerificationError('Provider payment metadata identifies a different customer.')
    if not payment_amount_matches_order(provider_payment, recharge.amount):
        raise RechargeVerificationError('Provider payment amount or currency does not match the recharge.')

    customer = Customer.query.filter_by(id=recharge.customer_id).with_for_update().first()
    if not customer:
        raise RechargeVerificationError('Recharge customer was not found.')
    expected_phone = normalize_kenyan_phone(customer.phone)
    attempted_phone = normalize_kenyan_phone(local_payment.phone_number)
    payer_phone = normalize_kenyan_phone(provider_payment.phone_number) if provider_payment.phone_number else None
    if not expected_phone or attempted_phone != expected_phone:
        raise RechargeVerificationError('Recharge attempt does not match the customer phone number.')
    if payer_phone and payer_phone != expected_phone:
        raise RechargeVerificationError('Provider payer phone does not match the customer phone number.')

    now = datetime.utcnow()
    local_payment.status = provider_payment.status
    local_payment.amount = provider_payment.amount
    local_payment.currency = provider_payment.currency
    local_payment.phone_number = provider_payment.phone_number or local_payment.phone_number
    local_payment.till_number = provider_payment.till_number or local_payment.till_number
    local_payment.payment_metadata = provider_payment.metadata or local_payment.payment_metadata
    local_payment.completed_at = provider_payment.completed_at or now
    local_payment.updated_at = now

    wallet = WalletAccount.query.filter_by(customer_id=customer.id).with_for_update().first()
    if not wallet:
        wallet = WalletAccount(
            customer_id=customer.id,
            balance=0.0,
            total_deposited=0.0,
            total_spent=0.0,
        )
        db.session.add(wallet)
        db.session.flush()

    existing_ledger = WalletTransaction.query.filter(
        WalletTransaction.account_id == wallet.id,
        WalletTransaction.reference_type == 'recharge',
        WalletTransaction.reference_id == str(recharge.id),
        WalletTransaction.transaction_type.in_(['recharge_approved', 'recharge_verified']),
    ).with_for_update().first()

    if recharge.status in {'approved', 'verified_and_credited'}:
        if webhook_event:
            webhook_event.processed = True
            webhook_event.processing_error = None
            webhook_event.processed_at = now
        db.session.commit()
        return recharge, wallet, False
    if recharge.status not in {'pending', 'awaiting_verification'}:
        raise RechargeVerificationError('Recharge request is already in a terminal state.')

    credit_amount = Decimal(provider_payment.amount) / Decimal(100)
    if existing_ledger:
        if Decimal(str(existing_ledger.amount)).quantize(Decimal('0.01')) != credit_amount:
            raise RechargeVerificationError('Existing wallet ledger amount does not match the provider payment.')
    else:
        claimed = db.session.execute(
            update(RechargeRequest)
            .where(
                RechargeRequest.id == recharge.id,
                RechargeRequest.status.in_(['pending', 'awaiting_verification']),
            )
            .values(
                status='approved',
                approved_at=now,
                approved_by=None,
                provider_transaction_ref=provider_payment.payment_id,
                provider_receipt_number=(metadata.get('receipt_number') or recharge.provider_receipt_number),
                verification_source=source,
                updated_at=now,
            )
        )
        if claimed.rowcount != 1:
            raise RechargeVerificationError('Recharge was processed by another payment callback.')

        balance_before = Decimal(str(wallet.balance or 0))
        balance_after = balance_before + credit_amount
        wallet.balance = float(balance_after)
        wallet.total_deposited = float(Decimal(str(wallet.total_deposited or 0)) + credit_amount)
        wallet.updated_at = now
        db.session.add(WalletTransaction(
            account_id=wallet.id,
            transaction_type='recharge_approved',
            amount=float(credit_amount),
            balance_before=float(balance_before),
            balance_after=float(balance_after),
            reference_type='recharge',
            reference_id=str(recharge.id),
            description=f'KopoKopo recharge credited: {provider_payment.payment_id}',
            status='completed',
        ))

    recharge.status = 'approved'
    recharge.approved_at = recharge.approved_at or now
    recharge.provider_transaction_ref = provider_payment.payment_id
    recharge.provider_receipt_number = metadata.get('receipt_number') or recharge.provider_receipt_number
    recharge.verification_source = source
    recharge.updated_at = now
    if webhook_event:
        webhook_event.processed = True
        webhook_event.processing_error = None
        webhook_event.processed_at = now

    db.session.commit()
    return recharge, wallet, not bool(existing_ledger)
