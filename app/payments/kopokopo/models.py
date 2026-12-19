"""
Kopo Kopo Database Models.

SQLAlchemy models for storing Kopo Kopo payment records.
"""

from datetime import datetime
from typing import Optional

from sqlalchemy import (
    JSON,
    BigInteger,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app import db


class KopokopoPayment(db.Model):
    """
    Kopo Kopo Payment Record.

    Stores payment information from Kopo Kopo incoming payments (STK Push).
    Linked to orders via the reference field (order reference).
    """

    __tablename__ = 'kopokopo_payments'

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, 'sqlite'),
        primary_key=True,
        autoincrement=True,
    )

    # Kopo Kopo payment ID (e.g., "in_1234567890")
    payment_id: Mapped[str] = mapped_column(String(100), unique=True, nullable=False, index=True)

    # Order reference (our internal order ID/reference)
    reference: Mapped[str] = mapped_column(String(100), nullable=False, index=True)

    # Optional direct link to Order model
    order_id: Mapped[Optional[int]] = mapped_column(
        BigInteger,
        ForeignKey('orders.id', ondelete='SET NULL'),
        nullable=True,
        index=True,
    )

    # Payment details
    amount: Mapped[int] = mapped_column(BigInteger, nullable=False)  # Amount in cents (KES)
    currency: Mapped[str] = mapped_column(String(3), default='KES', nullable=False)

    # Customer info
    phone_number: Mapped[str] = mapped_column(String(20), nullable=False)
    till_number: Mapped[str] = mapped_column(String(20), nullable=False)

    # Status tracking
    status: Mapped[str] = mapped_column(
        String(20),
        default='pending',
        nullable=False,
        index=True,
    )  # pending, completed, failed, cancelled

    # Metadata from payment request
    payment_metadata: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)

    # Failure reason (if failed)
    failure_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Kopo Kopo request ID for tracing
    request_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)

    # Timestamps
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=datetime.utcnow,
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=datetime.utcnow,
        onupdate=datetime.utcnow,
        nullable=False,
    )
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    # Relationships
    order = relationship("Order", backref="kopokopo_payments", lazy="select")

    __table_args__ = (
        Index('ix_kopokopo_payments_ref_status', 'reference', 'status'),
        Index('ix_kopokopo_payments_created', 'created_at'),
    )

    def __repr__(self) -> str:
        return f"<KopokopoPayment {self.payment_id} ref={self.reference} status={self.status}>"

    def to_dict(self) -> dict:
        """Convert to dictionary for API responses."""
        return {
            'id': self.id,
            'payment_id': self.payment_id,
            'reference': self.reference,
            'order_id': self.order_id,
            'amount': self.amount,
            'currency': self.currency,
            'phone_number': self.phone_number,
            'till_number': self.till_number,
            'status': self.status,
            'metadata': self.payment_metadata,
            'failure_reason': self.failure_reason,
            'request_id': self.request_id,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
            'completed_at': self.completed_at.isoformat() if self.completed_at else None,
        }


class KopokopoWebhookEvent(db.Model):
    """
    Kopo Kopo Webhook Event Log.

    Stores all incoming webhook events for audit and debugging.
    """

    __tablename__ = 'kopokopo_webhook_events'

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, 'sqlite'),
        primary_key=True,
        autoincrement=True,
    )

    # Kopo Kopo event ID
    event_id: Mapped[str] = mapped_column(String(100), unique=True, nullable=False, index=True)

    # Event type (e.g., "incoming_payment.completed")
    event_type: Mapped[str] = mapped_column(String(50), nullable=False, index=True)

    # Related payment ID
    payment_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True, index=True)

    # Raw payload for audit
    payload: Mapped[dict] = mapped_column(JSON, nullable=False)

    # Processing status
    processed: Mapped[bool] = mapped_column(default=False, nullable=False)
    processing_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Timestamp
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=datetime.utcnow,
        nullable=False,
        index=True,
    )
    processed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    def __repr__(self) -> str:
        return f"<KopokopoWebhookEvent {self.event_id} type={self.event_type}>"

    def to_dict(self) -> dict:
        """Convert to dictionary for API responses."""
        return {
            'id': self.id,
            'event_id': self.event_id,
            'event_type': self.event_type,
            'payment_id': self.payment_id,
            'payload': self.payload,
            'processed': self.processed,
            'processing_error': self.processing_error,
            'received_at': self.received_at.isoformat() if self.received_at else None,
            'processed_at': self.processed_at.isoformat() if self.processed_at else None,
        }