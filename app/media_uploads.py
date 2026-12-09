import os

from flask import current_app
from werkzeug.utils import secure_filename


ALLOWED_IMAGE_TYPES = {'png', 'jpg', 'jpeg', 'webp'}
MAX_UPLOAD_BYTES = 5 * 1024 * 1024


class ImageUploadError(Exception):
    def __init__(self, message, status_code):
        super().__init__(message)
        self.status_code = status_code


def upload_image_file(image):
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

    header = image.stream.read(12)
    image.stream.seek(0)
    valid_signatures = {
        'png': header.startswith(b'\x89PNG\r\n\x1a\n'),
        'jpg': header.startswith(b'\xff\xd8\xff'),
        'jpeg': header.startswith(b'\xff\xd8\xff'),
        'webp': header.startswith(b'RIFF') and header[8:12] == b'WEBP',
    }
    if not valid_signatures[extension]:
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
        image_url = result.get('secure_url')
        if not image_url:
            raise RuntimeError('Cloudinary returned no secure URL')
        return image_url
    except Exception as error:
        current_app.logger.exception('Cloudinary upload failed: %s', type(error).__name__)
        raise ImageUploadError('Image upload failed. Please try again.', 502) from error
