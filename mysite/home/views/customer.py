"""Customer portal views: dashboard, profile, addresses, bookings, payments, reviews, complaints."""

import uuid
from datetime import datetime, timedelta
from decimal import Decimal
from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.forms import PasswordChangeForm
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from ..decorators import customer_required
from ..forms import ComplaintForm, CustomerAddressForm, CustomerProfileForm, ReviewForm, SupportTicketForm
from ..models import (
    Booking,
    BookingAttachment,
    Complaint,
    Conversation,
    CustomerAddress,
    CustomerProfile,
    Favourite,
    Notification,
    Payment,
    ProviderProfile,
    ProviderService,
    Review,
    Service,
    SupportTicket,
)
from ..services.audit_service import notify_user
from ..services.booking_service import (
    compute_booking_pricing,
    create_booking,
    reschedule_booking,
    transition_booking_status,
)
from ..services.location_service import DISTRICT_CHOICES, get_district_coords, normalize_district
from ..services.payment_service import PaymentGatewayAdapter, record_payment


def _get_customer_profile(user) -> CustomerProfile:
    profile, _ = CustomerProfile.objects.get_or_create(user=user)
    return profile


@customer_required
def customer_dashboard(request):
    """Customer overview with real booking counts, recent bookings, favourites, and recommendations."""
    profile = _get_customer_profile(request.user)
    bookings_qs = Booking.objects.filter(customer=request.user).select_related("service", "provider__user")
    stats = bookings_qs.aggregate(
        total=Count("id"),
        pending=Count("id", filter=Q(status__in=[Booking.Status.PENDING, Booking.Status.ACCEPTED, Booking.Status.CONFIRMED])),
        completed=Count("id", filter=Q(status=Booking.Status.COMPLETED)),
        cancelled=Count("id", filter=Q(status__in=[Booking.Status.CANCELLED, Booking.Status.REJECTED, Booking.Status.REFUND_PENDING, Booking.Status.REFUNDED])),
    )
    favourites = Favourite.objects.filter(customer=request.user).select_related("provider__user")[:4]
    notifications = Notification.objects.filter(user=request.user)[:5]
    recommended_services = Service.objects.filter(is_active=True, is_deleted=False).select_related("category")[:4]
    return render(
        request,
        "home/UserHome.html",
        {
            "profile": profile,
            "stats": stats,
            "recent_bookings": bookings_qs[:5],
            "favourites": favourites,
            "notifications": notifications,
            "recommended_services": recommended_services,
        },
    )


@customer_required
def customer_profile(request):
    """Edit profile, upload avatar, and change password."""
    profile = _get_customer_profile(request.user)
    form = CustomerProfileForm(request.POST or None, request.FILES or None, instance=request.user)
    pwd_form = PasswordChangeForm(request.user, request.POST or None)

    if request.method == "POST":
        action = request.POST.get("action")
        if action == "update_profile" and form.is_valid():
            form.save()
            messages.success(request, "Profile updated successfully.")
            return redirect("customer_profile")
        if action == "change_password" and pwd_form.is_valid():
            user = pwd_form.save()
            update_session_auth_hash(request, user)
            messages.success(request, "Password changed successfully.")
            return redirect("customer_profile")

    return render(
        request,
        "home/customer_profile.html",
        {"profile": profile, "form": form, "pwd_form": pwd_form},
    )


@customer_required
def customer_addresses(request):
    """Manage multiple saved customer addresses."""
    profile = _get_customer_profile(request.user)
    form = CustomerAddressForm(request.POST or None)

    if request.method == "POST" and form.is_valid():
        addr = form.save(commit=False)
        addr.customer = profile
        addr.district = normalize_district(addr.district)
        if not addr.latitude or not addr.longitude:
            coords = get_district_coords(addr.district)
            if coords:
                addr.latitude = Decimal(str(coords[0]))
                addr.longitude = Decimal(str(coords[1]))
        if addr.is_default:
            CustomerAddress.objects.filter(customer=profile).update(is_default=False)
        addr.save()
        messages.success(request, "Address saved successfully.")
        return redirect("customer_addresses")

    addresses = CustomerAddress.objects.filter(customer=profile, is_deleted=False).order_by("-is_default", "-created_at")
    return render(request, "home/customer_addresses.html", {"form": form, "addresses": addresses})


@customer_required
def customer_address_action(request, address_id):
    """Set default or safely soft-delete an address."""
    profile = _get_customer_profile(request.user)
    addr = get_object_or_404(CustomerAddress, pk=address_id, customer=profile, is_deleted=False)
    action = request.POST.get("action") or request.GET.get("action")
    if action == "default":
        CustomerAddress.objects.filter(customer=profile).update(is_default=False)
        addr.is_default = True
        addr.save(update_fields=["is_default", "updated_at"])
        messages.success(request, "Default address updated.")
    elif action == "delete":
        in_use = Booking.objects.filter(address=addr, status__in=Booking.ACTIVE_SLOT_STATUSES).exists()
        if in_use:
            messages.error(request, "Cannot delete an address used by an active booking.")
        else:
            addr.is_deleted = True
            addr.save(update_fields=["is_deleted", "updated_at"])
            messages.success(request, "Address removed.")
    return redirect("customer_addresses")


@customer_required
def favourites_list(request):
    favourites = (
        Favourite.objects.filter(customer=request.user)
        .select_related("provider", "provider__user")
        .order_by("-created_at")
    )
    return render(request, "home/favourites.html", {"favourites": favourites})


@customer_required
def toggle_favourite(request, provider_id):
    provider = get_object_or_404(ProviderProfile, pk=provider_id, is_deleted=False)
    fav, created = Favourite.objects.get_or_create(customer=request.user, provider=provider)
    if not created:
        fav.delete()
        messages.info(request, f"Removed {provider.user.full_name} from favourites.")
    else:
        messages.success(request, f"Added {provider.user.full_name} to favourites.")
    return redirect(request.META.get("HTTP_REFERER") or "favourites_list")


@customer_required
def booking_create(request):
    """Create a booking with slot validation, server-side pricing, coupon, and optional photos."""
    profile = _get_customer_profile(request.user)
    pid = request.GET.get("pid") or request.POST.get("provider_id")
    sid = request.GET.get("sid") or request.POST.get("service_id")

    provider = get_object_or_404(
        ProviderProfile.objects.select_related("user"),
        pk=pid,
        verification_status=ProviderProfile.VerificationStatus.APPROVED,
        is_deleted=False,
    )
    offered = ProviderService.objects.filter(provider=provider, is_active=True).select_related("service__category")
    selected_service = None
    if sid:
        selected_service = Service.objects.filter(pk=sid, is_active=True).first()
    if not selected_service and offered.exists():
        selected_service = offered.first().service
    if not selected_service:
        selected_service = Service.objects.filter(is_active=True).first()

    addresses = CustomerAddress.objects.filter(customer=profile, is_deleted=False)

    if request.method == "POST":
        service_id = request.POST.get("service_id") or (selected_service.id if selected_service else None)
        service = get_object_or_404(Service, pk=service_id, is_active=True)
        address_id = request.POST.get("address_id")
        addr_obj = CustomerAddress.objects.filter(pk=address_id, customer=profile, is_deleted=False).first() if address_id else None

        manual_data = None
        if not addr_obj:
            manual_data = {
                "address_line": (request.POST.get("address_line") or "").strip(),
                "district": normalize_district(request.POST.get("district") or ""),
                "town": (request.POST.get("town") or "").strip(),
                "village": (request.POST.get("village") or "").strip(),
                "area": (request.POST.get("area") or "").strip(),
                "pincode": (request.POST.get("pincode") or "").strip(),
                "latitude": request.POST.get("latitude") or None,
                "longitude": request.POST.get("longitude") or None,
            }
            if not manual_data["address_line"] or not manual_data["district"]:
                messages.error(request, "Please select a saved address or enter a valid service address and district.")
                return redirect(f"/Book/?pid={provider.id}&sid={service.id}")

        try:
            pref_date = datetime.strptime(request.POST.get("preferred_date") or "", "%Y-%m-%d").date()
            start_t = datetime.strptime(request.POST.get("time_slot_start") or "10:00", "%H:%M").time()
            end_dt = datetime.combine(pref_date, start_t) + timedelta(minutes=service.estimated_duration_minutes)
            end_t = end_dt.time()
        except ValueError:
            messages.error(request, "Invalid date or time slot selected.")
            return redirect(f"/Book/?pid={provider.id}&sid={service.id}")

        problem = (request.POST.get("problem_description") or "").strip()
        if not problem:
            messages.error(request, "Please describe the service issue.")
            return redirect(f"/Book/?pid={provider.id}&sid={service.id}")

        try:
            booking = create_booking(
                customer=request.user,
                provider=provider,
                service=service,
                preferred_date=pref_date,
                time_slot_start=start_t,
                time_slot_end=end_t,
                problem_description=problem,
                address=addr_obj,
                manual_address_data=manual_data,
                additional_instructions=(request.POST.get("additional_instructions") or "").strip(),
                coupon_code=(request.POST.get("coupon_code") or "").strip(),
                payment_method=request.POST.get("payment_method") or Booking.PaymentMethod.CASH,
                submission_token=request.POST.get("submission_token") or "",
            )
            photo = request.FILES.get("issue_photo")
            if photo:
                att = BookingAttachment(
                    booking=booking,
                    uploaded_by=request.user,
                    attachment_type=BookingAttachment.AttachmentType.CUSTOMER_ISSUE,
                    file=photo,
                    caption="Customer uploaded issue photo",
                )
                att.full_clean()
                att.save()

            messages.success(request, f"Booking {booking.reference_number} confirmed!")
            return redirect("booking_detail", reference=booking.reference_number)
        except ValidationError as exc:
            for msg in getattr(exc, "messages", [str(exc)]):
                messages.error(request, msg)

    pricing_preview = compute_booking_pricing(provider, selected_service, request.user) if selected_service else {}
    return render(
        request,
        "home/Book.html",
        {
            "provider": provider,
            "offered_services": offered,
            "selected_service": selected_service,
            "addresses": addresses,
            "districts": DISTRICT_CHOICES,
            "pricing": pricing_preview,
            "today": timezone.localdate().isoformat(),
            "submission_token": uuid.uuid4().hex,
        },
    )


@customer_required
def booking_list(request):
    status_filter = request.GET.get("status") or ""
    qs = (
        Booking.objects.filter(customer=request.user)
        .select_related("service", "provider__user")
        .order_by("-created_at")
    )
    if status_filter:
        qs = qs.filter(status=status_filter)
    paginator = Paginator(qs, 10)
    page_obj = paginator.get_page(request.GET.get("page"))
    return render(
        request,
        "home/UserBookInfo.html",
        {"page_obj": page_obj, "status_filter": status_filter, "statuses": Booking.Status.choices},
    )


@customer_required
def booking_detail(request, reference):
    booking = get_object_or_404(
        Booking.objects.select_related("service", "provider__user", "coupon").prefetch_related(
            "status_history", "attachments", "payments", "refunds"
        ),
        reference_number=reference,
        customer=request.user,
    )
    conversation, _ = Conversation.objects.get_or_create(
        booking=booking,
        customer=request.user,
        provider=booking.provider.user,
        defaults={"subject": f"Booking {booking.reference_number}"},
    )
    can_review = booking.status == Booking.Status.COMPLETED and not Review.objects.filter(booking=booking).exists()
    is_paid = booking.payments.filter(status=Payment.Status.SUCCESS).exists()
    return render(
        request,
        "home/booking_detail.html",
        {
            "booking": booking,
            "conversation": conversation,
            "can_review": can_review,
            "is_paid": is_paid,
            "gateway_mode": PaymentGatewayAdapter.get_mode(),
        },
    )


@customer_required
def booking_cancel(request, reference):
    booking = get_object_or_404(Booking, reference_number=reference, customer=request.user)
    if request.method == "POST":
        reason = (request.POST.get("reason") or "Cancelled by customer").strip()
        try:
            transition_booking_status(booking, Booking.Status.CANCELLED, request.user, note=reason)
            messages.success(request, f"Booking {booking.reference_number} cancelled.")
        except ValidationError as exc:
            messages.error(request, "; ".join(exc.messages))
    return redirect("booking_detail", reference=reference)


@customer_required
def booking_reschedule(request, reference):
    booking = get_object_or_404(Booking, reference_number=reference, customer=request.user)
    if request.method == "POST":
        try:
            new_date = datetime.strptime(request.POST.get("preferred_date") or "", "%Y-%m-%d").date()
            new_start = datetime.strptime(request.POST.get("time_slot_start") or "", "%H:%M").time()
            new_end = (datetime.combine(new_date, new_start) + timedelta(minutes=booking.service.estimated_duration_minutes)).time()
            reschedule_booking(booking, new_date, new_start, new_end, request.user)
            messages.success(request, f"Booking rescheduled to {new_date} {new_start.strftime('%H:%M')}.")
        except (ValueError, ValidationError) as exc:
            msg = "; ".join(exc.messages) if hasattr(exc, "messages") else str(exc)
            messages.error(request, msg)
    return redirect("booking_detail", reference=reference)


@customer_required
def booking_confirm_completion(request, reference):
    booking = get_object_or_404(Booking, reference_number=reference, customer=request.user)
    if request.method == "POST" and booking.status == Booking.Status.COMPLETED:
        booking.completion_confirmed_by_customer = True
        booking.save(update_fields=["completion_confirmed_by_customer", "updated_at"])
        messages.success(request, "Thank you for confirming service completion!")
    return redirect("booking_detail", reference=reference)


@customer_required
def booking_rebook(request, reference):
    booking = get_object_or_404(Booking, reference_number=reference, customer=request.user)
    return redirect(f"/Book/?pid={booking.provider_id}&sid={booking.service_id}")


@customer_required
def booking_pay(request, reference=None):
    ref = reference or request.GET.get("ref")
    booking = get_object_or_404(Booking, reference_number=ref, customer=request.user)
    if request.method == "POST":
        method = request.POST.get("method") or Booking.PaymentMethod.ONLINE
        sig = request.POST.get("gateway_signature") or ""
        try:
            record_payment(booking, method, request.user, gateway_signature=sig)
            messages.success(request, "Payment recorded successfully!")
        except ValidationError as exc:
            messages.error(request, "; ".join(exc.messages))
    return redirect("booking_detail", reference=booking.reference_number)


@customer_required
def booking_invoice(request, reference):
    booking = get_object_or_404(
        Booking.objects.select_related("service", "provider__user", "customer", "invoice"),
        reference_number=reference,
        customer=request.user,
    )
    if request.GET.get("format") == "pdf":
        from io import BytesIO
        from reportlab.lib.pagesizes import A4
        from reportlab.pdfgen import canvas

        buf = BytesIO()
        p = canvas.Canvas(buf, pagesize=A4)
        p.setFont("Helvetica-Bold", 16)
        p.drawString(50, 790, "24X7 Local Home Service - Tax Invoice")
        p.setFont("Helvetica", 11)
        lines = [
            f"Invoice Number: {booking.invoice.invoice_number if hasattr(booking, 'invoice') else booking.reference_number}",
            f"Booking Reference: {booking.reference_number}",
            f"Customer: {booking.customer.full_name} ({booking.customer.mobile})",
            f"Provider: {booking.provider.user.full_name}",
            f"Service: {booking.service.name}",
            f"Service Date: {booking.preferred_date} ({booking.time_slot_start})",
            f"Address: {booking.service_address_snapshot}",
            f"Subtotal: INR {booking.estimated_amount}",
            f"Tax: INR {booking.tax_amount}",
            f"Total Amount: INR {booking.final_amount}",
            f"Booking Status: {booking.get_status_display()}",
        ]
        y = 750
        for line in lines:
            p.drawString(50, y, line[:95])
            y -= 22
        p.showPage()
        p.save()
        buf.seek(0)
        resp = HttpResponse(buf.getvalue(), content_type="application/pdf")
        resp["Content-Disposition"] = f'attachment; filename="invoice_{booking.reference_number}.pdf"'
        return resp

    return render(request, "home/invoice.html", {"booking": booking})


@customer_required
def review_create(request, reference=None):
    """Allow reviews ONLY for completed bookings owned by the customer, preventing duplicates."""
    ref = reference or request.GET.get("ref")
    if not ref:
        # Legacy /NewReview/?pid= fallback: find eligible completed booking for that provider
        pid = request.GET.get("pid")
        eligible = Booking.objects.filter(
            customer=request.user,
            provider_id=pid,
            status=Booking.Status.COMPLETED,
            review__isnull=True,
        ).first()
        if not eligible:
            messages.error(request, "Only customers with an unreviewed completed booking can submit a review.")
            return redirect("booking_list")
        ref = eligible.reference_number

    booking = get_object_or_404(Booking, reference_number=ref, customer=request.user)
    if booking.status != Booking.Status.COMPLETED:
        messages.error(request, "You can submit a review only after the booking is completed.")
        return redirect("booking_detail", reference=booking.reference_number)
    if Review.objects.filter(booking=booking).exists():
        messages.warning(request, "You have already submitted a review for this booking.")
        return redirect("booking_detail", reference=booking.reference_number)

    form = ReviewForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        review = form.save(commit=False)
        review.booking = booking
        review.customer = request.user
        review.provider = booking.provider
        review.service = booking.service
        review.save()
        booking.provider.recalculate_rating()
        notify_user(
            booking.provider.user,
            "New Customer Review",
            f"{request.user.full_name} rated your service {review.rating}/5.",
            notification_type="REVIEW",
            link_url="/provider/reviews/",
        )
        messages.success(request, "Thank you! Your review has been published.")
        return redirect("customer_reviews")

    return render(request, "home/NewReview.html", {"booking": booking, "form": form})


@customer_required
def customer_reviews(request):
    reviews = (
        Review.objects.filter(customer=request.user)
        .select_related("provider__user", "service", "booking")
        .order_by("-created_at")
    )
    return render(request, "home/UReviewInfo.html", {"reviews": reviews})


@customer_required
def complaints_view(request):
    form = ComplaintForm(request.POST or None, request.FILES or None, user=request.user)
    if request.method == "POST" and form.is_valid():
        complaint = form.save(commit=False)
        complaint.customer = request.user
        complaint.complaint_reference = f"CMP-{uuid.uuid4().hex[:8].upper()}"
        complaint.save()
        messages.success(request, f"Complaint {complaint.complaint_reference} submitted for review.")
        return redirect("customer_complaints")

    complaints = Complaint.objects.filter(customer=request.user).select_related("booking__service").order_by("-created_at")
    return render(request, "home/customer_complaints.html", {"form": form, "complaints": complaints})


@customer_required
def customer_notifications(request):
    if request.method == "POST":
        Notification.objects.filter(user=request.user, is_read=False).update(is_read=True)
        return redirect("customer_notifications")
    notifications = Notification.objects.filter(user=request.user)[:50]
    return render(request, "home/notifications.html", {"notifications": notifications, "portal": "customer"})


@customer_required
def customer_support(request):
    form = SupportTicketForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        ticket = form.save(commit=False)
        ticket.user = request.user
        ticket.ticket_reference = f"TKT-{uuid.uuid4().hex[:8].upper()}"
        ticket.save()
        messages.success(request, f"Support ticket {ticket.ticket_reference} created.")
        return redirect("customer_support")
    tickets = SupportTicket.objects.filter(user=request.user).order_by("-created_at")
    return render(request, "home/support.html", {"form": form, "tickets": tickets, "portal": "customer"})
