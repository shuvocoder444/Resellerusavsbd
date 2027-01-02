import logging
import os
from io import BytesIO

from django.core.files.base import ContentFile
from PIL import Image, ImageOps

logger = logging.getLogger(__name__)

# Max dimensions per image type (proportional resize, never upscale).
MAX_WIDTH = 1600
PRODUCT_MAX = 1200
BANNER_MAX = 1920
LOGO_MAX = 1200


def optimize_image_field(field_file, max_dimension=MAX_WIDTH, quality=82):
    """Optimize a newly uploaded image in place.

    - Applies EXIF orientation so phone photos do not rotate sideways.
    - Resizes proportionally so the longest side is <= max_dimension.
    - Converts to WebP (quality 82), keeping alpha for transparent images.
    - Falls back to optimized JPEG/PNG if WebP cannot be written.

    Only new uploads (``_committed == False``) are processed. Existing files
    are left untouched, so normal model saves do not re-encode anything.
    """
    if not field_file or not getattr(field_file, 'name', ''):
        return field_file
    if getattr(field_file, '_committed', True):
        return field_file

    original_name = field_file.name
    try:
        field_file.seek(0)
        raw = field_file.read()
        if not raw:
            return field_file

        image = Image.open(BytesIO(raw))
        image = ImageOps.exif_transpose(image)
        if getattr(image, 'is_animated', False):
            image.seek(0)

        max_dimension = int(max_dimension or MAX_WIDTH)
        if max(image.size) > max_dimension:
            image.thumbnail((max_dimension, max_dimension), Image.Resampling.LANCZOS)

        has_alpha = image.mode in ('RGBA', 'LA') or (
            image.mode == 'P' and 'transparency' in image.info
        )
        if has_alpha:
            if image.mode != 'RGBA':
                image = image.convert('RGBA')
        elif image.mode != 'RGB':
            image = image.convert('RGB')

        buffer = BytesIO()
        extension = '.webp'
        try:
            image.save(buffer, format='WEBP', quality=quality, method=6)
        except Exception:
            # Fallback when WebP support is not available.
            buffer = BytesIO()
            if has_alpha:
                image.save(buffer, format='PNG', optimize=True)
                extension = '.png'
            else:
                image.save(
                    buffer,
                    format='JPEG',
                    quality=quality,
                    optimize=True,
                    progressive=True,
                )
                extension = '.jpg'

        stem = os.path.splitext(os.path.basename(original_name))[0] or 'image'
        new_name = f'{stem}{extension}'
        field_file.save(new_name, ContentFile(buffer.getvalue()), save=False)
    except Exception:
        # Never break the upload/save because of image processing.
        logger.warning("Could not optimize uploaded image %s", original_name, exc_info=True)
        try:
            field_file.seek(0)
        except Exception:
            pass
    return field_file


def optimize_model_images(instance, specs):
    """Optimize the given ``(field_name, max_dimension)`` image fields on an instance."""
    for field_name, max_dimension in specs:
        field_file = getattr(instance, field_name, None)
        if field_file:
            optimize_image_field(field_file, max_dimension=max_dimension)
