"""Service Provider portal views: dashboard, KYC, availability, booking execution, earnings."""

import uuid
from decimal import Decimal
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db.models import Count, Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from ..decorators import provider_required
from ..forms import (
    ProviderAvailabilityForm,
    ProviderDocumentForm,
    ProviderProfileForm,
    ProviderServiceAreaForm,
    ProviderTimeSlotForm,
    SupportTicketForm,
)
from ..models import (
    Booking,
    BookingAttachment,
    Notification,
    Payment,
    ProviderAvailability,
    ProviderDocument,
    ProviderPayout,
    ProviderProfile,
    ProviderService,
    ProviderServiceArea,
    ProviderTimeSlot,
    Review,
    Service,
    SupportTicket,
)
from ..services.booking_service import transition_booking_status
from ..services.location_service import get_district_coords, normalize_district
from ..services.payment_service import record_payment


def _get_provider_profile(user) -> ProviderProfile:
    profile, _ = ProviderProfile.objects.get_or_create(user=user)
    return profile


@provider_required
def provider_dashboard(request):
    """Provider overview: today's schedule, earnings, rating, booking stats, notifications."""
    provider = _get_provider_profile(request.user)
    today = timezone.localdate()
    bookings_qs = Booking.objects.filter(provider=provider).select_related("customer", "service")
    stats = bookings_qs.aggregate(
        total=Count("id"),
        pending=Count("id", filter=Q(status=Booking.Status.PENDING)),
        accepted=Count("id", filter=Q(status__in=[Booking.Status.ACCEPTED, Booking.Status.CONFIRMED, Booking.Status.PROVIDER_ASSIGNED, Booking.Status.ON_THE_WAY, Booking.Status.ARRIVED, Booking.Status.IN_PROGRESS])),
        completed=Count("id", filter=Q(status=Booking.Status.COMPLETED)),
        cancelled=Count("id", filter=Q(status__in=[Booking.Status.CANCELLED, Booking.Status.REJECTED])),
    )
    month_earnings = (
        bookings_qs.filter(
            status=Booking.Status.COMPLETED,
            preferred_date__year=today.year,
            preferred_date__month=today.month,
        ).aggregate(total=Sum("provider_net_amount"))["total"]
        or Decimal("0.00")
    )
    total_payouts = (
        ProviderPayout.objects.filter(provider=provider, status=ProviderPayout.Status.COMPLETED).aggregate(
            total=Sum("net_amount")
        )["total"]
        or Decimal("0.00")
    )
    total_net = bookings_qs.filter(status=Booking.Status.COMPLETED).aggregate(total=Sum("provider_net_amount"))["total"] or Decimal("0.00")
    pending_payouts = max(total_net - total_payouts, Decimal("0.00"))
    today_schedule = bookings_qs.filter(preferred_date=today).order_by("time_slot_start")
    notifications = Notification.objects.filter(user=request.user)[:5]

    return render(
        request,
        "home/ServicerHome.html",
        {
            "provider": provider,
            "stats": stats,
            "today_schedule": today_schedule,
            "month_earnings": month_earnings,
            "pending_payouts": pending_payouts,
            "notifications": notifications,
        },
    )


@provider_required
def provider_profile(request):
    provider = _get_provider_profile(request.user)
    form = ProviderProfileForm(request.POST or None, request.FILES or None, instance=provider, user=request.user)
    if request.method == "POST" and form.is_valid():
        prof = form.save(commit=False)
        prof.district = normalize_district(prof.district)
        coords = get_district_coords(prof.district)
        if coords:
            prof.latitude = Decimal(str(coords[0]))
            prof.longitude = Decimal(str(coords[1]))
        prof.save()
        user = request.user
        user.full_name = form.cleaned_data["full_name"]
        user.email = form.cleaned_data["email"]
        user.mobile = form.cleaned_data["mobile"]
        if form.cleaned_data.get("profile_image"):
            user.profile_image = form.cleaned_data["profile_image"]
        user.save()
        messages.success(request, "Provider profile updated.")
        return redirect("provider_profile")

    return render(request, "home/SUpdate.html", {"provider": provider, "form": form})


@provider_required
def provider_kyc(request):
    provider = _get_provider_profile(request.user)
    form = ProviderDocumentForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        doc = form.save(commit=False)
        doc.provider = provider
        doc.status = ProviderDocument.DocStatus.PENDING
        doc.save()
        if provider.verification_status in {
            ProviderProfile.VerificationStatus.NOT_SUBMITTED,
            ProviderProfile.VerificationStatus.REJECTED,
            ProviderProfile.VerificationStatus.RESUBMISSION_REQUIRED,
        }:
            provider.verification_status = ProviderProfile.VerificationStatus.PENDING
            provider.save(update_fields=["verification_status", "updated_at"])
        messages.success(request, "KYC document uploaded securely for Admin verification.")
        return redirect("provider_kyc")

    documents = provider.documents.order_by("-created_at")
    return render(request, "home/provider_kyc.html", {"provider": provider, "form": form, "documents": documents})


@provider_required
def provider_services(request):
    provider = _get_provider_profile(request.user)
    if request.method == "POST":
        service_id = request.POST.get("service_id")
        price_str = request.POST.get("custom_price")
        action = request.POST.get("action")
        if action == "toggle":
            ps = get_object_or_404(ProviderService, pk=request.POST.get("ps_id"), provider=provider)
            ps.is_active = not ps.is_active
            ps.save(update_fields=["is_active", "updated_at"])
            messages.success(request, "Service offering status updated.")
        elif service_id and price_str:
            svc = get_object_or_404(Service, pk=service_id, is_active=True)
            try:
                price = Decimal(price_str)
                if price <= 0:
                    raise ValueError
            except Exception:
                messages.error(request, "Enter a valid positive price.")
                return redirect("provider_services")
            ProviderService.objects.update_or_create(
                provider=provider,
                service=svc,
                defaults={"custom_price": price, "is_active": True},
            )
            messages.success(request, f"Service '{svc.name}' price saved at ₹{price}.")
        return redirect("provider_services")

    offerings = ProviderService.objects.filter(provider=provider).select_related("service__category")
    all_services = Service.objects.filter(is_active=True, is_deleted=False).select_related("category")
    return render(
        request,
        "home/provider_services.html",
        {"provider": provider, "offerings": offerings, "all_services": all_services},
    )


@provider_required
def provider_areas(request):
    provider = _get_provider_profile(request.user)
    form = ProviderServiceAreaForm(request.POST or None)
    if request.method == "POST":
        if request.POST.get("delete_id"):
            ProviderServiceArea.objects.filter(pk=request.POST.get("delete_id"), provider=provider).delete()
            messages.info(request, "Service area removed.")
            return redirect("provider_areas")
        if form.is_valid():
            area_obj = form.save(commit=False)
            area_obj.provider = provider
            area_obj.district = normalize_district(area_obj.district)
            coords = get_district_coords(area_obj.district)
            if coords:
                area_obj.latitude = Decimal(str(coords[0]))
                area_obj.longitude = Decimal(str(coords[1]))
            area_obj.save()
            messages.success(request, "Service area added.")
            return redirect("provider_areas")

    areas = provider.service_areas.order_by("-created_at")
    return render(request, "home/provider_areas.html", {"provider": provider, "form": form, "areas": areas})


@provider_required
def provider_availability(request):
    provider = _get_provider_profile(request.user)
    avail_form = ProviderAvailabilityForm(request.POST or None)
    slot_form = ProviderTimeSlotForm(request.POST or None)

    if request.method == "POST":
        action = request.POST.get("action")
        if action == "toggle_online":
            provider.is_available = not provider.is_available
            provider.save(update_fields=["is_available", "updated_at"])
            messages.success(request, f"Availability set to {'Available' if provider.is_available else 'Unavailable'}.")
        elif action == "save_weekly" and avail_form.is_valid():
            cd = avail_form.cleaned_data
            ProviderAvailability.objects.update_or_create(
                provider=provider,
                day_of_week=cd["day_of_week"],
                defaults={
                    "is_working": cd["is_working"],
                    "start_time": cd["start_time"],
                    "end_time": cd["end_time"],
                    "break_start": cd.get("break_start"),
                    "break_end": cd.get("break_end"),
                    "max_bookings_per_slot": cd["max_bookings_per_slot"],
                },
            )
            messages.success(request, "Weekly availability schedule saved.")
        elif action == "save_slot" and slot_form.is_valid():
            cd = slot_form.cleaned_data
            ProviderTimeSlot.objects.update_or_create(
                provider=provider,
                date=cd["date"],
                start_time=cd["start_time"],
                defaults={
                    "end_time": cd["end_time"],
                    "is_holiday": cd["is_holiday"],
                    "is_available": cd["is_available"],
                    "capacity": cd["capacity"],
                    "note": cd.get("note", ""),
                },
            )
            messages.success(request, "Date-specific availability saved.")
        return redirect("provider_availability")

    weekly = provider.weekly_availability.all()
    slots = provider.time_slots.order_by("date", "start_time")[:30]
    return render(
        request,
        "home/provider_availability.html",
        {"provider": provider, "avail_form": avail_form, "slot_form": slot_form, "weekly": weekly, "slots": slots},
    )


@provider_required
def provider_bookings(request):
    provider = _get_provider_profile(request.user)
    pending_bookings = Booking.objects.filter(
        provider=provider, status=Booking.Status.PENDING
    ).select_related("customer", "service")
    other_bookings = Booking.objects.filter(provider=provider).exclude(
        status=Booking.Status.PENDING
    ).select_related("customer", "service")
    return render(
        request,
        "home/SBookInfo.html",
        {"provider": provider, "pending_bookings": pending_bookings, "other_bookings": other_bookings},
    )


@provider_required
def provider_booking_detail(request, reference):
    provider = _get_provider_profile(request.user)
    booking = get_object_or_404(
        Booking.objects.select_related("customer", "service").prefetch_related("status_history", "attachments", "payments"),
        reference_number=reference,
        provider=provider,
    )
    is_paid = booking.payments.filter(status=Payment.Status.SUCCESS).exists()
    return render(request, "home/provider_booking_detail.html", {"booking": booking, "is_paid": is_paid})


@provider_required
def provider_booking_action(request, reference=None):
    provider = _get_provider_profile(request.user)
    ref = reference or request.POST.get("reference") or request.GET.get("ref")
    booking = get_object_or_404(Booking, reference_number=ref, provider=provider)

    if request.method == "POST":
        new_status = request.POST.get("status")
        note = (request.POST.get("note") or "").strip()
        action_type = request.POST.get("action_type")

        if action_type == "upload_photo":
            photo = request.FILES.get("photo")
            ptype = request.POST.get("attachment_type") or BookingAttachment.AttachmentType.BEFORE_SERVICE
            if photo:
                att = BookingAttachment(booking=booking, uploaded_by=request.user, attachment_type=ptype, file=photo, caption=note)
                att.full_clean()
                att.save()
                messages.success(request, "Service photo uploaded.")
            return redirect("provider_booking_detail", reference=booking.reference_number)

        if action_type == "collect_cash":
            try:
                record_payment(booking, Booking.PaymentMethod.CASH, request.user)
                messages.success(request, "Cash payment collected and recorded.")
            except ValidationError as exc:
                messages.error(request, "; ".join(exc.messages))
            return redirect("provider_booking_detail", reference=booking.reference_number)

        if note and new_status in {Booking.Status.IN_PROGRESS, Booking.Status.COMPLETED}:
            booking.service_notes = note
            booking.save(update_fields=["service_notes", "updated_at"])

        final_override = None
        if new_status == Booking.Status.COMPLETED and request.POST.get("final_amount"):
            try:
                final_override = Decimal(request.POST.get("final_amount"))
            except Exception:
                final_override = None

        try:
            transition_booking_status(booking, new_status, request.user, note=note, final_amount_override=final_override)
            messages.success(request, f"Booking {booking.reference_number} updated to {booking.get_status_display()}.")
        except ValidationError as exc:
            messages.error(request, "; ".join(exc.messages))

    return redirect("provider_booking_detail", reference=booking.reference_number)


@provider_required
def provider_earnings(request):
    provider = _get_provider_profile(request.user)
    today = timezone.localdate()
    week_start = today - timezone.timedelta(days=today.weekday())
    completed = Booking.objects.filter(provider=provider, status=Booking.Status.COMPLETED).select_related("customer", "service")
    daily = completed.filter(preferred_date=today).aggregate(total=Sum("provider_net_amount"))["total"] or Decimal("0.00")
    weekly = completed.filter(preferred_date__gte=week_start).aggregate(total=Sum("provider_net_amount"))["total"] or Decimal("0.00")
    monthly = completed.filter(preferred_date__year=today.year, preferred_date__month=today.month).aggregate(total=Sum("provider_net_amount"))["total"] or Decimal("0.00")
    totals = completed.aggregate(
        gross=Sum("estimated_amount"),
        commission=Sum("platform_commission_amount"),
        net=Sum("provider_net_amount"),
    )
    payouts = ProviderPayout.objects.filter(provider=provider).order_by("-created_at")
    paid_out = payouts.filter(status=ProviderPayout.Status.COMPLETED).aggregate(total=Sum("net_amount"))["total"] or Decimal("0.00")
    pending_payout = max((totals["net"] or Decimal("0.00")) - paid_out, Decimal("0.00"))

    return render(
        request,
        "home/SPaymentInfo.html",
        {
            "provider": provider,
            "completed_bookings": completed,
            "daily": daily,
            "weekly": weekly,
            "monthly": monthly,
            "gross": totals["gross"] or Decimal("0.00"),
            "commission": totals["commission"] or Decimal("0.00"),
            "net": totals["net"] or Decimal("0.00"),
            "paid_out": paid_out,
            "pending_payout": pending_payout,
            "payouts": payouts,
        },
    )


@provider_required
def provider_reviews(request):
    provider = _get_provider_profile(request.user)
    reviews = Review.objects.filter(provider=provider, is_hidden=False).select_related("customer", "service")
    breakdown = {i: reviews.filter(rating=i).count() for i in range(5, 0, -1)}
    return render(
        request,
        "home/SReviewInfo.html",
        {"provider": provider, "reviews": reviews, "breakdown": breakdown},
    )


@provider_required
def provider_notifications(request):
    if request.method == "POST":
        Notification.objects.filter(user=request.user, is_read=False).update(is_read=True)
        return redirect("provider_notifications")
    notifications = Notification.objects.filter(user=request.user)[:50]
    return render(request, "home/notifications.html", {"notifications": notifications, "portal": "provider"})


@provider_required
def provider_support(request):
    form = SupportTicketForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        ticket = form.save(commit=False)
        ticket.user = request.user
        ticket.ticket_reference = f"TKT-{uuid.uuid4().hex[:8].upper()}"
        ticket.save()
        messages.success(request, f"Support ticket {ticket.ticket_reference} submitted.")
        return redirect("provider_support")
    tickets = SupportTicket.objects.filter(user=request.user).order_by("-created_at")
    return render(request, "home/support.html", {"form": form, "tickets": tickets, "portal": "provider"})
