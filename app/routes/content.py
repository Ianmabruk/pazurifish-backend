from datetime import datetime
import os
import uuid

from flask import Blueprint, current_app, jsonify, request, send_from_directory
from sqlalchemy import inspect, text

from app.admin_deletions import delete_admin_record
from app.extensions import db
from app.media_uploads import ImageUploadError, upload_image_file
from app.models import HeroContent
from app.routes.auth import get_authenticated_admin

content_bp = Blueprint('content', __name__, url_prefix='/api')


@content_bp.post('/admin/uploads')
def upload_image():
    admin = get_authenticated_admin()
    if admin is None:
        return jsonify({'error': 'Unauthorized'}), 401
    image = request.files.get('file') or request.files.get('image')
    if image is None or not image.filename:
        return jsonify({'error': 'Please select an image file.'}), 400
    image_type = request.form.get('image_type', 'default')
    try:
        public_url = upload_image_file(image, image_type=image_type)
    except ImageUploadError as error:
        return jsonify({'error': str(error)}), error.status_code
    return jsonify({
        'image_url': public_url,
        'url': public_url,
    }), 201


@content_bp.get('/uploads/<path:filename>')
def serve_upload(filename):
    return send_from_directory(os.path.join(current_app.instance_path, 'uploads'), filename)


@content_bp.get('/content/hero')
def get_hero():
    slides = HeroContent.query.filter(HeroContent.is_published.is_(True)).order_by(HeroContent.sort_order.asc(), HeroContent.id.asc()).all()
    slides = slides[:6]
    data = {'hero': slides[0].to_dict() if slides else None, 'slides': [slide.to_dict() for slide in slides]}
    response = jsonify(data)
    # Cache for 5 minutes with ETag support
    response.headers['Cache-Control'] = 'public, max-age=30, must-revalidate'
    response.headers['ETag'] = f'"{hash(str(data))}"'
    return response


@content_bp.route('/admin/content/hero', methods=['GET', 'POST', 'PUT', 'DELETE'])
def admin_hero():
    admin = get_authenticated_admin()
    if admin is None:
        return jsonify({'error': 'Unauthorized'}), 401

    if request.method == 'GET':
        slides = HeroContent.query.order_by(HeroContent.sort_order.asc(), HeroContent.id.asc()).all()
        return jsonify({'slides': [slide.to_dict() for slide in slides]})

    if request.method == 'POST':
        payload = request.get_json(silent=True) or {}
        slide = HeroContent(
            title=payload.get('title', 'FRESH CATCH, DELIVERED EVERY DAY.'),
            subtitle=payload.get('subtitle', 'FRESH FROM LAKE VICTORIA'),
            description=payload.get('description', ''),
            cta_label=payload.get('cta_label', ''),
            cta_url=payload.get('cta_url', ''),
            image_url=payload.get('image_url') or payload.get('url') or '',
            product_id=payload.get('product_id'),
            sort_order=int(payload.get('sort_order', 0) or 0),
            is_published=bool(payload.get('is_published', True)),
        )
        db.session.add(slide)
        db.session.commit()
        return jsonify({'slide': slide.to_dict()}), 201

    if request.method == 'DELETE':
        payload = request.get_json(silent=True) or {}
        slide_id = payload.get('id') or request.args.get('id')
        if slide_id is None:
            return jsonify({'error': 'slide id is required'}), 400
        if isinstance(slide_id, bool):
            return jsonify({'error': 'slide id must be a positive integer.'}), 400
        try:
            slide_id = int(slide_id)
        except (TypeError, ValueError):
            return jsonify({'error': 'slide id must be a positive integer.'}), 400
        if slide_id <= 0:
            return jsonify({'error': 'slide id must be a positive integer.'}), 400
        slide = db.session.get(HeroContent, slide_id)
        if slide is None:
            return jsonify({'error': 'Hero slide not found.'}), 404
        return delete_admin_record(slide, 'hero slide', slide_id, (slide.image_url, slide.description))

    payload = request.get_json(silent=True) or {}
    slide_id = payload.get('id')
    if slide_id is None:
        return jsonify({'error': 'slide id is required'}), 400
    slide = HeroContent.query.get_or_404(int(slide_id))
    slide.title = payload.get('title', slide.title)
    slide.subtitle = payload.get('subtitle', slide.subtitle)
    slide.description = payload.get('description', slide.description)
    slide.cta_label = payload.get('cta_label', slide.cta_label)
    slide.cta_url = payload.get('cta_url', slide.cta_url)
    slide.image_url = payload.get('image_url') or payload.get('url') or slide.image_url
    if 'product_id' in payload:
        slide.product_id = payload.get('product_id')
    slide.sort_order = int(payload.get('sort_order', slide.sort_order) or slide.sort_order)
    slide.is_published = payload.get('is_published', slide.is_published)
    slide.updated_at = datetime.utcnow()
    db.session.commit()
    return jsonify({'slide': slide.to_dict()})


@content_bp.post('/admin/content/hero/clear-all')
def admin_clear_all_hero():
    admin = get_authenticated_admin()
    if admin is None:
        return jsonify({'error': 'Unauthorized'}), 401
    payload = request.get_json(silent=True) or {}
    confirmation = payload.get('confirmation')
    if confirmation != 'CLEAR ALL HERO CONTENT':
        return jsonify({'error': 'Please confirm with "CLEAR ALL HERO CONTENT".'}), 400
    
    slide_ids = [s.id for s in HeroContent.query.with_entities(HeroContent.id).all()]
    if not slide_ids:
        return jsonify({'deleted_count': 0, 'deleted_ids': [], 'message': 'No hero content to delete.'}), 200
    
    HeroContent.query.filter(HeroContent.id.in_(slide_ids)).delete(synchronize_session=False)
    db.session.commit()
    
    return jsonify({
        'deleted_count': len(slide_ids),
        'deleted_ids': slide_ids,
        'message': f'All {len(slide_ids)} hero content slides permanently deleted.'
    }), 200


@content_bp.post('/admin/uploads/hero')
def upload_hero_image():
    admin = get_authenticated_admin()
    if admin is None:
        return jsonify({'error': 'Unauthorized'}), 401

    image = request.files.get('file') or request.files.get('image')
    if image is None:
        return jsonify({'error': 'An image file is required.'}), 400
    
    try:
        public_url = upload_image_file(image, image_type='hero', folder='pazuri-website/hero')
        slide = HeroContent(
            title=payload_title(request) or 'FRESH CATCH, DELIVERED EVERY DAY.',
            subtitle='FRESH FROM LAKE VICTORIA',
            image_url=public_url,
            sort_order=int(request.form.get('sort_order', 0) or 0),
            is_published=True,
        )
        db.session.add(slide)
        db.session.commit()
        return jsonify({
            'slide': slide.to_dict(),
            'image_url': public_url,
            'url': public_url,
        }), 201
    except ImageUploadError as error:
        return jsonify({'error': str(error)}), error.status_code
    except Exception:
        current_app.logger.exception('Cloudinary hero upload failed')
        return jsonify({'error': 'Image upload failed. Please try again.'}), 502


def payload_title(request):
    """Read an optional title from form or JSON body without breaking multipart uploads."""
    try:
        if request.form.get('title'):
            return request.form.get('title')
    except Exception:
        pass
    return None


@content_bp.get('/admin/diagnostics')
def admin_diagnostics():
    """Protected diagnostic: reports service health without revealing secrets."""
    admin = get_authenticated_admin()
    if admin is None:
        return jsonify({'error': 'Unauthorized'}), 401

    cloud_name = bool(os.getenv('CLOUDINARY_CLOUD_NAME', '').strip())
    api_key = bool(os.getenv('CLOUDINARY_API_KEY', '').strip())
    api_secret = bool(os.getenv('CLOUDINARY_API_SECRET', '').strip())

    db_status = 'offline'
    tables = []
    missing = []
    try:
        with db.engine.connect() as connection:
            connection.execute(text('SELECT 1'))
        db_status = 'connected'
        inspector = inspect(db.engine)
        tables = inspector.get_table_names()
        required = {'admin_users', 'admin_tokens', 'customers', 'products', 'orders', 'hero_content'}
        missing = sorted(required - set(tables))
    except Exception:
        pass

    return jsonify({
        'status': 'ok',
        'application': 'healthy',
        'database': db_status,
        'cloudinary_configured': all([cloud_name, api_key, api_secret]),
        'required_tables_present': not missing,
        'missing_tables': missing,
    }), 200
