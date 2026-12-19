"""Server-side validators for uploaded files, phone numbers, and pincodes."""

from pathlib import Path
from django.conf import settings
from django.core.exceptions import ValidationError
from PIL import Image, UnidentifiedImageError


def validate_image_file(uploaded_file) -> None:
    """Validate uploaded image size, extension, and actual image headers."""
    if not uploaded_file:
        return
    if uploaded_file.size > settings.MAX_UPLOAD_SIZE_BYTES:
        raise ValidationError("Image file size must not exceed 5 MB.")
    ext = Path(uploaded_file.name).suffix.lower()
    if ext not in settings.ALLOWED_IMAGE_EXTENSIONS:
        raise ValidationError("Only JPG, JPEG, PNG, and WEBP images are allowed.")
    try:
        pos = uploaded_file.tell()
        img = Image.open(uploaded_file)
        img.verify()
        uploaded_file.seek(pos)
    except (UnidentifiedImageError, OSError) as exc:
        raise ValidationError("Uploaded file is not a valid image.") from exc


def validate_document_file(uploaded_file) -> None:
    """Validate KYC document size, extension, and image integrity when applicable."""
    if not uploaded_file:
        return
    if uploaded_file.size > settings.MAX_UPLOAD_SIZE_BYTES:
        raise ValidationError("Document file size must not exceed 5 MB.")
    ext = Path(uploaded_file.name).suffix.lower()
    if ext not in settings.ALLOWED_DOCUMENT_EXTENSIONS:
        raise ValidationError("Only JPG, JPEG, PNG, and PDF documents are allowed.")
    if ext != ".pdf":
        validate_image_file(uploaded_file)
