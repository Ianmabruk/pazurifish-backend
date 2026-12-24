import os

from sqlalchemy import inspect, text

os.environ['DATABASE_URL'] = 'sqlite:///:memory:'

from app import create_app, ensure_schema_compatibility
from app.extensions import db
from app.models import RechargeRequest


def test_schema_compatibility_adds_missing_recharge_provider_columns():
    app = create_app()

    with app.app_context():
        db.session.execute(text('DROP TABLE recharge_requests'))
        db.session.execute(text(
            'CREATE TABLE recharge_requests ('
            'id INTEGER PRIMARY KEY, '
            'customer_id INTEGER NOT NULL, '
            'amount FLOAT NOT NULL, '
            'payment_reference VARCHAR(200), '
            'payment_method VARCHAR(80), '
            'status VARCHAR(40), '
            'admin_note TEXT, '
            'approved_by INTEGER, '
            'approved_at DATETIME, '
            'created_at DATETIME, '
            'updated_at DATETIME'
            ')'
        ))
        db.session.commit()

        ensure_schema_compatibility()

        columns = {
            column['name']
            for column in inspect(db.engine).get_columns('recharge_requests')
        }
        assert {
            'verification_source',
            'provider_transaction_ref',
            'provider_receipt_number',
        }.issubset(columns)
        assert RechargeRequest.query.all() == []


def test_schema_compatibility_adds_recovery_email_status_without_dropping_rows():
    app = create_app()

    with app.app_context():
        db.session.execute(text('DROP TABLE pin_reset_requests'))
        db.session.execute(text(
            'CREATE TABLE pin_reset_requests (id INTEGER PRIMARY KEY, status VARCHAR(32))'
        ))
        db.session.execute(text(
            "INSERT INTO pin_reset_requests (id, status) VALUES (9, 'pending')"
        ))
        db.session.commit()

        ensure_schema_compatibility()

        columns = {
            column['name']
            for column in inspect(db.engine).get_columns('pin_reset_requests')
        }
        assert {'email_status', 'email_provider_id'}.issubset(columns)
        assert db.session.execute(
            text('SELECT status FROM pin_reset_requests WHERE id = 9')
        ).scalar_one() == 'pending'


def test_schema_compatibility_adds_customer_email_verification_timestamp():
    app = create_app()

    with app.app_context():
        db.session.execute(text('ALTER TABLE customers DROP COLUMN email_verified_at'))
        db.session.commit()

        ensure_schema_compatibility()

        columns = {
            column['name']
            for column in inspect(db.engine).get_columns('customers')
        }
        assert 'email_verified_at' in columns
