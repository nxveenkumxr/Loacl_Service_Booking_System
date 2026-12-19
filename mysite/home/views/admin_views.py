"""Admin portal views: overview, customer/provider/KYC management, catalog, finances, reports, audit logs."""

from datetime import datetime
from decimal import Decimal
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Count, Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from ..decorators import admin_required
from ..forms import CouponForm, PlatformSettingsForm, ServiceCategoryForm, ServiceForm
from ..models import (
    AdminAuditLog,
    Booking,
    Complaint,
    Coupon,
    Payment,
    PlatformSettings,
    ProviderDocument,
    ProviderPayout,
    ProviderProfile,
    Refund,
    Review,
    Service,
    ServiceCategory,
    SupportTicket,
    User,
)
from ..services.audit_service import log_admin_action, notify_user
from ..services.booking_service import transition_booking_status
from ..services.payment_service import create_provider_payout, process_refund
from ..services.report_service import build_report_data, export_report_csv


@admin_required
def admin_dashboard(request):
    """Admin overview using real database aggregations."""
    customers_count = User.objects.filter(role=User.Role.CUSTOMER, is_deleted=False).count()
    providers_qs = ProviderProfile.objects.filter(is_deleted=False)
    providers_count = providers_qs.count()
    approved_providers = providers_qs.filter(verification_status=ProviderProfile.VerificationStatus.APPROVED).count()
    pending_kyc = providers_qs.filter(verification_status=ProviderProfile.VerificationStatus.PENDING).count()
    categories_count = ServiceCategory.objects.filter(is_deleted=False).count()
    services_count = Service.objects.filter(is_deleted=False).count()

    booking_stats = Booking.objects.aggregate(
        total=Count("id"),
        pending=Count("id", filter=Q(status=Booking.Status.PENDING)),
        completed=Count("id", filter=Q(status=Booking.Status.COMPLETED)),
        cancelled=Count("id", filter=Q(status__in=[Booking.Status.CANCELLED, Booking.Status.REFUND_PENDING, Booking.Status.REFUNDED])),
        commission=Sum("platform_commission_amount", filter=Q(status=Booking.Status.COMPLETED)),
    )
    revenue = Payment.objects.filter(status=Payment.Status.SUCCESS).aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
    pending_refunds = Refund.objects.filter(status__in=[Refund.Status.REQUESTED, Refund.Status.APPROVED]).count()
    recent_bookings = Booking.objects.select_related("customer", "provider__user", "service")[:8]
    recent_customers = User.objects.filter(role=User.Role.CUSTOMER, is_deleted=False).order_by("-created_at")[:8]

    return render(
        request,
        "home/AdminHome.html",
        {
            "metrics": {
                "customers": customers_count,
                "providers": providers_count,
                "approved_providers": approved_providers,
                "pending_kyc": pending_kyc,
                "categories": categories_count,
                "services": services_count,
                "bookings_total": booking_stats["total"],
                "bookings_pending": booking_stats["pending"],
                "bookings_completed": booking_stats["completed"],
                "bookings_cancelled": booking_stats["cancelled"],
                "revenue": revenue,
                "commission": booking_stats["commission"] or Decimal("0.00"),
                "pending_refunds": pending_refunds,
            },
            "recent_bookings": recent_bookings,
            "recent_customers": recent_customers,
        },
    )


@admin_required
def admin_customers(request):
    q = (request.GET.get("q") or "").strip()
    status_filter = request.GET.get("status") or ""
    qs = User.objects.filter(role=User.Role.CUSTOMER, is_deleted=False).annotate(
        booking_count=Count("customer_bookings")
    ).order_by("-created_at")
    if q:
        qs = qs.filter(Q(full_name__icontains=q) | Q(email__icontains=q) | Q(mobile__icontains=q))
    if status_filter == "active":
        qs = qs.filter(is_active=True)
    elif status_filter == "inactive":
        qs = qs.filter(is_active=False)

    if request.method == "POST":
        user_id = request.POST.get("user_id")
        target = get_object_or_404(User, pk=user_id, role=User.Role.CUSTOMER)
        prev = target.is_active
        target.is_active = not target.is_active
        target.save(update_fields=["is_active", "updated_at"])
        log_admin_action(request.user, "TOGGLE_CUSTOMER_ACTIVE", "User", target.id, prev, target.is_active, request)
        messages.success(request, f"Customer {target.full_name} {'activated' if target.is_active else 'deactivated'}.")
        return redirect("admin_customers")

    paginator = Paginator(qs, 15)
    return render(
        request,
        "home/admin_customers.html",
        {"page_obj": paginator.get_page(request.GET.get("page")), "q": q, "status_filter": status_filter},
    )


@admin_required
def admin_customer_detail(request, user_id):
    customer = get_object_or_404(User, pk=user_id, role=User.Role.CUSTOMER)
    bookings = Booking.objects.filter(customer=customer).select_related("service", "provider__user")
    complaints = Complaint.objects.filter(customer=customer).select_related("booking")
    return render(
        request,
        "home/admin_customer_detail.html",
        {"customer": customer, "bookings": bookings, "complaints": complaints},
    )


@admin_required
def admin_providers(request):
    q = (request.GET.get("q") or "").strip()
    kyc_filter = request.GET.get("kyc") or ""
    qs = ProviderProfile.objects.filter(is_deleted=False).select_related("user").annotate(
        booking_count=Count("provider_bookings"),
        net_earned=Sum("provider_bookings__provider_net_amount", filter=Q(provider_bookings__status=Booking.Status.COMPLETED)),
    ).order_by("-created_at")
    if q:
        qs = qs.filter(Q(user__full_name__icontains=q) | Q(user__email__icontains=q) | Q(district__icontains=q))
    if kyc_filter:
        qs = qs.filter(verification_status=kyc_filter)

    if request.method == "POST":
        pid = request.POST.get("provider_id")
        prov = get_object_or_404(ProviderProfile.objects.select_related("user"), pk=pid)
        prev = prov.user.is_active
        prov.user.is_active = not prov.user.is_active
        prov.user.save(update_fields=["is_active", "updated_at"])
        log_admin_action(request.user, "TOGGLE_PROVIDER_ACTIVE", "ProviderProfile", prov.id, prev, prov.user.is_active, request)
        messages.success(request, f"Provider {prov.user.full_name} {'activated' if prov.user.is_active else 'deactivated'}.")
        return redirect("AServicerInfo")

    paginator = Paginator(qs, 15)
    return render(
        request,
        "home/AServicerInfo.html",
        {
            "page_obj": paginator.get_page(request.GET.get("page")),
            "q": q,
            "kyc_filter": kyc_filter,
            "kyc_choices": ProviderProfile.VerificationStatus.choices,
        },
    )


@admin_required
def admin_kyc(request):
    if request.method == "POST":
        pid = request.POST.get("provider_id")
        decision = request.POST.get("decision")
        notes = (request.POST.get("notes") or "").strip()
        prov = get_object_or_404(ProviderProfile.objects.select_related("user"), pk=pid)
        prev_status = prov.verification_status

        if decision in {
            ProviderProfile.VerificationStatus.APPROVED,
            ProviderProfile.VerificationStatus.REJECTED,
            ProviderProfile.VerificationStatus.RESUBMISSION_REQUIRED,
        }:
            prov.verification_status = decision
            prov.verification_notes = notes
            prov.verified_by = request.user
            prov.verified_at = timezone.now()
            prov.save()

            doc_status = (
                ProviderDocument.DocStatus.APPROVED
                if decision == ProviderProfile.VerificationStatus.APPROVED
                else decision
            )
            prov.documents.update(status=doc_status, admin_remarks=notes, reviewed_at=timezone.now())
            log_admin_action(request.user, "KYC_DECISION", "ProviderProfile", prov.id, prev_status, decision, request)
            notify_user(
                prov.user,
                "KYC Verification Update",
                f"Your KYC status is now {prov.get_verification_status_display()}. {notes}".strip(),
                notification_type="KYC",
                link_url="/provider/kyc/",
            )
            messages.success(request, f"Updated KYC for {prov.user.full_name} to {decision}.")
        return redirect("admin_kyc")

    providers = ProviderProfile.objects.filter(is_deleted=False).select_related("user").prefetch_related("documents").order_by("verification_status", "-created_at")
    return render(request, "home/admin_kyc.html", {"providers": providers})


@admin_required
def admin_categories(request):
    """Manage categories (preserves /NewService/ and /newservice/ route names)."""
    form = ServiceCategoryForm(request.POST or None, request.FILES or None)
    if request.method == "POST":
        action = request.POST.get("action") or "create"
        if action == "toggle":
            cat = get_object_or_404(ServiceCategory, pk=request.POST.get("category_id"))
            prev = cat.is_active
            cat.is_active = not cat.is_active
            cat.save(update_fields=["is_active", "updated_at"])
            log_admin_action(request.user, "TOGGLE_CATEGORY", "ServiceCategory", cat.id, prev, cat.is_active, request)
            messages.success(request, f"Category '{cat.name}' updated.")
            return redirect("NewService")
        if action == "edit":
            cat = get_object_or_404(ServiceCategory, pk=request.POST.get("category_id"))
            edit_form = ServiceCategoryForm(request.POST, request.FILES, instance=cat)
            if edit_form.is_valid():
                edit_form.save()
                log_admin_action(request.user, "EDIT_CATEGORY", "ServiceCategory", cat.id, "", cat.name, request)
                messages.success(request, f"Category '{cat.name}' updated.")
            return redirect("NewService")
        if form.is_valid():
            cat = form.save()
            log_admin_action(request.user, "CREATE_CATEGORY", "ServiceCategory", cat.id, "", cat.name, request)
            messages.success(request, f"Category '{cat.name}' created.")
            return redirect("NewService")

    categories = ServiceCategory.objects.filter(is_deleted=False).annotate(service_count=Count("services"))
    return render(request, "home/NewService.html", {"form": form, "categories": categories})


@admin_required
def admin_remove_category(request):
    cid = request.GET.get("id")
    if cid:
        cat = get_object_or_404(ServiceCategory, pk=cid)
        if Booking.objects.filter(service__category=cat).exists():
            cat.is_active = False
            cat.is_deleted = True
            cat.save(update_fields=["is_active", "is_deleted", "updated_at"])
            messages.info(request, f"Category '{cat.name}' deactivated safely (existing bookings preserved).")
        else:
            cat.is_deleted = True
            cat.is_active = False
            cat.save(update_fields=["is_active", "is_deleted", "updated_at"])
            messages.success(request, f"Category '{cat.name}' removed.")
        log_admin_action(request.user, "REMOVE_CATEGORY", "ServiceCategory", cat.id, "active", "deleted", request)
    return redirect("NewService")


@admin_required
def admin_services(request):
    form = ServiceForm(request.POST or None, request.FILES or None)
    if request.method == "POST":
        action = request.POST.get("action") or "create"
        if action == "toggle":
            svc = get_object_or_404(Service, pk=request.POST.get("service_id"))
            svc.is_active = not svc.is_active
            svc.save(update_fields=["is_active", "updated_at"])
            log_admin_action(request.user, "TOGGLE_SERVICE", "Service", svc.id, not svc.is_active, svc.is_active, request)
            messages.success(request, f"Service '{svc.name}' updated.")
            return redirect("admin_services")
        if action == "update_price":
            svc = get_object_or_404(Service, pk=request.POST.get("service_id"))
            prev = svc.starting_price
            svc.starting_price = Decimal(request.POST.get("starting_price"))
            svc.save(update_fields=["starting_price", "updated_at"])
            log_admin_action(request.user, "UPDATE_SERVICE_PRICE", "Service", svc.id, prev, svc.starting_price, request)
            messages.success(request, f"Updated price for '{svc.name}'.")
            return redirect("admin_services")
        if form.is_valid():
            svc = form.save()
            log_admin_action(request.user, "CREATE_SERVICE", "Service", svc.id, "", svc.name, request)
            messages.success(request, f"Service '{svc.name}' added.")
            return redirect("admin_services")

    services = Service.objects.filter(is_deleted=False).select_related("category")
    return render(request, "home/admin_services.html", {"form": form, "services": services})


@admin_required
def admin_bookings(request):
    status_filter = request.GET.get("status") or ""
    category_filter = request.GET.get("category") or ""
    date_filter = request.GET.get("date") or ""
    q = (request.GET.get("q") or "").strip()

    qs = Booking.objects.select_related("customer", "provider__user", "service__category").order_by("-created_at")
    if status_filter:
        qs = qs.filter(status=status_filter)
    if category_filter:
        qs = qs.filter(service__category_id=category_filter)
    if date_filter:
        qs = qs.filter(preferred_date=date_filter)
    if q:
        qs = qs.filter(
            Q(reference_number__icontains=q)
            | Q(customer__full_name__icontains=q)
            | Q(provider__user__full_name__icontains=q)
        )

    if request.method == "POST":
        ref = request.POST.get("reference")
        new_status = request.POST.get("status")
        note = (request.POST.get("note") or "Updated by Admin").strip()
        booking = get_object_or_404(Booking, reference_number=ref)
        prev = booking.status
        try:
            transition_booking_status(booking, new_status, request.user, note=note)
            log_admin_action(request.user, "ADMIN_BOOKING_STATUS", "Booking", booking.reference_number, prev, booking.status, request)
            messages.success(request, f"Booking {booking.reference_number} updated to {booking.status}.")
        except ValidationError as exc:
            messages.error(request, "; ".join(exc.messages))
        return redirect("ABookingInfo")

    paginator = Paginator(qs, 15)
    return render(
        request,
        "home/ABookingInfo.html",
        {
            "page_obj": paginator.get_page(request.GET.get("page")),
            "statuses": Booking.Status.choices,
            "categories": ServiceCategory.objects.filter(is_deleted=False),
            "filters": {"status": status_filter, "category": category_filter, "date": date_filter, "q": q},
        },
    )


@admin_required
def admin_payments(request):
    payments = Payment.objects.select_related("booking__customer", "booking__provider__user", "booking__service").order_by("-created_at")
    paginator = Paginator(payments, 20)
    return render(request, "home/admin_payments.html", {"page_obj": paginator.get_page(request.GET.get("page"))})


@admin_required
def admin_refunds(request):
    if request.method == "POST":
        refund = get_object_or_404(Refund, pk=request.POST.get("refund_id"))
        approve = request.POST.get("decision") == "approve"
        prev = refund.status
        try:
            process_refund(refund, request.user, approve=approve)
            log_admin_action(request.user, "PROCESS_REFUND", "Refund", refund.refund_reference, prev, refund.status, request)
            messages.success(request, f"Refund {refund.refund_reference} marked {refund.status}.")
        except ValidationError as exc:
            messages.error(request, "; ".join(exc.messages))
        return redirect("admin_refunds")

    refunds = Refund.objects.select_related("booking__customer", "payment").order_by("-created_at")
    return render(request, "home/admin_refunds.html", {"refunds": refunds})


@admin_required
def admin_payouts(request):
    if request.method == "POST":
        prov = get_object_or_404(ProviderProfile, pk=request.POST.get("provider_id"))
        try:
            p_start = datetime.strptime(request.POST.get("period_start"), "%Y-%m-%d").date()
            p_end = datetime.strptime(request.POST.get("period_end"), "%Y-%m-%d").date()
            payout = create_provider_payout(prov, p_start, p_end, notes=request.POST.get("notes") or "")
            log_admin_action(request.user, "CREATE_PAYOUT", "ProviderPayout", payout.payout_reference, "", payout.net_amount, request)
            messages.success(request, f"Payout {payout.payout_reference} created for ₹{payout.net_amount}.")
        except (ValueError, ValidationError) as exc:
            msg = "; ".join(exc.messages) if hasattr(exc, "messages") else str(exc)
            messages.error(request, msg)
        return redirect("admin_payouts")

    payouts = ProviderPayout.objects.select_related("provider__user").order_by("-created_at")
    providers = ProviderProfile.objects.filter(verification_status=ProviderProfile.VerificationStatus.APPROVED).select_related("user")
    provider_balances = []
    for p in providers:
        completed_net = (
            Booking.objects.filter(provider=p, status=Booking.Status.COMPLETED, payments__status=Payment.Status.SUCCESS)
            .distinct()
            .aggregate(total=Sum("provider_net_amount"))["total"]
            or Decimal("0.00")
        )
        settled = (
            ProviderPayout.objects.filter(provider=p, status=ProviderPayout.Status.COMPLETED)
            .aggregate(total=Sum("net_amount"))["total"]
            or Decimal("0.00")
        )
        dates = list(
            Booking.objects.filter(provider=p, status=Booking.Status.COMPLETED, payments__status=Payment.Status.SUCCESS)
            .values_list("preferred_date", flat=True)
            .order_by("preferred_date")
        )
        pending_amt = max(completed_net - settled, Decimal("0.00")).quantize(Decimal("0.01"))
        if pending_amt > 0:
            provider_balances.append({
                "provider": p,
                "pending_amount": pending_amt,
                "first_date": dates[0].isoformat() if dates else "",
                "last_date": dates[-1].isoformat() if dates else "",
                "first_date_obj": dates[0] if dates else None,
                "last_date_obj": dates[-1] if dates else None,
            })
    return render(
        request,
        "home/admin_payouts.html",
        {"payouts": payouts, "providers": providers, "provider_balances": provider_balances},
    )


@admin_required
def admin_reviews(request):
    if request.method == "POST":
        review = get_object_or_404(Review, pk=request.POST.get("review_id"))
        prev = review.is_hidden
        review.is_hidden = not review.is_hidden
        review.moderation_note = (request.POST.get("moderation_note") or "").strip()
        review.moderated_by = request.user
        review.save()
        review.provider.recalculate_rating()
        log_admin_action(request.user, "MODERATE_REVIEW", "Review", review.id, prev, review.is_hidden, request)
        messages.success(request, f"Review #{review.id} {'hidden' if review.is_hidden else 'visible'}.")
        return redirect("AReviewInfo")

    reviews = Review.objects.select_related("customer", "provider__user", "service").order_by("-created_at")
    return render(request, "home/AReviewInfo.html", {"reviews": reviews})


@admin_required
def admin_complaints(request):
    if request.method == "POST":
        if request.POST.get("complaint_id"):
            cmp = get_object_or_404(Complaint, pk=request.POST.get("complaint_id"))
            prev = cmp.status
            cmp.status = request.POST.get("status") or Complaint.Status.RESOLVED
            cmp.admin_response = (request.POST.get("admin_response") or "").strip()
            cmp.resolved_by = request.user
            cmp.resolved_at = timezone.now()
            cmp.save()
            log_admin_action(request.user, "RESOLVE_COMPLAINT", "Complaint", cmp.complaint_reference, prev, cmp.status, request)
            notify_user(cmp.customer, "Complaint Update", f"Complaint {cmp.complaint_reference} is now {cmp.status}.", "COMPLAINT", "/customer/complaints/")
            messages.success(request, f"Complaint {cmp.complaint_reference} updated.")
        elif request.POST.get("ticket_id"):
            tkt = get_object_or_404(SupportTicket, pk=request.POST.get("ticket_id"))
            prev = tkt.status
            tkt.status = request.POST.get("status") or SupportTicket.Status.RESOLVED
            tkt.admin_reply = (request.POST.get("admin_reply") or "").strip()
            tkt.replied_by = request.user
            tkt.save()
            log_admin_action(request.user, "REPLY_TICKET", "SupportTicket", tkt.ticket_reference, prev, tkt.status, request)
            messages.success(request, f"Ticket {tkt.ticket_reference} updated.")
        return redirect("admin_complaints")

    complaints = Complaint.objects.select_related("customer", "booking").order_by("-created_at")
    tickets = SupportTicket.objects.select_related("user").order_by("-created_at")
    return render(request, "home/admin_complaints.html", {"complaints": complaints, "tickets": tickets})


@admin_required
def admin_coupons(request):
    form = CouponForm(request.POST or None)
    if request.method == "POST":
        if request.POST.get("toggle_id"):
            cpn = get_object_or_404(Coupon, pk=request.POST.get("toggle_id"))
            cpn.is_active = not cpn.is_active
            cpn.save(update_fields=["is_active", "updated_at"])
            log_admin_action(request.user, "TOGGLE_COUPON", "Coupon", cpn.code, not cpn.is_active, cpn.is_active, request)
            messages.success(request, f"Coupon {cpn.code} updated.")
            return redirect("admin_coupons")
        if form.is_valid():
            cpn = form.save()
            log_admin_action(request.user, "CREATE_COUPON", "Coupon", cpn.code, "", cpn.discount_value, request)
            messages.success(request, f"Coupon {cpn.code} created.")
            return redirect("admin_coupons")

    coupons = Coupon.objects.order_by("-created_at")
    return render(request, "home/admin_coupons.html", {"form": form, "coupons": coupons})


@admin_required
def admin_reports(request):
    report_type = request.GET.get("type") or "daily_bookings"
    if request.GET.get("export") == "csv":
        return export_report_csv(report_type)
    title, headers, rows = build_report_data(report_type)
    return render(
        request,
        "home/admin_reports.html",
        {"report_type": report_type, "title": title, "headers": headers, "rows": rows},
    )


@admin_required
def admin_audit_logs(request):
    logs = AdminAuditLog.objects.select_related("admin_user").order_by("-created_at")
    paginator = Paginator(logs, 30)
    return render(request, "home/admin_audit_logs.html", {"page_obj": paginator.get_page(request.GET.get("page"))})


@admin_required
def admin_settings_view(request):
    settings_obj = PlatformSettings.get_solo()
    form = PlatformSettingsForm(request.POST or None, instance=settings_obj)
    if request.method == "POST" and form.is_valid():
        form.save()
        log_admin_action(request.user, "UPDATE_PLATFORM_SETTINGS", "PlatformSettings", settings_obj.id, "", "Updated settings", request)
        messages.success(request, "Platform settings updated.")
        return redirect("admin_settings")
    return render(request, "home/admin_settings.html", {"form": form})
