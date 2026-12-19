"""Notification and Admin Audit Log helpers."""

from ..models import AdminAuditLog, Notification


def notify_user(user, title: str, message: str, notification_type: str = "BOOKING", link_url: str = "") -> Notification:
    """Create an in-app notification for a user."""
    return Notification.objects.create(
        user=user,
        title=title[:150],
        message=message,
        notification_type=notification_type,
        link_url=link_url[:255],
    )


def get_client_ip(request) -> str | None:
    """Extract client IP safely from request headers."""
    if not request:
        return None
    xff = request.META.get("HTTP_X_FORWARDED_FOR")
    if xff:
        return xff.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR")


def log_admin_action(
    admin_user,
    action: str,
    target_model: str,
    target_id,
    previous_value: str = "",
    new_value: str = "",
    request=None,
) -> AdminAuditLog:
    """Persist an immutable admin audit log entry."""
    return AdminAuditLog.objects.create(
        admin_user=admin_user if getattr(admin_user, "is_authenticated", False) else None,
        action=action,
        target_model=target_model,
        target_id=str(target_id),
        previous_value=str(previous_value),
        new_value=str(new_value),
        ip_address=get_client_ip(request),
    )
