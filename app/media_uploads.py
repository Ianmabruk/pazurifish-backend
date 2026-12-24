import os
import io
import logging
from typing import Optional, List, Dict

from flask import current_app
from werkzeug.utils import secure_filename

from PIL import Image, ImageOps

logger = logging.getLogger(__name__)

ALLOWED_IMAGE_TYPES = {'png', 'jpg', 'jpeg', 'webp'}
MAX_UPLOAD_BYTES = 5 * 1024 * 1024
TARGET_MAX_BYTES = 1 * 1024 * 1024
MAX_DIMENSION = 1600
WEBP_QUALITY_START = 85
WEBP_QUALITY_MIN = 45
WEBP_QUALITY_STEP = 5

# Eager transformations for different image types
EAGER_TRANSFORMATIONS = {
    'hero': [
        {'width': 1600, 'height': 900, 'crop': 'fill', 'gravity': 'auto', 'quality': 'auto:good', 'fetch_format': 'auto'},
        {'width': 1200, 'height': 675, 'crop': 'fill', 'gravity': 'auto', 'quality': 'auto:good', 'fetch_format': 'auto'},
        {'width': 800, 'height': 450, 'crop': 'fill', 'gravity': 'auto', 'quality': 'auto:good', 'fetch_format': 'auto'},
        {'width': 400, 'height': 225, 'crop': 'fill', 'gravity': 'auto', 'quality': 'auto:good', 'fetch_format': 'auto'},
    ],
    'product': [
        {'width': 800, 'height': 800, 'crop': 'limit', 'quality': 'auto:good', 'fetch_format': 'auto'},
        {'width': 600, 'height': 600, 'crop': 'limit', 'quality': 'auto:good', 'fetch_format': 'auto'},
        {'width': 400, 'height': 400, 'crop': 'limit', 'quality': 'auto:good', 'fetch_format': 'auto'},
        {'width': 200, 'height': 200, 'crop': 'limit', 'quality': 'auto:good', 'fetch_format': 'auto'},
    ],
    'category': [
        {'width': 600, 'height': 600, 'crop': 'fill', 'gravity': 'auto', 'quality': 'auto:good', 'fetch_format': 'auto'},
        {'width': 400, 'height': 400, 'crop': 'fill', 'gravity': 'auto', 'quality': 'auto:good', 'fetch_format': 'auto'},
        {'width': 200, 'height': 200, 'crop': 'fill', 'gravity': 'auto', 'quality': 'auto:good', 'fetch_format': 'auto'},
    ],
    'default': [
        {'width': 1600, 'crop': 'limit', 'quality': 'auto:good', 'fetch_format': 'auto'},
        {'width': 800, 'crop': 'limit', 'quality': 'auto:good', 'fetch_format': 'auto'},
    ],
}

class ImageUploadError(Exception):
    def __init__(self, message, status_code):
        super().__init__(message)
        self.status_code = status_code


def _process_image(image_stream, filename: str) -> bytes:
    """
    Process uploaded image: validate, correct orientation, resize, compress to WebP.
    Returns optimized WebP bytes.
    """
    extension = filename.rsplit('.', 1)[-1].lower() if '.' in filename else ''
    
    # Open image with Pillow
    try:
        img = Image.open(image_stream)
    except Exception as e:
        logger.exception('Failed to open image: %s', type(e).__name__)
        raise ImageUploadError('The file contents do not match a supported image format.', 400)

    # Validate format matches extension
    format_map = {
        'png': 'PNG',
        'jpg': 'JPEG',
        'jpeg': 'JPEG',
        'webp': 'WEBP',
    }
    expected_format = format_map.get(extension)
    if expected_format and img.format != expected_format:
        logger.warning('Image format mismatch: expected %s, got %s', expected_format, img.format)
        raise ImageUploadError('The file contents do not match a supported image format.', 400)

    # Correct orientation from EXIF
    img = ImageOps.exif_transpose(img)

    # Handle transparency for PNG - preserve alpha channel
    has_transparency = img.mode in ('RGBA', 'LA', 'PA') or (
        img.mode == 'P' and 'transparency' in img.info
    )

    # Convert to RGB if not already, preserving alpha if needed
    if img.mode in ('RGBA', 'LA'):
        pass  # Keep alpha
    elif img.mode == 'P':
        img = img.convert('RGBA' if has_transparency else 'RGB')
    elif img.mode not in ('RGB', 'RGBA'):
        img = img.convert('RGB')

    # Resize if larger than max dimension
    if max(img.width, img.height) > MAX_DIMENSION:
        img.thumbnail((MAX_DIMENSION, MAX_DIMENSION), Image.Resampling.LANCZOS)

    # Progressive compression to target size
    output = io.BytesIO()
    
    # For images with transparency, we need to handle WebP alpha
    # WebP supports both lossless and lossy alpha
    quality = WEBP_QUALITY_START
    
    while quality >= WEBP_QUALITY_MIN:
        output.seek(0)
        output.truncate(0)
        
        try:
            if has_transparency and img.mode in ('RGBA', 'LA'):
                # Use lossless WebP for transparency at higher quality, lossy for lower
                if quality >= 70:
                    img.save(output, format='WEBP', lossless=True, method=6)
                else:
                    img.save(output, format='WEBP', quality=quality, method=6)
            else:
                img.save(output, format='WEBP', quality=quality, method=6)
        except Exception as e:
            logger.exception('WebP encoding failed: %s', type(e).__name__)
            # Fallback to original format
            output.seek(0)
            output.truncate(0)
            if extension in ('jpg', 'jpeg'):
                img.convert('RGB').save(output, format='JPEG', quality=quality, optimize=True)
            elif extension == 'png':
                img.save(output, format='PNG', optimize=True)
            else:
                img.save(output, format='WEBP', quality=quality, method=6)
        
        size = output.tell()
        if size <= TARGET_MAX_BYTES:
            logger.info('Image compressed to %d bytes at quality %d', size, quality)
            break
            
        quality -= WEBP_QUALITY_STEP
    else:
        # Even at minimum quality, still too large - accept it but log warning
        logger.warning('Image could not reach target size (%d bytes), final size: %d bytes', TARGET_MAX_BYTES, output.tell())

    output.seek(0)
    return output.read()


def upload_image_file(image, image_type: str = 'default', folder: str = 'pazuri-website'):
    """
    Upload an image to Cloudinary with eager transformations for responsive delivery.
    
    Args:
        image: The uploaded file object
        image_type: Type of image ('hero', 'product', 'category', 'default')
        folder: Cloudinary folder to upload to
    """
    filename = secure_filename(image.filename or '')
    if not filename:
        raise ImageUploadError('Please select an image file.', 400)
    extension = filename.rsplit('.', 1)[-1].lower() if '.' in filename else ''
    if extension not in ALLOWED_IMAGE_TYPES:
        raise ImageUploadError('Use a JPG, PNG, or WebP image.', 400)

    image.stream.seek(0, os.SEEK_END)
    size = image.stream.tell()
    image.stream.seek(0)
    if size == 0:
        raise ImageUploadError('The selected image is empty.', 400)
    if size > MAX_UPLOAD_BYTES:
        raise ImageUploadError('Image must be 5 MB or smaller.', 400)

    # Read header for signature validation
    header = image.stream.read(12)
    image.stream.seek(0)
    valid_signatures = {
        'png': header.startswith(b'\x89PNG\r\n\x1a\n'),
        'jpg': header.startswith(b'\xff\xd8\xff'),
        'jpeg': header.startswith(b'\xff\xd8\xff'),
        'webp': header.startswith(b'RIFF') and header[8:12] == b'WEBP',
    }
    if not valid_signatures.get(extension, False):
        raise ImageUploadError('The file contents do not match a supported image format.', 400)

    cloud_name = os.getenv('CLOUDINARY_CLOUD_NAME', '').strip()
    api_key = os.getenv('CLOUDINARY_API_KEY', '').strip()
    api_secret = os.getenv('CLOUDINARY_API_SECRET', '').strip()
    if not all([cloud_name, api_key, api_secret]):
        raise ImageUploadError('Image upload is not configured on the server.', 503)

    try:
        import cloudinary
        import cloudinary.uploader

        cloudinary.config(
            cloud_name=cloud_name,
            api_key=api_key,
            api_secret=api_secret,
            secure=True,
        )

        # Process image: optimize and convert to WebP
        optimized_bytes = _process_image(image.stream, filename)
        
        # Get eager transformations for this image type
        eager = EAGER_TRANSFORMATIONS.get(image_type, EAGER_TRANSFORMATIONS['default'])
        
        # Upload optimized image to Cloudinary
        public_id_base = os.path.splitext(filename)[0]
        
        result = cloudinary.uploader.upload(
            optimized_bytes,
            folder=folder,
            resource_type='image',
            overwrite=False,
            unique_filename=True,
            public_id=f'{public_id_base}-{os.urandom(8).hex()}',
            format='webp',
            eager=eager,
            eager_async=True,
        )
        image_url = result.get('secure_url')
        if not image_url:
            raise RuntimeError('Cloudinary returned no secure URL')
        return image_url
    except ImageUploadError:
        raise
    except Exception as error:
        current_app.logger.exception('Cloudinary upload failed: %s', type(error).__name__)
        raise ImageUploadError('Image upload failed. Please try again.', 502) from error
