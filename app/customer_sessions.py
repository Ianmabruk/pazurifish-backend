import secrets
from datetime import datetime

from app.extensions import db
from app.models import Customer, CustomerSession


def customer_for_token(token: str):
    if not token:
        return None

    session = CustomerSession.query.filter_by(token=token, revoked_at=None).first()
    if session is not None:
        return db.session.get(Customer, session.customer_id)

    return Customer.query.filter_by(auth_token=token).first()


def issue_customer_token(customer: Customer) -> str:
    token = secrets.token_urlsafe(32)
    db.session.add(CustomerSession(customer_id=customer.id, token=token))
    return token


def revoke_customer_token(customer: Customer, token: str) -> None:
    session = CustomerSession.query.filter_by(
        customer_id=customer.id,
        token=token,
        revoked_at=None,
    ).first()
    if session is not None:
        session.revoked_at = datetime.utcnow()
    elif customer.auth_token == token:
        customer.auth_token = None


def revoke_all_customer_tokens(customer: Customer) -> None:
    now = datetime.utcnow()
    CustomerSession.query.filter_by(
        customer_id=customer.id,
        revoked_at=None,
    ).update({'revoked_at': now}, synchronize_session=False)
    customer.auth_token = None
