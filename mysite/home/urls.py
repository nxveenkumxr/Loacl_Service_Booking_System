"""Complete URL routing for Customer, Provider, Admin, and API endpoints."""

from django.conf import settings
from django.conf.urls.static import static
from django.urls import path, re_path
from django.views.static import serve

from . import views

urlpatterns = [
    # Public pages
    path("", views.index, name="index"),
    path("about/", views.about, name="about"),
    path("contact/", views.contact, name="contact"),
    path("terms/", views.terms, name="terms"),
    path("privacy/", views.privacy, name="privacy"),
    path("services/", views.services_catalog, name="services_catalog"),
    path("services/<slug:slug>/", views.service_detail, name="service_detail"),
    path("USearch/", views.services_catalog, name="USearch"),
    path("Search/", views.provider_search, name="Search"),
    path("providers/", views.provider_search, name="provider_search"),
    path("providers/<int:provider_id>/", views.provider_detail, name="provider_detail"),
    path("fullInfo/", views.provider_detail, name="fullInfo"),

    # Authentication & Account Security
    path("NewUser/", views.customer_register, name="NewUser"),
    path("newuser/", views.customer_register, name="newuser"),
    path("UserLogin/", views.customer_login, name="UserLogin"),
    path("userlogin/", views.customer_login, name="userlogin"),
    path("NewServicer/", views.provider_register, name="NewServicer"),
    path("newservicer/", views.provider_register, name="newservicer"),
    path("ServicerLogin/", views.provider_login, name="ServicerLogin"),
    path("servicerlogin/", views.provider_login, name="servicerlogin"),
    path("AdminLogin/", views.admin_login, name="AdminLogin"),
    path("adminlogin/", views.admin_login, name="adminlogin"),
    path("logout/", views.logout_view, name="logout"),
    path("forgot-password/", views.forgot_password, name="forgot_password"),
    path("legacy-reset/", views.legacy_reset, name="legacy_reset"),

    # Customer Portal
    path("UserHome/", views.customer_dashboard, name="UserHome"),
    path("customer/dashboard/", views.customer_dashboard, name="customer_dashboard"),
    path("customer/profile/", views.customer_profile, name="customer_profile"),
    path("customer/addresses/", views.customer_addresses, name="customer_addresses"),
    path("customer/addresses/<int:address_id>/", views.customer_address_action, name="customer_address_action"),
    path("customer/favourites/", views.favourites_list, name="favourites_list"),
    path("customer/favourites/toggle/<int:provider_id>/", views.toggle_favourite, name="toggle_favourite"),
    path("Book/", views.booking_create, name="Book"),
    path("book/", views.booking_create, name="book"),
    path("UserBookInfo/", views.booking_list, name="UserBookInfo"),
    path("customer/bookings/", views.booking_list, name="booking_list"),
    path("bookings/<str:reference>/", views.booking_detail, name="booking_detail"),
    path("bookings/<str:reference>/cancel/", views.booking_cancel, name="booking_cancel"),
    path("bookings/<str:reference>/reschedule/", views.booking_reschedule, name="booking_reschedule"),
    path("bookings/<str:reference>/confirm-completion/", views.booking_confirm_completion, name="booking_confirm_completion"),
    path("bookings/<str:reference>/rebook/", views.booking_rebook, name="booking_rebook"),
    path("bookings/<str:reference>/pay/", views.booking_pay, name="booking_pay"),
    path("UPay/", views.booking_pay, name="UPay"),
    path("bookings/<str:reference>/invoice/", views.booking_invoice, name="booking_invoice"),
    path("bookings/<str:reference>/review/", views.review_create, name="booking_review"),
    path("NewReview/", views.review_create, name="NewReview"),
    path("newreview/", views.review_create, name="newreview"),
    path("UReviewInfo/", views.customer_reviews, name="UReviewInfo"),
    path("customer/reviews/", views.customer_reviews, name="customer_reviews"),
    path("customer/complaints/", views.complaints_view, name="customer_complaints"),
    path("customer/notifications/", views.customer_notifications, name="customer_notifications"),
    path("customer/support/", views.customer_support, name="customer_support"),

    # Service Provider Portal
    path("ServicerHome/", views.provider_dashboard, name="ServicerHome"),
    path("provider/dashboard/", views.provider_dashboard, name="provider_dashboard"),
    path("SUpdate/", views.provider_profile, name="SUpdate"),
    path("supdate/", views.provider_profile, name="supdate"),
    path("provider/profile/", views.provider_profile, name="provider_profile"),
    path("provider/kyc/", views.provider_kyc, name="provider_kyc"),
    path("provider/services/", views.provider_services, name="provider_services"),
    path("provider/areas/", views.provider_areas, name="provider_areas"),
    path("provider/availability/", views.provider_availability, name="provider_availability"),
    path("SBookInfo/", views.provider_bookings, name="SBookInfo"),
    path("provider/bookings/", views.provider_bookings, name="provider_bookings"),
    path("provider/bookings/<str:reference>/", views.provider_booking_detail, name="provider_booking_detail"),
    path("provider/bookings/<str:reference>/action/", views.provider_booking_action, name="provider_booking_action"),
    path("SBookAction/", views.provider_booking_action, name="SBookAction"),
    path("SPaymentInfo/", views.provider_earnings, name="SPaymentInfo"),
    path("provider/earnings/", views.provider_earnings, name="provider_earnings"),
    path("SReviewInfo/", views.provider_reviews, name="SReviewInfo"),
    path("provider/reviews/", views.provider_reviews, name="provider_reviews"),
    path("provider/notifications/", views.provider_notifications, name="provider_notifications"),
    path("provider/support/", views.provider_support, name="provider_support"),

    # Admin Portal
    path("AdminHome/", views.admin_dashboard, name="AdminHome"),
    path("admin-portal/dashboard/", views.admin_dashboard, name="admin_dashboard"),
    path("admin-portal/customers/", views.admin_customers, name="admin_customers"),
    path("admin-portal/customers/<int:user_id>/", views.admin_customer_detail, name="admin_customer_detail"),
    path("AServicerInfo/", views.admin_providers, name="AServicerInfo"),
    path("admin-portal/providers/", views.admin_providers, name="admin_providers"),
    path("admin-portal/kyc/", views.admin_kyc, name="admin_kyc"),
    path("NewService/", views.admin_categories, name="NewService"),
    path("newservice/", views.admin_categories, name="newservice"),
    path("ARemove/", views.admin_remove_category, name="ARemove"),
    path("admin-portal/services/", views.admin_services, name="admin_services"),
    path("ABookingInfo/", views.admin_bookings, name="ABookingInfo"),
    path("admin-portal/bookings/", views.admin_bookings, name="admin_bookings"),
    path("admin-portal/payments/", views.admin_payments, name="admin_payments"),
    path("admin-portal/refunds/", views.admin_refunds, name="admin_refunds"),
    path("admin-portal/payouts/", views.admin_payouts, name="admin_payouts"),
    path("AReviewInfo/", views.admin_reviews, name="AReviewInfo"),
    path("admin-portal/reviews/", views.admin_reviews, name="admin_reviews"),
    path("admin-portal/complaints/", views.admin_complaints, name="admin_complaints"),
    path("admin-portal/coupons/", views.admin_coupons, name="admin_coupons"),
    path("admin-portal/reports/", views.admin_reports, name="admin_reports"),
    path("admin-portal/audit-logs/", views.admin_audit_logs, name="admin_audit_logs"),
    path("admin-portal/settings/", views.admin_settings_view, name="admin_settings"),

    # Protected Docs, Chat & Fetch Polling APIs
    path("protected-docs/<int:doc_id>/", views.protected_document_download, name="protected_document_download"),
    path("Chat/", views.chat_inbox, name="Chat"),
    path("chat/thread/<int:conversation_id>/", views.chat_thread, name="chat_thread"),
    path("chat", views.ai_chat_api, name="chat"),
    path("api/notifications/", views.notifications_poll, name="notifications_poll"),
    path("api/notifications/read/", views.notifications_mark_read, name="notifications_mark_read"),
    path("api/bookings/<str:reference>/status/", views.booking_status_poll, name="booking_status_poll"),
    path("api/providers/<int:provider_id>/slots/", views.provider_slots_api, name="provider_slots_api"),
    path("api/search-suggestions/", views.search_suggestions_api, name="search_suggestions_api"),
    path("api/coupons/validate/", views.coupon_validate_api, name="coupon_validate_api"),
    path("api/chat/<int:conversation_id>/messages/", views.chat_messages_poll, name="chat_messages_poll"),
    path("api/chat/<int:conversation_id>/send/", views.chat_send_message, name="chat_send_message"),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
else:
    urlpatterns += [
        re_path(r"^media/(?P<path>.*)$", serve, {"document_root": settings.MEDIA_ROOT}),
    ]
