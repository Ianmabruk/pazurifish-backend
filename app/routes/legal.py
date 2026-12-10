import hashlib
import re
from datetime import datetime

from flask import Blueprint, jsonify, request

from app.extensions import db
from app.models import LegalAcceptance


legal_bp = Blueprint('legal', __name__, url_prefix='/api/legal')

TERMS_VERSION = '1.0'
PRIVACY_VERSION = '1.0'
TERMS = {
    'version': TERMS_VERSION,
    'title': 'Pazuri Fish Terms and Conditions',
    'review_required': True,
    'sections': [
        {
            'title': 'Orders and availability',
            'content': 'Product availability, prices and order totals are confirmed when an order is accepted. An order request is not confirmation that payment has been received.',
        },
        {
            'title': 'Delivery',
            'content': 'Delivery availability and fees depend on the selected listed delivery destination. If a location or fee cannot be confirmed, contact Pazuri Fish before completing the order.',
        },
        {
            'title': 'Payments',
            'content': 'A payment is treated as received only after it has been confirmed through the applicable payment record or by an authorized administrator. Do not share your PIN or payment password with anyone.',
        },
        {
            'title': 'Fish handling and bones',
            'content': 'Fish is carefully prepared but may contain bones. Inspect portions before serving and supervise children while eating. Contact Pazuri Fish with questions about preparation or allergens.',
        },
        {
            'title': 'Rewards and prepaid account',
            'content': 'Rewards points and prepaid-account funds are separate balances. Their use, availability and value are subject to the applicable programme settings shown in your account.',
        },
        {
            'title': 'Changes and support',
            'content': 'These terms may be updated. The current version and effective version number are shown on this page. Contact Pazuri Fish through the Contact section of this website with questions.',
        },
    ],
}
PRIVACY = {
    'version': PRIVACY_VERSION,
    'title': 'Pazuri Fish Privacy Policy',
    'sections': [
        {
            'title': 'Information collected',
            'content': 'When you place an order or create an account, the site may collect your name, mobile number, delivery details, order contents, loyalty or prepaid-account activity, and payment references you submit.',
        },
        {
            'title': 'How information is used',
            'content': 'Information is used to process and deliver orders, provide customer support, maintain rewards and prepaid accounts, confirm payments, prevent duplicate or fraudulent transactions, and meet applicable legal obligations.',
        },
        {
            'title': 'Service providers',
            'content': 'Some services may process information on behalf of Pazuri Fish, such as hosting, delivery or payment services when used. A verified, complete public list of those providers has not yet been supplied.',
        },
        {
            'title': 'Retention',
            'content': 'Pazuri Fish has not supplied a fixed retention schedule for account, order, consent or security-log records. Records should not be assumed to be deleted immediately; contact the business through the Contact section of this website for a retention request or question.',
        },
        {
            'title': 'Your choices and requests',
            'content': 'You may contact Pazuri Fish to ask about access, correction or deletion of personal information. Requests may be limited where information must be retained for an open order, dispute, payment record or legal obligation.',
        },
        {
            'title': 'Security',
            'content': 'The site uses account authentication and access controls. No online service can guarantee absolute security; do not share your account PIN or payment credentials.',
        },
        {
            'title': 'Policy updates',
            'content': 'The current policy version is shown above. Material updates may require renewed consent during a later browsing session.',
        },
    ],
    'review_required': True,
}


def _session_hash(value):
    session_id = str(value or '').strip()
    if not re.fullmatch(r'[A-Za-z0-9-]{20,100}', session_id):
        return None
    return hashlib.sha256(session_id.encode('utf-8')).hexdigest()


@legal_bp.get('/terms')
def get_terms():
    return jsonify({'policy': TERMS})


@legal_bp.get('/privacy')
def get_privacy():
    return jsonify({'policy': PRIVACY})


@legal_bp.get('/session/status')
def session_terms_status():
    session_hash = _session_hash(request.args.get('session_id'))
    if session_hash is None:
        return jsonify({'error': 'A valid browser session identifier is required.'}), 400
    accepted = LegalAcceptance.query.filter_by(
        session_hash=session_hash,
        consent_type='terms',
        policy_version=TERMS_VERSION,
    ).first()
    return jsonify({
        'accepted': accepted is not None,
        'terms_version': TERMS_VERSION,
        'privacy_version': PRIVACY_VERSION,
    })


@legal_bp.post('/session/accept')
def accept_session_terms():
    payload = request.get_json(silent=True) or {}
    session_hash = _session_hash(payload.get('session_id'))
    if session_hash is None:
        return jsonify({'error': 'A valid browser session identifier is required.'}), 400
    if payload.get('terms_version') != TERMS_VERSION or payload.get('accepted') is not True:
        return jsonify({'error': 'Accept the current Terms and Conditions to continue.'}), 400

    acceptance = LegalAcceptance.query.filter_by(
        session_hash=session_hash,
        consent_type='terms',
        policy_version=TERMS_VERSION,
    ).first()
    if acceptance is None:
        acceptance = LegalAcceptance(
            session_hash=session_hash,
            consent_type='terms',
            policy_version=TERMS_VERSION,
            accepted_at=datetime.utcnow(),
        )
        db.session.add(acceptance)
        db.session.commit()
    return jsonify({'accepted': True, 'accepted_at': acceptance.accepted_at.isoformat()})
