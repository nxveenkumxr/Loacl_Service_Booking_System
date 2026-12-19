"""Template context processors for navigation badges and platform settings."""

from .models import ChatMessage, Notification, PlatformSettings


def global_context(request):
    """Expose unread notification/message counts and platform settings to templates."""
    ctx = {
        "platform_settings": None,
        "unread_notifications_count": 0,
        "unread_messages_count": 0,
    }
    try:
        ctx["platform_settings"] = PlatformSettings.get_solo()
        if getattr(request, "user", None) and request.user.is_authenticated:
            ctx["unread_notifications_count"] = Notification.objects.filter(
                user=request.user, is_read=False
            ).count()
            ctx["unread_messages_count"] = (
                ChatMessage.objects.filter(is_read=False)
                .exclude(sender=request.user)
                .filter(
                    conversation__customer=request.user
                ).count()
                + ChatMessage.objects.filter(is_read=False)
                .exclude(sender=request.user)
                .filter(
                    conversation__provider=request.user
                ).count()
            )
    except Exception:
        # Tables may not exist yet before initial migrations run.
        pass
    return ctx
