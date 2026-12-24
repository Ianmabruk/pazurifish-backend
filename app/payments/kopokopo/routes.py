"""
Kopo Kopo Payment API Routes.

REST API endpoints for:
- Initiating incoming payments (STK Push)
- Checking payment status
- Payment history
"""

from flask import Blueprint, current_app, jsonify, request
from sqlalchemy import desc

from app import db
from app.models import Order
from app.payments.kopokopo.service import (
    KopokopoPaymentService,
    get_kopokopo_payment_service,
    IncomingPaymentRequest,
    WebhookSubscription,
)
from app.payments.kopokopo.models import KopokopoPayment, KopokopoWebhookEvent
from app.payments.kopokopo.exceptions import (
    KopokopoAPIError,
    KopokopoValidationError,
    KopokopoAuthenticationError,
)
from app.phone_numbers import normalize_kenyan_phone
from app.extensions import limiter
from app.rate_limiting import order_identity_key

# Create blueprint
kopokopo_bp = Blueprint('kopokopo', __name__, url_prefix='/api/payments/kopokopo')


@kopokopo_bp.route('/initiate', methods=['POST'])
@limiter.limit('10 per hour', escalate=True, scope='kopokopo-initiate-ip')
@limiter.limit(
    '5 per hour',
    key_func=order_identity_key,
    escalate=True,
    scope='kopokopo-initiate-order',
)
def initiate_payment():
    """
    Initiate an incoming payment (STK Push).

    Request body:
    {
        "order_id": 123,              # Required: Order ID
        "phone_number": "0712345678", # Required: Customer phone
        "amount": 50000,              # Required: Amount in cents (KES)
        "callback_url": "https://...", # Optional: Override default callback
        "metadata": {}                # Optional: Additional data
    }

    Response:
    {
        "success": true,
        "payment": {
            "payment_id": "in_...",
            "status": "pending",
            "reference": "order_123"
        }
    }
    """
    try:
        data = request.get_json()
        if not data:
            return jsonify({'error': 'Request body must be JSON'}), 400

        # Validate required fields
        order_id = data.get('order_id')
        phone_number = data.get('phone_number')
        amount = data.get('amount')

        if not order_id:
            return jsonify({'error': 'order_id is required'}), 400
        if not phone_number:
            return jsonify({'error': 'phone_number is required'}), 400
        if amount is None:
            return jsonify({'error': 'amount is required'}), 400

        # Verify order exists
        order = Order.query.filter_by(id=order_id).with_for_update().first()
        if not order:
            return jsonify({'error': 'Order not found'}), 404

        # Check order status - only allow payment for pending orders
        if str(order.payment_status or '').strip().lower() in ('paid', 'completed'):
            return jsonify({'error': 'Order already paid'}), 400

        normalized_phone = normalize_kenyan_phone(phone_number)
        if not normalized_phone:
            return jsonify({'error': 'Enter a valid Kenyan mobile number.'}), 400
        if normalize_kenyan_phone(order.customer_phone) != normalized_phone:
            return jsonify({'error': 'Phone number does not match the order customer.'}), 400

        if not isinstance(amount, int) or isinstance(amount, bool):
            return jsonify({'error': 'Amount must be an integer in cents.'}), 400
        expected_amount = int(round(float(order.total) * 100))
        if amount != expected_amount:
            return jsonify({'error': 'Payment amount does not match the order total.'}), 400

        active_payment = KopokopoPayment.query.filter(
            KopokopoPayment.order_id == order.id,
            KopokopoPayment.status.in_(['pending', 'processing']),
        ).order_by(desc(KopokopoPayment.created_at)).first()
        if active_payment:
            db.session.rollback()
            return jsonify({
                'success': True,
                'duplicate': True,
                'payment': {
                    'payment_id': active_payment.payment_id,
                    'status': active_payment.status,
                    'reference': active_payment.reference,
                    'amount': active_payment.amount,
                },
            }), 200

        # Get service
        service = get_kopokopo_payment_service()

        # Build callback URL
        callback_url = data.get('callback_url') or _get_default_callback_url()

        # Generate reference from order
        reference = f"order_{order.id}"
        attempt_number = KopokopoPayment.query.filter_by(order_id=order.id).count() + 1

        # Initiate payment
        response = service.initiate_incoming_payment(
            amount=amount,
            phone_number=normalized_phone,
            reference=reference,
            callback_url=callback_url,
            metadata=data.get('metadata'),
            idempotency_key=f'pazuri-kopokopo-order-{order.id}-attempt-{attempt_number}',
        )

        # Store payment record
        payment_record = KopokopoPayment(
            payment_id=response.payment_id,
            reference=reference,
            order_id=order.id,
            amount=amount,
            phone_number=phone_number,
            till_number=service.config.till_number,
            status='pending',
            payment_metadata=data.get('metadata'),
            request_id=response.request_id,
        )
        db.session.add(payment_record)

        # Update order with payment reference
        order.payment_reference = reference
        order.payment_status = 'pending'
        db.session.commit()

        current_app.logger.info(
            "Initiated Kopo Kopo payment: payment_id=%s, order_id=%d, amount=%d",
            response.payment_id,
            order.id,
            amount,
        )

        return jsonify({
            'success': True,
            'payment': {
                'payment_id': response.payment_id,
                'status': response.status,
                'reference': reference,
                'amount': amount,
            },
        }), 201

    except KopokopoValidationError as exc:
        db.session.rollback()
        return jsonify({'error': str(exc)}), 400
    except KopokopoAuthenticationError as exc:
        db.session.rollback()
        current_app.logger.error("Kopo Kopo auth error: %s", exc)
        return jsonify({'error': 'Payment service authentication failed'}), 503
    except KopokopoAPIError as exc:
        db.session.rollback()
        current_app.logger.error("Kopo Kopo API error: %s", exc)
        return jsonify({
            'error': 'Payment initiation failed',
            'details': exc.error_message if hasattr(exc, 'error_message') else str(exc),
        }), 502
    except Exception as exc:
        db.session.rollback()
        current_app.logger.exception("Payment initiation error: %s", exc)
        return jsonify({'error': 'Internal server error'}), 500


@kopokopo_bp.route('/status/<payment_id>', methods=['GET'])
def get_payment_status(payment_id: str):
    """
    Get payment status by Kopo Kopo payment ID.

    Response:
    {
        "payment_id": "in_...",
        "status": "completed",
        "amount": 50000,
        "phone_number": "254712345678",
        "reference": "order_123",
        "created_at": "2024-01-15T10:30:00Z",
        "completed_at": "2024-01-15T10:30:15Z"
    }
    """
    try:
        service = get_kopokopo_payment_service()
        status = service.get_payment_status(payment_id)

        # Also check local record
        local_payment = KopokopoPayment.query.filter_by(payment_id=payment_id).first()

        response = {
            'payment_id': status.payment_id,
            'status': status.status,
            'amount': status.amount,
            'phone_number': status.phone_number,
            'till_number': status.till_number,
            'reference': status.reference,
            'metadata': status.metadata,
            'created_at': status.created_at.isoformat() if status.created_at else None,
            'updated_at': status.updated_at.isoformat() if status.updated_at else None,
            'completed_at': status.completed_at.isoformat() if status.completed_at else None,
            'failure_reason': status.failure_reason,
        }

        if local_payment:
            response['local_record'] = local_payment.to_dict()

        return jsonify(response), 200

    except KopokopoValidationError as exc:
        return jsonify({'error': str(exc)}), 400
    except KopokopoAPIError as exc:
        if exc.status_code == 404:
            return jsonify({'error': 'Payment not found'}), 404
        current_app.logger.error("Kopo Kopo API error: %s", exc)
        return jsonify({'error': 'Failed to fetch payment status'}), 502
    except Exception as exc:
        current_app.logger.exception("Payment status error: %s", exc)
        return jsonify({'error': 'Internal server error'}), 500


@kopokopo_bp.route('/status/reference/<reference>', methods=['GET'])
def get_payment_status_by_reference(reference: str):
    """
    Get payment status by merchant reference (order reference).

    Response: Same as /status/<payment_id> but for the latest payment with this reference.
    """
    try:
        # Find latest payment for this reference
        local_payment = KopokopoPayment.query.filter_by(
            reference=reference
        ).order_by(desc(KopokopoPayment.created_at)).first()

        if not local_payment:
            return jsonify({'error': 'No payment found for reference'}), 404

        # Fetch latest status from Kopo Kopo
        service = get_kopokopo_payment_service()
        status = service.get_payment_status(local_payment.payment_id)

        response = {
            'payment_id': status.payment_id,
            'status': status.status,
            'amount': status.amount,
            'phone_number': status.phone_number,
            'till_number': status.till_number,
            'reference': status.reference,
            'metadata': status.metadata,
            'created_at': status.created_at.isoformat() if status.created_at else None,
            'updated_at': status.updated_at.isoformat() if status.updated_at else None,
            'completed_at': status.completed_at.isoformat() if status.completed_at else None,
            'failure_reason': status.failure_reason,
            'local_record': local_payment.to_dict(),
        }

        return jsonify(response), 200

    except KopokopoAPIError as exc:
        if exc.status_code == 404:
            return jsonify({'error': 'Payment not found on Kopo Kopo'}), 404
        current_app.logger.error("Kopo Kopo API error: %s", exc)
        return jsonify({'error': 'Failed to fetch payment status'}), 502
    except Exception as exc:
        current_app.logger.exception("Payment status error: %s", exc)
        return jsonify({'error': 'Internal server error'}), 500


@kopokopo_bp.route('/status/order/<int:order_id>', methods=['GET'])
@limiter.limit('60 per minute', escalate=True, scope='kopokopo-status-order')
def get_payment_status_by_order(order_id: int):
    """
    Get payment status for a specific order (customer-facing).

    This endpoint allows customers to check their order's payment status
    without exposing other customers' data. Requires phone number verification.

    Query params:
    - phone: Customer's phone number (required for authorization)

    Response:
    {
        "order_id": 123,
        "order_number": "PF-20240115-00001",
        "payment_status": "PENDING|PAID|FAILED|CANCELLED|EXPIRED",
        "payment": {
            "payment_id": "in_...",
            "status": "pending|completed|failed|cancelled",
            "amount": 50000,
            "phone_number": "254712345678",
            "created_at": "2024-01-15T10:30:00Z",
            "updated_at": "2024-01-15T10:30:15Z",
            "completed_at": "2024-01-15T10:30:15Z",
            "failure_reason": null
        }
    }
    """
    try:
        # Verify phone number for authorization
        phone = request.args.get('phone', '').strip()
        if not phone:
            return jsonify({'error': 'Phone number is required'}), 400

        normalized_phone = normalize_kenyan_phone(phone)
        if not normalized_phone:
            return jsonify({'error': 'Enter a valid Kenyan mobile number.'}), 400

        # Get order
        order = Order.query.get(order_id)
        if not order:
            return jsonify({'error': 'Order not found'}), 404

        # Verify phone matches order
        if normalize_kenyan_phone(order.customer_phone) != normalized_phone:
            return jsonify({'error': 'Unauthorized'}), 403

        # Find associated Kopo Kopo payment
        local_payment = KopokopoPayment.query.filter_by(order_id=order_id).order_by(
            desc(KopokopoPayment.created_at)
        ).first()

        response = {
            'order_id': order.id,
            'order_number': order.order_number,
            'payment_status': order.payment_status,
            'payment': None,
        }

        if local_payment:
            # Fetch latest status from Kopo Kopo if not terminal
            payment_status = local_payment.status
            payment_data = local_payment.to_dict()

            if payment_status not in ('completed', 'failed', 'cancelled', 'expired'):
                try:
                    service = get_kopokopo_payment_service()
                    status = service.get_payment_status(local_payment.payment_id)
                    if status.reference and status.reference != local_payment.reference:
                        raise KopokopoValidationError(
                            'Provider payment reference does not match the stored order.'
                        )
                    if status.amount and status.amount != local_payment.amount:
                        raise KopokopoValidationError(
                            'Provider payment amount does not match the stored order amount.'
                        )
                    from app.payments.kopokopo.polling import PaymentPollingService
                    PaymentPollingService(service=service, app=current_app._get_current_object())._update_payment_from_status(
                        local_payment,
                        status,
                    )
                    payment_status = status.status
                    payment_data = {
                        'payment_id': status.payment_id,
                        'status': status.status,
                        'amount': status.amount,
                        'phone_number': status.phone_number,
                        'till_number': status.till_number,
                        'reference': status.reference,
                        'metadata': status.metadata,
                        'created_at': status.created_at.isoformat() if status.created_at else None,
                        'updated_at': status.updated_at.isoformat() if status.updated_at else None,
                        'completed_at': status.completed_at.isoformat() if status.completed_at else None,
                        'failure_reason': status.failure_reason,
                    }
                except KopokopoAPIError:
                    # Use local record if API fails
                    pass
                except KopokopoAuthenticationError:
                    # Token issue, use local record
                    pass

            response['payment'] = payment_data

        return jsonify(response), 200

    except KopokopoValidationError as exc:
        db.session.rollback()
        current_app.logger.warning("Payment status validation rejected: %s", exc)
        return jsonify({'error': 'Payment status could not be reconciled safely.'}), 409
    except Exception as exc:
        current_app.logger.exception("Payment status by order error: %s", exc)
        return jsonify({'error': 'Internal server error'}), 500


@kopokopo_bp.route('/history', methods=['GET'])
def get_payment_history():
    """
    Get payment history with pagination.

    Query params:
    - page: Page number (default 1)
    - per_page: Items per page (default 20, max 100)
    - status: Filter by status
    - reference: Filter by reference
    - order_id: Filter by order ID

    Response:
    {
        "payments": [...],
        "pagination": {
            "page": 1,
            "per_page": 20,
            "total": 100,
            "pages": 5
        }
    }
    """
    try:
        page = request.args.get('page', 1, type=int)
        per_page = min(request.args.get('per_page', 20, type=int), 100)
        status_filter = request.args.get('status', type=str)
        reference_filter = request.args.get('reference', type=str)
        order_id_filter = request.args.get('order_id', type=int)

        query = KopokopoPayment.query

        if status_filter:
            query = query.filter(KopokopoPayment.status == status_filter)
        if reference_filter:
            query = query.filter(KopokopoPayment.reference.ilike(f'%{reference_filter}%'))
        if order_id_filter:
            query = query.filter(KopokopoPayment.order_id == order_id_filter)

        query = query.order_by(desc(KopokopoPayment.created_at))

        pagination = query.paginate(page=page, per_page=per_page, error_out=False)

        return jsonify({
            'payments': [p.to_dict() for p in pagination.items],
            'pagination': {
                'page': pagination.page,
                'per_page': pagination.per_page,
                'total': pagination.total,
                'pages': pagination.pages,
            },
        }), 200

    except Exception as exc:
        current_app.logger.exception("Payment history error: %s", exc)
        return jsonify({'error': 'Internal server error'}), 500


@kopokopo_bp.route('/webhook/events', methods=['GET'])
def get_webhook_events():
    """
    Get webhook event log (admin only).

    Query params:
    - page: Page number (default 1)
    - per_page: Items per page (default 20, max 100)
    - event_type: Filter by event type
    - processed: Filter by processed status (true/false)
    """
    try:
        page = request.args.get('page', 1, type=int)
        per_page = min(request.args.get('per_page', 20, type=int), 100)
        event_type = request.args.get('event_type', type=str)
        processed = request.args.get('processed', type=str)

        query = KopokopoWebhookEvent.query

        if event_type:
            query = query.filter(KopokopoWebhookEvent.event_type == event_type)
        if processed is not None:
            query = query.filter(KopokopoWebhookEvent.processed == (processed.lower() == 'true'))

        query = query.order_by(desc(KopokopoWebhookEvent.received_at))

        pagination = query.paginate(page=page, per_page=per_page, error_out=False)

        return jsonify({
            'events': [e.to_dict() for e in pagination.items],
            'pagination': {
                'page': pagination.page,
                'per_page': pagination.per_page,
                'total': pagination.total,
                'pages': pagination.pages,
            },
        }), 200

    except Exception as exc:
        current_app.logger.exception("Webhook events error: %s", exc)
        return jsonify({'error': 'Internal server error'}), 500


@kopokopo_bp.route('/webhook/subscriptions', methods=['GET'])
def list_webhook_subscriptions():
    """
    List all webhook subscriptions.

    Response:
    {
        "subscriptions": [
            {
                "id": "sub_...",
                "event_type": "buygoods_transaction_received",
                "scope": "till",
                "scope_reference": "123456",
                "target_url": "https://...",
                "status": "active",
                "created_at": "2024-01-15T10:30:00Z",
                "updated_at": "2024-01-15T10:30:00Z"
            }
        ]
    }
    """
    try:
        service = get_kopokopo_payment_service()
        subscriptions = service.get_webhook_subscriptions()

        return jsonify({
            'subscriptions': [
                {
                    'id': sub.id,
                    'event_type': sub.event_type,
                    'scope': sub.scope,
                    'scope_reference': sub.scope_reference,
                    'target_url': sub.target_url,
                    'status': sub.status,
                    'created_at': sub.created_at.isoformat() if sub.created_at else None,
                    'updated_at': sub.updated_at.isoformat() if sub.updated_at else None,
                }
                for sub in subscriptions
            ]
        }), 200

    except KopokopoAPIError as exc:
        current_app.logger.error("Kopo Kopo API error listing subscriptions: %s", exc)
        return jsonify({'error': 'Failed to fetch webhook subscriptions'}), 502
    except Exception as exc:
        current_app.logger.exception("Webhook subscriptions error: %s", exc)
        return jsonify({'error': 'Internal server error'}), 500


@kopokopo_bp.route('/webhook/subscriptions', methods=['POST'])
def create_webhook_subscription():
    """
    Create or ensure a webhook subscription.

    Request body:
    {
        "target_url": "https://...",      # Required: Webhook callback URL
        "event_type": "buygoods_transaction_received",  # Optional
        "scope": "till",                  # Optional
        "scope_reference": "123456"       # Optional: Uses config default if not provided
    }

    Response:
    {
        "subscription": {
            "id": "sub_...",
            "event_type": "buygoods_transaction_received",
            "scope": "till",
            "scope_reference": "123456",
            "target_url": "https://...",
            "status": "active",
            "created_at": "2024-01-15T10:30:00Z",
            "updated_at": "2024-01-15T10:30:00Z"
        }
    }
    """
    try:
        data = request.get_json()
        if not data:
            return jsonify({'error': 'Request body must be JSON'}), 400

        target_url = data.get('target_url')
        if not target_url:
            return jsonify({'error': 'target_url is required'}), 400

        event_type = data.get('event_type', 'buygoods_transaction_received')
        scope = data.get('scope', 'till')
        scope_reference = data.get('scope_reference')

        service = get_kopokopo_payment_service()
        subscription = service.ensure_webhook_subscription(
            target_url=target_url,
            event_type=event_type,
            scope=scope,
            scope_reference=scope_reference,
        )

        return jsonify({
            'subscription': {
                'id': subscription.id,
                'event_type': subscription.event_type,
                'scope': subscription.scope,
                'scope_reference': subscription.scope_reference,
                'target_url': subscription.target_url,
                'status': subscription.status,
                'created_at': subscription.created_at.isoformat() if subscription.created_at else None,
                'updated_at': subscription.updated_at.isoformat() if subscription.updated_at else None,
            }
        }), 201

    except KopokopoValidationError as exc:
        return jsonify({'error': str(exc)}), 400
    except KopokopoAPIError as exc:
        current_app.logger.error("Kopo Kopo API error creating subscription: %s", exc)
        return jsonify({'error': 'Failed to create webhook subscription'}), 502
    except Exception as exc:
        current_app.logger.exception("Create webhook subscription error: %s", exc)
        return jsonify({'error': 'Internal server error'}), 500


def _get_default_callback_url() -> str:
    """Get default webhook callback URL from config."""
    base_url = current_app.config.get('BACKEND_URL')
    if not base_url:
        raise RuntimeError("BACKEND_URL or RENDER_EXTERNAL_URL must be configured for webhook callback")
    return f"{base_url.rstrip('/')}/api/payments/kopokopo/webhook"