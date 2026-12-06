import gzip
import json
import os
from datetime import datetime, timedelta

os.environ['DATABASE_URL'] = 'sqlite:///:memory:'
os.environ['ADMIN_ALLOWED_EMAILS'] = 'ian@gmail.com,dickson@gmail.com,noah@gmail.com'

from app import create_app
from app.extensions import db
from app.models import (
    BlogArticle,
    BusinessResetBackupChunk,
    BusinessResetRun,
    Customer,
    Deal,
    LoyaltyAccount,
    LoyaltyRedemption,
    LoyaltyTransaction,
    Offer,
    Order,
    OrderItem,
    OrderStatusUpdate,
    Product,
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


def _admin_client(monkeypatch):
    app = create_app()
    client = app.test_client()
    monkeypatch.setenv('ADMIN_PROVISION_TOKEN', 'business-reset-test-provision')
    provision = client.post(
        '/api/auth/provision-admin',
        headers={'X-Admin-Provision-Token': 'business-reset-test-provision'},
        json={
            'email': 'ian@gmail.com',
            'password': 'ChangeMe123!',
            'full_name': 'Test Administrator',
        },
    )
    assert provision.status_code == 201
    login = client.post('/api/auth/login', json={
        'email': 'ian@gmail.com',
        'password': 'ChangeMe123!',
    })
    assert login.status_code == 200
    return app, client, {'Authorization': f"Bearer {login.get_json()['token']}"}


def test_bulk_product_delete_preserves_order_and_sale_history(monkeypatch):
    app, client, headers = _admin_client(monkeypatch)
    for key in ('CLOUDINARY_CLOUD_NAME', 'CLOUDINARY_API_KEY', 'CLOUDINARY_API_SECRET'):
        monkeypatch.delenv(key, raising=False)

    with app.app_context():
        product = Product(
            sku='TEST-BULK-DELETE-1',
            name='Bulk Delete Product',
            description='Selected for permanent deletion.',
            category='Raw Fish Butchery',
            selling_price=600,
            stock_quantity=8,
            image_url='https://res.cloudinary.com/test/image/upload/v123/pazuri-products/bulk-delete.jpg',
        )
        shared_product = Product(
            sku='TEST-BULK-DELETE-2',
            name='Shared Image Product',
            description='Shares its image with a surviving product.',
            category='Raw Fish Butchery',
            selling_price=400,
            image_url='https://res.cloudinary.com/test/image/upload/v123/pazuri-products/shared.jpg',
        )
        surviving_product = Product(
            sku='TEST-BULK-DELETE-3',
            name='Surviving Shared Image Product',
            description='Keeps the shared asset in use.',
            category='Raw Fish Butchery',
            selling_price=300,
            image_url='https://res.cloudinary.com/test/image/upload/v123/pazuri-products/shared.jpg',
        )
        db.session.add_all([product, shared_product, surviving_product])
        db.session.flush()
        variation = ProductVariation(
            product_id=product.id,
            name='Half kg',
            size_label='Half kg',
            selling_price=300,
            stock_quantity=2,
        )
        order = Order(order_number='BULK-DELETE-TEST-ORDER')
        sale = Sale(receipt_number='BULK-DELETE-TEST-SALE')
        db.session.add_all([variation, order, sale])
        db.session.flush()
        order_item = OrderItem(
            order_id=order.id,
            product_id=product.id,
            product_name=product.name,
            quantity=1,
            unit_price=600,
            total_price=600,
            variation_id=variation.id,
        )
        sale_item = SaleItem(
            sale_id=sale.id,
            product_id=product.id,
            product_name=product.name,
            quantity=1,
            unit_price=600,
            total_price=600,
        )
        db.session.add_all([
            order_item,
            sale_item,
            StockMovement(
                product_id=product.id,
                movement_type='adjustment',
                quantity_before=9,
                quantity_changed=-1,
                quantity_after=8,
            ),
            Offer(product_id=product.id, title='Test offer', description='Product link'),
            Deal(title='Test deal', product_ids=json.dumps([product.id, surviving_product.id])),
            BlogArticle(
                title='Test article',
                slug='bulk-delete-test-article',
                related_product_ids=json.dumps([product.id, surviving_product.id]),
            ),
        ])
        db.session.flush()
        product_ids = [product.id, shared_product.id]
        surviving_product_id = surviving_product.id
        order_item_id = order_item.id
        sale_item_id = sale_item.id
        db.session.commit()

    unauthorized = client.post('/api/admin/products/bulk-delete', json={
        'product_ids': product_ids,
        'confirmation': 'DELETE PRODUCTS PERMANENTLY',
    })
    assert unauthorized.status_code == 401
    response = client.post('/api/admin/products/bulk-delete', headers=headers, json={
        'product_ids': product_ids,
        'confirmation': 'DELETE PRODUCTS PERMANENTLY',
    })
    assert response.status_code == 200
    assert response.get_json()['deleted_count'] == 2
    assert response.get_json()['media_cleanup'] == {'queued': 1, 'completed': 0, 'pending': 1}

    with app.app_context():
        assert Product.query.filter(Product.id.in_(product_ids)).count() == 0
        assert db.session.get(Product, surviving_product_id) is not None
        assert Order.query.count() == 1
        assert Sale.query.count() == 1
        assert db.session.get(OrderItem, order_item_id).product_id is None
        assert db.session.get(OrderItem, order_item_id).variation_id is None
        assert db.session.get(SaleItem, sale_item_id).product_id is None
        assert StockMovement.query.filter(StockMovement.product_id.in_(product_ids)).count() == 0
        assert Offer.query.filter_by(title='Test offer').one().product_id is None
        assert json.loads(Deal.query.filter_by(title='Test deal').one().product_ids) == [surviving_product_id]
        assert json.loads(BlogArticle.query.filter_by(slug='bulk-delete-test-article').one().related_product_ids) == [surviving_product_id]
        job = ProductMediaCleanupJob.query.one()
        assert job.public_id == 'pazuri-products/bulk-delete'
        assert job.status == 'pending'


def test_business_reset_verifies_backup_and_preserves_customer_ledgers(monkeypatch):
    app, client, headers = _admin_client(monkeypatch)
    with app.app_context():
        customer = Customer(full_name='Reset Test Customer', phone='254700000019')
        db.session.add(customer)
        db.session.flush()
        loyalty_account = LoyaltyAccount(
            customer_id=customer.id,
            customer_name=customer.full_name,
            phone=customer.phone,
            available_points=23,
            total_earned=30,
            total_redeemed=7,
        )
        wallet_account = WalletAccount(
            customer_id=customer.id,
            balance=47.5,
            total_deposited=50,
            total_spent=2.5,
        )
        product = Product(
            sku='TEST-BUSINESS-RESET',
            name='Reset Inventory Test Product',
            description='Inventory is reset only when selected.',
            category='Combos',
            selling_price=900,
            stock_quantity=11,
        )
        db.session.add_all([loyalty_account, wallet_account, product])
        db.session.flush()
        variation = ProductVariation(
            product_id=product.id,
            name='Large',
            size_label='Large',
            selling_price=900,
            stock_quantity=4,
        )
        order = Order(order_number='BUSINESS-RESET-TEST-ORDER')
        sale = Sale(receipt_number='BUSINESS-RESET-TEST-SALE')
        db.session.add_all([variation, order, sale])
        db.session.flush()
        db.session.add_all([
            LoyaltyTransaction(
                account_id=loyalty_account.id,
                transaction_type='earned',
                points=30,
                balance_after=23,
                description='Preserved test ledger row',
            ),
            WalletTransaction(
                account_id=wallet_account.id,
                transaction_type='deposit',
                amount=50,
                balance_after=47.5,
                description='Preserved test ledger row',
            ),
            OrderItem(
                order_id=order.id,
                product_id=product.id,
                product_name=product.name,
                quantity=1,
                unit_price=900,
                total_price=900,
            ),
            OrderStatusUpdate(order_id=order.id, status='PENDING', note='Test status'),
            SaleItem(
                sale_id=sale.id,
                product_id=product.id,
                product_name=product.name,
                quantity=1,
                unit_price=900,
                total_price=900,
            ),
            StockMovement(
                product_id=product.id,
                movement_type='adjustment',
                quantity_before=10,
                quantity_changed=1,
                quantity_after=11,
            ),
            WhatsAppMessage(order_id=order.id, message_id='reset-linked-message'),
            WhatsAppMessage(order_id=None, message_id='reset-unlinked-message'),
            LoyaltyRedemption(
                account_id=loyalty_account.id,
                order_id=order.id,
                points_reserved=2,
                monetary_value=20,
                status='confirmed',
                expires_at=datetime.utcnow() + timedelta(days=1),
            ),
            RechargeRequest(customer_id=customer.id, amount=50, payment_reference='RESET-TEST-PAYMENT'),
        ])
        db.session.commit()
        customer_id = customer.id
        loyalty_account_id = loyalty_account.id
        wallet_account_id = wallet_account.id
        product_id = product.id

    prepared = client.post('/api/admin/business-reset/prepare', headers=headers, json={
        'request_id': 'business-reset-test-1',
        'inventory_reset': True,
    })
    assert prepared.status_code == 201
    run = prepared.get_json()['run']
    assert run['status'] == 'prepared'
    assert run['backup_sha256']
    assert run['confirmation_phrase'] == 'RESET BUSINESS DATA'
    assert run['row_counts']['wallet_transactions'] == 1

    backup = client.get(f"/api/admin/business-reset/{run['id']}/backup", headers=headers)
    assert backup.status_code == 200
    records = [
        json.loads(line)
        for line in gzip.decompress(backup.data).decode('utf-8').splitlines()
    ]
    assert any(record.get('table') == 'orders' for record in records)
    assert any(record.get('table') == 'wallet_transactions' for record in records)

    rejected = client.post(f"/api/admin/business-reset/{run['id']}/execute", headers=headers, json={
        'confirmation': 'RESET',
    })
    assert rejected.status_code == 400
    with app.app_context():
        assert Order.query.count() == 1

    executed = client.post(f"/api/admin/business-reset/{run['id']}/execute", headers=headers, json={
        'confirmation': 'RESET BUSINESS DATA',
    })
    assert executed.status_code == 200
    assert executed.get_json()['run']['status'] == 'completed'
    with app.app_context():
        assert Order.query.count() == 0
        assert OrderItem.query.count() == 0
        assert OrderStatusUpdate.query.count() == 0
        assert Sale.query.count() == 0
        assert SaleItem.query.count() == 0
        assert StockMovement.query.count() == 0
        assert WhatsAppMessage.query.filter_by(message_id='reset-linked-message').count() == 0
        assert WhatsAppMessage.query.filter_by(message_id='reset-unlinked-message').count() == 1
        assert LoyaltyRedemption.query.one().order_id is None
        assert db.session.get(LoyaltyAccount, loyalty_account_id).available_points == 23
        assert LoyaltyTransaction.query.count() == 1
        assert db.session.get(WalletAccount, wallet_account_id).balance == 47.5
        assert WalletTransaction.query.count() == 1
        assert RechargeRequest.query.count() == 1
        assert db.session.get(Customer, customer_id) is not None
        assert db.session.get(Product, product_id).stock_quantity == 0
        assert ProductVariation.query.filter_by(product_id=product_id).one().stock_quantity == 0
        assert db.session.get(BusinessResetRun, run['id']).status == 'completed'


def test_business_reset_refuses_stale_or_corrupt_backup(monkeypatch):
    app, client, headers = _admin_client(monkeypatch)
    with app.app_context():
        db.session.add(Order(order_number='BUSINESS-RESET-STALE-BASELINE'))
        db.session.commit()

    prepared = client.post('/api/admin/business-reset/prepare', headers=headers, json={
        'request_id': 'business-reset-stale-test',
        'inventory_reset': False,
    })
    assert prepared.status_code == 201
    stale_run_id = prepared.get_json()['run']['id']
    with app.app_context():
        db.session.add(Order(order_number='BUSINESS-RESET-STALE-NEW'))
        db.session.commit()
    stale = client.post(f'/api/admin/business-reset/{stale_run_id}/execute', headers=headers, json={
        'confirmation': 'RESET BUSINESS DATA',
    })
    assert stale.status_code == 409
    with app.app_context():
        assert Order.query.count() == 2
        assert db.session.get(BusinessResetRun, stale_run_id).status == 'stale'

    prepared_corrupt = client.post('/api/admin/business-reset/prepare', headers=headers, json={
        'request_id': 'business-reset-corrupt-test',
        'inventory_reset': False,
    })
    assert prepared_corrupt.status_code == 201
    corrupt_run_id = prepared_corrupt.get_json()['run']['id']
    with app.app_context():
        chunk = BusinessResetBackupChunk.query.filter_by(run_id=corrupt_run_id).first()
        chunk.data = b'not a gzip backup'
        db.session.commit()
    corrupt = client.post(f'/api/admin/business-reset/{corrupt_run_id}/execute', headers=headers, json={
        'confirmation': 'RESET BUSINESS DATA',
    })
    assert corrupt.status_code == 500
    with app.app_context():
        assert Order.query.count() == 2
        assert db.session.get(BusinessResetRun, corrupt_run_id).status == 'backup_failed'


def test_business_reset_does_not_zero_inventory_when_unselected(monkeypatch):
    app, client, headers = _admin_client(monkeypatch)
    with app.app_context():
        product = Product(
            sku='TEST-INVENTORY-PRESERVATION',
            name='Inventory Preservation Product',
            description='Inventory should remain unchanged.',
            category='Others',
            selling_price=250,
            stock_quantity=7,
        )
        db.session.add(product)
        db.session.flush()
        variation = ProductVariation(
            product_id=product.id,
            name='Pack',
            size_label='Pack',
            selling_price=250,
            stock_quantity=4,
        )
        db.session.add(variation)
        db.session.commit()
        product_id = product.id

    prepared = client.post('/api/admin/business-reset/prepare', headers=headers, json={
        'request_id': 'business-reset-inventory-preserved',
        'inventory_reset': False,
    })
    assert prepared.status_code == 201
    run_id = prepared.get_json()['run']['id']
    executed = client.post(f'/api/admin/business-reset/{run_id}/execute', headers=headers, json={
        'confirmation': 'RESET BUSINESS DATA',
    })
    assert executed.status_code == 200
    with app.app_context():
        assert db.session.get(Product, product_id).stock_quantity == 7
        assert ProductVariation.query.filter_by(product_id=product_id).one().stock_quantity == 4
