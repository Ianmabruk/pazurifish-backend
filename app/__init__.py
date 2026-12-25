import os
import json
import gzip
from datetime import datetime, timedelta

from flask import Flask, jsonify, request
from flask_cors import CORS
from sqlalchemy import inspect, text
from sqlalchemy import create_engine
from sqlalchemy.exc import DBAPIError, SQLAlchemyError
from werkzeug.exceptions import HTTPException
from werkzeug.security import generate_password_hash

from app.config import Config, _is_production_runtime, configure_trusted_proxy
from app.extensions import db, limiter
from app.models import (
    AdminUser, AdminToken, AdminSetting, BlogArticle, Category, Deal, DeliveryDestination, DeliveryZone, HeroContent, Offer,
    Order, OrderItem, OrderStatusUpdate, Product, RateLimitBucket, Sale, SaleItem,
    StockMovement, WhatsAppMessage, LoyaltySettings, ProductVariation,
)
from app.payments.kopokopo.models import KopokopoPayment, KopokopoWebhookEvent
from app.category_names import (
    FISH_BUTCHERIES,
    FISH_AND_CRAFT_KITCHEN,
    migrate_category_display_names,
    reconcile_approved_categories,
)
from app.delivery_config import (
    ZONE_3_BASE_FEE_KES,
    ZONE_3_CODE,
    ZONE_3_DISPATCH_HUB,
    ZONE_3_NAME,
    ZONE_3_TIERS,
)

from app.routes.admin import admin_bp, initialize_overview_baseline
from app.routes.auth import auth_bp
from app.routes.content import content_bp
from app.routes.deals import deals_bp
from app.routes.delivery import delivery_bp
from app.routes.offers import offers_bp
from app.routes.orders import orders_bp
from app.routes.notifications import notifications_bp
from app.routes.products import products_bp
from app.routes.settings import settings_bp
from app.routes.security import security_bp
from app.routes.whatsapp import whatsapp_bp
from app.routes.categories import categories_bp
from app.routes.blog import blog_bp
from app.routes.customer_auth import customer_auth_bp
from app.routes.loyalty import loyalty_bp
from app.routes.legal import legal_bp
from app.routes.wallet import wallet_bp
from app.routes.menu_posters import menu_posters_bp
from app.payments.kopokopo.routes import kopokopo_bp
from app.payments.kopokopo.webhook import kopokopo_webhook_bp


def validate_kopokopo_production_config() -> None:
    """
    Validate Kopo Kopo production configuration at startup.

    Ensures all required production credentials are present and correctly formatted.
    Raises RuntimeError with descriptive message if validation fails.
    """
    import logging
    logger = logging.getLogger(__name__)

    environment = os.getenv('KOPOKOPO_ENVIRONMENT', '').strip().lower()
    if environment != 'production':
        logger.warning("KOPOKOPO_ENVIRONMENT is not set to 'production' (current: '%s'). Skipping production validation.", environment)
        return

    logger.info("Validating Kopo Kopo production configuration...")

    required_vars = {
        'KOPOKOPO_BASE_URL': 'https://api.kopokopo.com',
        'KOPOKOPO_TOKEN_URL': 'https://api.kopokopo.com/oauth/token',
        'KOPOKOPO_CLIENT_ID': None,
        'KOPOKOPO_CLIENT_SECRET': None,
        'KOPOKOPO_API_KEY': None,
        'KOPOKOPO_TILL_NUMBER': None,
    }

    missing = []
    invalid = []

    for var, expected_value in required_vars.items():
        value = os.getenv(var)
        if not value or not value.strip():
            missing.append(var)
            continue

        # Check for leading/trailing whitespace
        if value != value.strip():
            invalid.append(f"{var} has leading/trailing whitespace")

        # Validate specific values
        if expected_value and value.strip() != expected_value:
            invalid.append(f"{var} must be '{expected_value}' in production (got '{value.strip()}')")

    # Validate BACKEND_URL for callback URL generation
    backend_url = os.getenv('BACKEND_URL', '').strip().rstrip('/')
    if not backend_url:
        # Fallback to RENDER_EXTERNAL_URL
        backend_url = os.getenv('RENDER_EXTERNAL_URL', '').strip().rstrip('/')

    if not backend_url:
        missing.append('BACKEND_URL (or RENDER_EXTERNAL_URL)')
    elif not backend_url.startswith('https://'):
        invalid.append(f"BACKEND_URL must use HTTPS (got '{backend_url}')")

    if missing:
        error_msg = f"Missing required Kopo Kopo production environment variables: {', '.join(missing)}"
        logger.error(error_msg)
        raise RuntimeError(error_msg)

    if invalid:
        error_msg = f"Invalid Kopo Kopo production configuration: {'; '.join(invalid)}"
        logger.error(error_msg)
        raise RuntimeError(error_msg)

    logger.info("Kopo Kopo production configuration validation passed.")
    logger.info("Callback URL will be: %s/api/payments/kopokopo/webhook", backend_url)

def ensure_schema_compatibility():
    inspector = inspect(db.engine)
    tables = set(inspector.get_table_names())

    if 'product_specifications' in tables:
        specification_columns = {
            column['name'] for column in inspector.get_columns('product_specifications')
        }
        if 'value' not in specification_columns:
            dialect = db.engine.dialect.name
            ddl = (
                'ALTER TABLE product_specifications ADD COLUMN value TEXT DEFAULT \'\''
                if dialect in {'postgresql', 'sqlite'}
                else 'ALTER TABLE product_specifications ADD COLUMN value TEXT'
            )
            with db.engine.begin() as conn:
                conn.execute(text(ddl))

    if 'stock_movements' in tables:
        stock_columns = {
            column['name']: column
            for column in inspector.get_columns('stock_movements')
        }
        dialect = db.engine.dialect.name
        with db.engine.begin() as conn:
            if 'product_sku' not in stock_columns:
                add_column = (
                    'ALTER TABLE stock_movements ADD COLUMN IF NOT EXISTS product_sku VARCHAR(100)'
                    if dialect == 'postgresql'
                    else 'ALTER TABLE stock_movements ADD COLUMN product_sku VARCHAR(100)'
                )
                conn.execute(text(add_column))
            if 'product_name' not in stock_columns:
                add_column = (
                    'ALTER TABLE stock_movements ADD COLUMN IF NOT EXISTS product_name VARCHAR(200)'
                    if dialect == 'postgresql'
                    else 'ALTER TABLE stock_movements ADD COLUMN product_name VARCHAR(200)'
                )
                conn.execute(text(add_column))

        if not stock_columns['product_id']['nullable']:
            if dialect == 'postgresql':
                with db.engine.begin() as conn:
                    conn.execute(text(
                        'ALTER TABLE stock_movements ALTER COLUMN product_id DROP NOT NULL'
                    ))
            elif dialect == 'sqlite':
                with db.engine.begin() as conn:
                    conn.exec_driver_sql('''
                        CREATE TABLE stock_movements_nullable (
                            id INTEGER NOT NULL PRIMARY KEY,
                            product_id INTEGER,
                            product_sku VARCHAR(100),
                            product_name VARCHAR(200),
                            movement_type VARCHAR(80) NOT NULL,
                            quantity_before INTEGER,
                            quantity_changed INTEGER,
                            quantity_after INTEGER,
                            reason VARCHAR(200),
                            reference_type VARCHAR(80),
                            reference_id VARCHAR(120),
                            user_id VARCHAR(120),
                            created_at DATETIME,
                            FOREIGN KEY(product_id) REFERENCES products (id)
                        )
                    ''')
                    conn.exec_driver_sql('''
                        INSERT INTO stock_movements_nullable (
                            id, product_id, product_sku, product_name, movement_type,
                            quantity_before, quantity_changed, quantity_after, reason,
                            reference_type, reference_id, user_id, created_at
                        )
                        SELECT id, product_id, product_sku, product_name, movement_type,
                               quantity_before, quantity_changed, quantity_after, reason,
                               reference_type, reference_id, user_id, created_at
                        FROM stock_movements
                    ''')
                    conn.exec_driver_sql('DROP TABLE stock_movements')
                    conn.exec_driver_sql(
                        'ALTER TABLE stock_movements_nullable RENAME TO stock_movements'
                    )
                    conn.exec_driver_sql(
                        'CREATE INDEX ix_stock_movements_product_id ON stock_movements (product_id)'
                    )
            else:
                raise RuntimeError(
                    f'Cannot migrate stock_movements.product_id on {dialect}.'
                )

    if 'recharge_requests' in tables:
        recharge_columns = {
            column['name']
            for column in inspector.get_columns('recharge_requests')
        }
        for column_name, ddl in {
            'verification_source': "ALTER TABLE recharge_requests ADD COLUMN verification_source VARCHAR(40) DEFAULT 'webhook'",
            'provider_transaction_ref': 'ALTER TABLE recharge_requests ADD COLUMN provider_transaction_ref VARCHAR(200)',
            'provider_receipt_number': 'ALTER TABLE recharge_requests ADD COLUMN provider_receipt_number VARCHAR(200)',
            'rejected_by': 'ALTER TABLE recharge_requests ADD COLUMN rejected_by INTEGER',
            'rejected_at': 'ALTER TABLE recharge_requests ADD COLUMN rejected_at TIMESTAMP',
        }.items():
            if column_name not in recharge_columns:
                with db.engine.begin() as conn:
                    conn.execute(text(ddl))

    if 'wallet_transactions' in tables:
        wallet_transaction_columns = {
            column['name']
            for column in inspector.get_columns('wallet_transactions')
        }
        if 'balance_before' not in wallet_transaction_columns:
            with db.engine.begin() as conn:
                conn.execute(text('ALTER TABLE wallet_transactions ADD COLUMN balance_before FLOAT'))

    if 'products' in tables:
        product_columns = {column['name'] for column in inspector.get_columns('products')}
        if 'specifications' not in product_columns:
            with db.engine.begin() as conn:
                conn.execute(text("ALTER TABLE products ADD COLUMN specifications TEXT DEFAULT ''"))
        if 'idempotency_key' not in product_columns:
            with db.engine.begin() as conn:
                conn.execute(text('ALTER TABLE products ADD COLUMN idempotency_key VARCHAR(100)'))
        with db.engine.begin() as conn:
            conn.execute(text(
                'CREATE UNIQUE INDEX IF NOT EXISTS ix_products_idempotency_key '
                'ON products(idempotency_key)'
            ))
        if 'is_available' not in product_columns:
            with db.engine.begin() as conn:
                conn.execute(text('ALTER TABLE products ADD COLUMN is_available BOOLEAN DEFAULT TRUE'))
        for column_name, ddl in {
            'featured': 'ALTER TABLE products ADD COLUMN featured BOOLEAN DEFAULT FALSE',
            'status': "ALTER TABLE products ADD COLUMN status VARCHAR(20) DEFAULT 'Active'",
            'discount_price': 'ALTER TABLE products ADD COLUMN discount_price FLOAT',
            'serving_sizes': "ALTER TABLE products ADD COLUMN serving_sizes TEXT DEFAULT ''",
            'category_id': 'ALTER TABLE products ADD COLUMN category_id INTEGER',
        }.items():
            if column_name not in product_columns:
                with db.engine.begin() as conn:
                    conn.execute(text(ddl))

    if 'product_variations' in tables:
        variation_columns = {column['name'] for column in inspector.get_columns('product_variations')}
        if 'is_default' not in variation_columns:
            with db.engine.begin() as conn:
                conn.execute(text('ALTER TABLE product_variations ADD COLUMN is_default BOOLEAN DEFAULT FALSE'))

    if 'order_items' in tables:
        order_item_columns = {column['name'] for column in inspector.get_columns('order_items')}
        for column_name, ddl in {
            'variation_id': 'ALTER TABLE order_items ADD COLUMN variation_id INTEGER',
            'variation_name': 'ALTER TABLE order_items ADD COLUMN variation_name VARCHAR(100)',
            'menu_poster_id': 'ALTER TABLE order_items ADD COLUMN menu_poster_id INTEGER REFERENCES menu_posters(id) ON DELETE SET NULL',
        }.items():
            if column_name not in order_item_columns:
                with db.engine.begin() as conn:
                    conn.execute(text(ddl))
        with db.engine.begin() as conn:
            conn.execute(text(
                'CREATE INDEX IF NOT EXISTS ix_order_items_menu_poster_id '
                'ON order_items(menu_poster_id)'
            ))

    if 'offers' in tables:
        offer_columns = {column['name'] for column in inspector.get_columns('offers')}
        if 'product_id' not in offer_columns:
            with db.engine.begin() as conn:
                conn.execute(text('ALTER TABLE offers ADD COLUMN product_id INTEGER'))
        if 'cta_label' not in offer_columns:
            with db.engine.begin() as conn:
                conn.execute(text("ALTER TABLE offers ADD COLUMN cta_label VARCHAR(80) DEFAULT 'Shop Offers'"))
        if 'cta_url' not in offer_columns:
            with db.engine.begin() as conn:
                conn.execute(text("ALTER TABLE offers ADD COLUMN cta_url VARCHAR(500) DEFAULT '#offers'"))

    if 'admin_users' in tables:
        admin_columns = {column['name'] for column in inspector.get_columns('admin_users')}
        if 'password_hash' not in admin_columns:
            with db.engine.begin() as conn:
                conn.execute(text('ALTER TABLE admin_users ADD COLUMN password_hash VARCHAR(255)'))

    if 'customers' in tables:
        customer_columns = {column['name'] for column in inspector.get_columns('customers')}
        for column_name, ddl in {
            'pin_hash': 'ALTER TABLE customers ADD COLUMN pin_hash VARCHAR(255)',
            'auth_token': 'ALTER TABLE customers ADD COLUMN auth_token VARCHAR(255)',
            'is_active': 'ALTER TABLE customers ADD COLUMN is_active BOOLEAN DEFAULT TRUE',
            'email_verified_at': 'ALTER TABLE customers ADD COLUMN email_verified_at TIMESTAMP',
            'updated_at': 'ALTER TABLE customers ADD COLUMN updated_at TIMESTAMP',
        }.items():
            if column_name not in customer_columns:
                with db.engine.begin() as conn:
                    conn.execute(text(ddl))
        # Add unique index on phone if not exists
        customer_indexes = inspector.get_indexes('customers')
        phone_index_exists = any('phone' in idx.get('column_names', []) for idx in customer_indexes)
        if not phone_index_exists:
            with db.engine.begin() as conn:
                conn.execute(text('CREATE UNIQUE INDEX IF NOT EXISTS ix_customers_phone ON customers(phone)'))

    if 'pin_reset_requests' in tables:
        reset_columns = {column['name'] for column in inspector.get_columns('pin_reset_requests')}
        for column_name, ddl in {
            'email_status': "ALTER TABLE pin_reset_requests ADD COLUMN email_status VARCHAR(24) NOT NULL DEFAULT 'not_sent'",
            'email_provider_id': 'ALTER TABLE pin_reset_requests ADD COLUMN email_provider_id VARCHAR(120)',
        }.items():
            if column_name not in reset_columns:
                with db.engine.begin() as conn:
                    conn.execute(text(ddl))

    if 'loyalty_accounts' in tables:
        loyalty_columns = {column['name'] for column in inspector.get_columns('loyalty_accounts')}
        if 'customer_id' not in loyalty_columns:
            with db.engine.begin() as conn:
                conn.execute(text('ALTER TABLE loyalty_accounts ADD COLUMN customer_id INTEGER REFERENCES customers(id)'))

    if 'loyalty_settings' in tables:
        loyalty_settings_columns = {column['name'] for column in inspector.get_columns('loyalty_settings')}
        # Check if using old key-value schema (has 'key' column)
        if 'key' in loyalty_settings_columns:
            with db.engine.begin() as conn:
                conn.execute(text('DROP TABLE loyalty_settings'))
            # Table will be recreated by db.create_all()

    if 'hero_content' in tables:
        hero_columns = {column['name'] for column in inspector.get_columns('hero_content')}
        if 'sort_order' not in hero_columns:
            with db.engine.begin() as conn:
                conn.execute(text('ALTER TABLE hero_content ADD COLUMN sort_order INTEGER DEFAULT 0'))
        for column_name, ddl in {
            'description': "ALTER TABLE hero_content ADD COLUMN description VARCHAR(500) DEFAULT ''",
            'cta_label': "ALTER TABLE hero_content ADD COLUMN cta_label VARCHAR(80) DEFAULT ''",
            'cta_url': "ALTER TABLE hero_content ADD COLUMN cta_url VARCHAR(500) DEFAULT ''",
            'image_url': "ALTER TABLE hero_content ADD COLUMN image_url VARCHAR(500) DEFAULT ''",
            'product_id': "ALTER TABLE hero_content ADD COLUMN product_id INTEGER",
            'is_published': "ALTER TABLE hero_content ADD COLUMN is_published BOOLEAN DEFAULT TRUE",
            'created_at': 'ALTER TABLE hero_content ADD COLUMN created_at TIMESTAMP',
            'updated_at': 'ALTER TABLE hero_content ADD COLUMN updated_at TIMESTAMP',
        }.items():
            if column_name not in hero_columns:
                with db.engine.begin() as conn:
                    conn.execute(text(ddl))

    if 'sales' in tables:
        sale_columns = {column['name'] for column in inspector.get_columns('sales')}
        if 'source' not in sale_columns:
            with db.engine.begin() as conn:
                conn.execute(text("ALTER TABLE sales ADD COLUMN source VARCHAR(40) DEFAULT 'POS'"))

    if 'orders' in tables:
        order_columns = {column['name'] for column in inspector.get_columns('orders')}
        if 'tracking_number' not in order_columns:
            with db.engine.begin() as conn:
                conn.execute(text('ALTER TABLE orders ADD COLUMN tracking_number VARCHAR(80)'))
        if 'idempotency_key' not in order_columns:
            with db.engine.begin() as conn:
                conn.execute(text('ALTER TABLE orders ADD COLUMN idempotency_key VARCHAR(100)'))
        for column_name, ddl in {
            'customer_email': 'ALTER TABLE orders ADD COLUMN customer_email VARCHAR(200)',
            'delivery_zone': 'ALTER TABLE orders ADD COLUMN delivery_zone VARCHAR(200)',
            'destination_name': 'ALTER TABLE orders ADD COLUMN destination_name VARCHAR(200)',
            'destination_type': 'ALTER TABLE orders ADD COLUMN destination_type VARCHAR(60)',
            'destination_address': 'ALTER TABLE orders ADD COLUMN destination_address VARCHAR(500)',
            'additional_location_details': "ALTER TABLE orders ADD COLUMN additional_location_details TEXT DEFAULT ''",
            'building_location_details': "ALTER TABLE orders ADD COLUMN building_location_details TEXT DEFAULT ''",
            'dispatch_hub': 'ALTER TABLE orders ADD COLUMN dispatch_hub VARCHAR(500)',
            'customer_latitude': 'ALTER TABLE orders ADD COLUMN customer_latitude FLOAT',
            'customer_longitude': 'ALTER TABLE orders ADD COLUMN customer_longitude FLOAT',
            'shop_latitude': 'ALTER TABLE orders ADD COLUMN shop_latitude FLOAT',
            'shop_longitude': 'ALTER TABLE orders ADD COLUMN shop_longitude FLOAT',
            'distance_km': 'ALTER TABLE orders ADD COLUMN distance_km FLOAT',
            'distance_miles': 'ALTER TABLE orders ADD COLUMN distance_miles FLOAT',
            'delivery_zone_number': 'ALTER TABLE orders ADD COLUMN delivery_zone_number INTEGER',
            'paid_at': 'ALTER TABLE orders ADD COLUMN paid_at TIMESTAMP',
        }.items():
            if column_name not in order_columns:
                with db.engine.begin() as conn:
                    conn.execute(text(ddl))
        for order in Order.query.filter(Order.tracking_number.is_(None)).all():
            order.tracking_number = f"PAZ-{order.created_at.strftime('%Y%m%d') if order.created_at else datetime.utcnow().strftime('%Y%m%d')}-{order.id:06d}"
        db.session.commit()

    for table_name, column_name, ddl in (
        ('order_status_updates', 'admin_id', 'ALTER TABLE order_status_updates ADD COLUMN admin_id INTEGER REFERENCES admin_users(id)'),
        ('offers', 'display_location', "ALTER TABLE offers ADD COLUMN display_location VARCHAR(40) NOT NULL DEFAULT 'offers'"),
        ('deals', 'display_location', "ALTER TABLE deals ADD COLUMN display_location VARCHAR(40) NOT NULL DEFAULT 'deals'"),
    ):
        if table_name in tables:
            columns = {column['name'] for column in inspector.get_columns(table_name)}
            if column_name not in columns:
                with db.engine.begin() as conn:
                    conn.execute(text(ddl))

    if 'delivery_zones' in tables:
        zone_columns = {column['name'] for column in inspector.get_columns('delivery_zones')}
        if 'code' not in zone_columns:
            with db.engine.begin() as conn:
                conn.execute(text('ALTER TABLE delivery_zones ADD COLUMN code VARCHAR(40)'))
        with db.engine.begin() as conn:
            conn.execute(text(
                'CREATE UNIQUE INDEX IF NOT EXISTS ix_delivery_zones_code ON delivery_zones (code)'
            ))
        if 'minimum_order_amount' not in zone_columns:
            with db.engine.begin() as conn:
                conn.execute(text('ALTER TABLE delivery_zones ADD COLUMN minimum_order_amount FLOAT DEFAULT 0'))

    if 'delivery_destinations' in tables:
        dest_columns = {column['name'] for column in inspector.get_columns('delivery_destinations')}
        if 'fee_kes' not in dest_columns:
            with db.engine.begin() as conn:
                conn.execute(text('ALTER TABLE delivery_destinations ADD COLUMN fee_kes FLOAT'))
        if 'corridor' not in dest_columns:
            with db.engine.begin() as conn:
                conn.execute(text("ALTER TABLE delivery_destinations ADD COLUMN corridor VARCHAR(80) DEFAULT ''"))

    # Create indexes for performance (SQLite compatible)
    if 'products' in tables:
        product_indexes = inspector.get_indexes('products')
        existing_index_names = {idx['name'] for idx in product_indexes}
        indexes_to_create = {
            'ix_product_available_category': 'CREATE INDEX IF NOT EXISTS ix_product_available_category ON products(is_available, category)',
            'ix_product_available_featured': 'CREATE INDEX IF NOT EXISTS ix_product_available_featured ON products(is_available, featured)',
            'ix_product_category_featured': 'CREATE INDEX IF NOT EXISTS ix_product_category_featured ON products(category, featured)',
            'ix_product_category_id': 'CREATE INDEX IF NOT EXISTS ix_product_category_id ON products(category_id)',
        }
        for index_name, ddl in indexes_to_create.items():
            if index_name not in existing_index_names:
                with db.engine.begin() as conn:
                    conn.execute(text(ddl))

    if 'orders' in tables:
        order_indexes = inspector.get_indexes('orders')
        existing_index_names = {idx['name'] for idx in order_indexes}
        indexes_to_create = {
            'ix_order_status_created': 'CREATE INDEX IF NOT EXISTS ix_order_status_created ON orders(order_status, created_at)',
            'ix_order_customer_phone': 'CREATE INDEX IF NOT EXISTS ix_order_customer_phone ON orders(customer_phone)',
        }
        for index_name, ddl in indexes_to_create.items():
            if index_name not in existing_index_names:
                with db.engine.begin() as conn:
                    conn.execute(text(ddl))

    # Add indexes for frequently queried tables
    index_definitions = {
        'categories': [
            ('ix_categories_active_homepage', 'CREATE INDEX IF NOT EXISTS ix_categories_active_homepage ON categories(is_active, show_on_homepage, display_order)'),
        ],
        'hero_content': [
            ('ix_hero_content_published_sort', 'CREATE INDEX IF NOT EXISTS ix_hero_content_published_sort ON hero_content(is_published, sort_order)'),
        ],
        'offers': [
            ('ix_offers_published_location', 'CREATE INDEX IF NOT EXISTS ix_offers_published_location ON offers(is_published, display_location)'),
            ('ix_offers_dates', 'CREATE INDEX IF NOT EXISTS ix_offers_dates ON offers(start_date, expiry_date)'),
        ],
        'deals': [
            ('ix_deals_active_location', 'CREATE INDEX IF NOT EXISTS ix_deals_active_location ON deals(is_active, display_location)'),
            ('ix_deals_dates', 'CREATE INDEX IF NOT EXISTS ix_deals_dates ON deals(start_date, end_date)'),
            ('ix_deals_display_order', 'CREATE INDEX IF NOT EXISTS ix_deals_display_order ON deals(display_order, id)'),
        ],
        'menu_posters': [
            ('ix_menu_posters_published', 'CREATE INDEX IF NOT EXISTS ix_menu_posters_published ON menu_posters(is_published, is_deleted, display_order)'),
        ],
        'blog_articles': [
            ('ix_blog_status_category', 'CREATE INDEX IF NOT EXISTS ix_blog_status_category ON blog_articles(status, category)'),
            ('ix_blog_published_at', 'CREATE INDEX IF NOT EXISTS ix_blog_published_at ON blog_articles(published_at)'),
        ],
        'customers': [
            ('ix_customers_phone_active', 'CREATE INDEX IF NOT EXISTS ix_customers_phone_active ON customers(phone, is_active)'),
            ('uq_customers_email_normalized', 'CREATE UNIQUE INDEX IF NOT EXISTS uq_customers_email_normalized ON customers(lower(email))'),
        ],
        'loyalty_accounts': [
            ('ix_loyalty_customer_active', 'CREATE INDEX IF NOT EXISTS ix_loyalty_customer_active ON loyalty_accounts(customer_id, is_active)'),
        ],
    }

    for table_name, indexes in index_definitions.items():
        if table_name in tables:
            table_indexes = inspector.get_indexes(table_name)
            existing_index_names = {idx['name'] for idx in table_indexes}
            for index_name, ddl in indexes:
                if index_name not in existing_index_names:
                    with db.engine.begin() as conn:
                        conn.execute(text(ddl))

    # Note: New tables (promotions, loyalty_accounts, loyalty_transactions, loyalty_redemptions,
    # loyalty_settings, loyalty_consent, deals, mpesa_transactions, mpesa_config, admin_tokens)
    # are created by db.create_all() using SQLAlchemy models, which handles dialect differences.
    # Only ALTER TABLE statements for existing tables are handled here.
    # Only ALTER TABLE statements for existing tables are handled here.


def seed_delivery_locations(db):
    """Seed the initial Langata (Zone 1) and Kilimani/Ngong/CBD (Zone 2) delivery locations idempotently.

    Safe to run on every deployment: existing zones and destinations are reconciled
    (fees/dispatch hub/addresses updated) rather than duplicated.
    """
    # --- Zone 1: Langata (KSh 100) ---
    zone1 = DeliveryZone.query.filter_by(name='Langata – Maboko Road and surrounding areas').first()
    if zone1 is None:
        zone1 = DeliveryZone(
            name='Langata – Maboko Road and surrounding areas',
            fee_kes=100.0,
            dispatch_hub='Pazuri Fish (Soleri Apartments, Maboko Rd, Nairobi)',
            is_active=True,
        )
        db.session.add(zone1)
        db.session.flush()
    else:
        zone1.fee_kes = 100.0
        zone1.dispatch_hub = 'Pazuri Fish (Soleri Apartments, Maboko Rd, Nairobi)'
        zone1.is_active = True

    zone1_destinations = [
        ('Langata Apartments', 'apartment', 'Langata', 'MQFM+564, Maboko Rd, Nairobi'),
        ('Makao Apartments - Langata', 'apartment', 'Langata', 'MQGM+G67, Maboko Rd, Nairobi'),
        ('LANGATA HEIGHTS BUSINESS AND RESIDENCE', 'mixed_residence', 'Langata', 'Maboko Rd, Nairobi'),
        ('Langata Gardens Apartments', 'apartment', 'Langata', 'MQGG+X6P, Nairobi'),
        ('Langata Paradise Apartments', 'apartment', 'Langata', 'Langata Rd, Nairobi'),
        ('Freedom Heights Residences', 'apartment', 'Langata', 'Langata Rd, Nairobi'),
        ('Jamhuri Heights Langata', 'apartment', 'Langata', 'MQHX+8MP, Off Langata Rd, Nairobi'),
        ('NGEI 2 ESTATE LANGATA', 'estate', 'Langata', 'Ngei-2 Estate, Nairobi'),
        ('Ngei 2 Estate', 'estate', 'Langata', '165 Malibet Rd, Nairobi'),
        ('Royal Park Estate', 'estate', 'Langata', 'Police Dog Unit Rd, Nairobi'),
        ('Freedom Heights Mall', 'commercial_landmark', 'Langata', 'Langata Rd, Nairobi'),
        ('Pazuri Fish – Soleri Apartments, Maboko Road', 'landmark', 'Langata', 'Soleri Apartments, Maboko Road, Nairobi'),
        ('Uhuru Gardens – Langata Road', 'landmark', 'Langata', 'Uhuru Gardens, Langata Road, Nairobi'),
        ('Carnivore Grounds – Langata Road', 'landmark', 'Langata', 'Carnivore Grounds, Langata Road, Nairobi'),
        ('Nairobi National Park – Langata entrance area', 'landmark', 'Langata', 'Nairobi National Park, Langata entrance area, Nairobi'),
        ('Galleria Mall – Langata Road', 'landmark', 'Langata', 'Galleria Mall, Langata Road, Nairobi'),
        ('The Waterfront Mall – Karen', 'landmark', 'Karen', 'The Waterfront Mall, Karen, Nairobi'),
        ('Bomas of Kenya – Langata Road', 'landmark', 'Langata', 'Bomas of Kenya, Langata Road, Nairobi'),
    ]
    _upsert_destinations(db, zone1.id, zone1_destinations)

    # --- Zone 2: Kilimani, Ngong Road, CBD & Ngara (KSh 200) ---
    zone2 = DeliveryZone.query.filter_by(name='Kilimani, Ngong Road & Town Corridor').first()
    if zone2 is None:
        zone2 = DeliveryZone(
            name='Kilimani, Ngong Road & Town Corridor',
            fee_kes=200.0,
            dispatch_hub='Pazuri Fish (Soleri Apartments, Maboko Rd, Nairobi)',
            is_active=True,
        )
        db.session.add(zone2)
        db.session.flush()
    else:
        zone2.fee_kes = 200.0
        zone2.dispatch_hub = 'Pazuri Fish (Soleri Apartments, Maboko Rd, Nairobi)'
        zone2.is_active = True

    zone2_destinations = [
        # KILIMANI
        ('Capital Rise Apartments - Kilimani', 'apartment', 'Kilimani', 'Menelik Rd, Nairobi'),
        ('Capital Garden Apartments Kilimani', 'apartment', 'Kilimani', 'George Padmore Road, Nairobi'),
        ('Heartland Apartments Kilimani', 'apartment', 'Kilimani', 'Nairobi'),
        ('Skyhorse Apartments', 'apartment', 'Kilimani', 'Wood Ave & Kindaruma Rd, Nairobi'),
        ('Kilimani Furnished Apartments', 'apartment', 'Kilimani', 'Argwings Kodhek Rd, Nairobi'),
        ('Estate 24', 'estate', 'Kilimani', 'Kirichwa Rd, Nairobi'),
        ('Smart Homes Airbnbs Kilimani, Nairobi', 'apartment', 'Kilimani', 'Wood Ave, Nairobi'),
        ('Stunning Homes Apartment', 'apartment', 'Kilimani', '5 Turbo Rd, Nairobi'),
        # NGONG ROAD
        ('Ngong Road Apartments', 'apartment', 'Ngong Road', 'PQ2X+7Q8, Ngong Rd, Nairobi'),
        ('Serengeti Homes', 'apartment', 'Ngong Road', 'Ngong Rd, Nairobi'),
        ('Jamhuri Estate Phase 1/2', 'estate', 'Ngong Road', 'Ngong Road, Nairobi'),
        ('Enkang - Ngong Road', 'apartment', 'Ngong Road', 'Ngong Rd, Nairobi'),
        ('Casamia Apartments (ngong road)', 'apartment', 'Ngong Road', 'PQ2V+5R9, Ngong Rd, Nairobi'),
        ('Amani estate Ngong road', 'estate', 'Ngong Road', 'MQX2+5RX, Ngong Rd, Nairobi'),
        # NAIROBI CBD AND TOWN APPROACH
        ('Nairobi Homes and Apartments', 'apartment', 'CBD', 'Kaunda St, Nairobi'),
        ('Seefar Apartments - Highrise', 'apartment', 'CBD Approach', 'MRM4+4FH, Nairobi'),
        ('West Suites Sherry Homes', 'apartment', 'CBD Approach', 'Kisauni Rd, Nairobi'),
        ('Residential apartment Ngara', 'apartment', 'Ngara', 'Ngara, Nairobi'),
    ]
    _upsert_destinations(db, zone2.id, zone2_destinations)

    zone3 = DeliveryZone.query.filter_by(code=ZONE_3_CODE).first()
    if zone3 is None:
        zone3 = DeliveryZone.query.filter_by(name=ZONE_3_NAME).first()
    if zone3 is None:
        zone3 = DeliveryZone(
            code=ZONE_3_CODE,
            name=ZONE_3_NAME,
            fee_kes=ZONE_3_BASE_FEE_KES,
            dispatch_hub=ZONE_3_DISPATCH_HUB,
            is_active=True,
        )
        db.session.add(zone3)
        db.session.flush()
    else:
        zone3.code = ZONE_3_CODE
        zone3.name = ZONE_3_NAME
        zone3.fee_kes = ZONE_3_BASE_FEE_KES
        zone3.dispatch_hub = ZONE_3_DISPATCH_HUB
        zone3.is_active = True

    zone3_destinations = [
        (location, 'landmark', tier['name'], 'Thika Road Corridor', tier['fee_kes'])
        for tier in ZONE_3_TIERS
        for location in tier['locations']
    ]
    _upsert_destinations(db, zone3.id, zone3_destinations)

    db.session.commit()


def _upsert_destinations(db, zone_id, destinations):
    """Insert destinations missing from a zone; update existing ones in place.

    Reconciles by destination name within the zone so repeated deployments never
    create duplicate records.
    """
    existing = {
        dest.name: dest
        for dest in DeliveryDestination.query.filter_by(zone_id=zone_id).all()
    }
    for destination_data in destinations:
        name, dtype, corridor, address = destination_data[:4]
        fee_kes = destination_data[4] if len(destination_data) > 4 else None
        dest = existing.get(name)
        if dest is None:
            db.session.add(DeliveryDestination(
                zone_id=zone_id,
                fee_kes=fee_kes,
                name=name,
                type=dtype,
                corridor=corridor,
                address=address,
                is_active=True,
            ))
        else:
            dest.fee_kes = fee_kes
            dest.type = dtype
            dest.corridor = corridor
            dest.address = address
            dest.is_active = True


def migrate_fish_kraft_category_name():
    legacy_category = Category.query.filter(
        db.func.lower(Category.name) == 'fish and craft kitchen'
    ).first()
    canonical_category = Category.query.filter(
        db.func.lower(Category.name) == FISH_AND_CRAFT_KITCHEN.lower()
    ).first()

    category = legacy_category or canonical_category
    if legacy_category and canonical_category and legacy_category.id != canonical_category.id:
        Product.query.filter_by(category_id=legacy_category.id).update(
            {Product.category_id: canonical_category.id},
            synchronize_session=False,
        )
        legacy_category.is_active = False
        legacy_category.show_on_homepage = False
        category = canonical_category

    if category:
        category.name = FISH_AND_CRAFT_KITCHEN
        Product.query.filter(
            Product.category_id.is_(None),
            db.func.lower(Product.category).in_({
                'fish and kraft kitchen',
                'fish and craft kitchen',
                FISH_AND_CRAFT_KITCHEN.lower(),
            }),
        ).update(
            {Product.category_id: category.id},
            synchronize_session=False,
        )
        Product.query.filter(
            (Product.category_id == category.id)
            | db.func.lower(Product.category).in_({
                'fish and kraft kitchen',
                'fish and craft kitchen',
                FISH_AND_CRAFT_KITCHEN.lower(),
            })
        ).update(
            {Product.category: FISH_AND_CRAFT_KITCHEN},
            synchronize_session=False,
        )
    else:
        Product.query.filter(
            db.func.lower(Product.category).in_({
                'fish and kraft kitchen',
                FISH_AND_CRAFT_KITCHEN.lower(),
            })
        ).update(
            {Product.category: FISH_AND_CRAFT_KITCHEN},
            synchronize_session=False,
        )

    db.session.commit()


def create_app():
    app = Flask(__name__)
    app.config.from_object(Config)
    configure_trusted_proxy(app)
    app.config['MAX_CONTENT_LENGTH'] = int(os.getenv('MAX_REQUEST_BYTES', str(10 * 1024 * 1024)))
    app.config['FRONTEND_URL'] = os.getenv('FRONTEND_URL', '').strip().rstrip('/')
    app.config['BACKEND_URL'] = (
        os.getenv('BACKEND_URL', '').strip().rstrip('/')
        or os.getenv('RENDER_EXTERNAL_URL', '').strip().rstrip('/')
    )

    db.init_app(app)

    # Validate Kopo Kopo production configuration early
    if _is_production_runtime():
        validate_kopokopo_production_config()

    production_origins = [
        'https://pazurifish.com',
        'https://www.pazurifish.com',
        'https://pazurifish2026.netlify.app',
    ]
    default_dev_origins = (
        'http://localhost:5173,http://localhost:5174,http://localhost:5175,http://localhost:4173,http://localhost:4174,'
        'http://127.0.0.1:5173,http://127.0.0.1:5174,http://127.0.0.1:5175,http://127.0.0.1:4173,'
        'http://192.168.100.34:4173'
    )
    is_production_runtime = _is_production_runtime()
    configured_origins = os.getenv('CORS_ORIGINS')
    if configured_origins is None and is_production_runtime:
        configured_origins = ''
    elif configured_origins is None:
        configured_origins = default_dev_origins
    configured_origins = [
        origin.strip()
        for origin in configured_origins.split(',')
        if origin.strip()
    ]
    frontend_origin = os.getenv('FRONTEND_URL', '').strip().rstrip('/')
    cors_origins = production_origins + configured_origins
    if frontend_origin and frontend_origin not in cors_origins:
        cors_origins.append(frontend_origin)
    if '*' in cors_origins:
        raise ValueError('CORS_ORIGINS must contain explicit origins, not a wildcard.')
    CORS(
        app,
        resources={r'/api/.*': {'origins': cors_origins}},
        methods=['GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'OPTIONS'],
        allow_headers=['Content-Type', 'Authorization', 'X-Requested-With', 'Accept', 'Origin', 'Cache-Control', 'X-Request-ID'],
        supports_credentials=False,
        max_age=86400,
        send_wildcard=False,
        always_send=True,
    )

    app.config['RATELIMIT_DEFAULT'] = os.getenv(
        'RATELIMIT_DEFAULT',
        '200 per day;50 per hour',
    )
    app.config['RATELIMIT_HEADERS_ENABLED'] = True
    limiter.init_app(app)

    # Apply stricter limits to auth endpoints
    limiter.limit("5 per minute")(auth_bp)
    limiter.limit("10 per minute")(products_bp)
    limiter.limit("10 per minute")(categories_bp)

    # Security headers
    @app.after_request
    def add_security_headers(response):
        from app.security import request_correlation_id
        response.headers.setdefault('X-Request-ID', getattr(request, 'pazuri_request_id', request_correlation_id()))
        if getattr(request, 'pazuri_no_store', False):
            response.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
        # Prevent clickjacking
        response.headers['X-Frame-Options'] = 'DENY'
        # Prevent MIME type sniffing
        response.headers['X-Content-Type-Options'] = 'nosniff'
        # Enable XSS protection
        response.headers['X-XSS-Protection'] = '1; mode=block'
        # Referrer policy
        response.headers['Referrer-Policy'] = 'strict-origin-when-cross-origin'
        # Content Security Policy (adjust as needed for your frontend)
        csp = (
            "default-src 'self'; "
            "script-src 'self' 'unsafe-inline' 'unsafe-eval' https://challenges.cloudflare.com https://maps.googleapis.com https://maps.gstatic.com; "
            "style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: https:; "
            "font-src 'self' data:; "
            "connect-src 'self' https://pazurifish-backend.onrender.com https://api.cloudinary.com https://maps.googleapis.com; "
            "frame-src 'self' https://challenges.cloudflare.com https://maps.google.com https://www.google.com; "
            "frame-ancestors 'none'; "
            "base-uri 'self'; "
            "form-action 'self'"
        )
        response.headers['Content-Security-Policy'] = csp
        # HSTS (only in production with HTTPS)
        if not app.debug and os.getenv('FLASK_ENV') == 'production':
            response.headers['Strict-Transport-Security'] = 'max-age=31536000; includeSubDomains'
        # Add cache control headers
        # Public endpoints that benefit from caching
        excluded_paths = ['/api/deals', '/api/admin/.*']
        import re
        if not any(re.match(excluded, request.path) for excluded in excluded_paths):
            # Products and categories can be cached for 5 minutes
            if request.path.startswith('/api/products') or request.path.startswith('/api/categories'):
                response.headers['Cache-Control'] = 'public, max-age=300'
                response.headers['Pragma'] = 'cache'
            # Blog can be cached for 1 minute
            elif request.path.startswith('/api/blog'):
                response.headers['Cache-Control'] = 'public, max-age=60'
                response.headers['Pragma'] = 'cache'

        # Compress JSON and text responses when the client explicitly supports gzip.
        # This is especially useful for catalogue payloads on mobile connections.
        if (
            request.method == 'GET'
            and response.status_code < 300
            and response.status_code != 204
            and 'gzip' not in response.headers.get('Content-Encoding', '')
            and 'gzip' in request.headers.get('Accept-Encoding', '').lower()
        ):
            mimetype = response.mimetype or ''
            if mimetype.startswith('application/json') or mimetype.startswith('text/'):
                payload = response.get_data()
                if payload and len(payload) >= 1024:
                    compressed = gzip.compress(payload, compresslevel=6)
                    if len(compressed) < len(payload):
                        response.set_data(compressed)
                        response.headers['Content-Encoding'] = 'gzip'
                        response.headers['Content-Length'] = str(len(compressed))
                        response.headers['Vary'] = (
                            f"{response.headers.get('Vary', '')}, Accept-Encoding"
                            if response.headers.get('Vary')
                            else 'Accept-Encoding'
                        )

        return response

    @app.before_request
    def log_api_request():
        from app.security import request_correlation_id
        request.pazuri_request_id = request_correlation_id()
        if request.path.startswith('/api/customer/') or request.path.startswith('/api/auth/') or request.path.startswith('/api/admin/'):
            request.pazuri_no_store = True
        if request.path.startswith('/api/'):
            if request.method == 'OPTIONS':
                app.logger.info(
                    'api_preflight method=%s path=%s origin=%s requested_method=%s requested_headers=%s',
                    request.method,
                    request.path,
                    request.headers.get('Origin', ''),
                    request.headers.get('Access-Control-Request-Method', ''),
                    request.headers.get('Access-Control-Request-Headers', ''),
                )
            else:
                app.logger.info(
                    'api_request method=%s path=%s',
                    request.method,
                    request.path,
                )

    with app.app_context():
        db.create_all()
        ensure_schema_compatibility()
        initialize_overview_baseline()
        loyalty_settings = db.session.query(LoyaltySettings).first()
        if loyalty_settings:
            if float(loyalty_settings.points_per_kes or 0) == 1.0:
                loyalty_settings.points_per_kes = 0.01
            if float(loyalty_settings.point_value_kes or 0) == 100.0:
                loyalty_settings.point_value_kes = 10.0
            db.session.commit()
        from app.routes.auth import cleanup_expired_tokens
        cleanup_expired_tokens()

        catalog_seeding_enabled = os.getenv(
            'PAZURI_AUTO_SEED_CATALOG', 'false'
        ).strip().lower() in {'1', 'true', 'yes', 'on'}
        seed_marker_key = 'pazuri_initial_catalog_content_seeded_v1'
        seed_marker = AdminSetting.query.filter_by(key=seed_marker_key).first()
        has_existing_catalog_content = any((
            Product.query.first(),
            Category.query.first(),
            HeroContent.query.first(),
            Offer.query.first(),
            Deal.query.first(),
            BlogArticle.query.first(),
            Order.query.first(),
            Sale.query.first(),
            AdminSetting.query.filter(AdminSetting.key != seed_marker_key).first(),
        ))
        seed_initial_catalog_content = seed_marker is None and not has_existing_catalog_content
        if seed_marker is None:
            db.session.add(AdminSetting(key=seed_marker_key, value='true'))

        if seed_initial_catalog_content:
            for kitchen_product in Product.query.filter(db.func.lower(Product.category) == 'kitchen').all():
                if not kitchen_product.serving_sizes:
                    kitchen_product.serving_sizes = json.dumps(['1 Person', '2–3 People', '4–5 People', '6–7 People'])

        if seed_initial_catalog_content and catalog_seeding_enabled and Product.query.count() == 0:
            default_products = [
                Product(
                    sku='PF-001',
                    name='Fresh Whole Tilapia',
                    description='Fresh whole tilapia, selected for your table.',
                    specifications='Lake Victoria fresh catch; ideal for grilling, frying and stews; locally sourced.',
                    category='Fish Butchery',
                    selling_price=650,
                    cost_price=480,
                    unit='per kg',
                    image_url='https://images.unsplash.com/photo-1544943910-4c1dc44aab77?auto=format&fit=crop&w=900&q=80',
                    stock_quantity=25,
                    minimum_stock=5,
                    is_available=True,
                ),
                Product(
                    sku='PF-002',
                    name='Fresh Juice',
                    description='Refreshing fruit juice to pair with your fish meal.',
                    specifications='Prepared daily with fresh ingredients for a crisp, clean finish.',
                    category='Drinks',
                    selling_price=250,
                    cost_price=150,
                    unit='per bottle',
                    image_url='https://images.unsplash.com/photo-1546173159-315724a31696?auto=format&fit=crop&w=900&q=80',
                    stock_quantity=30,
                    minimum_stock=8,
                    is_available=True,
                ),
                Product(
                    sku='PF-003',
                    name='Tilapia Fillet',
                    description='Convenient fillets for everyday cooking.',
                    specifications='Cleaned, portioned and ready for quick prep at home or in the kitchen.',
                    category='Fish Butchery',
                    selling_price=1100,
                    cost_price=810,
                    unit='per kg',
                    image_url='https://images.unsplash.com/photo-1519708227418-c8fd9a32b7a2?auto=format&fit=crop&w=900&q=80',
                    stock_quantity=12,
                    minimum_stock=3,
                    is_available=True,
                ),
                Product(
                    sku='PF-004',
                    name='Fish Fingers',
                    description='Easy-to-prepare fish portions.',
                    specifications='Lightly seasoned and ideal for quick family meals.',
                    category='Fish Butchery',
                    selling_price=750,
                    cost_price=520,
                    unit='per pack',
                    image_url='https://images.unsplash.com/photo-1510130387422-82bed34b37e9?auto=format&fit=crop&w=900&q=80',
                    stock_quantity=18,
                    minimum_stock=4,
                    is_available=True,
                ),
                Product(
                    sku='PF-005',
                    name='Grilled Tilapia',
                    description='A freshly prepared kitchen favourite.',
                    specifications='Perfectly grilled and served ready for immediate dining.',
                    category=FISH_AND_CRAFT_KITCHEN,
                    selling_price=1200,
                    cost_price=870,
                    unit='per serving',
                    image_url='https://images.unsplash.com/photo-1559847844-5315695dadae?auto=format&fit=crop&w=900&q=80',
                    stock_quantity=16,
                    minimum_stock=3,
                    is_available=True,
                    serving_sizes=json.dumps(['1 Person', '2–3 People', '4–5 People', '6–7 People']),
                ),
                Product(
                    sku='PF-006',
                    name='Fish and Chips',
                    description='A satisfying classic meal.',
                    specifications='Crisp golden chips paired with fresh fish for a favourite comfort meal.',
                    category=FISH_AND_CRAFT_KITCHEN,
                    selling_price=950,
                    cost_price=680,
                    unit='per serving',
                    image_url='https://images.unsplash.com/photo-1579208030886-b937da0925dc?auto=format&fit=crop&w=900&q=80',
                    stock_quantity=14,
                    minimum_stock=3,
                    is_available=True,
                    serving_sizes=json.dumps(['1 Person', '2–3 People', '4–5 People', '6–7 People']),
                ),
                Product(
                    sku='PF-007',
                    name='Family Fish Combo',
                    description='A generous selection for sharing.',
                    specifications='Curated to serve families and gatherings with variety and value.',
                    category='Combos',
                    selling_price=2400,
                    cost_price=1700,
                    unit='per combo',
                    image_url='https://images.unsplash.com/photo-1515516969-d4008cc6241a?auto=format&fit=crop&w=900&q=80',
                    stock_quantity=10,
                    minimum_stock=2,
                    is_available=True,
                ),
                Product(
                    sku='PF-008',
                    name='Fresh Nile Perch',
                    description='Quality Nile perch, prepared to order.',
                    specifications='Premium fillets and cuts for family meals and restaurant use.',
                    category='Fish Butchery',
                    selling_price=850,
                    cost_price=620,
                    unit='per kg',
                    image_url='https://images.unsplash.com/photo-1535399831218-d5bd36d1a6b3?auto=format&fit=crop&w=900&q=80',
                    stock_quantity=18,
                    minimum_stock=4,
                    is_available=True,
                ),
            ]
            db.session.add_all(default_products)

        category_products = [
            ('PF-FISH-01', 'Fresh Whole Tilapia', 'Fish Butchery', 'Whole Lake Victoria tilapia, cleaned and prepared to order.', 760, 'per kg', '/images/categories/fish-butchery/tilapia.jpg'),
            ('PF-FISH-02', 'Fresh Nile Perch Fillet', 'Fish Butchery', 'Boneless Nile perch fillet, portioned for easy cooking.', 1250, 'per kg', '/images/categories/fish-butchery/nile-perch.jpg'),
            ('PF-FISH-03', 'Fresh Fish Cuts', 'Fish Butchery', 'A selection of fresh fish cuts, ready for your preferred recipe.', 850, 'per kg', '/images/categories/fish-butchery/fish-cuts.jpg'),
            ('PF-COMBO-01', 'Family Seafood Feast', 'Combos', 'A shareable seafood selection with fresh fish and sides.', 3200, 'per combo', '/images/categories/combos/family-feast.jpg'),
            ('PF-COMBO-02', 'Tilapia and Perch Duo', 'Combos', 'A fresh pairing of tilapia and Nile perch for the table.', 2800, 'per combo', '/images/categories/combos/grill-box.jpg'),
            ('PF-COMBO-03', 'Grill Night Seafood Box', 'Combos', 'A mix of grill-ready seafood portions for a family meal.', 3500, 'per box', '/images/categories/combos/supper-bundle.jpg'),
            ('PF-COMBO-04', 'Fish Supper Bundle', 'Combos', 'Fresh fish portions paired with a classic side.', 1950, 'per combo', '/images/products/fish-and-chips.jpg'),
            ('PF-COMBO-05', 'Lake Catch Sharing Pack', 'Combos', 'A selection of Lake Victoria fish cuts to share.', 2600, 'per pack', '/images/products/family-combo.jpg'),
            ('PF-COMBO-06', 'Weekend Seafood Mix', 'Combos', 'A varied seafood selection prepared for weekend cooking.', 3000, 'per combo', '/images/products/fresh-fish.jpg'),
            ('PF-KITCHEN-01', 'Grilled Tilapia Meal', 'Kitchen', 'A freshly grilled tilapia meal, served with a choice of sides.', 1450, 'per serving', '/images/categories/kitchen/grilled-tilapia.jpg'),
            ('PF-KITCHEN-02', 'Fish and Chips', 'Kitchen', 'Crisp golden chips served with freshly prepared fish.', 1050, 'per serving', '/images/categories/kitchen/fish-and-chips.jpg'),
            ('PF-KITCHEN-03', 'Pan-Seared Nile Perch', 'Kitchen', 'Tender Nile perch, pan-seared and served ready to enjoy.', 1650, 'per serving', '/images/categories/kitchen/pan-seared-perch.jpg'),
            ('PF-KITCHEN-04', 'Crispy Fish Fillet Plate', 'Kitchen', 'A golden fish fillet plate prepared fresh to order.', 1250, 'per serving', '/images/products/fish-cuts.jpg'),
            ('PF-KITCHEN-05', 'Seafood Rice Bowl', 'Kitchen', 'A hearty seafood bowl with seasoned rice and fresh vegetables.', 1350, 'per serving', '/images/products/kitchen-meal.jpg'),
            ('PF-KITCHEN-06', 'Family Fish Platter', 'Kitchen', 'A prepared fish platter designed for sharing.', 2400, 'per platter', '/images/products/family-combo.jpg'),
            ('PF-DRINK-01', 'Tropical Fruit Cooler', 'Drinks', 'A chilled fruit cooler with a bright, tropical finish.', 280, 'per bottle', '/images/categories/drinks/tropical-cooler.jpg'),
            ('PF-DRINK-02', 'Orange Sunrise Juice', 'Drinks', 'A bright orange juice served chilled.', 300, 'per bottle', '/images/categories/drinks/orange-juice.jpg'),
            ('PF-DRINK-03', 'Iced Hibiscus Cooler', 'Drinks', 'A refreshing hibiscus cooler with a hint of citrus.', 280, 'per glass', '/images/categories/drinks/hibiscus-cooler.jpg'),
            ('PF-DRINK-04', 'Tropical Smoothie', 'Drinks', 'A smooth tropical fruit blend, served cold.', 350, 'per bottle', '/images/categories/drinks/tropical-smoothie.jpg'),
            ('PF-DRINK-05', 'Lemon Mint Cooler', 'Drinks', 'A cool lemon and mint drink for a refreshing pairing.', 280, 'per glass', '/images/categories/drinks/lemon-mint.jpg'),
            ('PF-DRINK-06', 'Passion Fruit Juice', 'Drinks', 'A chilled passion fruit juice with a tangy finish.', 300, 'per bottle', '/images/categories/drinks/passion-fruit.jpg'),
        ]
        if not catalog_seeding_enabled or not seed_initial_catalog_content:
            category_products = []
        seeded_products_by_sku = {sku: details for sku, *details in category_products}
        legacy_skus = [sku.replace('PF-', 'DEMO-', 1) for sku, *_ in category_products]
        legacy_products = Product.query.filter(Product.sku.in_(legacy_skus)).all()
        existing_skus = {sku for (sku,) in Product.query.with_entities(Product.sku).all()}
        for product in legacy_products:
            category_sku = product.sku.replace('DEMO-', 'PF-', 1)
            if category_sku in existing_skus:
                product.is_available = False
                product.stock_quantity = 0
                continue
            product.sku = category_sku
            product.description = seeded_products_by_sku[category_sku][2]
            product.specifications = 'Prepared and packed for customer orders.'
            if product.category == 'Kitchen' and not product.serving_sizes:
                product.serving_sizes = json.dumps(['1 Person', '2–3 People', '4–5 People', '6–7 People'])
            existing_skus.add(category_sku)

        db.session.flush()
        for category in ('Fish Butchery', 'Combos', 'Kitchen', 'Drinks'):
            category_stock = Product.query.filter(
                db.func.lower(Product.category) == category.lower(),
                Product.is_available.is_(True),
                Product.stock_quantity > 0,
            ).count()
            for sku, name, product_category, description, price, unit, image_url in category_products:
                if product_category != category or category_stock >= 3 or sku in existing_skus:
                    continue
                db.session.add(Product(
                    sku=sku,
                    name=name,
                    description=description,
                    specifications='Prepared and packed for customer orders.',
                    category=product_category,
                    selling_price=price,
                    unit=unit,
                    image_url=image_url,
                    stock_quantity=20,
                    minimum_stock=2,
                    is_available=True,
                    serving_sizes=json.dumps(['1 Person', '2–3 People', '4–5 People', '6–7 People']) if product_category == 'Kitchen' else '',
                ))
                existing_skus.add(sku)
                category_stock += 1


        if seed_initial_catalog_content and Offer.query.count() == 0:
            first_product = Product.query.first()
            db.session.add_all([
                Offer(
                    title='Fresh Tilapia Special',
                    description='Special prices on selected fresh tilapia.',
                    product_id=first_product.id if first_product else None,
                    image_url='https://images.unsplash.com/photo-1544943910-4c1dc44aab77?auto=format&fit=crop&w=900&q=80',
                    badge='OFFER 01',
                    discount_type='percentage',
                    discount_value=10,
                    original_price=850,
                    promo_price=760,
                    is_published=True,
                ),
                Offer(
                    title='Family Fish Combo',
                    description='Enjoy our family fish selection.',
                    product_id=first_product.id if first_product else None,
                    image_url='https://images.unsplash.com/photo-1515516969-d4008cc6241a?auto=format&fit=crop&w=900&q=80',
                    badge='OFFER 02',
                    discount_type='percentage',
                    discount_value=12,
                    original_price=2400,
                    promo_price=2100,
                    is_published=True,
                ),
                Offer(
                    title='Weekend Specials',
                    description='Discover our latest weekend offers.',
                    product_id=first_product.id if first_product else None,
                    image_url='https://images.unsplash.com/photo-1510130387422-82bed34b37e9?auto=format&fit=crop&w=900&q=80',
                    badge='OFFER 03',
                    discount_type='percentage',
                    discount_value=15,
                    original_price=1200,
                    promo_price=1020,
                    is_published=True,
                ),
            ])

        active_deals = [
            ('Fresh Tilapia Special', 'A fresh lake tilapia special for everyday family meals.', 'Fish Butchery', 850, 760, '/images/products/fresh-fish.jpg'),
            ('Family Seafood Combo', 'A generous seafood combo prepared for sharing.', 'Combos', 2400, 2100, '/images/categories/combos/family-feast.jpg'),
            ('Seafood Kitchen Meal Deal', 'A satisfying prepared seafood meal with a choice of sides.', 'Kitchen', 1450, 1250, '/images/categories/kitchen/grilled-tilapia.jpg'),
        ]
        deal_now = datetime.utcnow()
        deal_expiry = deal_now + timedelta(days=30)
        if seed_initial_catalog_content:
            for deal_index, (title, description, category_name, original_price, promo_price, image_url) in enumerate(active_deals):
                if Offer.query.filter_by(title=title).first():
                    continue
                product = Product.query.filter(db.func.lower(Product.category) == category_name.lower()).first()
                db.session.add(Offer(
                    product_id=product.id if product else None,
                    title=title,
                    description=description,
                    image_url=image_url,
                    badge=f'DEAL {deal_index + 1}',
                    discount_type='percentage',
                    discount_value=round((1 - promo_price / original_price) * 100),
                    original_price=original_price,
                    promo_price=promo_price,
                    start_date=deal_now,
                    expiry_date=deal_expiry,
                    cta_label='View Deal',
                    cta_url='#deals',
                    is_published=True,
                ))

        if seed_initial_catalog_content and Category.query.count() == 0:
            default_categories = [
                Category(name=FISH_BUTCHERIES, image_url='https://images.unsplash.com/photo-1544943910-4c1dc44aab77?auto=format&fit=crop&w=900&q=80', display_order=0, is_active=True, show_on_homepage=True),
                Category(name=FISH_AND_CRAFT_KITCHEN, image_url='https://images.unsplash.com/photo-1559847844-5315695dadae?auto=format&fit=crop&w=900&q=80', display_order=1, is_active=True, show_on_homepage=True),
                Category(name='Combos & Snacks', image_url='https://images.unsplash.com/photo-1546173159-315724a31696?auto=format&fit=crop&w=900&q=80', display_order=2, is_active=True, show_on_homepage=True),
                Category(name='Others', image_url='/images/products/fresh-fish.jpg', display_order=3, is_active=True, show_on_homepage=True),
            ]
            db.session.add_all(default_categories)

        if seed_initial_catalog_content and Category.query.filter(db.func.lower(Category.name) == 'others').first() is None:
            db.session.add(Category(
                name='Others',
                image_url='/images/products/fresh-fish.jpg',
                display_order=3,
                is_active=True,
                show_on_homepage=True,
            ))

        if seed_initial_catalog_content:
            migrate_fish_kraft_category_name()
        if os.getenv('PAZURI_MIGRATE_CATEGORY_DISPLAY_NAMES', 'false').strip().lower() in {
            '1', 'true', 'yes', 'on',
        }:
            migrate_category_display_names(db)
        if seed_initial_catalog_content:
            reconcile_approved_categories(db)
        db.session.commit()

        if seed_initial_catalog_content and catalog_seeding_enabled:
            seed_delivery_locations(db)

    # Bootstrap initial admin user from environment variables
    def get_allowed_admin_emails_local():
        configured = os.getenv('ADMIN_ALLOWED_EMAILS', '')
        emails = {item.strip().lower() for item in configured.split(',') if item.strip()}
        initial_email = os.getenv('INITIAL_ADMIN_EMAIL', '').strip().lower()
        if initial_email:
            emails.add(initial_email)
        default_emails = {'ien@gmail.com', 'dickson@gmail.com', 'noah@gmail.com'}
        return emails or default_emails

    def bootstrap_admin():
        """Create initial admin user from INITIAL_ADMIN_EMAIL and INITIAL_ADMIN_PASSWORD env vars."""
        initial_email = os.getenv('INITIAL_ADMIN_EMAIL')
        initial_password = os.getenv('INITIAL_ADMIN_PASSWORD')
        if not initial_email or not initial_password:
            return
        email = initial_email.strip().lower()
        if email not in get_allowed_admin_emails_local():
            return
        existing = AdminUser.query.filter_by(email=email).first()
        if existing:
            # Ensure existing admin has correct role and is active
            if existing.role != 'administrator':
                existing.role = 'administrator'
            db.session.commit()
            return
        # Create new admin user
        from werkzeug.security import generate_password_hash
        admin = AdminUser(
            email=email,
            full_name='Pazuri Administrator',
            role='administrator',
            password_hash=generate_password_hash(initial_password),
        )
        db.session.add(admin)
        db.session.commit()

    # Call bootstrap within app context
    with app.app_context():
        bootstrap_admin()

    app.register_blueprint(products_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(orders_bp)
    app.register_blueprint(notifications_bp)
    app.register_blueprint(content_bp)
    app.register_blueprint(offers_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(whatsapp_bp)
    app.register_blueprint(categories_bp)
    app.register_blueprint(deals_bp)
    app.register_blueprint(delivery_bp)
    app.register_blueprint(settings_bp)
    app.register_blueprint(security_bp)
    app.register_blueprint(blog_bp)
    app.register_blueprint(customer_auth_bp)
    app.register_blueprint(loyalty_bp)
    app.register_blueprint(legal_bp)
    app.register_blueprint(wallet_bp)
    app.register_blueprint(menu_posters_bp)
    app.register_blueprint(kopokopo_bp)
    app.register_blueprint(kopokopo_webhook_bp)

    # Initialize and start payment polling service for webhook-independent payment confirmation
    if _is_production_runtime():
        from app.payments.kopokopo.polling import start_payment_polling
        start_payment_polling(app)
        app.logger.info("Kopo Kopo payment polling service started for production")
    else:
        app.logger.info("Kopo Kopo payment polling service disabled (non-production environment)")

    @app.route('/api/health')
    def health():
        """Liveness probe - basic application health"""
        try:
            with db.engine.connect() as connection:
                connection.execute(text('SELECT 1'))
            return jsonify({
                'status': 'ok',
                'primary': 'healthy',
                'timestamp': datetime.utcnow().isoformat(),
                'version': os.getenv('APP_VERSION', 'unknown')
            })
        except SQLAlchemyError as error:
            app.logger.warning('Database liveness check failed (%s).', type(error).__name__)
            return jsonify({
                'status': 'degraded',
                'primary': 'offline',
                'error': 'Database temporarily unavailable.',
            }), 503

    @app.route('/api/health/ready')
    def health_ready():
        """Readiness probe - checks if application can serve traffic"""
        checks = {
            'database': False,
            'tables': False,
            'admin_user': False,
        }
        errors = []

        # Check database connection with retry
        max_retries = 3
        for attempt in range(max_retries):
            try:
                with db.engine.connect() as connection:
                    connection.execute(text('SELECT 1'))
                checks['database'] = True
                break
            except SQLAlchemyError as error:
                if attempt == max_retries - 1:
                    errors.append(f'Database unavailable ({type(error).__name__}).')
                else:
                    import time
                    time.sleep(0.5 * (attempt + 1))

        if checks['database']:
            try:
                inspector = inspect(db.engine)
                required_tables = {'admin_users', 'admin_tokens', 'customers', 'loyalty_accounts', 'products', 'orders', 'rate_limit_buckets'}
                tables = set(inspector.get_table_names())
                missing = sorted(required_tables - tables)
                if not missing:
                    checks['tables'] = True
                else:
                    errors.append(f'Missing tables: {missing}')

                # Check at least one admin user exists
                admin_count = AdminUser.query.count()
                if admin_count > 0:
                    checks['admin_user'] = True
                else:
                    errors.append('No admin users configured')
            except SQLAlchemyError as error:
                errors.append(f'Database table check failed ({type(error).__name__}).')

        all_healthy = all(checks.values())
        status_code = 200 if all_healthy else 503

        return jsonify({
            'status': 'ok' if all_healthy else 'not_ready',
            'checks': checks,
            'errors': errors,
            'timestamp': datetime.utcnow().isoformat(),
        }), status_code

    @app.route('/api/health/app')
    def health_app():
        return jsonify({'status': 'ok', 'application': 'healthy', 'timestamp': datetime.utcnow().isoformat()})

    @app.route('/api/health/db')
    def health_db():
        try:
            with db.engine.connect() as connection:
                connection.execute(text('SELECT 1'))
            inspector = inspect(db.engine)
            required_tables = {'admin_users', 'admin_tokens', 'customers', 'loyalty_accounts', 'products', 'orders', 'rate_limit_buckets'}
            tables = set(inspector.get_table_names())
            missing = sorted(required_tables - tables)
            if missing:
                return jsonify({'status': 'degraded', 'database': 'connected', 'missing_tables': missing}), 503
            return jsonify({'status': 'ok', 'database': 'connected', 'required_tables': 'present', 'timestamp': datetime.utcnow().isoformat()})
        except SQLAlchemyError as error:
            app.logger.warning('Database readiness check failed (%s).', type(error).__name__)
            return jsonify({
                'status': 'degraded',
                'database': 'offline',
                'error': 'Database temporarily unavailable.',
            }), 503

    @app.errorhandler(DBAPIError)
    def handle_database_error(error):
        if error.connection_invalidated:
            app.logger.warning('Database connection invalidated; request was not retried.')
            return jsonify({'error': 'Database temporarily unavailable.'}), 503
        app.logger.error('Database operation failed (%s).', type(error).__name__)
        return jsonify({'error': 'Database operation failed.'}), 500

    # Global error handlers
    @app.errorhandler(413)
    def request_too_large(error):
        return jsonify({'error': 'Request is too large.'}), 413

    @app.errorhandler(404)
    def not_found_error(error):
        return jsonify({'error': 'Resource not found'}), 404

    @app.errorhandler(500)
    def internal_error(error):
        db.session.rollback()
        app.logger.error(f'Internal server error: {error}')
        return jsonify({'error': 'Internal server error'}), 500

    @app.errorhandler(HTTPException)
    def handle_http_exception(error):
        response = error.get_response()
        response.data = app.json.dumps({'error': error.description})
        response.content_type = 'application/json'
        return response

    @app.errorhandler(Exception)
    def handle_exception(error):
        db.session.rollback()
        app.logger.exception(f'Unhandled exception: {error}')
        return jsonify({'error': 'An unexpected error occurred'}), 500

    return app


app = create_app()
# Deploy trigger Sun 29 Nov 2026 05:32:49 PM EAT
