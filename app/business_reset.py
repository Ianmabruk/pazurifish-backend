import hashlib
import json
import logging
import os
import re
import uuid
import zlib
from collections import Counter
from datetime import date, datetime
from urllib.parse import urlsplit

from sqlalchemy import case, delete, insert, text, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.extensions import db
from app.models import (
    AdminSetting,
    BlogArticle,
    BusinessResetBackupChunk,
    BusinessResetRun,
    Category,
    Deal,
    HeroContent,
    LoyaltyAccount,
    LoyaltyConsent,
    LoyaltyRedemption,
    LoyaltySettings,
    LoyaltyTransaction,
    Offer,
    Order,
    OrderItem,
    OrderStatusUpdate,
    Product,
    ProductSpecification,
    ProductMediaCleanupJob,
    ProductVariation,
    RechargeRequest,
    Sale,
    SaleItem,
    StockMovement,
    WalletAccount,
    WalletTransaction,
    WhatsAppMessage,
)


logger = logging.getLogger(__name__)
RESET_CONFIRMATION_PHRASE = 'RESET BUSINESS DATA'
PRODUCT_DELETE_CONFIRMATION_PHRASE = 'DELETE PRODUCTS PERMANENTLY'
BACKUP_CHUNK_SIZE = 1024 * 1024
BACKUP_CHUNKS_PER_FLUSH = 8
CLOUDINARY_URL_PATTERN = re.compile(r"""https?://res\.cloudinary\.com/[^"'\s<>]+""", re.IGNORECASE)


def _json_line(value):
    return (json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False) + '\n').encode('utf-8')


def _serialized_value(value):
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return value


def _model_record(instance, fields=None):
    columns = fields or [column.name for column in instance.__table__.columns]
    return {name: _serialized_value(getattr(instance, name)) for name in columns}


def _reset_sources(inventory_reset):
    sources = [
        ('orders', Order.query.order_by(Order.id)),
        ('order_items', OrderItem.query.order_by(OrderItem.id)),
        ('order_status_updates', OrderStatusUpdate.query.order_by(OrderStatusUpdate.id)),
        ('sales', Sale.query.order_by(Sale.id)),
        ('sale_items', SaleItem.query.order_by(SaleItem.id)),
        ('stock_movements', StockMovement.query.order_by(StockMovement.id)),
        (
            'order_linked_whatsapp_messages',
            WhatsAppMessage.query.filter(WhatsAppMessage.order_id.is_not(None)).order_by(WhatsAppMessage.id),
        ),
        (
            'loyalty_accounts',
            LoyaltyAccount.query.order_by(LoyaltyAccount.id),
        ),
        (
            'loyalty_transactions',
            LoyaltyTransaction.query.order_by(LoyaltyTransaction.id),
        ),
        (
            'loyalty_redemptions',
            LoyaltyRedemption.query.order_by(LoyaltyRedemption.id),
        ),
        ('loyalty_consents', LoyaltyConsent.query.order_by(LoyaltyConsent.id)),
        ('loyalty_settings', LoyaltySettings.query.order_by(LoyaltySettings.id)),
        ('wallet_accounts', WalletAccount.query.order_by(WalletAccount.id)),
        ('wallet_transactions', WalletTransaction.query.order_by(WalletTransaction.id)),
        ('recharge_requests', RechargeRequest.query.order_by(RechargeRequest.id)),
    ]
    if inventory_reset:
        sources.extend([
            ('product_inventory', Product.query.order_by(Product.id), ('id', 'stock_quantity')),
            (
                'variation_inventory',
                ProductVariation.query.order_by(ProductVariation.id),
                ('id', 'product_id', 'stock_quantity'),
            ),
        ])
    return sources


def _write_backup(run):
    compressor = zlib.compressobj(level=6, wbits=16 + zlib.MAX_WBITS)
    compressed_buffer = bytearray()
    pending_chunks = []
    chunk_index = 0
    snapshot_digest = hashlib.sha256()
    data_digest = hashlib.sha256()
    row_counts = {}

    def store_compressed(data):
        nonlocal chunk_index
        if not data:
            return
        compressed_buffer.extend(data)
        while len(compressed_buffer) >= BACKUP_CHUNK_SIZE:
            chunk = bytes(compressed_buffer[:BACKUP_CHUNK_SIZE])
            del compressed_buffer[:BACKUP_CHUNK_SIZE]
            pending_chunks.append({
                'run_id': run.id,
                'chunk_index': chunk_index,
                'data': chunk,
            })
            chunk_index += 1
            if len(pending_chunks) >= BACKUP_CHUNKS_PER_FLUSH:
                db.session.execute(insert(BusinessResetBackupChunk), pending_chunks)
                pending_chunks.clear()

    def write_raw(data, include_in_fingerprint=False):
        snapshot_digest.update(data)
        if include_in_fingerprint:
            data_digest.update(data)
        store_compressed(compressor.compress(data))

    header = {
        'backup_version': 1,
        'run_id': run.id,
        'created_at': datetime.utcnow().isoformat(),
        'inventory_reset': bool(run.inventory_reset),
    }
    write_raw(_json_line({'header': header}))

    for table_name, query, *field_spec in _reset_sources(run.inventory_reset):
        fields = field_spec[0] if field_spec else None
        row_counts[table_name] = 0
        for instance in query.yield_per(500):
            line = _json_line({'table': table_name, 'record': _model_record(instance, fields)})
            write_raw(line, include_in_fingerprint=True)
            row_counts[table_name] += 1

    store_compressed(compressor.flush())
    if compressed_buffer:
        pending_chunks.append({
            'run_id': run.id,
            'chunk_index': chunk_index,
            'data': bytes(compressed_buffer),
        })
    if pending_chunks:
        db.session.execute(insert(BusinessResetBackupChunk), pending_chunks)
    db.session.flush()
    return snapshot_digest.hexdigest(), data_digest.hexdigest(), row_counts


def _verify_backup(run_id, expected_sha256):
    decompressor = zlib.decompressobj(wbits=16 + zlib.MAX_WBITS)
    digest = hashlib.sha256()
    expected_index = 0
    chunks = BusinessResetBackupChunk.query.filter_by(run_id=run_id).order_by(
        BusinessResetBackupChunk.chunk_index
    )
    for chunk in chunks.yield_per(10):
        if chunk.chunk_index != expected_index:
            return False
        expected_index += 1
        raw = decompressor.decompress(bytes(chunk.data))
        digest.update(raw)
        if decompressor.unused_data:
            return False
    digest.update(decompressor.flush())
    return decompressor.eof and digest.hexdigest() == expected_sha256 and expected_index > 0


def prepare_business_reset(admin, request_id, inventory_reset):
    if not isinstance(request_id, str) or not re.fullmatch(r'[A-Za-z0-9._:-]{1,100}', request_id):
        return {'error': 'A valid request_id is required.'}, 400
    if type(inventory_reset) is not bool:
        return {'error': 'inventory_reset must be a boolean.'}, 400

    existing = BusinessResetRun.query.filter_by(request_id=request_id).first()
    if existing is not None:
        if existing.admin_id != admin.id or existing.inventory_reset != inventory_reset:
            return {'error': 'That request_id is already in use.'}, 409
        return {'run': business_reset_run_payload(existing)}, 200

    run = BusinessResetRun(
        id=str(uuid.uuid4()),
        request_id=request_id,
        admin_id=admin.id,
        inventory_reset=inventory_reset,
        status='preparing',
    )
    db.session.add(run)
    try:
        db.session.flush()
        backup_sha256, data_fingerprint, row_counts = _write_backup(run)
        run.backup_sha256 = backup_sha256
        run.data_fingerprint = data_fingerprint
        run.row_counts = json.dumps(row_counts, sort_keys=True)
        db.session.commit()
    except Exception:
        db.session.rollback()
        logger.exception('Could not create business reset backup')
        return {'error': 'Backup creation failed; no business data was reset.'}, 500

    try:
        verified = _verify_backup(run.id, backup_sha256)
    except Exception:
        logger.exception('Could not verify business reset backup')
        verified = False

    if not verified:
        run = db.session.get(BusinessResetRun, run.id)
        if run is not None:
            run.status = 'backup_failed'
            run.failure_message = 'Stored backup verification failed.'
            db.session.commit()
        return {'error': 'Backup verification failed; no business data was reset.'}, 500

    run = db.session.get(BusinessResetRun, run.id)
    run.status = 'prepared'
    run.prepared_at = datetime.utcnow()
    db.session.commit()
    return {'run': business_reset_run_payload(run)}, 201


def business_reset_run_payload(run):
    try:
        row_counts = json.loads(run.row_counts or '{}')
    except (TypeError, ValueError):
        row_counts = {}
    try:
        deleted_counts = json.loads(run.deleted_counts or '{}')
    except (TypeError, ValueError):
        deleted_counts = {}
    return {
        'id': run.id,
        'status': run.status,
        'inventory_reset': bool(run.inventory_reset),
        'backup_sha256': run.backup_sha256,
        'row_counts': row_counts,
        'deleted_counts': deleted_counts,
        'failure_message': run.failure_message or '',
        'created_at': run.created_at.isoformat() if run.created_at else None,
        'prepared_at': run.prepared_at.isoformat() if run.prepared_at else None,
        'completed_at': run.completed_at.isoformat() if run.completed_at else None,
        'confirmation_phrase': RESET_CONFIRMATION_PHRASE if run.status == 'prepared' else None,
    }


def _lock_reset_tables(inventory_reset):
    if db.engine.dialect.name != 'postgresql':
        return
    tables = {
        model.__tablename__
        for model in (
            Order,
            OrderItem,
            OrderStatusUpdate,
            Sale,
            SaleItem,
            StockMovement,
            WhatsAppMessage,
            LoyaltyAccount,
            LoyaltyTransaction,
            LoyaltyRedemption,
            LoyaltyConsent,
            LoyaltySettings,
            WalletAccount,
            WalletTransaction,
            RechargeRequest,
        )
    }
    if inventory_reset:
        tables.update({'products', 'product_variations'})
    db.session.execute(text(
        f"LOCK TABLE {', '.join(sorted(tables))} IN SHARE ROW EXCLUSIVE MODE"
    ))


def _delete_rows(model, condition=None):
    statement = delete(model)
    if condition is not None:
        statement = statement.where(condition)
    result = db.session.execute(statement)
    return int(result.rowcount or 0)


def _fingerprint_reset_data(inventory_reset):
    digest = hashlib.sha256()
    counts = {}
    for table_name, query, *field_spec in _reset_sources(inventory_reset):
        fields = field_spec[0] if field_spec else None
        count = 0
        for instance in query.yield_per(500):
            digest.update(_json_line({'table': table_name, 'record': _model_record(instance, fields)}))
            count += 1
        counts[table_name] = count
    return digest.hexdigest(), counts


def execute_business_reset(admin, run_id, confirmation):
    if confirmation != RESET_CONFIRMATION_PHRASE:
        return {'error': f'Type "{RESET_CONFIRMATION_PHRASE}" exactly to continue.'}, 400
    run = BusinessResetRun.query.filter_by(id=run_id, admin_id=admin.id).first()
    if run is None:
        return {'error': 'Reset preparation not found.'}, 404
    if run.status == 'completed':
        return {'run': business_reset_run_payload(run), 'already_completed': True}, 200
    if run.status != 'prepared':
        return {'error': f'Reset is not ready to execute (status: {run.status}).'}, 409

    try:
        backup_verified = _verify_backup(run.id, run.backup_sha256)
    except Exception:
        logger.exception('Could not verify business reset backup before execution')
        backup_verified = False
    if not backup_verified:
        run.status = 'backup_failed'
        run.failure_message = 'Stored backup verification failed before reset.'
        db.session.commit()
        return {'error': 'Backup verification failed; no business data was reset.'}, 500

    try:
        updated = db.session.execute(
            update(BusinessResetRun)
            .where(BusinessResetRun.id == run.id, BusinessResetRun.status == 'prepared')
            .values(status='executing')
        )
        if updated.rowcount != 1:
            db.session.rollback()
            return {'error': 'This reset is already being processed or is no longer ready.'}, 409
        _lock_reset_tables(run.inventory_reset)

        current_fingerprint, _ = _fingerprint_reset_data(run.inventory_reset)
        if current_fingerprint != run.data_fingerprint:
            run.status = 'stale'
            run.failure_message = 'Business data changed after the backup was prepared.'
            db.session.commit()
            return {'error': 'Business data changed after backup; prepare a new verified backup.'}, 409

        deleted_counts = {
            'order_status_updates': _delete_rows(OrderStatusUpdate),
            'order_items': _delete_rows(OrderItem),
            'order_linked_whatsapp_messages': _delete_rows(
                WhatsAppMessage, WhatsAppMessage.order_id.is_not(None)
            ),
            'sale_items': _delete_rows(SaleItem),
            'sales': _delete_rows(Sale),
            'orders': _delete_rows(Order),
            'stock_movements': _delete_rows(StockMovement),
        }
        detached_redemptions = db.session.execute(
            update(LoyaltyRedemption)
            .where(LoyaltyRedemption.order_id.is_not(None))
            .values(order_id=None)
        )
        deleted_counts['loyalty_redemptions_detached'] = int(detached_redemptions.rowcount or 0)

        if run.inventory_reset:
            product_stock = db.session.execute(
                update(Product).values(stock_quantity=0)
            )
            variation_stock = db.session.execute(
                update(ProductVariation).values(stock_quantity=0)
            )
            deleted_counts['products_inventory_reset'] = int(product_stock.rowcount or 0)
            deleted_counts['variations_inventory_reset'] = int(variation_stock.rowcount or 0)

        run.status = 'completed'
        run.deleted_counts = json.dumps(deleted_counts, sort_keys=True)
        run.failure_message = ''
        run.completed_at = datetime.utcnow()
        db.session.commit()
        return {'run': business_reset_run_payload(run)}, 200
    except Exception:
        db.session.rollback()
        logger.exception('Business reset execution failed')
        failed_run = db.session.get(BusinessResetRun, run_id)
        if failed_run is not None and failed_run.status == 'prepared':
            failed_run.status = 'failed'
            failed_run.failure_message = 'Reset transaction failed; no reset was committed.'
            db.session.commit()
        return {'error': 'Reset failed; the database transaction was rolled back.'}, 500


def _cloudinary_public_id(value):
    if not isinstance(value, str):
        return None
    for match in CLOUDINARY_URL_PATTERN.finditer(value):
        url = match.group(0).rstrip('.,);]')
        parsed = urlsplit(url)
        if parsed.hostname != 'res.cloudinary.com':
            continue
        path_parts = parsed.path.strip('/').split('/')
        if 'upload' not in path_parts:
            continue
        upload_index = path_parts.index('upload')
        version_index = next(
            (index for index in range(upload_index + 1, len(path_parts)) if re.fullmatch(r'v\d+', path_parts[index])),
            None,
        )
        if version_index is None or version_index + 1 >= len(path_parts):
            continue
        public_id = '/'.join(path_parts[version_index + 1:])
        public_id = re.sub(r'\.(?:jpe?g|png|webp|gif|avif|bmp|tiff?)$', '', public_id, flags=re.IGNORECASE)
        if public_id:
            yield public_id


def _image_reference_counts():
    fields = (
        Product.image_url,
        Product.description,
        Product.specifications,
        Offer.image_url,
        Offer.description,
        HeroContent.image_url,
        HeroContent.description,
        BlogArticle.featured_image,
        BlogArticle.content,
        BlogArticle.gallery,
        Category.image_url,
        Category.description,
        Deal.image_url,
        Deal.description,
        AdminSetting.value,
    )
    counts = Counter()
    for field in fields:
        for (value,) in db.session.query(field).yield_per(500):
            counts.update(_cloudinary_public_id(value))
    return counts


def _lock_media_reference_data(job_id):
    dialect = db.engine.dialect.name
    if dialect == 'postgresql':
        models = (Product, Offer, HeroContent, BlogArticle, Category, Deal, AdminSetting)
        tables = sorted({model.__tablename__ for model in models})
        db.session.execute(text(
            f"LOCK TABLE {', '.join(tables)} IN SHARE ROW EXCLUSIVE MODE"
        ))
        return True
    if dialect == 'sqlite':
        result = db.session.execute(
            update(ProductMediaCleanupJob)
            .where(ProductMediaCleanupJob.id == job_id, ProductMediaCleanupJob.status == 'pending')
            .values(updated_at=datetime.utcnow())
        )
        return result.rowcount == 1
    return False


def create_media_cleanup_jobs_for_values(values):
    selected_image_counts = Counter()
    for value in values:
        selected_image_counts.update(_cloudinary_public_id(value))
    if not selected_image_counts:
        return []

    all_reference_counts = _image_reference_counts()
    job_ids = []
    for public_id, selected_count in selected_image_counts.items():
        if selected_count != 1 or all_reference_counts[public_id] != 1:
            continue
        job = ProductMediaCleanupJob.query.filter_by(public_id=public_id).first()
        if job is None:
            job = ProductMediaCleanupJob(public_id=public_id, status='pending')
            db.session.add(job)
            db.session.flush()
        if job.status != 'completed':
            job_ids.append(job.id)
    return job_ids


def _create_media_cleanup_jobs(products):
    return create_media_cleanup_jobs_for_values(product.image_url for product in products)


def process_media_cleanup_jobs(job_ids=None, limit=20):
    query = ProductMediaCleanupJob.query.filter_by(status='pending').order_by(ProductMediaCleanupJob.id)
    if job_ids is not None:
        query = query.filter(ProductMediaCleanupJob.id.in_(job_ids))
    pending_total = query.count()
    jobs = query.limit(max(1, min(int(limit), 100))).all()
    if not jobs:
        return {'completed': 0, 'pending': pending_total}

    cloud_name = os.getenv('CLOUDINARY_CLOUD_NAME', '').strip()
    api_key = os.getenv('CLOUDINARY_API_KEY', '').strip()
    api_secret = os.getenv('CLOUDINARY_API_SECRET', '').strip()
    if not all((cloud_name, api_key, api_secret)):
        for job in jobs:
            job.last_error = 'Cloudinary is not configured on the server.'
        db.session.commit()
        return {'completed': 0, 'pending': pending_total}

    completed = 0
    for job in jobs:
        cleanup_succeeded = False
        try:
            if not _lock_media_reference_data(job.id):
                job.last_error = 'Image deletion is unavailable without database reference locks.'
                db.session.commit()
                continue
            if _image_reference_counts()[job.public_id] > 0:
                job.last_error = 'Image is still referenced by product or site content.'
                db.session.commit()
                continue

            import cloudinary
            import cloudinary.uploader

            cloudinary.config(
                cloud_name=cloud_name,
                api_key=api_key,
                api_secret=api_secret,
                secure=True,
            )
            result = cloudinary.uploader.destroy(job.public_id, invalidate=True, resource_type='image')
            if result.get('result') not in {'ok', 'not found'}:
                raise RuntimeError(f"Unexpected Cloudinary result: {result.get('result')!r}")
            job.status = 'completed'
            job.last_error = ''
            job.attempts += 1
            cleanup_succeeded = True
        except Exception as error:
            logger.exception('Cloudinary cleanup failed for queued media %s', job.id)
            job.attempts += 1
            job.status = 'pending'
            job.last_error = f'{type(error).__name__}: {error}'[:500]
        job.updated_at = datetime.utcnow()
        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
            logger.exception('Could not persist Cloudinary cleanup status for job %s', job.id)
            continue
        if cleanup_succeeded:
            completed += 1
    return {
        'completed': completed,
        'pending': ProductMediaCleanupJob.query.filter_by(status='pending').count()
        if job_ids is None
        else ProductMediaCleanupJob.query.filter(
            ProductMediaCleanupJob.status == 'pending',
            ProductMediaCleanupJob.id.in_(job_ids),
        ).count(),
    }


def process_media_cleanup_jobs_after_delete(job_ids):
    try:
        return process_media_cleanup_jobs(job_ids)
    except Exception:
        db.session.rollback()
        logger.exception('Media cleanup failed after a successful database deletion; jobs remain queued.')
        return {'completed': 0, 'pending': len(job_ids)}


def bulk_delete_products(product_ids, confirmation):
    if confirmation != PRODUCT_DELETE_CONFIRMATION_PHRASE:
        return {'error': f'Please confirm deletion with "{PRODUCT_DELETE_CONFIRMATION_PHRASE}".'}, 400
    if (
        not isinstance(product_ids, list)
        or not product_ids
        or len(product_ids) > 1000
        or any(type(product_id) is not int or product_id <= 0 for product_id in product_ids)
    ):
        return {'error': 'product_ids must be a non-empty list of positive integers (maximum 1000).'}, 400

    unique_ids = list(dict.fromkeys(product_ids))
    logger.info('product_delete_requested ids=%s', unique_ids)
    products = Product.query.filter(Product.id.in_(unique_ids)).order_by(Product.id).with_for_update().all()
    found_ids = {product.id for product in products}
    selected_ids = found_ids
    skipped_ids = [product_id for product_id in unique_ids if product_id not in found_ids]
    logger.info(
        'product_delete_records_found requested_count=%s found_count=%s skipped_ids=%s',
        len(unique_ids),
        len(products),
        skipped_ids,
    )
    if not products:
        return {
            'deleted_count': 0,
            'deleted_ids': [],
            'skipped_ids': skipped_ids,
            'failed': [{'id': product_id, 'reason': 'Product does not exist.'} for product_id in skipped_ids],
            'media_cleanup': {'queued': 0, 'completed': 0, 'pending': 0},
        }, 200

    deletable_ids = [product.id for product in products]
    deal_updates = []
    for deal in Deal.query.order_by(Deal.id).all():
        try:
            values = json.loads(deal.product_ids or '[]')
        except (TypeError, ValueError):
            return {'error': f'Deal {deal.id} has invalid product references; fix it before deleting products.'}, 409
        if not isinstance(values, list):
            return {'error': f'Deal {deal.id} has invalid product references; fix it before deleting products.'}, 409
        filtered = [
            value for value in values
            if not (
                (type(value) is int and value in selected_ids)
                or (isinstance(value, str) and value.isdigit() and int(value) in selected_ids)
            )
        ]
        if filtered != values:
            deal_updates.append((deal, json.dumps(filtered)))

    article_updates = []
    for article in BlogArticle.query.order_by(BlogArticle.id).all():
        try:
            values = json.loads(article.related_product_ids or '[]')
        except (TypeError, ValueError):
            return {
                'error': f'Blog article {article.id} has invalid product references; fix it before deleting products.'
            }, 409
        if not isinstance(values, list):
            return {
                'error': f'Blog article {article.id} has invalid product references; fix it before deleting products.'
            }, 409
        filtered = [
            value for value in values
            if not (
                (type(value) is int and value in selected_ids)
                or (isinstance(value, str) and value.isdigit() and int(value) in selected_ids)
            )
        ]
        if filtered != values:
            article_updates.append((article, json.dumps(filtered)))

    try:
        media_job_ids = _create_media_cleanup_jobs(products)
        variations = db.session.query(ProductVariation.id, ProductVariation.name).filter(
            ProductVariation.product_id.in_(deletable_ids)
        ).all()
        variation_names = {variation_id: name for variation_id, name in variations}
        variation_ids = list(variation_names)
        db.session.execute(
            update(OrderItem)
            .where(OrderItem.product_id.in_(deletable_ids))
            .values(product_id=None)
        )
        if variation_ids:
            db.session.execute(
                update(OrderItem)
                .where(OrderItem.variation_id.in_(variation_ids))
                .values(
                    variation_id=None,
                    variation_name=case(
                        (
                            OrderItem.variation_name.is_(None),
                            case(
                                variation_names,
                                value=OrderItem.variation_id,
                                else_=None,
                            ),
                        ),
                        else_=OrderItem.variation_name,
                    ),
                )
            )
        db.session.execute(
            update(SaleItem)
            .where(SaleItem.product_id.in_(deletable_ids))
            .values(product_id=None)
        )
        db.session.execute(
            update(StockMovement)
            .where(StockMovement.product_id.in_(deletable_ids))
            .values(
                product_id=None,
                product_sku=case(
                    {product.id: product.sku for product in products},
                    value=StockMovement.product_id,
                    else_=StockMovement.product_sku,
                ),
                product_name=case(
                    {product.id: product.name for product in products},
                    value=StockMovement.product_id,
                    else_=StockMovement.product_name,
                ),
            )
        )
        db.session.execute(
            update(Offer)
            .where(Offer.product_id.in_(deletable_ids))
            .values(product_id=None)
        )
        for deal, product_ids_json in deal_updates:
            deal.product_ids = product_ids_json
        for article, product_ids_json in article_updates:
            article.related_product_ids = product_ids_json
        if variation_ids:
            db.session.execute(
                delete(ProductVariation).where(ProductVariation.id.in_(variation_ids))
            )
        db.session.execute(
            delete(ProductSpecification).where(ProductSpecification.product_id.in_(deletable_ids))
        )
        deleted = db.session.execute(delete(Product).where(Product.id.in_(deletable_ids)))
        deleted_count = int(deleted.rowcount or 0)
        if deleted_count != len(deletable_ids):
            raise RuntimeError('The selected product set changed during deletion.')
        db.session.commit()
        logger.info(
            'product_delete_transaction_committed requested_count=%s deleted_count=%s deleted_ids=%s',
            len(unique_ids),
            deleted_count,
            deletable_ids,
        )
    except IntegrityError:
        db.session.rollback()
        logger.exception(
            'product_delete_foreign_key_failure ids=%s; transaction rolled back',
            deletable_ids,
        )
        return {
            'error': 'Some selected products are protected by database references and could not be deleted.',
            'deleted_count': 0,
            'deleted_ids': [],
            'skipped_ids': skipped_ids,
            'failed': [
                {'id': product_id, 'reason': 'Product has protected database references.'}
                for product_id in deletable_ids
            ],
            'media_cleanup': {'queued': 0, 'completed': 0, 'pending': 0},
        }, 409
    except SQLAlchemyError:
        db.session.rollback()
        logger.exception(
            'product_delete_sqlalchemy_failure ids=%s; transaction rolled back',
            deletable_ids,
        )
        return {'error': 'Product deletion failed; the database transaction was rolled back.'}, 500
    except Exception:
        db.session.rollback()
        logger.exception(
            'product_delete_failure ids=%s; transaction rolled back',
            deletable_ids,
        )
        return {'error': 'Product deletion failed; the database transaction was rolled back.'}, 500

    media_result = process_media_cleanup_jobs_after_delete(media_job_ids) if media_job_ids else {'completed': 0, 'pending': 0}
    return {
        'deleted_count': deleted_count,
        'deleted_ids': deletable_ids,
        'skipped_ids': skipped_ids,
        'failed': [
            {'id': product_id, 'reason': 'Product does not exist.'} for product_id in skipped_ids
        ],
        'media_cleanup': {
            'queued': len(media_job_ids),
            'completed': media_result['completed'],
            'pending': media_result['pending'],
        },
    }, 200
