import os
from dotenv import load_dotenv
import json
from datetime import datetime, timedelta

from flask import Flask, jsonify, request
from werkzeug.exceptions import HTTPException
from flask_cors import CORS
from sqlalchemy import inspect, text
from sqlalchemy import create_engine
from werkzeug.security import generate_password_hash

from app.config import Config
from app.extensions import db
from app.models import (
    AdminUser, AdminSession, Category, Customer, Deal, HeroContent, LoyaltyAccount, LoyaltyConsent, LoyaltyRedemption,
    LoyaltySettings, LoyaltyTransaction, MpesaConfig, MpesaTransaction, Offer,
    Order, OrderItem, OrderStatusUpdate, Product, Promotion, RechargeRequest, Sale, SaleItem,
    StockMovement, WalletAccount, WalletTransaction, WhatsAppMessage
)

from app.routes.admin import admin_bp
from app.routes.auth import auth_bp
from app.routes.content import content_bp
from app.routes.customer_auth import customer_auth_bp
from app.routes.deals import deals_bp
from app.routes.loyalty import loyalty_bp
from app.routes.mpesa import mpesa_bp
from app.routes.offers import offers_bp
from app.routes.orders import orders_bp
from app.routes.products import products_bp
from app.routes.promotions import promotions_bp
from app.routes.settings import settings_bp
from app.routes.wallet import wallet_bp
from app.routes.whatsapp import whatsapp_bp
from app.routes.categories import categories_bp
from app.routes.blog import blog_bp


def ensure_schema_compatibility():
    inspector = inspect(db.engine)
    tables = set(inspector.get_table_names())

    if 'customers' in tables:
        customer_columns = {column['name'] for column in inspector.get_columns('customers')}
        for column_name, ddl in {
            'pin_hash': 'ALTER TABLE customers ADD COLUMN pin_hash VARCHAR(255)',
            'auth_token': 'ALTER TABLE customers ADD COLUMN auth_token VARCHAR(255)',
            'is_active': 'ALTER TABLE customers ADD COLUMN is_active BOOLEAN DEFAULT TRUE',
            'updated_at': 'ALTER TABLE customers ADD COLUMN updated_at TIMESTAMP',
        }.items():
            if column_name not in customer_columns:
                with db.engine.begin() as conn:
                    conn.execute(text(ddl))

    if 'loyalty_accounts' in tables:
        loyalty_columns = {column['name'] for column in inspector.get_columns('loyalty_accounts')}
        for column_name, ddl in {
            'customer_id': 'ALTER TABLE loyalty_accounts ADD COLUMN customer_id INTEGER',
            'customer_name': 'ALTER TABLE loyalty_accounts ADD COLUMN customer_name VARCHAR(200)',
            'phone': 'ALTER TABLE loyalty_accounts ADD COLUMN phone VARCHAR(80)',
        }.items():
            if column_name not in loyalty_columns:
                with db.engine.begin() as conn:
                    conn.execute(text(ddl))

    if 'loyalty_settings' in tables:
        settings_columns = {
            column['name']: column
            for column in inspector.get_columns('loyalty_settings')
        }
        for column_name, ddl in {
            'points_per_kes': 'ALTER TABLE loyalty_settings ADD COLUMN points_per_kes FLOAT DEFAULT 1.0',
            'point_value_kes': 'ALTER TABLE loyalty_settings ADD COLUMN point_value_kes FLOAT DEFAULT 100.0',
            'min_redemption_points': 'ALTER TABLE loyalty_settings ADD COLUMN min_redemption_points INTEGER DEFAULT 1',
            'max_redemption_percent': 'ALTER TABLE loyalty_settings ADD COLUMN max_redemption_percent FLOAT DEFAULT 100.0',
            'min_order_for_points': 'ALTER TABLE loyalty_settings ADD COLUMN min_order_for_points FLOAT DEFAULT 0.0',
            'points_expire_days': 'ALTER TABLE loyalty_settings ADD COLUMN points_expire_days INTEGER DEFAULT 365',
            'earn_on_discounted': 'ALTER TABLE loyalty_settings ADD COLUMN earn_on_discounted BOOLEAN DEFAULT TRUE',
            'earn_on_redeemed_portion': 'ALTER TABLE loyalty_settings ADD COLUMN earn_on_redeemed_portion BOOLEAN DEFAULT FALSE',
            'programme_active': 'ALTER TABLE loyalty_settings ADD COLUMN programme_active BOOLEAN DEFAULT TRUE',
        }.items():
            if column_name not in settings_columns:
                with db.engine.begin() as conn:
                    conn.execute(text(ddl))

        legacy_key = settings_columns.get('key')
        if legacy_key and not legacy_key['nullable']:
            with db.engine.begin() as conn:
                has_settings = conn.execute(
                    text('SELECT 1 FROM loyalty_settings LIMIT 1')
                ).first()
                if not has_settings:
                    legacy_value = settings_columns.get('value')
                    if legacy_value:
                        conn.execute(text(
                            'INSERT INTO loyalty_settings ("key", "value") VALUES (:key, :value)'
                        ), {'key': 'default', 'value': ''})
                    else:
                        conn.execute(text(
                            'INSERT INTO loyalty_settings ("key") VALUES (:key)'
                        ), {'key': 'default'})

    if 'products' in tables:
        product_columns = {column['name'] for column in inspector.get_columns('products')}
        if 'specifications' not in product_columns:
            with db.engine.begin() as conn:
                conn.execute(text("ALTER TABLE products ADD COLUMN specifications TEXT DEFAULT ''"))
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

    if 'admin_sessions' in tables:
        session_columns = {column['name'] for column in inspector.get_columns('admin_sessions')}
        if 'admin_id' not in session_columns:
            with db.engine.begin() as conn:
                conn.execute(text(
                    'ALTER TABLE admin_sessions ADD COLUMN admin_id INTEGER REFERENCES admin_users(id)'
                ))
        if 'token' not in session_columns:
            with db.engine.begin() as conn:
                conn.execute(text(
                    'ALTER TABLE admin_sessions ADD COLUMN token VARCHAR(255)'
                ))
        if 'expires_at' not in session_columns:
            with db.engine.begin() as conn:
                conn.execute(text(
                    'ALTER TABLE admin_sessions ADD COLUMN expires_at TIMESTAMP WITHOUT TIME ZONE'
                ))
        if 'created_at' not in session_columns:
            with db.engine.begin() as conn:
                conn.execute(text(
                    'ALTER TABLE admin_sessions ADD COLUMN created_at TIMESTAMP WITHOUT TIME ZONE DEFAULT CURRENT_TIMESTAMP'
                ))
        for column_name, ddl in {
            'admin_user_id': 'ALTER TABLE admin_sessions ADD COLUMN admin_user_id INTEGER REFERENCES admin_users(id)',
            'token_hash': 'ALTER TABLE admin_sessions ADD COLUMN token_hash VARCHAR(255)',
            'revoked_at': 'ALTER TABLE admin_sessions ADD COLUMN revoked_at TIMESTAMP WITHOUT TIME ZONE',
        }.items():
            if column_name not in session_columns:
                with db.engine.begin() as conn:
                    conn.execute(text(ddl))
        if db.engine.dialect.name == 'postgresql':
            with db.engine.begin() as conn:
                conn.execute(text('ALTER TABLE admin_sessions ALTER COLUMN admin_user_id DROP NOT NULL'))
                conn.execute(text('ALTER TABLE admin_sessions ALTER COLUMN token_hash DROP NOT NULL'))

    if 'hero_content' in tables:
        hero_columns = {column['name'] for column in inspector.get_columns('hero_content')}
        if 'sort_order' not in hero_columns:
            with db.engine.begin() as conn:
                conn.execute(text('ALTER TABLE hero_content ADD COLUMN sort_order INTEGER DEFAULT 0'))
        for column_name, ddl in {
            'description': "ALTER TABLE hero_content ADD COLUMN description VARCHAR(500) DEFAULT ''",
            'cta_label': "ALTER TABLE hero_content ADD COLUMN cta_label VARCHAR(80) DEFAULT ''",
            'cta_url': "ALTER TABLE hero_content ADD COLUMN cta_url VARCHAR(500) DEFAULT ''",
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
        for order in Order.query.filter(Order.tracking_number.is_(None)).all():
            order.tracking_number = f"PAZ-{order.created_at.strftime('%Y%m%d') if order.created_at else datetime.utcnow().strftime('%Y%m%d')}-{order.id:06d}"
        db.session.commit()

    if 'wallet_accounts' not in tables:
        with db.engine.begin() as conn:
            conn.execute(text('''
                CREATE TABLE wallet_accounts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    customer_id INTEGER UNIQUE NOT NULL REFERENCES customers(id),
                    balance REAL DEFAULT 0.0,
                    total_deposited REAL DEFAULT 0.0,
                    total_spent REAL DEFAULT 0.0,
                    is_active BOOLEAN DEFAULT 1,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            '''))

    if 'wallet_transactions' not in tables:
        with db.engine.begin() as conn:
            conn.execute(text('''
                CREATE TABLE wallet_transactions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    account_id INTEGER NOT NULL REFERENCES wallet_accounts(id),
                    transaction_type VARCHAR(50) NOT NULL,
                    amount REAL NOT NULL,
                    balance_after REAL NOT NULL,
                    reference_type VARCHAR(50),
                    reference_id VARCHAR(120),
                    description TEXT DEFAULT '',
                    status VARCHAR(40) DEFAULT 'completed',
                    admin_id INTEGER REFERENCES admin_users(id),
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            '''))

    if 'recharge_requests' not in tables:
        with db.engine.begin() as conn:
            conn.execute(text('''
                CREATE TABLE recharge_requests (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    customer_id INTEGER NOT NULL REFERENCES customers(id),
                    amount REAL NOT NULL,
                    payment_reference VARCHAR(200),
                    payment_method VARCHAR(80) DEFAULT 'M-Pesa',
                    status VARCHAR(40) DEFAULT 'pending',
                    admin_note TEXT DEFAULT '',
                    approved_by INTEGER REFERENCES admin_users(id),
                    approved_at TIMESTAMP,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            '''))

    # New tables for promotions, loyalty, M-Pesa (use SQLAlchemy models for dialect-aware creation)
    # Raw SQL creation is SQLite-specific; rely on db.create_all() for PostgreSQL
    new_tables_sqlite = {
        'promotions': '''
            CREATE TABLE IF NOT EXISTS promotions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title VARCHAR(200) NOT NULL,
                description TEXT DEFAULT '',
                image_url VARCHAR(500) DEFAULT '',
                badge VARCHAR(80) DEFAULT 'PROMOTION',
                discount_type VARCHAR(40) DEFAULT 'percentage',
                discount_value FLOAT DEFAULT 0.0,
                product_ids TEXT DEFAULT '[]',
                category_ids TEXT DEFAULT '[]',
                original_price FLOAT DEFAULT 0.0,
                promo_price FLOAT DEFAULT 0.0,
                start_date TIMESTAMP,
                end_date TIMESTAMP,
                is_active BOOLEAN DEFAULT 1,
                is_featured BOOLEAN DEFAULT 0,
                display_order INTEGER DEFAULT 0,
                cta_label VARCHAR(80) DEFAULT 'View Offer',
                cta_url VARCHAR(500) DEFAULT '#shop',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''',
        'loyalty_accounts': '''
            CREATE TABLE IF NOT EXISTS loyalty_accounts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                customer_name VARCHAR(200),
                phone VARCHAR(80) UNIQUE NOT NULL,
                email VARCHAR(200),
                available_points INTEGER DEFAULT 0,
                total_earned INTEGER DEFAULT 0,
                total_redeemed INTEGER DEFAULT 0,
                is_active BOOLEAN DEFAULT 1,
                last_activity_at TIMESTAMP,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''',
        'loyalty_transactions': '''
            CREATE TABLE IF NOT EXISTS loyalty_transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                account_id INTEGER NOT NULL REFERENCES loyalty_accounts(id),
                transaction_type VARCHAR(40) NOT NULL,
                points INTEGER NOT NULL,
                balance_after INTEGER NOT NULL,
                reference_type VARCHAR(40),
                reference_id VARCHAR(120),
                description TEXT DEFAULT '',
                order_amount FLOAT,
                admin_id INTEGER,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''',
        'loyalty_redemptions': '''
            CREATE TABLE IF NOT EXISTS loyalty_redemptions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                account_id INTEGER NOT NULL REFERENCES loyalty_accounts(id),
                order_id INTEGER REFERENCES orders(id),
                points_reserved INTEGER NOT NULL,
                monetary_value FLOAT NOT NULL,
                status VARCHAR(40) DEFAULT 'pending',
                expires_at TIMESTAMP NOT NULL,
                confirmed_at TIMESTAMP,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''',
        'loyalty_settings': '''
            CREATE TABLE IF NOT EXISTS loyalty_settings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                key VARCHAR(100) UNIQUE NOT NULL,
                value TEXT DEFAULT '',
                description TEXT DEFAULT '',
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''',
        'loyalty_consent': '''
            CREATE TABLE IF NOT EXISTS loyalty_consent (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                account_id INTEGER NOT NULL REFERENCES loyalty_accounts(id),
                terms_version VARCHAR(40) DEFAULT '1.0',
                accepted BOOLEAN DEFAULT 0,
                accepted_at TIMESTAMP,
                ip_address VARCHAR(80),
                user_agent TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''',
        'deals': '''
            CREATE TABLE IF NOT EXISTS deals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title VARCHAR(200) NOT NULL,
                description TEXT DEFAULT '',
                image_url VARCHAR(500) DEFAULT '',
                deal_type VARCHAR(80) DEFAULT 'bundle',
                original_price FLOAT DEFAULT 0.0,
                deal_price FLOAT DEFAULT 0.0,
                discount_info VARCHAR(200) DEFAULT '',
                product_ids TEXT DEFAULT '[]',
                start_date TIMESTAMP,
                end_date TIMESTAMP,
                is_active BOOLEAN DEFAULT 1,
                is_featured BOOLEAN DEFAULT 0,
                display_order INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''',
        'mpesa_transactions': '''
            CREATE TABLE IF NOT EXISTS mpesa_transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                order_id INTEGER REFERENCES orders(id),
                loyalty_redemption_id INTEGER REFERENCES loyalty_redemptions(id),
                phone VARCHAR(20) NOT NULL,
                customer_name VARCHAR(200),
                amount FLOAT NOT NULL,
                account_reference VARCHAR(100) DEFAULT 'PAZURI',
                transaction_desc VARCHAR(200) DEFAULT 'Pazuri Fish Order',
                checkout_request_id VARCHAR(100) UNIQUE,
                merchant_request_id VARCHAR(100),
                mpesa_receipt_number VARCHAR(100),
                transaction_date TIMESTAMP,
                result_code INTEGER,
                result_desc TEXT,
                callback_data TEXT,
                status VARCHAR(40) DEFAULT 'initiated',
                retry_count INTEGER DEFAULT 0,
                last_retry_at TIMESTAMP,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                completed_at TIMESTAMP
            )
        ''',
        'mpesa_config': '''
            CREATE TABLE IF NOT EXISTS mpesa_config (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                key VARCHAR(100) UNIQUE NOT NULL,
                value_encrypted TEXT NOT NULL,
                description TEXT DEFAULT '',
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''',
    }

    # Only run raw SQLite DDL for SQLite databases
    dialect = db.engine.dialect.name
    if dialect == 'sqlite':
        for table_name, ddl in new_tables_sqlite.items():
            if table_name not in tables:
                with db.engine.begin() as conn:
                    conn.execute(text(ddl))


def create_app():
    load_dotenv()
    app = Flask(__name__)
    app.config.from_object(Config)
    if os.getenv('PYTEST_CURRENT_TEST'):
        app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///:memory:'
    if app.config['SQLALCHEMY_DATABASE_URI'].startswith(('postgresql://', 'postgresql+')):
        app.config['SQLALCHEMY_ENGINE_OPTIONS'] = {
            'pool_pre_ping': True,
            'pool_recycle': 300,
        }

    db.init_app(app)

    cors_origins = [
        'https://pazurifish.com',
        'https://www.pazurifish.com',
    ]
    if app.debug or os.getenv('FLASK_ENV') == 'development':
        cors_origins.extend([
            'http://localhost:5173',
            'http://localhost:4173',
            'http://localhost:4174',
            'http://127.0.0.1:5173',
            'http://127.0.0.1:4173',
        ])

    CORS(
        app,
        resources={r'/api/*': {
            'origins': cors_origins,
            'methods': ['GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'OPTIONS'],
            'allow_headers': ['Content-Type', 'Authorization', 'Accept', 'X-Requested-With'],
            'supports_credentials': False,
            'max_age': 86400,
        }}
    )

    @app.after_request
    def log_api_requests(response):
        if request.path.startswith('/api/') and (response.status_code >= 400 or request.method != 'GET'):
            app.logger.warning(
                'API request completed method=%s path=%s status=%s origin=%s',
                request.method,
                request.path,
                response.status_code,
                request.headers.get('Origin', '-'),
            )
        return response

    @app.errorhandler(Exception)
    def handle_unexpected_error(error):
        if isinstance(error, HTTPException):
            response = jsonify({'error': error.description}), error.code
        else:
            app.logger.exception(
                'Unhandled API exception method=%s path=%s origin=%s',
                request.method,
                request.path,
                request.headers.get('Origin', '-'),
            )
            response = jsonify({'error': 'Internal server error'}), 500
        return response

    with app.app_context():
        db.create_all()
        ensure_schema_compatibility()

        for kitchen_product in Product.query.filter(db.func.lower(Product.category) == 'kitchen').all():
            if not kitchen_product.serving_sizes:
                kitchen_product.serving_sizes = json.dumps(['1 Person', '2–3 People', '4–5 People', '6–7 People'])
        db.session.commit()

        if Product.query.count() == 0:
            default_products = [
                Product(
                    sku='PF-001',
                    name='Fresh Whole Tilapia',
                    description='Fresh whole tilapia, selected for your table.',
                    specifications='Lake Victoria fresh catch; ideal for grilling, frying and stews; locally sourced.',
                    category='Raw Fish Butchery',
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
                    category='Others',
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
                    category='Raw Fish Butchery',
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
                    category='Raw Fish Butchery',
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
                    category='Fish & Craft Kitchen',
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
                    category='Fish & Craft Kitchen',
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
                    category='Raw Fish Butchery',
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
            ('PF-FISH-01', 'Fresh Whole Tilapia', 'Raw Fish Butchery', 'Whole Lake Victoria tilapia, cleaned and prepared to order.', 760, 'per kg', '/images/categories/fish-butchery/tilapia.jpg'),
            ('PF-FISH-02', 'Fresh Nile Perch Fillet', 'Raw Fish Butchery', 'Boneless Nile perch fillet, portioned for easy cooking.', 1250, 'per kg', '/images/categories/fish-butchery/nile-perch.jpg'),
            ('PF-FISH-03', 'Fresh Fish Cuts', 'Raw Fish Butchery', 'A selection of fresh fish cuts, ready for your preferred recipe.', 850, 'per kg', '/images/categories/fish-butchery/fish-cuts.jpg'),
            ('PF-COMBO-01', 'Family Seafood Feast', 'Combos', 'A shareable seafood selection with fresh fish and sides.', 3200, 'per combo', '/images/categories/combos/family-feast.jpg'),
            ('PF-COMBO-02', 'Tilapia and Perch Duo', 'Combos', 'A fresh pairing of tilapia and Nile perch for the table.', 2800, 'per combo', '/images/categories/combos/grill-box.jpg'),
            ('PF-COMBO-03', 'Grill Night Seafood Box', 'Combos', 'A mix of grill-ready seafood portions for a family meal.', 3500, 'per box', '/images/categories/combos/supper-bundle.jpg'),
            ('PF-COMBO-04', 'Fish Supper Bundle', 'Combos', 'Fresh fish portions paired with a classic side.', 1950, 'per combo', '/images/products/fish-and-chips.jpg'),
            ('PF-COMBO-05', 'Lake Catch Sharing Pack', 'Combos', 'A selection of Lake Victoria fish cuts to share.', 2600, 'per pack', '/images/products/family-combo.jpg'),
            ('PF-COMBO-06', 'Weekend Seafood Mix', 'Combos', 'A varied seafood selection prepared for weekend cooking.', 3000, 'per combo', '/images/products/fresh-fish.jpg'),
            ('PF-KITCHEN-01', 'Grilled Tilapia Meal', 'Fish & Craft Kitchen', 'A freshly grilled tilapia meal, served with a choice of sides.', 1450, 'per serving', '/images/categories/kitchen/grilled-tilapia.jpg'),
            ('PF-KITCHEN-02', 'Fish and Chips', 'Fish & Craft Kitchen', 'Crisp golden chips served with freshly prepared fish.', 1050, 'per serving', '/images/categories/kitchen/fish-and-chips.jpg'),
            ('PF-KITCHEN-03', 'Pan-Seared Nile Perch', 'Fish & Craft Kitchen', 'Tender Nile perch, pan-seared and served ready to enjoy.', 1650, 'per serving', '/images/categories/kitchen/pan-seared-perch.jpg'),
            ('PF-KITCHEN-04', 'Crispy Fish Fillet Plate', 'Fish & Craft Kitchen', 'A golden fish fillet plate prepared fresh to order.', 1250, 'per serving', '/images/products/fish-cuts.jpg'),
            ('PF-KITCHEN-05', 'Seafood Rice Bowl', 'Fish & Craft Kitchen', 'A hearty seafood bowl with seasoned rice and fresh vegetables.', 1350, 'per serving', '/images/products/kitchen-meal.jpg'),
            ('PF-KITCHEN-06', 'Family Fish Platter', 'Fish & Craft Kitchen', 'A prepared fish platter designed for sharing.', 2400, 'per platter', '/images/products/family-combo.jpg'),
            ('PF-DRINK-01', 'Tropical Fruit Cooler', 'Others', 'A chilled fruit cooler with a bright, tropical finish.', 280, 'per bottle', '/images/categories/drinks/tropical-cooler.jpg'),
            ('PF-DRINK-02', 'Orange Sunrise Juice', 'Others', 'A bright orange juice served chilled.', 300, 'per bottle', '/images/categories/drinks/orange-juice.jpg'),
            ('PF-DRINK-03', 'Iced Hibiscus Cooler', 'Others', 'A refreshing hibiscus cooler with a hint of citrus.', 280, 'per glass', '/images/categories/drinks/hibiscus-cooler.jpg'),
            ('PF-DRINK-04', 'Tropical Smoothie', 'Others', 'A smooth tropical fruit blend, served cold.', 350, 'per bottle', '/images/categories/drinks/tropical-smoothie.jpg'),
            ('PF-DRINK-05', 'Lemon Mint Cooler', 'Others', 'A cool lemon and mint drink for a refreshing pairing.', 280, 'per glass', '/images/categories/drinks/lemon-mint.jpg'),
            ('PF-DRINK-06', 'Passion Fruit Juice', 'Others', 'A chilled passion fruit juice with a tangy finish.', 300, 'per bottle', '/images/categories/drinks/passion-fruit.jpg'),
        ]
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
            if product.category == 'Fish & Craft Kitchen' and not product.serving_sizes:
                product.serving_sizes = json.dumps(['1 Person', '2–3 People', '4–5 People', '6–7 People'])
            existing_skus.add(category_sku)

        db.session.flush()
        for category in ('Raw Fish Butchery', 'Combos', 'Fish & Craft Kitchen', 'Others'):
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


        demo_hero_slides = [
            ('Demo hero: Fresh seafood', '/images/hero-seafood.png'),
            ('Demo hero: Fresh fish', '/images/products/fresh-fish.jpg'),
            ('Demo hero: Nile perch', '/images/products/nile-perch.jpg'),
            ('Demo hero: Fish cuts', '/images/products/fish-cuts.jpg'),
            ('Demo hero: Family combo', '/images/products/family-combo.jpg'),
            ('Demo hero: Fish and chips', '/images/products/fish-and-chips.jpg'),
        ]
        existing_hero_slides = HeroContent.query.all()
        existing_hero_titles = {slide.title for slide in existing_hero_slides}
        next_hero_order = max((slide.sort_order or 0 for slide in existing_hero_slides), default=-1) + 1
        for image_index, (title, image_url) in enumerate(demo_hero_slides):
            if title in existing_hero_titles:
                continue
            db.session.add(HeroContent(
                title=title,
                subtitle='FRESH FROM LAKE VICTORIA',
                image_url=image_url,
                sort_order=next_hero_order + image_index,
                is_published=True,
            ))

        if Offer.query.count() == 0:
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

        if Category.query.count() == 0:
            default_categories = [
                Category(name='Raw Fish Butchery', image_url='https://images.unsplash.com/photo-1544943910-4c1dc44aab77?auto=format&fit=crop&w=900&q=80', display_order=0, is_active=True, show_on_homepage=True),
                Category(name='Fish & Craft Kitchen', image_url='https://images.unsplash.com/photo-1559847844-5315695dadae?auto=format&fit=crop&w=900&q=80', display_order=1, is_active=True, show_on_homepage=True),
                Category(name='Combos', image_url='https://images.unsplash.com/photo-1515516969-d4008cc6241a?auto=format&fit=crop&w=900&q=80', display_order=2, is_active=True, show_on_homepage=True),
                Category(name='Others', image_url='https://images.unsplash.com/photo-1546173159-315724a31696?auto=format&fit=crop&w=900&q=80', display_order=3, is_active=True, show_on_homepage=True),
            ]
            db.session.add_all(default_categories)

        db.session.commit()

    app.register_blueprint(products_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(orders_bp)
    app.register_blueprint(content_bp)
    app.register_blueprint(offers_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(whatsapp_bp)
    app.register_blueprint(categories_bp)
    app.register_blueprint(deals_bp)
    app.register_blueprint(promotions_bp)
    app.register_blueprint(loyalty_bp)
    app.register_blueprint(mpesa_bp)
    app.register_blueprint(settings_bp)
    app.register_blueprint(customer_auth_bp)
    app.register_blueprint(wallet_bp)
    app.register_blueprint(blog_bp)

    @app.route('/api/health')
    def health():
        try:
            with db.engine.connect() as connection:
                connection.execute(text('SELECT 1'))
            return jsonify({'status': 'ok', 'primary': 'healthy'})
        except Exception:
            return jsonify({'status': 'degraded', 'primary': 'offline'}), 503

    @app.route('/api/health/app')
    def health_app():
        return jsonify({'status': 'ok', 'application': 'healthy', 'build': '3a6f3cb-explicit-allowlist'})

    @app.route('/api/health/db')
    def health_db():
        try:
            with db.engine.connect() as connection:
                connection.execute(text('SELECT 1'))
            inspector = inspect(db.engine)
            required_tables = {'admin_users', 'admin_sessions', 'customers', 'loyalty_accounts', 'products', 'orders'}
            tables = set(inspector.get_table_names())
            missing = sorted(required_tables - tables)
            if missing:
                return jsonify({'status': 'degraded', 'database': 'connected', 'missing_tables': missing}), 503
            required_columns = {
                'admin_users': {'id', 'email', 'password_hash', 'role'},
                'admin_sessions': {'id', 'admin_id', 'token', 'expires_at', 'created_at'},
            }
            missing_columns = {}
            for table_name, required in required_columns.items():
                columns = {column['name'] for column in inspector.get_columns(table_name)}
                missing = sorted(required - columns)
                if missing:
                    missing_columns[table_name] = missing
            if missing_columns:
                return jsonify({'status': 'degraded', 'database': 'connected', 'missing_columns': missing_columns}), 503
            return jsonify({'status': 'ok', 'database': 'connected', 'required_tables': 'present'})
        except Exception:
            return jsonify({'status': 'degraded', 'database': 'offline'}), 503

    return app


app = create_app()
# Deploy trigger Sun 29 Nov 2026 05:32:49 PM EAT
# Deploy trigger Sun 29 Nov 2026 05:52:05 PM EAT
# Deploy trigger Sun 29 Nov 2026 06:02:06 PM EAT
