from datetime import datetime
import os
import uuid

from flask import Blueprint, current_app, jsonify, request, send_from_directory
from sqlalchemy import inspect, text
from werkzeug.utils import secure_filename

from app.extensions import db
from app.models import HeroContent
from app.routes.auth import get_authenticated_admin

content_bp = Blueprint('content', __name__, url_prefix='/api')

ALLOWED_IMAGE_TYPES = {'png', 'jpg', 'jpeg', 'webp'}
MAX_UPLOAD_BYTES = 5 * 1024 * 1024


@content_bp.post('/admin/uploads')
def upload_image():
    admin = get_authenticated_admin()
    if admin is None:
        return jsonify({'error': 'Unauthorized'}), 401
    image = request.files.get('file') or request.files.get('image')
    if image is None:
        return jsonify({'error': 'An image file is required.'}), 400
    filename = secure_filename(image.filename or '')
    extension = filename.rsplit('.', 1)[-1].lower() if '.' in filename else ''
    if extension not in ALLOWED_IMAGE_TYPES:
        return jsonify({'error': 'Use a JPG, PNG, or WebP image.'}), 400
    header = image.stream.read(12)
    image.stream.seek(0)
    valid_signatures = {
        'png': header.startswith(b'\x89PNG\r\n\x1a\n'),
        'jpg': header.startswith(b'\xff\xd8\xff'),
        'jpeg': header.startswith(b'\xff\xd8\xff'),
        'webp': header.startswith(b'RIFF') and header[8:12] == b'WEBP',
    }
    if not valid_signatures[extension]:
        return jsonify({'error': 'The file contents do not match a supported image format.'}), 400
    image.seek(0, os.SEEK_END)
    size = image.tell()
    image.seek(0)
    if size > MAX_UPLOAD_BYTES:
        return jsonify({'error': 'Image must be 5 MB or smaller.'}), 400

    cloud_name = os.getenv('CLOUDINARY_CLOUD_NAME', '').strip()
    api_key = os.getenv('CLOUDINARY_API_KEY', '').strip()
    api_secret = os.getenv('CLOUDINARY_API_SECRET', '').strip()
    if all([cloud_name, api_key, api_secret]):
        try:
            import cloudinary
            import cloudinary.uploader
            cloudinary.config(cloud_name=cloud_name, api_key=api_key, api_secret=api_secret, secure=True)
            result = cloudinary.uploader.upload(
                image,
                folder='pazuri-website',
                resource_type='image',
                overwrite=False,
                unique_filename=True,
                transformation=[
                    {'width': 1600, 'height': 1600, 'crop': 'limit'},
                    {'quality': 'auto:good', 'fetch_format': 'auto'},
                ],
            )
            public_url = result.get('secure_url')
            if not public_url:
                raise RuntimeError('Cloudinary returned no URL')
            return jsonify({
                'image_url': public_url,
                'url': public_url,
                'public_id': result.get('public_id'),
            }), 201
        except Exception as exc:
            current_app.logger.exception('Cloudinary upload failed: %s', type(exc).__name__)
            return jsonify({'error': 'Image upload failed. Please try again.'}), 502

    if not all([cloud_name, api_key, api_secret]):
        return jsonify({'error': 'Image upload is not configured on the server'}), 503


@content_bp.get('/uploads/<path:filename>')
def serve_upload(filename):
    return send_from_directory(os.path.join(current_app.instance_path, 'uploads'), filename)


@content_bp.get('/content/hero')
def get_hero():
    slides = HeroContent.query.filter(HeroContent.is_published.is_(True)).order_by(HeroContent.sort_order.asc(), HeroContent.id.asc()).all()
    fixed_images = [
        '/images/products/fresh-fish.jpg',
        '/images/categories/combos/family-feast.jpg',
        '/images/categories/kitchen/grilled-tilapia.jpg',
        '/images/categories/drinks/tropical-cooler.jpg',
        '/images/products/fish-cuts.jpg',
        '/images/products/fish-and-chips.jpg',
    ]
    existing_images = {slide.image_url for slide in slides}
    for sort_order, image_url in enumerate(fixed_images):
        if image_url in existing_images:
            continue
        db.session.add(HeroContent(
            title='Pazuri Fish Fresh Catch',
            subtitle='FRESH FROM LAKE VICTORIA',
            description="Sourced from Lake Victoria's waters",
            image_url=image_url,
            sort_order=sort_order,
            is_published=True,
        ))
    if slides:
        db.session.commit()
        slides = HeroContent.query.filter(HeroContent.is_published.is_(True)).order_by(HeroContent.sort_order.asc(), HeroContent.id.asc()).all()
    else:
        db.session.commit()
        slides = HeroContent.query.filter(HeroContent.is_published.is_(True)).order_by(HeroContent.sort_order.asc(), HeroContent.id.asc()).all()
    slides = slides[:6]
    return jsonify({'hero': slides[0].to_dict(), 'slides': [slide.to_dict() for slide in slides]})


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
            image_url=payload.get('image_url') or payload.get('url') or 'https://images.unsplash.com/photo-1544943910-4c1dc44aab77?auto=format&fit=crop&w=1200&q=80',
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
        slide = HeroContent.query.get_or_404(int(slide_id))
        db.session.delete(slide)
        db.session.commit()
        return jsonify({'deleted': True, 'id': int(slide_id)})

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
    filename = secure_filename(image.filename or '')
    extension = filename.rsplit('.', 1)[-1].lower() if '.' in filename else ''
    if extension not in ALLOWED_IMAGE_TYPES:
        return jsonify({'error': 'Use a JPG, PNG, or WebP image.'}), 400
    header = image.stream.read(12)
    image.stream.seek(0)
    valid_signatures = {
        'png': header.startswith(b'\x89PNG\r\n\x1a\n'),
        'jpg': header.startswith(b'\xff\xd8\xff'),
        'jpeg': header.startswith(b'\xff\xd8\xff'),
        'webp': header.startswith(b'RIFF') and header[8:12] == b'WEBP',
    }
    if not valid_signatures.get(extension):
        return jsonify({'error': 'The file contents do not match a supported image format.'}), 400
    image.seek(0, os.SEEK_END)
    size = image.tell()
    image.seek(0)
    if size > MAX_UPLOAD_BYTES:
        return jsonify({'error': 'Image must be 5 MB or smaller.'}), 400

    cloud_name = os.getenv('CLOUDINARY_CLOUD_NAME', '').strip()
    api_key = os.getenv('CLOUDINARY_API_KEY', '').strip()
    api_secret = os.getenv('CLOUDINARY_API_SECRET', '').strip()
    if not all([cloud_name, api_key, api_secret]):
        return jsonify({'error': 'Image upload is not configured on the server'}), 503

    try:
        import cloudinary
        import cloudinary.uploader
        cloudinary.config(cloud_name=cloud_name, api_key=api_key, api_secret=api_secret, secure=True)
        result = cloudinary.uploader.upload(
            image,
            folder='pazuri-website/hero',
            resource_type='image',
            overwrite=False,
            unique_filename=True,
            transformation=[
                {'width': 1600, 'height': 1600, 'crop': 'limit'},
                {'quality': 'auto:good', 'fetch_format': 'auto'},
            ],
        )
        public_url = result.get('secure_url')
        if not public_url:
            raise RuntimeError('Cloudinary returned no URL')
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
            'public_id': result.get('public_id'),
        }), 201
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
