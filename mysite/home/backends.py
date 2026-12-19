"""Custom authentication backend supporting email, mobile, or username login."""

from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend
from django.db.models import Q


User = get_user_model()


class EmailOrMobileBackend(ModelBackend):
    """Authenticate a user by email, mobile number, or username."""

    def authenticate(self, request, username=None, password=None, **kwargs):
        identifier = (username or kwargs.get("email") or kwargs.get("mobile") or "").strip()
        if not identifier or not password:
            return None

        user = (
            User.objects.filter(
                Q(email__iexact=identifier) | Q(mobile=identifier) | Q(username__iexact=identifier),
                is_deleted=False,
            )
            .first()
        )
        if not user:
            return None

        if user.check_password(password) and self.user_can_authenticate(user):
            return user
        return None
