"""Validation and normalization for user profile images."""

from io import BytesIO
from uuid import uuid4

from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image, ImageOps, UnidentifiedImageError
from rest_framework import serializers


MAX_PROFILE_IMAGE_SIZE = 5 * 1024 * 1024
MAX_PROFILE_IMAGE_DIMENSION = 512
ALLOWED_PROFILE_IMAGE_TYPES = {
    'image/jpeg': 'JPEG',
    'image/png': 'PNG',
    'image/webp': 'WEBP',
}
ALLOWED_PROFILE_IMAGE_FORMATS = frozenset(ALLOWED_PROFILE_IMAGE_TYPES.values())


def profile_image_url(user):
    """Return a safe URL or null for a user's optional image field."""

    image = getattr(user, 'profile_image', None)
    return image.url if image else None


def _rewind(upload):
    try:
        upload.seek(0)
    except (AttributeError, OSError):
        pass


def normalize_profile_image(upload):
    """Validate actual image bytes and return a bounded, metadata-free WebP."""

    if upload.size > MAX_PROFILE_IMAGE_SIZE:
        raise serializers.ValidationError('Profile image must be 5 MB or smaller.')

    declared_type = getattr(upload, 'content_type', None)
    expected_format = ALLOWED_PROFILE_IMAGE_TYPES.get(declared_type)
    if expected_format is None:
        raise serializers.ValidationError(
            'Profile image must be a JPEG, PNG, or WebP image.'
        )

    try:
        _rewind(upload)
        with Image.open(upload) as source:
            actual_format = source.format
            source.verify()
        if actual_format not in ALLOWED_PROFILE_IMAGE_FORMATS:
            raise serializers.ValidationError(
                'Profile image must be a JPEG, PNG, or WebP image.'
            )
        if actual_format != expected_format:
            raise serializers.ValidationError(
                'Profile image content does not match its declared type.'
            )

        _rewind(upload)
        with Image.open(upload) as source:
            image = ImageOps.exif_transpose(source)
            if image.mode not in ('RGB', 'RGBA'):
                image = image.convert('RGBA' if 'A' in image.getbands() else 'RGB')
            image.thumbnail(
                (MAX_PROFILE_IMAGE_DIMENSION, MAX_PROFILE_IMAGE_DIMENSION),
                Image.Resampling.LANCZOS,
            )
            output = BytesIO()
            image.save(output, format='WEBP', quality=85, method=6)
    except (OSError, SyntaxError, UnidentifiedImageError) as exc:
        raise serializers.ValidationError(
            'The uploaded file is not a valid supported image.'
        ) from exc

    return SimpleUploadedFile(
        f'{uuid4().hex}.webp',
        output.getvalue(),
        content_type='image/webp',
    )
