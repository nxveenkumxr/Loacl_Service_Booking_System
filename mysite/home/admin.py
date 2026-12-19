"""Django Admin registrations for HomeService models."""

from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .models import (
    AdminAuditLog,
    Booking,
    BookingAttachment,
    BookingStatusHistory,
    ChatMessage,
    Complaint,
    Conversation,
    Coupon,
    CouponUsage,
    CustomerAddress,
    CustomerProfile,
    Favourite,
    Invoice,
    Notification,
    Payment,
    PlatformSettings,
    ProviderAvailability,
    ProviderDocument,
    ProviderPayout,
    ProviderProfile,
    ProviderService,
    ProviderServiceArea,
    ProviderTimeSlot,
    Refund,
    Review,
    Service,
    ServiceCategory,
    SupportTicket,
    User,
)


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ("username", "full_name", "email", "mobile", "role", "is_active")
    list_filter = ("role", "is_active", "is_staff")
    fieldsets = BaseUserAdmin.fieldsets + (
        ("HomeService Profile", {"fields": ("role", "full_name", "mobile", "profile_image", "requires_password_reset")}),
    )


for model in (
    CustomerProfile,
    CustomerAddress,
    ProviderProfile,
    ProviderDocument,
    ServiceCategory,
    Service,
    ProviderService,
    ProviderServiceArea,
    ProviderAvailability,
    ProviderTimeSlot,
    Booking,
    BookingStatusHistory,
    BookingAttachment,
    Payment,
    Refund,
    ProviderPayout,
    Invoice,
    Review,
    Favourite,
    Complaint,
    SupportTicket,
    Notification,
    Conversation,
    ChatMessage,
    Coupon,
    CouponUsage,
    PlatformSettings,
    AdminAuditLog,
):
    admin.site.register(model)
