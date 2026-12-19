"""Custom storage backends for HomeService."""

from django.conf import settings
from django.core.files.storage import FileSystemStorage


class ProtectedDocumentStorage(FileSystemStorage):
    """Store sensitive KYC documents outside public static/media roots."""

    @property
    def base_location(self):
        return str(settings.PROTECTED_MEDIA_ROOT)

    @property
    def location(self):
        return str(settings.PROTECTED_MEDIA_ROOT)


protected_storage = ProtectedDocumentStorage(base_url=None)
