import json
from datetime import datetime

from app.extensions import db
from flask import current_app


def get_cdn_url(path: str) -> str:
    """Convert a local path or URL to CDN URL if CDN is configured."""
    if not path:
        return path
    if path.startswith(('http://', 'https://', 'data:')):
        return path
    cdn_base = current_app.config.get('CDN_BASE_URL', '') if current_app else ''
    if cdn_base:
        return f"{cdn_base.rstrip('/')}/{path.lstrip('/')}"
    return path


class Product(db.Model):
    __tablename__ = 'products'

    id = db.Column(db.Integer, primary_key=True)
    sku = db.Column(db.String(100), unique=True, nullable=False, default='PF-0001')
    name = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, nullable=False)
    specifications = db.Column(db.Text, default='')
    category = db.Column(db.String(80), default='Fish Butchery')
    category_id = db.Column(db.Integer, db.ForeignKey('categories.id'))
    selling_price = db.Column(db.Float, nullable=False, default=0.0)
    cost_price = db.Column(db.Float, default=0.0)
    unit = db.Column(db.String(50), default='per kg')
    image_url = db.Column(db.String(500))
    stock_quantity = db.Column(db.Integer, default=0)
    minimum_stock = db.Column(db.Integer, default=0)
    is_available = db.Column(db.Boolean, default=True)
    featured = db.Column(db.Boolean, default=False)
    status = db.Column(db.String(20), default='Active')
    discount_price = db.Column(db.Float)
    serving_sizes = db.Column(db.Text, default='')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def to_dict(self):
        try:
            serving_sizes = json.loads(self.serving_sizes or '[]')
        except (TypeError, ValueError):
            serving_sizes = []
        if not isinstance(serving_sizes, list):
            serving_sizes = []
        return {
            'id': self.id,
            'sku': self.sku,
            'name': self.name,
            'description': self.description,
            'specifications': self.specifications or '',
            'category': self.category,
            'category_id': self.category_id,
            'price': float(self.selling_price),
            'selling_price': float(self.selling_price),
            'cost_price': float(self.cost_price or 0),
            'unit': self.unit,
            'image_url': get_cdn_url(self.image_url or ''),
            'stock_quantity': self.stock_quantity,
            'minimum_stock': self.minimum_stock,
            'is_available': self.is_available,
            'featured': bool(self.featured),
            'status': self.status or ('Out of Stock' if self.stock_quantity <= 0 else ('Active' if self.is_available else 'Draft')),
            'discount_price': float(self.discount_price) if self.discount_price is not None else None,
            'serving_sizes': serving_sizes,
            'demo_only': bool(self.sku and self.sku.startswith('DEMO-')),
            'image': get_cdn_url(self.image_url or ''),
        }


class Offer(db.Model):
    __tablename__ = 'offers'

    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey('products.id'))
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, nullable=False)
    image_url = db.Column(db.String(500))
    badge = db.Column(db.String(80), default='OFFER')
    discount_type = db.Column(db.String(40), default='percentage')
    discount_value = db.Column(db.Float, default=0.0)
    original_price = db.Column(db.Float, default=0.0)
    promo_price = db.Column(db.Float, default=0.0)
    start_date = db.Column(db.DateTime)
    expiry_date = db.Column(db.DateTime)
    cta_label = db.Column(db.String(80), default='Shop Offers')
    cta_url = db.Column(db.String(500), default='#offers')
    is_published = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    product = db.relationship('Product', backref='offers', lazy=True)

    def to_dict(self):
        return {
            'id': self.id,
            'product_id': self.product_id,
            'product_name': self.product.name if self.product else None,
            'title': self.title,
            'description': self.description,
            'image_url': get_cdn_url(self.image_url or ''),
            'badge': self.badge,
            'discount_type': self.discount_type,
            'discount_value': self.discount_value,
            'original_price': self.original_price,
            'promo_price': self.promo_price,
            'start_date': self.start_date.isoformat() if self.start_date else None,
            'expiry_date': self.expiry_date.isoformat() if self.expiry_date else None,
            'ends_at': self.expiry_date.isoformat() if self.expiry_date else None,
            'cta_label': self.cta_label or 'Shop Offers',
            'cta_url': self.cta_url or '#offers',
            'is_published': self.is_published,
        }


class Promotion(db.Model):
    __tablename__ = 'promotions'

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    badge = db.Column(db.String(80), default='PROMO')
    description = db.Column(db.Text, default='')
    image_url = db.Column(db.String(500), default='')
    discount_type = db.Column(db.String(40), default='percentage')
    discount_value = db.Column(db.Float, default=0.0)
    original_price = db.Column(db.Float, default=0.0)
    promo_price = db.Column(db.Float, default=0.0)
    start_date = db.Column(db.DateTime)
    end_date = db.Column(db.DateTime)
    product_ids = db.Column(db.Text, default='[]')
    category_ids = db.Column(db.Text, default='[]')
    display_order = db.Column(db.Integer, default=0)
    cta_label = db.Column(db.String(80), default='Shop Now')
    cta_url = db.Column(db.String(500), default='#shop')
    is_active = db.Column(db.Boolean, default=True)
    is_featured = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def to_dict(self):
        try:
            associated_products = json.loads(self.product_ids or '[]')
        except (TypeError, ValueError):
            associated_products = []
        if not isinstance(associated_products, list):
            associated_products = []
        try:
            associated_categories = json.loads(self.category_ids or '[]')
        except (TypeError, ValueError):
            associated_categories = []
        if not isinstance(associated_categories, list):
            associated_categories = []
        return {
            'id': self.id,
            'title': self.title,
            'badge': self.badge,
            'description': self.description or '',
            'image_url': get_cdn_url(self.image_url or ''),
            'discount_type': self.discount_type or 'percentage',
            'discount_value': float(self.discount_value or 0),
            'original_price': float(self.original_price or 0),
            'promo_price': float(self.promo_price or 0),
            'start_date': self.start_date.isoformat() if self.start_date else None,
            'end_date': self.end_date.isoformat() if self.end_date else None,
            'product_ids': associated_products,
            'category_ids': associated_categories,
            'display_order': self.display_order or 0,
            'cta_label': self.cta_label or 'Shop Now',
            'cta_url': self.cta_url or '#shop',
            'is_active': bool(self.is_active),
            'is_featured': bool(self.is_featured),
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
        }


class HeroContent(db.Model):
    __tablename__ = 'hero_content'

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), default='FRESH CATCH, DELIVERED EVERY DAY.')
    subtitle = db.Column(db.String(200), default='FRESH FROM LAKE VICTORIA')
    description = db.Column(db.String(500), default='')
    cta_label = db.Column(db.String(80), default='')
    cta_url = db.Column(db.String(500), default='')
    image_url = db.Column(db.String(500), default='https://images.unsplash.com/photo-1544943910-4c1dc44aab77?auto=format&fit=crop&w=1200&q=80')
    sort_order = db.Column(db.Integer, default=0)
    is_published = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id,
            'title': self.title,
            'subtitle': self.subtitle,
            'description': self.description or '',
            'cta_label': self.cta_label or '',
            'cta_url': self.cta_url or '',
            'image_url': get_cdn_url(self.image_url or ''),
            'sort_order': self.sort_order,
            'is_published': self.is_published,
        }


class BlogArticle(db.Model):
    __tablename__ = 'blog_articles'

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    slug = db.Column(db.String(220), unique=True, nullable=False, index=True)
    short_description = db.Column(db.String(500), default='')
    featured_image = db.Column(db.String(1000), default='')
    featured_image_alt = db.Column(db.String(300), default='')
    content = db.Column(db.Text, nullable=False, default='')
    category = db.Column(db.String(100), default='News and Updates')
    status = db.Column(db.String(20), default='draft', index=True)
    meta_title = db.Column(db.String(200), default='')
    meta_description = db.Column(db.String(500), default='')
    canonical_url = db.Column(db.String(500), default='')
    author_name = db.Column(db.String(200), default='')
    author_id = db.Column(db.Integer, db.ForeignKey('admin_users.id'))
    related_product_ids = db.Column(db.Text, default='[]')
    gallery = db.Column(db.Text, default='[]')
    scheduled_at = db.Column(db.DateTime)
    published_at = db.Column(db.DateTime)
    views = db.Column(db.Integer, default=0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def to_dict(self, include_content=True):
        try:
            related_product_ids = json.loads(self.related_product_ids or '[]')
        except (TypeError, ValueError):
            related_product_ids = []
        try:
            gallery = json.loads(self.gallery or '[]')
        except (TypeError, ValueError):
            gallery = []
        return {
            'id': self.id,
            'title': self.title,
            'slug': self.slug,
            'short_description': self.short_description or '',
            'featured_image': get_cdn_url(self.featured_image or ''),
            'featured_image_alt': self.featured_image_alt or '',
            'content': self.content if include_content else '',
            'category': self.category or 'News and Updates',
            'status': self.status,
            'meta_title': self.meta_title or '',
            'meta_description': self.meta_description or '',
            'canonical_url': self.canonical_url or '',
            'author': self.author_name or 'Pazuri Fish',
            'related_product_ids': related_product_ids if isinstance(related_product_ids, list) else [],
            'gallery': gallery if isinstance(gallery, list) else [],
            'scheduled_at': self.scheduled_at.isoformat() if self.scheduled_at else None,
            'published_at': self.published_at.isoformat() if self.published_at else None,
            'views': self.views or 0,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
        }


class AdminUser(db.Model):
    __tablename__ = 'admin_users'

    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(200), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    full_name = db.Column(db.String(200), default='Administrator')
    role = db.Column(db.String(80), default='administrator')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id,
            'email': self.email,
            'full_name': self.full_name,
            'role': self.role,
        }


class AdminSession(db.Model):
    __tablename__ = 'admin_sessions'

    id = db.Column(db.Integer, primary_key=True)
    admin_id = db.Column(db.Integer, db.ForeignKey('admin_users.id'), nullable=False)
    token = db.Column(db.String(255), unique=True, nullable=False)
    admin_user_id = db.Column(db.Integer, db.ForeignKey('admin_users.id'))
    token_hash = db.Column(db.String(255))
    revoked_at = db.Column(db.DateTime)
    expires_at = db.Column(db.DateTime, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    admin = db.relationship(
        'AdminUser',
        foreign_keys=[admin_id],
        backref=db.backref('sessions', lazy=True),
    )

    def is_expired(self):
        return datetime.utcnow() > self.expires_at


class Customer(db.Model):
    __tablename__ = 'customers'

    id = db.Column(db.Integer, primary_key=True)
    full_name = db.Column(db.String(200), nullable=False)
    phone = db.Column(db.String(80), nullable=False, unique=True)
    email = db.Column(db.String(200))
    pin_hash = db.Column(db.String(255), nullable=False)
    is_active = db.Column(db.Boolean, default=True)
    auth_token = db.Column(db.String(255), unique=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id,
            'full_name': self.full_name,
            'phone': self.phone,
            'email': self.email,
            'is_active': self.is_active,
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


class Order(db.Model):
    __tablename__ = 'orders'

    id = db.Column(db.Integer, primary_key=True)
    order_number = db.Column(db.String(80), unique=True, nullable=False)
    tracking_number = db.Column(db.String(80), unique=True)
    idempotency_key = db.Column(db.String(100), index=True)
    customer_name = db.Column(db.String(200))
    customer_phone = db.Column(db.String(80))
    delivery_area = db.Column(db.String(100), default='Nairobi')
    delivery_address = db.Column(db.String(200))
    source = db.Column(db.String(40), default='ONLINE')
    subtotal = db.Column(db.Float, default=0.0)
    discount = db.Column(db.Float, default=0.0)
    delivery_fee = db.Column(db.Float, default=0.0)
    total = db.Column(db.Float, default=0.0)
    order_status = db.Column(db.String(80), default='PENDING_CONFIRMATION')
    payment_status = db.Column(db.String(80), default='PENDING')
    whatsapp_status = db.Column(db.String(80), default='PENDING')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    items = db.relationship('OrderItem', backref='order', lazy=True, cascade='all, delete-orphan')

    def to_dict(self):
        return {
            'id': self.id,
            'order_number': self.order_number,
            'tracking_number': self.tracking_number or self.order_number,
            'idempotency_key': self.idempotency_key,
            'customer_name': self.customer_name,
            'customer_phone': self.customer_phone,
            'delivery_area': self.delivery_area,
            'delivery_address': self.delivery_address,
            'source': self.source,
            'subtotal': float(self.subtotal),
            'discount': float(self.discount),
            'delivery_fee': float(self.delivery_fee),
            'total': float(self.total),
            'status': self.order_status,
            'order_status': self.order_status,
            'payment_status': self.payment_status,
            'whatsapp_status': self.whatsapp_status,
            'items': [item.to_dict() for item in self.items],
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'status_history': [update.to_dict() for update in sorted(self.status_updates, key=lambda item: item.created_at or datetime.min)],
        }


class OrderItem(db.Model):
    __tablename__ = 'order_items'

    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey('orders.id'), nullable=False)
    product_id = db.Column(db.Integer, db.ForeignKey('products.id'))
    product_name = db.Column(db.String(200), nullable=False)
    quantity = db.Column(db.Integer, nullable=False)
    unit_price = db.Column(db.Float, nullable=False)
    total_price = db.Column(db.Float, nullable=False)

    def to_dict(self):
        return {
            'id': self.id,
            'product_id': self.product_id,
            'product_name': self.product_name,
            'quantity': self.quantity,
            'unit_price': float(self.unit_price),
            'total_price': float(self.total_price),
        }


class OrderStatusUpdate(db.Model):
    __tablename__ = 'order_status_updates'

    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey('orders.id'), nullable=False)
    status = db.Column(db.String(80), nullable=False)
    note = db.Column(db.String(500), default='')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    order = db.relationship('Order', backref=db.backref('status_updates', lazy=True, cascade='all, delete-orphan'))

    def to_dict(self):
        return {
            'id': self.id,
            'status': self.status,
            'note': self.note or '',
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


class Sale(db.Model):
    __tablename__ = 'sales'

    id = db.Column(db.Integer, primary_key=True)
    receipt_number = db.Column(db.String(80), unique=True, nullable=False)
    cashier_id = db.Column(db.String(80), default='cashier')
    source = db.Column(db.String(40), default='POS')
    subtotal = db.Column(db.Float, default=0.0)
    discount = db.Column(db.Float, default=0.0)
    total = db.Column(db.Float, default=0.0)
    payment_method = db.Column(db.String(80), default='Cash')
    payment_reference = db.Column(db.String(120))
    sale_status = db.Column(db.String(80), default='COMPLETED')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    items = db.relationship('SaleItem', backref='sale', lazy=True, cascade='all, delete-orphan')

    def to_dict(self):
        return {
            'id': self.id,
            'receipt_number': self.receipt_number,
            'cashier_id': self.cashier_id,
            'subtotal': float(self.subtotal),
            'discount': float(self.discount),
            'total': float(self.total),
            'payment_method': self.payment_method,
            'payment_reference': self.payment_reference,
            'sale_status': self.sale_status,
            'items': [item.to_dict() for item in self.items],
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


class SaleItem(db.Model):
    __tablename__ = 'sale_items'

    id = db.Column(db.Integer, primary_key=True)
    sale_id = db.Column(db.Integer, db.ForeignKey('sales.id'), nullable=False)
    product_id = db.Column(db.Integer, db.ForeignKey('products.id'))
    product_name = db.Column(db.String(200), nullable=False)
    quantity = db.Column(db.Integer, nullable=False)
    unit_price = db.Column(db.Float, nullable=False)
    total_price = db.Column(db.Float, nullable=False)

    def to_dict(self):
        return {
            'id': self.id,
            'product_id': self.product_id,
            'product_name': self.product_name,
            'quantity': self.quantity,
            'unit_price': float(self.unit_price),
            'total_price': float(self.total_price),
        }


class StockMovement(db.Model):
    __tablename__ = 'stock_movements'

    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey('products.id'), nullable=False)
    movement_type = db.Column(db.String(80), nullable=False)
    quantity_before = db.Column(db.Integer, default=0)
    quantity_changed = db.Column(db.Integer, default=0)
    quantity_after = db.Column(db.Integer, default=0)
    reason = db.Column(db.String(200), default='manual-adjustment')
    reference_type = db.Column(db.String(80), default='manual')
    reference_id = db.Column(db.String(120))
    user_id = db.Column(db.String(120), default='system')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class WhatsAppMessage(db.Model):
    __tablename__ = 'whatsapp_messages'

    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey('orders.id'))
    message_id = db.Column(db.String(200), nullable=False)
    recipient = db.Column(db.String(120))
    message_type = db.Column(db.String(80), default='outbound')
    delivery_status = db.Column(db.String(80), default='pending')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id,
            'order_id': self.order_id,
            'message_id': self.message_id,
            'recipient': self.recipient,
            'message_type': self.message_type,
            'delivery_status': self.delivery_status,
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


class Category(db.Model):
    __tablename__ = 'categories'

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), unique=True, nullable=False)
    slug = db.Column(db.String(100), unique=True)
    description = db.Column(db.Text, default='')
    image_url = db.Column(db.String(500), default='')
    display_order = db.Column(db.Integer, default=0)
    is_active = db.Column(db.Boolean, default=True)
    show_on_homepage = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id,
            'name': self.name,
            'slug': self.slug or '',
            'description': self.description or '',
            'image_url': get_cdn_url(self.image_url or ''),
            'display_order': self.display_order,
            'is_active': self.is_active,
            'show_on_homepage': self.show_on_homepage,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
        }


class Deal(db.Model):
    __tablename__ = 'deals'

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, default='')
    image_url = db.Column(db.String(500), default='')
    deal_type = db.Column(db.String(80), default='bundle')
    original_price = db.Column(db.Float, default=0.0)
    deal_price = db.Column(db.Float, default=0.0)
    discount_info = db.Column(db.String(200), default='')
    product_ids = db.Column(db.Text, default='[]')
    start_date = db.Column(db.DateTime)
    end_date = db.Column(db.DateTime)
    is_active = db.Column(db.Boolean, default=True)
    is_featured = db.Column(db.Boolean, default=False)
    display_order = db.Column(db.Integer, default=0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def to_dict(self):
        try:
            associated_products = json.loads(self.product_ids or '[]')
        except (TypeError, ValueError):
            associated_products = []
        if not isinstance(associated_products, list):
            associated_products = []
        return {
            'id': self.id,
            'title': self.title,
            'description': self.description or '',
            'image_url': get_cdn_url(self.image_url or ''),
            'deal_type': self.deal_type or 'bundle',
            'product_ids': associated_products,
            'original_price': float(self.original_price or 0),
            'deal_price': float(self.deal_price or 0),
            'discount_info': self.discount_info or '',
            'start_date': self.start_date.isoformat() if self.start_date else None,
            'end_date': self.end_date.isoformat() if self.end_date else None,
            'is_active': bool(self.is_active),
            'is_featured': bool(self.is_featured),
            'display_order': self.display_order or 0,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
        }


class AdminSetting(db.Model):
    __tablename__ = 'admin_settings'

    id = db.Column(db.Integer, primary_key=True)
    key = db.Column(db.String(100), unique=True, nullable=False)
    value = db.Column(db.Text, default='')
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class LoyaltyAccount(db.Model):
    __tablename__ = 'loyalty_accounts'

    id = db.Column(db.Integer, primary_key=True)
    customer_name = db.Column(db.String(200))
    phone = db.Column(db.String(80))
    customer_id = db.Column(db.Integer, db.ForeignKey('customers.id'), unique=True, nullable=False)
    available_points = db.Column(db.Integer, default=0)
    total_earned = db.Column(db.Integer, default=0)
    total_redeemed = db.Column(db.Integer, default=0)
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    customer = db.relationship('Customer', backref=db.backref('loyalty_account', uselist=False), lazy=True)

    def to_dict(self):
        return {
            'id': self.id,
            'customer_id': self.customer_id,
            'available_points': self.available_points,
            'total_earned': self.total_earned,
            'total_redeemed': self.total_redeemed,
            'monetary_value': self.available_points * 100,  # 1 point = KSh 100
            'is_active': self.is_active,
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


class LoyaltyTransaction(db.Model):
    __tablename__ = 'loyalty_transactions'

    id = db.Column(db.Integer, primary_key=True)
    account_id = db.Column(db.Integer, db.ForeignKey('loyalty_accounts.id'), nullable=False)
    transaction_type = db.Column(db.String(50), nullable=False)  # 'earned', 'redeemed', 'adjusted', 'expired'
    points = db.Column(db.Integer, nullable=False)  # positive for earned, negative for redeemed
    balance_after = db.Column(db.Integer, nullable=False)
    reference_type = db.Column(db.String(50))  # 'order', 'adjustment', 'redemption', 'expiry'
    reference_id = db.Column(db.String(100))
    description = db.Column(db.Text, default='')
    order_amount = db.Column(db.Float, default=0.0)
    admin_id = db.Column(db.Integer, db.ForeignKey('admin_users.id'))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    account = db.relationship('LoyaltyAccount', backref=db.backref('transactions', lazy=True, order_by='LoyaltyTransaction.created_at.desc()'))
    admin = db.relationship('AdminUser', backref=db.backref('loyalty_adjustments', lazy=True))

    def to_dict(self):
        return {
            'id': self.id,
            'account_id': self.account_id,
            'transaction_type': self.transaction_type,
            'points': self.points,
            'balance_after': self.balance_after,
            'reference_type': self.reference_type,
            'reference_id': self.reference_id,
            'description': self.description,
            'order_amount': float(self.order_amount) if self.order_amount else 0.0,
            'admin_id': self.admin_id,
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


class LoyaltyRedemption(db.Model):
    __tablename__ = 'loyalty_redemptions'

    id = db.Column(db.Integer, primary_key=True)
    account_id = db.Column(db.Integer, db.ForeignKey('loyalty_accounts.id'), nullable=False)
    order_id = db.Column(db.Integer, db.ForeignKey('orders.id'))
    points_reserved = db.Column(db.Integer, nullable=False)
    monetary_value = db.Column(db.Float, default=0.0)
    status = db.Column(db.String(40), default='pending')  # 'pending', 'confirmed', 'released', 'expired'
    expires_at = db.Column(db.DateTime, nullable=False)
    confirmed_at = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    account = db.relationship('LoyaltyAccount', backref=db.backref('redemptions', lazy=True))
    order = db.relationship('Order', backref=db.backref('loyalty_redemption', uselist=False), lazy=True)

    def to_dict(self):
        return {
            'id': self.id,
            'account_id': self.account_id,
            'order_id': self.order_id,
            'points_reserved': self.points_reserved,
            'monetary_value': float(self.monetary_value),
            'status': self.status,
            'expires_at': self.expires_at.isoformat() if self.expires_at else None,
            'confirmed_at': self.confirmed_at.isoformat() if self.confirmed_at else None,
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


class LoyaltyConsent(db.Model):
    __tablename__ = 'loyalty_consent'

    id = db.Column(db.Integer, primary_key=True)
    account_id = db.Column(db.Integer, db.ForeignKey('loyalty_accounts.id'), nullable=False)
    terms_version = db.Column(db.String(40), default='1.0')
    accepted = db.Column(db.Boolean, default=False)
    accepted_at = db.Column(db.DateTime)
    ip_address = db.Column(db.String(80))
    user_agent = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    account = db.relationship('LoyaltyAccount', backref=db.backref('consents', lazy=True))

    def to_dict(self):
        return {
            'id': self.id,
            'account_id': self.account_id,
            'terms_version': self.terms_version,
            'accepted': self.accepted,
            'accepted_at': self.accepted_at.isoformat() if self.accepted_at else None,
            'ip_address': self.ip_address,
            'user_agent': self.user_agent,
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


class LoyaltySettings(db.Model):
    __tablename__ = 'loyalty_settings'

    id = db.Column(db.Integer, primary_key=True)
    points_per_kes = db.Column(db.Float, default=1.0)  # How many points per KSh spent
    point_value_kes = db.Column(db.Float, default=100.0)  # 1 point = KSh 100
    min_redemption_points = db.Column(db.Integer, default=1)
    max_redemption_percent = db.Column(db.Float, default=100.0)
    min_order_for_points = db.Column(db.Float, default=0.0)
    points_expire_days = db.Column(db.Integer, default=365)
    earn_on_discounted = db.Column(db.Boolean, default=True)
    earn_on_redeemed_portion = db.Column(db.Boolean, default=False)
    programme_active = db.Column(db.Boolean, default=True)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    DEFAULTS = {
        'points_per_kes': 1.0,
        'point_value_kes': 100.0,
        'min_redemption_points': 1,
        'max_redemption_percent': 100.0,
        'min_order_for_points': 0.0,
        'points_expire_days': 365,
        'earn_on_discounted': True,
        'earn_on_redeemed_portion': False,
        'programme_active': True,
    }

    def to_dict(self):
        return {
            'id': self.id,
            'points_per_kes': float(self.points_per_kes),
            'point_value_kes': float(self.point_value_kes),
            'min_redemption_points': self.min_redemption_points,
            'max_redemption_percent': float(self.max_redemption_percent),
            'min_order_for_points': float(self.min_order_for_points),
            'points_expire_days': self.points_expire_days,
            'earn_on_discounted': self.earn_on_discounted,
            'earn_on_redeemed_portion': self.earn_on_redeemed_portion,
            'programme_active': self.programme_active,
        }


class MpesaConfig(db.Model):
    __tablename__ = 'mpesa_config'

    id = db.Column(db.Integer, primary_key=True)
    env = db.Column(db.String(40), default='sandbox')
    consumer_key = db.Column(db.String(200), default='')
    consumer_secret = db.Column(db.String(200), default='')
    shortcode = db.Column(db.String(40), default='')
    passkey = db.Column(db.String(200), default='')
    callback_url = db.Column(db.String(500), default='')
    transaction_type = db.Column(db.String(40), default='CustomerPayBillOnline')
    account_reference = db.Column(db.String(80), default='Pazuri Fish')
    is_active = db.Column(db.Boolean, default=False)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    DEFAULTS = {
        'env': 'sandbox',
        'consumer_key': '',
        'consumer_secret': '',
        'shortcode': '',
        'passkey': '',
        'callback_url': '',
        'transaction_type': 'CustomerPayBillOnline',
        'account_reference': 'Pazuri Fish',
        'is_active': False,
    }

    def to_dict(self):
        return {
            'id': self.id,
            'env': self.env,
            'consumer_key': self.consumer_key,
            'consumer_secret': self.consumer_secret,
            'shortcode': self.shortcode,
            'passkey': self.passkey,
            'callback_url': self.callback_url,
            'transaction_type': self.transaction_type,
            'account_reference': self.account_reference,
            'is_active': self.is_active,
        }


class MpesaTransaction(db.Model):
    __tablename__ = 'mpesa_transactions'

    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey('orders.id'))
    loyalty_redemption_id = db.Column(db.Integer, db.ForeignKey('loyalty_redemptions.id'))
    phone = db.Column(db.String(80), nullable=False)
    customer_name = db.Column(db.String(200))
    amount = db.Column(db.Float, default=0.0)
    account_reference = db.Column(db.String(80), default='')
    transaction_desc = db.Column(db.String(200), default='')
    checkout_request_id = db.Column(db.String(100), unique=True, nullable=False)
    merchant_request_id = db.Column(db.String(100), default='')
    mpesa_receipt_number = db.Column(db.String(100))
    transaction_date = db.Column(db.DateTime)
    result_code = db.Column(db.Integer)
    result_desc = db.Column(db.String(500))
    callback_data = db.Column(db.Text)
    status = db.Column(db.String(40), default='initiated')  # 'initiated', 'pending', 'completed', 'failed', 'cancelled', 'timeout'
    retry_count = db.Column(db.Integer, default=0)
    last_retry_at = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    completed_at = db.Column(db.DateTime)

    order = db.relationship('Order', backref=db.backref('mpesa_transactions', lazy=True))
    loyalty_redemption = db.relationship('LoyaltyRedemption', backref=db.backref('mpesa_transaction', uselist=False), lazy=True)

    def to_dict(self):
        return {
            'id': self.id,
            'order_id': self.order_id,
            'loyalty_redemption_id': self.loyalty_redemption_id,
            'phone': self.phone,
            'customer_name': self.customer_name,
            'amount': float(self.amount),
            'account_reference': self.account_reference,
            'transaction_desc': self.transaction_desc,
            'checkout_request_id': self.checkout_request_id,
            'merchant_request_id': self.merchant_request_id,
            'mpesa_receipt_number': self.mpesa_receipt_number,
            'transaction_date': self.transaction_date.isoformat() if self.transaction_date else None,
            'result_code': self.result_code,
            'result_desc': self.result_desc,
            'status': self.status,
            'retry_count': self.retry_count,
            'last_retry_at': self.last_retry_at.isoformat() if self.last_retry_at else None,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'completed_at': self.completed_at.isoformat() if self.completed_at else None,
        }


class WalletAccount(db.Model):
    __tablename__ = 'wallet_accounts'

    id = db.Column(db.Integer, primary_key=True)
    customer_id = db.Column(db.Integer, db.ForeignKey('customers.id'), unique=True, nullable=False)
    balance = db.Column(db.Float, default=0.0)
    total_deposited = db.Column(db.Float, default=0.0)
    total_spent = db.Column(db.Float, default=0.0)
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    customer = db.relationship('Customer', backref=db.backref('wallet_account', uselist=False), lazy=True)

    def to_dict(self):
        return {
            'id': self.id,
            'customer_id': self.customer_id,
            'balance': float(self.balance),
            'total_deposited': float(self.total_deposited),
            'total_spent': float(self.total_spent),
            'is_active': self.is_active,
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


class WalletTransaction(db.Model):
    __tablename__ = 'wallet_transactions'

    id = db.Column(db.Integer, primary_key=True)
    account_id = db.Column(db.Integer, db.ForeignKey('wallet_accounts.id'), nullable=False)
    transaction_type = db.Column(db.String(50), nullable=False)  # 'recharge_pending', 'recharge_approved', 'recharge_rejected', 'purchase_deduction', 'refund', 'adjustment'
    amount = db.Column(db.Float, nullable=False)  # positive for credit, negative for debit
    balance_after = db.Column(db.Float, nullable=False)
    reference_type = db.Column(db.String(50))  # 'recharge', 'order', 'adjustment'
    reference_id = db.Column(db.String(120))
    description = db.Column(db.Text, default='')
    status = db.Column(db.String(40), default='completed')  # 'pending', 'completed', 'failed', 'reversed'
    admin_id = db.Column(db.Integer, db.ForeignKey('admin_users.id'))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    account = db.relationship('WalletAccount', backref=db.backref('transactions', lazy=True, order_by='WalletTransaction.created_at.desc()'))
    admin = db.relationship('AdminUser', backref=db.backref('wallet_adjustments', lazy=True))

    def to_dict(self):
        return {
            'id': self.id,
            'account_id': self.account_id,
            'transaction_type': self.transaction_type,
            'amount': float(self.amount),
            'balance_after': float(self.balance_after),
            'reference_type': self.reference_type,
            'reference_id': self.reference_id,
            'description': self.description,
            'status': self.status,
            'admin_id': self.admin_id,
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


class RechargeRequest(db.Model):
    __tablename__ = 'recharge_requests'

    id = db.Column(db.Integer, primary_key=True)
    customer_id = db.Column(db.Integer, db.ForeignKey('customers.id'), nullable=False)
    amount = db.Column(db.Float, nullable=False)
    payment_reference = db.Column(db.String(200))
    payment_method = db.Column(db.String(80), default='M-Pesa')
    status = db.Column(db.String(40), default='pending')  # 'pending', 'approved', 'rejected'
    admin_note = db.Column(db.Text, default='')
    approved_by = db.Column(db.Integer, db.ForeignKey('admin_users.id'))
    approved_at = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    customer = db.relationship('Customer', backref=db.backref('recharge_requests', lazy=True))
    approver = db.relationship('AdminUser', foreign_keys=[approved_by], backref=db.backref('approved_recharges', lazy=True))

    def to_dict(self):
        return {
            'id': self.id,
            'customer_id': self.customer_id,
            'customer_name': self.customer.full_name if self.customer else '',
            'phone': self.customer.phone if self.customer else '',
            'amount': float(self.amount),
            'payment_reference': self.payment_reference,
            'payment_method': self.payment_method,
            'status': self.status,
            'admin_note': self.admin_note,
            'approved_by': self.approved_by,
            'approved_at': self.approved_at.isoformat() if self.approved_at else None,
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }
