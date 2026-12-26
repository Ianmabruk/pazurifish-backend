import json
import uuid
from datetime import datetime

from app.extensions import db
from flask import current_app, has_app_context
from sqlalchemy import UniqueConstraint, text


class RateLimitBucket(db.Model):
    __tablename__ = 'rate_limit_buckets'
    __table_args__ = (
        db.Index('ix_rate_limit_buckets_expires_at', 'expires_at'),
        db.CheckConstraint(
            'hit_count >= 0',
            name='ck_rate_limit_buckets_hit_count_nonnegative',
        ),
        db.CheckConstraint(
            'strikes >= 0',
            name='ck_rate_limit_buckets_strikes_nonnegative',
        ),
    )

    bucket_key = db.Column(db.String(64), primary_key=True)
    window_start = db.Column(db.DateTime(timezone=True), nullable=False)
    hit_count = db.Column(db.Integer, nullable=False, default=0, server_default='0')
    strikes = db.Column(db.Integer, nullable=False, default=0, server_default='0')
    last_violation_window = db.Column(db.DateTime(timezone=True))
    blocked_until = db.Column(db.DateTime(timezone=True))
    expires_at = db.Column(db.DateTime(timezone=True), nullable=False)


def get_cdn_url(path: str) -> str:
    """Convert a local path or URL to CDN URL if CDN is configured."""
    if not path:
        return path
    if path.startswith(('http://', 'https://', 'data:')):
        return path
    cdn_base = current_app.config.get('CDN_BASE_URL', '') if has_app_context() else ''
    if cdn_base:
        return f"{cdn_base.rstrip('/')}/{path.lstrip('/')}"
    return path


class Product(db.Model):
    __tablename__ = 'products'

    id = db.Column(db.Integer, primary_key=True)
    sku = db.Column(db.String(100), unique=True, nullable=False, default=lambda: f"PF-{uuid.uuid4().hex[:12].upper()}", index=True)
    name = db.Column(db.String(200), nullable=False, index=True)
    description = db.Column(db.Text, nullable=False)
    specifications = db.Column(db.Text, default='')
    category = db.Column(db.String(80), default='Fish Butchery', index=True)
    category_id = db.Column(db.Integer, db.ForeignKey('categories.id'), index=True)
    selling_price = db.Column(db.Float, nullable=False, default=0.0)
    cost_price = db.Column(db.Float, default=0.0)
    unit = db.Column(db.String(50), default='per kg')
    image_url = db.Column(db.String(500))
    idempotency_key = db.Column(db.String(100), unique=True)
    stock_quantity = db.Column(db.Integer, default=0, index=True)
    minimum_stock = db.Column(db.Integer, default=0)
    is_available = db.Column(db.Boolean, default=True, index=True)
    featured = db.Column(db.Boolean, default=False, index=True)
    status = db.Column(db.String(20), default='Active')
    discount_price = db.Column(db.Float)
    serving_sizes = db.Column(db.Text, default='')
    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Composite indexes for common query patterns
    __table_args__ = (
        db.Index('ix_product_available_category', 'is_available', 'category'),
        db.Index('ix_product_available_category_id', 'is_available', 'category_id'),
        db.Index('ix_product_available_featured', 'is_available', 'featured'),
        db.Index('ix_product_category_featured', 'category', 'featured'),
    )

    variations = db.relationship('ProductVariation', backref='product', lazy=True, cascade='all, delete-orphan')
    specifications_records = db.relationship(
        'ProductSpecification',
        backref='product',
        lazy=True,
        cascade='all, delete-orphan',
        order_by='ProductSpecification.sort_order',
    )

    def to_dict(self):
        try:
            serving_sizes = json.loads(self.serving_sizes or '[]')
        except (TypeError, ValueError):
            serving_sizes = []
        if not isinstance(serving_sizes, list):
            serving_sizes = []
        explicit_specs = self.specifications_records
        specs = []
        if explicit_specs:
            specs = [
                spec.to_dict()
                for spec in explicit_specs
                if spec.is_available and str(spec.label or '').strip()
            ]
        elif self.specifications:
            try:
                legacy_specs = json.loads(self.specifications)
                if isinstance(legacy_specs, list):
                    for spec in legacy_specs:
                        if isinstance(spec, dict):
                            specs.append(spec)
                        elif str(spec).strip():
                            specs.append({'label': str(spec), 'quantity_value': 0, 'unit': 'kg', 'pricing_type': 'calculated', 'price': 0, 'is_price_overridden': False, 'is_available': True, 'sort_order': 0})
            except (TypeError, ValueError):
                if str(self.specifications).strip():
                    specs = [{'label': self.specifications.strip(), 'quantity_value': 0, 'unit': 'kg', 'pricing_type': 'calculated', 'price': 0, 'is_price_overridden': False, 'is_available': True, 'sort_order': 0}]
        
        return {
            'id': self.id,
            'sku': self.sku,
            'name': self.name,
            'description': self.description,
            'specifications': specs or [],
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
            'variations': [variation.to_dict() for variation in sorted(
                (variation for variation in self.variations if variation.is_active),
                key=lambda variation: (variation.display_order, variation.id),
            )],
        }


class ProductVariation(db.Model):
    __tablename__ = 'product_variations'

    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey('products.id'), nullable=False, index=True)
    name = db.Column(db.String(100), nullable=False)
    size_label = db.Column(db.String(100), nullable=False, default='')
    selling_price = db.Column(db.Float, nullable=False, default=0.0)
    stock_quantity = db.Column(db.Integer, nullable=False, default=0)
    is_active = db.Column(db.Boolean, nullable=False, default=True, index=True)
    is_default = db.Column(db.Boolean, nullable=False, default=False, index=True)
    display_order = db.Column(db.Integer, nullable=False, default=0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        db.Index('ix_product_variation_product_active', 'product_id', 'is_active'),
    )

    def to_dict(self):
        return {
            'id': self.id,
            'product_id': self.product_id,
            'name': self.name,
            'size_label': self.size_label or self.name,
            'selling_price': float(self.selling_price),
            'price': float(self.selling_price),
            'stock_quantity': int(self.stock_quantity),
            'is_active': bool(self.is_active),
            'is_default': bool(self.is_default),
            'display_order': int(self.display_order),
        }


class ProductSpecification(db.Model):
    __tablename__ = 'product_specifications'

    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey('products.id'), nullable=False, index=True)
    label = db.Column(db.String(200), nullable=False, default='')
    value = db.Column(db.Text, nullable=False, default='')
    quantity_value = db.Column(db.Float, nullable=False, default=1.0)
    unit = db.Column(db.String(50), nullable=False, default='kg')
    pricing_type = db.Column(db.String(20), nullable=False, default='calculated')
    price = db.Column(db.Float, nullable=False, default=0.0)
    is_price_overridden = db.Column(db.Boolean, nullable=False, default=False)
    is_available = db.Column(db.Boolean, nullable=False, default=True)
    sort_order = db.Column(db.Integer, nullable=False, default=0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        db.Index('ix_product_spec_product_active', 'product_id', 'is_available'),
        db.Index('ix_product_spec_product_sort', 'product_id', 'sort_order'),
    )

    def to_dict(self):
        return {
            'id': self.id,
            'product_id': self.product_id,
            'label': self.label,
            'value': str(self.value or ''),
            'quantity_value': float(self.quantity_value),
            'unit': self.unit,
            'pricing_type': self.pricing_type,
            'price': float(self.price),
            'is_price_overridden': bool(self.is_price_overridden),
            'is_available': bool(self.is_available),
            'sort_order': int(self.sort_order),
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
    display_location = db.Column(db.String(40), nullable=False, default='offers')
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
            'display_location': self.display_location or 'offers',
            'is_published': self.is_published,
        }


class HeroContent(db.Model):
    __tablename__ = 'hero_content'

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), default='FRESH CATCH, DELIVERED EVERY DAY.')
    subtitle = db.Column(db.String(200), default='FRESH FROM LAKE VICTORIA')
    description = db.Column(db.String(500), default='')
    cta_label = db.Column(db.String(80), default='')
    cta_url = db.Column(db.String(500), default='')
    image_url = db.Column(db.String(500), default='')
    product_id = db.Column(db.Integer, db.ForeignKey('products.id'), nullable=True, index=True)
    sort_order = db.Column(db.Integer, default=0)
    is_published = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    product = db.relationship('Product', backref='hero_slides', lazy=True)

    __table_args__ = (
        db.Index('ix_hero_content_published_sort', 'is_published', 'sort_order'),
    )

    def to_dict(self):
        return {
            'id': self.id,
            'title': self.title,
            'subtitle': self.subtitle,
            'description': self.description or '',
            'cta_label': self.cta_label or '',
            'cta_url': self.cta_url or '',
            'image_url': get_cdn_url(self.image_url or ''),
            'product_id': self.product_id,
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


class Customer(db.Model):
    __tablename__ = 'customers'

    id = db.Column(db.Integer, primary_key=True)
    full_name = db.Column(db.String(200), nullable=False)
    phone = db.Column(db.String(80), nullable=False, unique=True, index=True)
    email = db.Column(db.String(200), unique=True, index=True)
    pin_hash = db.Column(db.String(255))
    auth_token = db.Column(db.String(255), unique=True, index=True)
    is_active = db.Column(db.Boolean, default=True)
    email_verified_at = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id,
            'full_name': self.full_name,
            'phone': self.phone,
            'email': self.email,
            'email_verified': self.email_verified_at is not None,
            'email_verified_at': self.email_verified_at.isoformat() if self.email_verified_at else None,
            'is_active': self.is_active,
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


class CustomerSession(db.Model):
    __tablename__ = 'customer_sessions'

    id = db.Column(db.Integer, primary_key=True)
    customer_id = db.Column(db.Integer, db.ForeignKey('customers.id'), nullable=False, index=True)
    token = db.Column(db.String(255), unique=True, nullable=False, index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    revoked_at = db.Column(db.DateTime)


class LegalAcceptance(db.Model):
    __tablename__ = 'legal_acceptances'

    id = db.Column(db.Integer, primary_key=True)
    session_hash = db.Column(db.String(64), index=True)
    customer_id = db.Column(db.Integer, db.ForeignKey('customers.id'), index=True)
    order_id = db.Column(db.Integer, db.ForeignKey('orders.id'), index=True)
    consent_type = db.Column(db.String(40), nullable=False, index=True)
    policy_version = db.Column(db.String(40), nullable=False)
    accepted_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id,
            'consent_type': self.consent_type,
            'policy_version': self.policy_version,
            'accepted_at': self.accepted_at.isoformat() if self.accepted_at else None,
        }


class OverviewBaseline(db.Model):
    __tablename__ = 'overview_baselines'

    id = db.Column(db.Integer, primary_key=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)


class AnalyticsEvent(db.Model):
    __tablename__ = 'analytics_events'

    id = db.Column(db.Integer, primary_key=True)
    event_type = db.Column(db.String(50), nullable=False, index=True)
    visitor_id = db.Column(db.String(80), nullable=False, index=True)
    customer_id = db.Column(db.Integer, db.ForeignKey('customers.id'), nullable=True, index=True)
    country = db.Column(db.String(80), nullable=False, default='Kenya', index=True)
    path = db.Column(db.String(255), nullable=False, default='/')
    page_title = db.Column(db.String(255), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, index=True)


class CustomerActivityEvent(db.Model):
    __tablename__ = 'customer_activity_events'

    id = db.Column(db.Integer, primary_key=True)
    customer_id = db.Column(db.Integer, db.ForeignKey('customers.id'), nullable=False, index=True)
    event_type = db.Column(db.String(40), nullable=False, index=True)
    event_key = db.Column(db.String(120), unique=True, index=True)
    session_id = db.Column(db.String(120), nullable=True)
    order_id = db.Column(db.Integer, db.ForeignKey('orders.id'), nullable=True, index=True)
    success = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, index=True)

    customer = db.relationship('Customer', backref=db.backref('activity_events', lazy=True))


class Order(db.Model):
    __tablename__ = 'orders'

    id = db.Column(db.Integer, primary_key=True)
    order_number = db.Column(db.String(80), unique=True, nullable=False, index=True)
    tracking_number = db.Column(db.String(80), unique=True, index=True)
    idempotency_key = db.Column(db.String(100), index=True)
    customer_name = db.Column(db.String(200))
    customer_phone = db.Column(db.String(80), index=True)
    customer_email = db.Column(db.String(200))
    delivery_area = db.Column(db.String(100), default='Nairobi')
    delivery_address = db.Column(db.String(200))
    delivery_zone = db.Column(db.String(200))
    destination_name = db.Column(db.String(200))
    destination_type = db.Column(db.String(60))
    destination_address = db.Column(db.String(500))
    additional_location_details = db.Column(db.Text, default='')
    building_location_details = db.Column(db.Text, default='')
    dispatch_hub = db.Column(db.String(500))
    source = db.Column(db.String(40), default='ONLINE')
    subtotal = db.Column(db.Float, default=0.0)
    discount = db.Column(db.Float, default=0.0)
    delivery_fee = db.Column(db.Float, default=0.0)
    total = db.Column(db.Float, default=0.0)
    order_status = db.Column(db.String(80), default='PENDING_CONFIRMATION', index=True)
    payment_status = db.Column(db.String(80), default='PENDING', index=True)
    whatsapp_status = db.Column(db.String(80), default='PENDING')
    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)

    # GPS-based delivery fields
    customer_latitude = db.Column(db.Float, nullable=True)
    customer_longitude = db.Column(db.Float, nullable=True)
    shop_latitude = db.Column(db.Float, nullable=True)
    shop_longitude = db.Column(db.Float, nullable=True)
    distance_km = db.Column(db.Float, nullable=True)
    distance_miles = db.Column(db.Float, nullable=True)
    delivery_zone_number = db.Column(db.Integer, nullable=True)
    paid_at = db.Column(db.DateTime, nullable=True)

    items = db.relationship('OrderItem', backref='order', lazy=True, cascade='all, delete-orphan')

    __table_args__ = (
        db.Index('ix_order_status_created', 'order_status', 'created_at'),
        db.Index('ix_order_customer_phone', 'customer_phone'),
    )

    def to_dict(self, include_admin_details=False):
        return {
            'id': self.id,
            'order_number': self.order_number,
            'tracking_number': self.tracking_number or self.order_number,
            'idempotency_key': self.idempotency_key,
            'customer_name': self.customer_name,
            'customer_phone': self.customer_phone,
            'delivery_area': self.delivery_area,
            'delivery_address': self.delivery_address,
            'delivery_zone': self.delivery_zone,
            'destination_name': self.destination_name,
            'destination_type': self.destination_type,
            'destination_address': self.destination_address,
            'additional_location_details': self.additional_location_details or '',
            'building_location_details': self.building_location_details or '',
            'dispatch_hub': self.dispatch_hub,
            'source': self.source,
            'subtotal': float(self.subtotal),
            'discount': float(self.discount),
            'delivery_fee': float(self.delivery_fee),
            'total': float(self.total),
            'status': self.order_status,
            'order_status': self.order_status,
            'payment_status': self.payment_status,
            'amount_paid': round(sum(float(payment.amount or 0) for payment in self.payment_verifications), 2),
            'amount_due': max(0.0, round(
                float(self.total or 0) - sum(float(payment.amount or 0) for payment in self.payment_verifications),
                2,
            )),
            'payment_history': [payment.to_dict(include_admin_details) for payment in sorted(
                self.payment_verifications,
                key=lambda item: item.verified_at or datetime.min,
            )],
            'whatsapp_status': self.whatsapp_status,
            'items': [item.to_dict() for item in self.items],
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'status_history': [update.to_dict(include_admin_details) for update in sorted(self.status_updates, key=lambda item: item.created_at or datetime.min)],
            'customer_latitude': self.customer_latitude,
            'customer_longitude': self.customer_longitude,
            'shop_latitude': self.shop_latitude,
            'shop_longitude': self.shop_longitude,
            'distance_km': self.distance_km,
            'distance_miles': self.distance_miles,
            'delivery_zone_number': self.delivery_zone_number,
            'paid_at': self.paid_at.isoformat() if self.paid_at else None,
        }


class OrderItem(db.Model):
    __tablename__ = 'order_items'

    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey('orders.id'), nullable=False)
    product_id = db.Column(db.Integer, db.ForeignKey('products.id'))
    menu_poster_id = db.Column(db.Integer, db.ForeignKey('menu_posters.id', ondelete='SET NULL'), index=True)
    product_name = db.Column(db.String(200), nullable=False)
    quantity = db.Column(db.Integer, nullable=False)
    unit_price = db.Column(db.Float, nullable=False)
    total_price = db.Column(db.Float, nullable=False)
    variation_id = db.Column(db.Integer, db.ForeignKey('product_variations.id'), nullable=True)
    variation_name = db.Column(db.String(100), nullable=True)

    def to_dict(self):
        return {
            'id': self.id,
            'product_id': self.product_id,
            'menu_poster_id': self.menu_poster_id,
            'product_name': self.product_name,
            'quantity': self.quantity,
            'unit_price': float(self.unit_price),
            'total_price': float(self.total_price),
            'variation_id': self.variation_id,
            'variation_name': self.variation_name or '',
        }


class OrderStatusUpdate(db.Model):
    __tablename__ = 'order_status_updates'

    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey('orders.id'), nullable=False)
    status = db.Column(db.String(80), nullable=False)
    note = db.Column(db.String(500), default='')
    admin_id = db.Column(db.Integer, db.ForeignKey('admin_users.id'))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    order = db.relationship('Order', backref=db.backref('status_updates', lazy=True, cascade='all, delete-orphan'))
    admin = db.relationship('AdminUser')

    def to_dict(self, include_admin_details=False):
        data = {
            'id': self.id,
            'status': self.status,
            'note': self.note or '',
            'updated_by': 'Administrator' if self.admin_id is not None else 'System',
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }
        if include_admin_details:
            data['admin_id'] = self.admin_id
            data['admin_name'] = self.admin.full_name if self.admin else None
        return data


class OrderPaymentVerification(db.Model):
    __tablename__ = 'order_payment_verifications'

    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey('orders.id'), nullable=False, index=True)
    payment_method = db.Column(db.String(40), nullable=False)
    payment_reference = db.Column(db.String(120), unique=True)
    amount = db.Column(db.Float, nullable=False)
    verification_source = db.Column(db.String(40), nullable=False, default='manual_admin')
    note = db.Column(db.String(500), default='')
    verified_by = db.Column(db.Integer, db.ForeignKey('admin_users.id'))
    verified_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    order = db.relationship(
        'Order',
        backref=db.backref('payment_verifications', lazy=True, cascade='all, delete-orphan'),
    )
    admin = db.relationship('AdminUser')

    def to_dict(self, include_admin_details=False):
        data = {
            'id': self.id,
            'payment_method': self.payment_method,
            'payment_reference': self.payment_reference,
            'amount': float(self.amount),
            'verification_source': self.verification_source,
            'note': self.note or '',
            'verified_at': self.verified_at.isoformat() if self.verified_at else None,
        }
        if include_admin_details:
            data['verified_by'] = self.verified_by
            data['verified_by_name'] = self.admin.full_name if self.admin else None
        return data


class DeliveryZone(db.Model):
    __tablename__ = 'delivery_zones'

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(40), unique=True, nullable=True)
    name = db.Column(db.String(200), nullable=False, index=True)
    fee_kes = db.Column(db.Float, default=0.0, nullable=False)
    minimum_order_amount = db.Column(db.Float, default=0.0, nullable=False)
    dispatch_hub = db.Column(db.String(500), default='')
    is_active = db.Column(db.Boolean, default=True, index=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    destinations = db.relationship('DeliveryDestination', backref='zone', lazy=True, cascade='all, delete-orphan')

    def to_dict(self):
        return {
            'id': self.id,
            'code': self.code,
            'name': self.name,
            'fee_kes': float(self.fee_kes),
            'minimum_order_amount': float(self.minimum_order_amount or 0),
            'dispatch_hub': self.dispatch_hub,
            'is_active': bool(self.is_active),
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
        }


class DeliveryDestination(db.Model):
    __tablename__ = 'delivery_destinations'

    id = db.Column(db.Integer, primary_key=True)
    zone_id = db.Column(db.Integer, db.ForeignKey('delivery_zones.id'), nullable=False, index=True)
    fee_kes = db.Column(db.Float, nullable=True)
    name = db.Column(db.String(200), nullable=False, index=True)
    type = db.Column(db.String(60), nullable=False, default='apartment')
    corridor = db.Column(db.String(80), default='')
    address = db.Column(db.String(500), default='')
    latitude = db.Column(db.Float, nullable=True)
    longitude = db.Column(db.Float, nullable=True)
    is_active = db.Column(db.Boolean, default=True, index=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id,
            'zone_id': self.zone_id,
            'fee_kes': float(
                self.fee_kes
                if self.fee_kes is not None
                else (self.zone.fee_kes if self.zone else 0)
            ),
            'name': self.name,
            'type': self.type,
            'corridor': self.corridor,
            'address': self.address,
            'latitude': self.latitude,
            'longitude': self.longitude,
            'is_active': bool(self.is_active),
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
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
    product_id = db.Column(db.Integer, db.ForeignKey('products.id'), nullable=True)
    product_sku = db.Column(db.String(100))
    product_name = db.Column(db.String(200))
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
    display_location = db.Column(db.String(40), nullable=False, default='deals')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def to_dict(self):
        try:
            associated_products = json.loads(self.product_ids or '[]')
        except (TypeError, ValueError):
            associated_products = []
        if not isinstance(associated_products, list):
            associated_products = []
        original_price = float(self.original_price or 0)
        deal_price = float(self.deal_price or 0)
        discount_amount = max(0.0, original_price - deal_price)
        discount_percentage = round(discount_amount / original_price * 100, 2) if original_price > 0 else 0.0
        return {
            'id': self.id,
            'title': self.title,
            'description': self.description or '',
            'image_url': get_cdn_url(self.image_url or ''),
            'deal_type': self.deal_type or 'bundle',
            'product_ids': associated_products,
            'original_price': float(self.original_price or 0),
            'deal_price': float(self.deal_price or 0),
            'discount_amount': discount_amount,
            'discount_percentage': discount_percentage,
            'discount_info': self.discount_info or '',
            'start_date': self.start_date.isoformat() if self.start_date else None,
            'end_date': self.end_date.isoformat() if self.end_date else None,
            'is_active': bool(self.is_active),
            'is_featured': bool(self.is_featured),
            'display_order': self.display_order or 0,
            'display_location': self.display_location or 'deals',
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
        }


class AdminSetting(db.Model):
    __tablename__ = 'admin_settings'

    id = db.Column(db.Integer, primary_key=True)
    key = db.Column(db.String(100), unique=True, nullable=False)
    value = db.Column(db.Text, default='')
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class MenuPoster(db.Model):
    __tablename__ = 'menu_posters'
    __table_args__ = (
        UniqueConstraint(
            'source_type',
            'source_featured_menu_id',
            name='uq_menu_poster_featured_menu_source',
        ),
        db.Index('ix_menu_posters_public_order', 'is_published', 'is_deleted', 'display_order'),
    )

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    category = db.Column(db.String(100), nullable=False, default='Menu')
    image_url = db.Column(db.String(1000), nullable=False)
    description = db.Column(db.String(500), nullable=False, default='')
    price = db.Column(db.Float, nullable=False, default=0.0)
    source_type = db.Column(db.String(32), nullable=False, default='upload')
    source_featured_menu_id = db.Column(db.Integer)
    is_published = db.Column(db.Boolean, nullable=False, default=False, index=True)
    display_order = db.Column(db.Integer, nullable=False, default=0)
    is_deleted = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    def to_dict(self, use_cdn=False):
        return {
            'id': self.id,
            'title': self.title,
            'category': self.category,
            'image_url': get_cdn_url(self.image_url or '') if use_cdn else (self.image_url or ''),
            'description': self.description or '',
            'price': float(self.price or 0),
            'source_type': self.source_type,
            'source_featured_menu_id': self.source_featured_menu_id,
            'is_published': bool(self.is_published),
            'display_order': int(self.display_order or 0),
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
        }


class AdminPushSubscription(db.Model):
    __tablename__ = 'admin_push_subscriptions'

    id = db.Column(db.Integer, primary_key=True)
    admin_id = db.Column(db.Integer, nullable=False, index=True)
    endpoint = db.Column(db.Text, nullable=False, unique=True)
    p256dh_key = db.Column(db.Text, nullable=False)
    auth_key = db.Column(db.Text, nullable=False)
    device_label = db.Column(db.String(200), default='Administrator device')
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    last_used_at = db.Column(db.DateTime)


class OrderNotificationDelivery(db.Model):
    __tablename__ = 'order_notification_deliveries'

    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, nullable=False, index=True)
    order_number = db.Column(db.String(80), nullable=False, index=True)
    channel = db.Column(db.String(40), nullable=False, index=True)
    recipient = db.Column(db.String(255), nullable=False)
    event_key = db.Column(db.String(255), nullable=False, unique=True)
    status = db.Column(db.String(20), nullable=False, default='pending', index=True)
    error_message = db.Column(db.Text, default='')
    attempt_count = db.Column(db.Integer, nullable=False, default=0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    sent_at = db.Column(db.DateTime)


class AdminToken(db.Model):
    __tablename__ = 'admin_tokens'

    id = db.Column(db.Integer, primary_key=True)
    token = db.Column(db.String(255), unique=True, nullable=False, index=True)
    email = db.Column(db.String(200), nullable=False, index=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    expires_at = db.Column(db.DateTime, nullable=False)
    last_used_at = db.Column(db.DateTime)
    revoked = db.Column(db.Boolean, default=False)

    def is_valid(self) -> bool:
        if self.revoked:
            return False
        return datetime.utcnow() < self.expires_at


class LoyaltyAccount(db.Model):
    __tablename__ = 'loyalty_accounts'

    id = db.Column(db.Integer, primary_key=True)
    customer_id = db.Column(db.Integer, db.ForeignKey('customers.id'), unique=True, nullable=False)
    customer_name = db.Column(db.String(200))
    phone = db.Column(db.String(80))
    email = db.Column(db.String(200))
    available_points = db.Column(db.Integer, default=0)
    total_earned = db.Column(db.Integer, default=0)
    total_redeemed = db.Column(db.Integer, default=0)
    is_active = db.Column(db.Boolean, default=True)
    last_activity_at = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    customer = db.relationship('Customer', backref=db.backref('loyalty_account', uselist=False), lazy=True)

    def to_dict(self):
        return {
            'id': self.id,
            'customer_id': self.customer_id,
            'customer_name': self.customer_name,
            'phone': self.phone,
            'email': self.email,
            'available_points': self.available_points,
            'total_earned': self.total_earned,
            'total_redeemed': self.total_redeemed,
            'is_active': self.is_active,
            'last_activity_at': self.last_activity_at.isoformat() if self.last_activity_at else None,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
        }


class LoyaltyTransaction(db.Model):
    __tablename__ = 'loyalty_transactions'

    id = db.Column(db.Integer, primary_key=True)
    account_id = db.Column(db.Integer, db.ForeignKey('loyalty_accounts.id'), nullable=False)
    transaction_type = db.Column(db.String(40), nullable=False)
    points = db.Column(db.Integer, nullable=False)
    balance_after = db.Column(db.Integer, nullable=False)
    reference_type = db.Column(db.String(40))
    reference_id = db.Column(db.String(120))
    description = db.Column(db.Text, default='')
    order_amount = db.Column(db.Float)
    admin_id = db.Column(db.Integer)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    account = db.relationship('LoyaltyAccount', backref=db.backref('transactions', lazy=True, order_by='LoyaltyTransaction.created_at.desc()'))

    __table_args__ = (
        db.UniqueConstraint('account_id', 'reference_type', 'reference_id', 'transaction_type', name='uq_loyalty_tx_unique'),
    )

    def to_dict(self):
        return {
            'id': self.id,
            'account_id': self.account_id,
            'transaction_type': self.transaction_type,
            'points': self.points,
            'balance_after': self.balance_after,
            'reference_type': self.reference_type,
            'reference_id': self.reference_id,
            'description': self.description or '',
            'order_amount': float(self.order_amount) if self.order_amount else None,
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
    status = db.Column(db.String(40), default='pending')
    expires_at = db.Column(db.DateTime, nullable=False)
    confirmed_at = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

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
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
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
    points_per_kes = db.Column(db.Float, default=0.01)
    point_value_kes = db.Column(db.Float, default=10.0)
    min_redemption_points = db.Column(db.Integer, default=1)
    max_redemption_percent = db.Column(db.Float, default=100.0)
    min_order_for_points = db.Column(db.Float, default=0.0)
    points_expire_days = db.Column(db.Integer, default=365)
    earn_on_discounted = db.Column(db.Boolean, default=True)
    earn_on_redeemed_portion = db.Column(db.Boolean, default=False)
    programme_active = db.Column(db.Boolean, default=True)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    DEFAULTS = {
        'points_per_kes': 0.01,
        'point_value_kes': 10.0,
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
    transaction_type = db.Column(db.String(50), nullable=False)
    amount = db.Column(db.Float, nullable=False)
    balance_before = db.Column(db.Float)
    balance_after = db.Column(db.Float, nullable=False)
    reference_type = db.Column(db.String(50))
    reference_id = db.Column(db.String(120))
    description = db.Column(db.Text, default='')
    status = db.Column(db.String(40), default='completed')
    admin_id = db.Column(db.Integer)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    account = db.relationship('WalletAccount', backref=db.backref('transactions', lazy=True, order_by='WalletTransaction.created_at.desc()'))

    __table_args__ = (
        db.UniqueConstraint('account_id', 'reference_type', 'reference_id', 'transaction_type', name='uq_wallet_tx_unique'),
    )

    def to_dict(self):
        display_type = {
            'recharge_approved': 'Recharge',
            'recharge_verified': 'Recharge',
            'purchase_deduction': 'Purchase',
            'purchase': 'Purchase',
            'refund': 'Refund',
            'adjustment': 'Adjustment',
        }.get(self.transaction_type, self.transaction_type.replace('_', ' ').title())
        return {
            'id': self.id,
            'transaction_id': self.id,
            'account_id': self.account_id,
            'transaction_type': self.transaction_type,
            'transaction_type_display': display_type,
            'amount': float(self.amount),
            'balance_before': float(self.balance_before) if self.balance_before is not None else None,
            'balance_after': float(self.balance_after),
            'reference_type': self.reference_type,
            'reference_id': self.reference_id,
            'order_id': int(self.reference_id) if self.reference_type == 'order' and str(self.reference_id).isdigit() else None,
            'payment_method': 'Account Balance' if self.transaction_type in {'purchase_deduction', 'purchase'} else None,
            'description': self.description,
            'status': 'Successful' if self.status in {'completed', 'successful'} and self.transaction_type in {'purchase_deduction', 'purchase'} else self.status,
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
    status = db.Column(db.String(40), default='pending')
    admin_note = db.Column(db.Text, default='')
    approved_by = db.Column(db.Integer)
    approved_at = db.Column(db.DateTime)
    verification_source = db.Column(db.String(40), default='webhook')
    provider_transaction_ref = db.Column(db.String(200))
    provider_receipt_number = db.Column(db.String(200))
    rejected_by = db.Column(db.Integer)
    rejected_at = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    customer = db.relationship('Customer', backref=db.backref('recharge_requests', lazy=True))

    def to_dict(self):
        status_display = {
            'pending': 'Pending',
            'awaiting_verification': 'Awaiting Verification',
            'verified_and_credited': 'Approved',
            'approved': 'Approved',
            'rejected': 'Rejected',
            'failed': 'Failed',
            'cancelled': 'Cancelled',
            'expired': 'Expired',
            'payment_mismatch': 'Failed',
        }.get(self.status, str(self.status).replace('_', ' ').title())
        approval_status = {
            'verified_and_credited': 'approved',
            'approved': 'approved',
            'rejected': 'rejected',
        }.get(self.status, 'pending')
        return {
            'id': self.id,
            'customer_id': self.customer_id,
            'customer_name': self.customer.full_name if self.customer else '',
            'phone': self.customer.phone if self.customer else '',
            'amount': float(self.amount),
            'pending_recharge_amount': float(self.amount) if self.status in {'pending', 'awaiting_verification', 'payment_mismatch'} else 0.0,
            'payment_reference': self.payment_reference,
            'payment_method': self.payment_method,
            'status': self.status,
            'status_display': status_display,
            'approval_status': approval_status,
            'admin_note': self.admin_note,
            'approved_by': self.approved_by,
            'approved_at': self.approved_at.isoformat() if self.approved_at else None,
            'verification_source': self.verification_source,
            'provider_transaction_ref': self.provider_transaction_ref,
            'provider_receipt_number': self.provider_receipt_number,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
        }


class BusinessResetRun(db.Model):
    __tablename__ = 'business_reset_runs'

    id = db.Column(db.String(36), primary_key=True)
    request_id = db.Column(db.String(100), nullable=False, unique=True)
    admin_id = db.Column(db.Integer, db.ForeignKey('admin_users.id'), nullable=False)
    status = db.Column(db.String(32), nullable=False, default='preparing', index=True)
    inventory_reset = db.Column(db.Boolean, nullable=False, default=False)
    backup_sha256 = db.Column(db.String(64))
    data_fingerprint = db.Column(db.String(64))
    row_counts = db.Column(db.Text, nullable=False, default='{}')
    deleted_counts = db.Column(db.Text, nullable=False, default='{}')
    failure_message = db.Column(db.Text, nullable=False, default='')
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    prepared_at = db.Column(db.DateTime)
    completed_at = db.Column(db.DateTime)


class BusinessResetBackupChunk(db.Model):
    __tablename__ = 'business_reset_backup_chunks'
    __table_args__ = (
        db.UniqueConstraint('run_id', 'chunk_index', name='uq_business_reset_backup_chunk'),
    )

    id = db.Column(db.Integer, primary_key=True)
    run_id = db.Column(
        db.String(36),
        db.ForeignKey('business_reset_runs.id', ondelete='CASCADE'),
        nullable=False,
        index=True,
    )
    chunk_index = db.Column(db.Integer, nullable=False)
    data = db.Column(db.LargeBinary, nullable=False)


class ProductMediaCleanupJob(db.Model):
    __tablename__ = 'product_media_cleanup_jobs'

    id = db.Column(db.Integer, primary_key=True)
    public_id = db.Column(db.String(512), nullable=False, unique=True)
    status = db.Column(db.String(20), nullable=False, default='pending', index=True)
    attempts = db.Column(db.Integer, nullable=False, default=0)
    last_error = db.Column(db.String(500), nullable=False, default='')
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)


class PinResetRequest(db.Model):
    __tablename__ = 'pin_reset_requests'

    id = db.Column(db.Integer, primary_key=True)
    customer_id = db.Column(db.Integer, db.ForeignKey('customers.id'), nullable=False, index=True)
    phone = db.Column(db.String(80), nullable=False, index=True)
    temporary_code_hash = db.Column(db.String(255), nullable=False)
    status = db.Column(db.String(32), nullable=False, default='pending', index=True)
    attempts = db.Column(db.Integer, nullable=False, default=0)
    max_attempts = db.Column(db.Integer, nullable=False, default=5)
    failure_reason = db.Column(db.String(200))
    email_status = db.Column(db.String(24), nullable=False, default='not_sent')
    email_provider_id = db.Column(db.String(120))
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, index=True)
    expires_at = db.Column(db.DateTime, nullable=False, index=True)
    approved_by = db.Column(db.Integer, db.ForeignKey('admin_users.id'))
    approved_at = db.Column(db.DateTime)
    rejected_by = db.Column(db.Integer, db.ForeignKey('admin_users.id'))
    rejected_at = db.Column(db.DateTime)
    rejection_reason = db.Column(db.String(200))
    completed_at = db.Column(db.DateTime)

    customer = db.relationship('Customer', backref=db.backref('pin_reset_requests', lazy=True))
    approver = db.relationship('AdminUser', foreign_keys=[approved_by], lazy=True)
    rejecter = db.relationship('AdminUser', foreign_keys=[rejected_by], lazy=True)

    def to_dict(self):
        data = {
            'id': self.id,
            'customer_id': self.customer_id,
            'phone': self.phone,
            'status': self.status,
            'attempts': self.attempts,
            'max_attempts': self.max_attempts,
            'failure_reason': self.failure_reason,
            'email_status': self.email_status,
            'email_provider_id': self.email_provider_id,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'expires_at': self.expires_at.isoformat() if self.expires_at else None,
            'approved_at': self.approved_at.isoformat() if self.approved_at else None,
            'rejected_at': self.rejected_at.isoformat() if self.rejected_at else None,
            'rejection_reason': self.rejection_reason,
            'completed_at': self.completed_at.isoformat() if self.completed_at else None,
        }
        return data


class CustomerEmailVerification(db.Model):
    __tablename__ = 'customer_email_verifications'

    id = db.Column(db.Integer, primary_key=True)
    customer_id = db.Column(db.Integer, db.ForeignKey('customers.id'), nullable=False, index=True)
    email = db.Column(db.String(200), nullable=False)
    code_hash = db.Column(db.String(255), nullable=False)
    status = db.Column(db.String(24), nullable=False, default='issuing', index=True)
    attempts = db.Column(db.Integer, nullable=False, default=0)
    max_attempts = db.Column(db.Integer, nullable=False, default=5)
    failure_reason = db.Column(db.String(200))
    email_provider_id = db.Column(db.String(120))
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, index=True)
    expires_at = db.Column(db.DateTime, nullable=False, index=True)
    verified_at = db.Column(db.DateTime)

    customer = db.relationship('Customer', backref=db.backref('email_verifications', lazy=True))


class SecurityEvent(db.Model):
    __tablename__ = 'security_events'

    id = db.Column(db.Integer, primary_key=True)
    event_type = db.Column(db.String(60), nullable=False, index=True)
    customer_id = db.Column(db.Integer, db.ForeignKey('customers.id'), nullable=True, index=True)
    phone = db.Column(db.String(80), nullable=False, index=True)
    admin_id = db.Column(db.Integer, db.ForeignKey('admin_users.id'), nullable=True)
    success = db.Column(db.Boolean, nullable=False, default=True)
    ip_address = db.Column(db.String(80))
    user_agent = db.Column(db.String(500))
    details = db.Column(db.Text, default='')
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, index=True)

    customer = db.relationship('Customer', backref=db.backref('security_events', lazy=True))
    admin = db.relationship('AdminUser', backref=db.backref('security_events', lazy=True))

    def to_dict(self):
        return {
            'id': self.id,
            'event_type': self.event_type,
            'customer_id': self.customer_id,
            'phone': self.phone,
            'admin_id': self.admin_id,
            'success': bool(self.success),
            'ip_address': self.ip_address,
            'details': self.details or '',
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


class LoyaltyRewardProduct(db.Model):
    __tablename__ = 'loyalty_rewards'

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, default='')
    image_url = db.Column(db.String(500), default='')
    points_required = db.Column(db.Integer, nullable=False, default=0)
    min_available_points = db.Column(db.Integer, nullable=False, default=0)
    category = db.Column(db.String(80), default='')
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    display_order = db.Column(db.Integer, nullable=False, default=0)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id,
            'name': self.name,
            'description': self.description or '',
            'image_url': self.image_url or '',
            'points_required': self.points_required,
            'min_available_points': self.min_available_points,
            'category': self.category or '',
            'is_active': bool(self.is_active),
            'display_order': self.display_order or 0,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
        }


class LoyaltyRedemptionRequest(db.Model):
    __tablename__ = 'loyalty_redemption_requests'

    id = db.Column(db.Integer, primary_key=True)
    account_id = db.Column(db.Integer, db.ForeignKey('loyalty_accounts.id'), nullable=False, index=True)
    reward_product_id = db.Column(db.Integer, db.ForeignKey('loyalty_rewards.id'), nullable=False, index=True)
    points_required = db.Column(db.Integer, nullable=False)
    status = db.Column(db.String(32), nullable=False, default='pending', index=True)
    admin_id = db.Column(db.Integer, db.ForeignKey('admin_users.id'), nullable=True)
    rejection_reason = db.Column(db.String(200))
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, index=True)
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)
    processed_at = db.Column(db.DateTime)

    account = db.relationship('LoyaltyAccount', backref=db.backref('redemption_requests', lazy=True))
    reward_product = db.relationship('LoyaltyRewardProduct', lazy=True)
    admin = db.relationship('AdminUser', backref=db.backref('processed_redemption_requests', lazy=True))

    __table_args__ = (
        db.UniqueConstraint('account_id', 'reward_product_id', 'status', name='uq_loyalty_redemption_active'),
    )

    def to_dict(self):
        return {
            'id': self.id,
            'account_id': self.account_id,
            'reward_product_id': self.reward_product_id,
            'points_required': self.points_required,
            'status': self.status,
            'admin_id': self.admin_id,
            'rejection_reason': self.rejection_reason,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
            'processed_at': self.processed_at.isoformat() if self.processed_at else None,
        }
