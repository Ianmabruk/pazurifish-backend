import json
import re
from datetime import datetime, timezone
import os

from flask import Blueprint, jsonify, request

from app.admin_deletions import delete_admin_record
from app.extensions import db
from app.models import BlogArticle
from app.routes.auth import get_authenticated_admin

blog_bp = Blueprint('blog', __name__, url_prefix='/api')


def parse_scheduled_at(value):
    scheduled_at = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    if scheduled_at.tzinfo is not None:
        scheduled_at = scheduled_at.astimezone(timezone.utc).replace(tzinfo=None)
    return scheduled_at


def publish_due_articles():
    now = datetime.utcnow()
    due = BlogArticle.query.filter(
        BlogArticle.status == 'scheduled',
        BlogArticle.scheduled_at.is_not(None),
        BlogArticle.scheduled_at <= now,
    ).all()
    if due:
        for article in due:
            article.status = 'published'
            article.published_at = article.scheduled_at
        db.session.commit()


@blog_bp.post('/admin/blog/upload')
def upload_blog_image():
    admin = get_authenticated_admin()
    if admin is None:
        return jsonify({'error': 'Unauthorized'}), 401

    image = request.files.get('file') or request.files.get('image')
    if image is None:
        return jsonify({'error': 'An image file is required'}), 400
    if image.mimetype not in {'image/jpeg', 'image/png', 'image/webp', 'image/gif'}:
        return jsonify({'error': 'Only JPEG, PNG, WebP, and GIF images are allowed'}), 400
    image.stream.seek(0, 2)
    size = image.stream.tell()
    image.stream.seek(0)
    if size > 5 * 1024 * 1024:
        return jsonify({'error': 'Image must be smaller than 5 MB'}), 400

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
            folder='pazuri-blog',
            resource_type='image',
            overwrite=False,
            unique_filename=True,
            transformation=[
                {'width': 1600, 'height': 1600, 'crop': 'limit'},
                {'quality': 'auto:good', 'fetch_format': 'auto'},
            ],
        )
        return jsonify({
            'url': result.get('secure_url'),
            'public_id': result.get('public_id'),
            'width': result.get('width'),
            'height': result.get('height'),
            'format': result.get('format'),
        }), 201
    except Exception as exc:
        current_app.logger.exception('Cloudinary blog upload failed: %s', type(exc).__name__)
        return jsonify({
            'error': 'Image upload failed',
            'detail': type(exc).__name__,
        }), 502


def make_slug(value):
    slug = re.sub(r'[^a-z0-9]+', '-', str(value or '').lower()).strip('-')
    return slug or f'article-{int(datetime.utcnow().timestamp())}'


def unique_slug(base, article_id=None):
    slug = make_slug(base)
    candidate = slug
    suffix = 2
    while BlogArticle.query.filter(BlogArticle.slug == candidate, BlogArticle.id != article_id).first():
        candidate = f'{slug}-{suffix}'
        suffix += 1
    return candidate


@blog_bp.get('/blog')
def public_articles():
    publish_due_articles()
    category = request.args.get('category', '').strip()
    search = request.args.get('search', '').strip().lower()
    query = BlogArticle.query.filter_by(status='published')
    if category:
        query = query.filter(db.func.lower(BlogArticle.category) == category.lower())
    articles = query.order_by(BlogArticle.published_at.desc().nullslast(), BlogArticle.created_at.desc()).all()
    if search:
        articles = [item for item in articles if search in (item.title + ' ' + (item.short_description or '') + ' ' + (item.category or '')).lower()]
    return jsonify({'articles': [item.to_dict(include_content=False) for item in articles], 'total': len(articles)})


@blog_bp.get('/blog/<slug>')
def public_article(slug):
    publish_due_articles()
    article = BlogArticle.query.filter_by(slug=slug, status='published').first()
    if article is None:
        return jsonify({'error': 'Article not found'}), 404
    article.views = (article.views or 0) + 1
    db.session.commit()
    related = BlogArticle.query.filter(BlogArticle.status == 'published', BlogArticle.id != article.id).order_by(BlogArticle.published_at.desc()).limit(3).all()
    return jsonify({'article': article.to_dict(), 'related': [item.to_dict(include_content=False) for item in related]})


@blog_bp.get('/admin/blog')
def admin_articles():
    if get_authenticated_admin() is None:
        return jsonify({'error': 'Unauthorized'}), 401
    articles = BlogArticle.query.order_by(BlogArticle.updated_at.desc()).all()
    return jsonify({'articles': [item.to_dict() for item in articles], 'total': len(articles)})


@blog_bp.post('/admin/blog')
def create_article():
    admin = get_authenticated_admin()
    if admin is None:
        return jsonify({'error': 'Unauthorized'}), 401
    payload = request.get_json(silent=True) or {}
    title = str(payload.get('title') or '').strip()
    if not title:
        return jsonify({'error': 'Title is required'}), 400
    status = str(payload.get('status') or 'draft').lower()
    if status not in {'draft', 'published', 'scheduled'}:
        return jsonify({'error': 'Invalid article status'}), 400
    content = str(payload.get('content') or '')
    if status != 'draft' and not content.strip():
        return jsonify({'error': 'Article content is required before publishing or scheduling.'}), 400
    scheduled_at = None
    if status == 'scheduled':
        try:
            scheduled_at = parse_scheduled_at(payload.get('scheduled_at'))
        except (TypeError, ValueError):
            return jsonify({'error': 'A valid scheduled publication date is required'}), 400
    article = BlogArticle(
        title=title,
        slug=unique_slug(payload.get('slug') or title),
        short_description=str(payload.get('short_description') or '')[:500],
        featured_image=str(payload.get('featured_image') or ''),
        featured_image_alt=str(payload.get('featured_image_alt') or ''),
        content=content,
        category=str(payload.get('category') or 'News and Updates'),
        status=status,
        meta_title=str(payload.get('meta_title') or '')[:200],
        meta_description=str(payload.get('meta_description') or '')[:500],
        canonical_url=str(payload.get('canonical_url') or ''),
        author_name=admin.full_name or admin.email,
        author_id=admin.id,
        related_product_ids=json.dumps(payload.get('related_product_ids') if isinstance(payload.get('related_product_ids'), list) else []),
        gallery=json.dumps(payload.get('gallery') if isinstance(payload.get('gallery'), list) else []),
        scheduled_at=scheduled_at,
        published_at=datetime.utcnow() if status == 'published' else None,
    )
    db.session.add(article)
    db.session.commit()
    return jsonify({'article': article.to_dict()}), 201


@blog_bp.route('/admin/blog/<int:article_id>', methods=['PUT', 'DELETE'])
def manage_article(article_id):
    admin = get_authenticated_admin()
    if admin is None:
        return jsonify({'error': 'Unauthorized'}), 401
    article = db.session.get(BlogArticle, article_id)
    if article is None:
        return jsonify({'error': 'Article not found'}), 404
    if request.method == 'DELETE':
        return delete_admin_record(
            article,
            'blog article',
            article_id,
            (article.featured_image, article.content, article.gallery),
        )
    payload = request.get_json(silent=True) or {}
    next_status = str(payload.get('status', article.status)).lower()
    next_content = str(payload.get('content', article.content) or '')
    if next_status not in {'draft', 'published', 'scheduled'}:
        return jsonify({'error': 'Invalid article status'}), 400
    if next_status != 'draft' and not next_content.strip():
        return jsonify({'error': 'Article content is required before publishing or scheduling.'}), 400
    next_scheduled_at = payload.get('scheduled_at', article.scheduled_at)
    if next_status == 'scheduled' and not next_scheduled_at:
        return jsonify({'error': 'A valid scheduled publication date is required'}), 400
    if 'title' in payload:
        article.title = str(payload['title']).strip() or article.title
    if 'slug' in payload:
        article.slug = unique_slug(payload['slug'], article.id)
    for field in ('short_description', 'featured_image', 'featured_image_alt', 'content', 'category', 'meta_title', 'meta_description', 'canonical_url'):
        if field in payload:
            setattr(article, field, str(payload[field] or ''))
    if 'status' in payload:
        article.status = next_status
        if next_status == 'published':
            article.published_at = article.published_at or datetime.utcnow()
        elif next_status == 'draft':
            article.published_at = None
    if 'scheduled_at' in payload:
        try:
            article.scheduled_at = parse_scheduled_at(payload['scheduled_at']) if payload['scheduled_at'] else None
        except (TypeError, ValueError):
            return jsonify({'error': 'A valid scheduled publication date is required'}), 400
    if 'related_product_ids' in payload:
        article.related_product_ids = json.dumps(payload['related_product_ids'] if isinstance(payload['related_product_ids'], list) else [])
    if 'gallery' in payload:
        article.gallery = json.dumps(payload['gallery'] if isinstance(payload['gallery'], list) else [])
    db.session.commit()
    return jsonify({'article': article.to_dict()})
