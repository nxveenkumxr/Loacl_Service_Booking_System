"""Transaction-safe booking engine, pricing, slot validation, and lifecycle management."""

from datetime import datetime, time, timedelta
from decimal import Decimal, ROUND_HALF_UP
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from ..models import (
    Booking,
    BookingStatusHistory,
    Coupon,
    CouponUsage,
    CustomerAddress,
    Invoice,
    Payment,
    PlatformSettings,
    ProviderAvailability,
    ProviderProfile,
    ProviderService,
    ProviderTimeSlot,
    Refund,
    Service,
)
from .audit_service import notify_user


ALLOWED_TRANSITIONS = {
    Booking.Status.PENDING: {Booking.Status.ACCEPTED, Booking.Status.REJECTED, Booking.Status.CONFIRMED, Booking.Status.CANCELLED},
    Booking.Status.ACCEPTED: {Booking.Status.CONFIRMED, Booking.Status.PROVIDER_ASSIGNED, Booking.Status.ARRIVED, Booking.Status.COMPLETED, Booking.Status.CANCELLED},
    Booking.Status.CONFIRMED: {Booking.Status.PROVIDER_ASSIGNED, Booking.Status.ARRIVED, Booking.Status.COMPLETED, Booking.Status.CANCELLED},
    Booking.Status.PROVIDER_ASSIGNED: {Booking.Status.ARRIVED, Booking.Status.COMPLETED, Booking.Status.CANCELLED},
    Booking.Status.ARRIVED: {Booking.Status.COMPLETED, Booking.Status.CANCELLED},
    Booking.Status.COMPLETED: set(),
    Booking.Status.REJECTED: set(),
    Booking.Status.CANCELLED: {Booking.Status.REFUND_PENDING},
    Booking.Status.REFUND_PENDING: {Booking.Status.REFUNDED},
    Booking.Status.REFUNDED: set(),
}


def generate_booking_reference() -> str:
    """Generate a unique daily booking reference such as HS202612170001."""
    today_str = timezone.localdate().strftime("%Y%m%d")
    prefix = f"HS{today_str}"
    last = (
        Booking.objects.select_for_update()
        .filter(reference_number__startswith=prefix)
        .order_by("-reference_number")
        .first()
    )
    seq = 1
    if last:
        try:
            seq = int(last.reference_number[len(prefix):]) + 1
        except ValueError:
            seq = Booking.objects.filter(reference_number__startswith=prefix).count() + 1
    return f"{prefix}{seq:04d}"


def calculate_coupon_discount(coupon_code: str, subtotal: Decimal, customer) -> tuple[Coupon | None, Decimal]:
    """Validate coupon eligibility and return (Coupon, discount_amount)."""
    code = (coupon_code or "").strip().upper()
    if not code:
        return None, Decimal("0.00")

    coupon = Coupon.objects.filter(code=code, is_active=True).first()
    if not coupon:
        raise ValidationError("Invalid or inactive coupon code.")
    if coupon.expiry_date and coupon.expiry_date < timezone.localdate():
        raise ValidationError("This coupon has expired.")
    if coupon.used_count >= coupon.usage_limit:
        raise ValidationError("This coupon has reached its maximum usage limit.")
    if subtotal < coupon.min_booking_amount:
        raise ValidationError(f"Minimum booking amount of ₹{coupon.min_booking_amount} required for this coupon.")
    user_used = CouponUsage.objects.filter(coupon=coupon, user=customer).count()
    if user_used >= coupon.per_user_limit:
        raise ValidationError("You have already reached the usage limit for this coupon.")

    if coupon.discount_type == Coupon.DiscountType.PERCENTAGE:
        discount = (subtotal * coupon.discount_value / Decimal("100.00")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if coupon.max_discount is not None:
            discount = min(discount, coupon.max_discount)
    else:
        discount = min(coupon.discount_value, subtotal)

    return coupon, discount


def compute_booking_pricing(provider: ProviderProfile, service: Service, customer, coupon_code: str = "", custom_base_amount: Decimal | None = None) -> dict:
    """Compute subtotal, discount, tax, commission, and provider net strictly on the server."""
    settings_obj = PlatformSettings.get_solo()
    if custom_base_amount is not None:
        base_price = Decimal(custom_base_amount).quantize(Decimal("0.01"))
    else:
        ps = ProviderService.objects.filter(provider=provider, service=service, is_active=True).first()
        base_price = ps.custom_price if ps else service.starting_price

    coupon, discount = calculate_coupon_discount(coupon_code, base_price, customer)
    taxable = max(base_price - discount, Decimal("0.00"))
    tax_amount = (taxable * settings_obj.tax_percent / Decimal("100.00")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    final_amount = (taxable + tax_amount).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    commission = (taxable * settings_obj.default_commission_percent / Decimal("100.00")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    provider_net = max(taxable - commission, Decimal("0.00"))

    return {
        "estimated_amount": base_price,
        "discount_amount": discount,
        "tax_amount": tax_amount,
        "final_amount": final_amount,
        "platform_commission_amount": commission,
        "provider_net_amount": provider_net,
        "coupon": coupon,
    }


def validate_provider_slot(provider: ProviderProfile, preferred_date, start_time: time, end_time: time, exclude_booking_id=None) -> None:
    """Verify provider approval, availability, holiday blocks, and non-overlapping slots."""
    if not provider.is_verified:
        raise ValidationError("This provider is not yet KYC-approved for bookings.")
    if not provider.is_available or provider.is_deleted or not provider.user.is_active:
        raise ValidationError("This provider is currently unavailable.")
    if preferred_date < timezone.localdate():
        raise ValidationError("Booking date cannot be in the past.")
    if end_time <= start_time:
        raise ValidationError("End time must be after start time.")

    # Check date-specific holiday or blocked slot
    blocked_holiday = ProviderTimeSlot.objects.filter(
        provider=provider, date=preferred_date, is_holiday=True
    ).exists()
    if blocked_holiday:
        raise ValidationError("Provider is on holiday on the selected date.")

    # Check weekly working schedule if configured
    weekday = preferred_date.weekday()
    weekly = ProviderAvailability.objects.filter(provider=provider, day_of_week=weekday).first()
    if weekly:
        if not weekly.is_working:
            raise ValidationError("Provider does not work on the selected day.")
        if start_time < weekly.start_time or end_time > weekly.end_time:
            raise ValidationError(
                f"Provider is available between {weekly.start_time.strftime('%H:%M')} and {weekly.end_time.strftime('%H:%M')}."
            )
        if weekly.break_start and weekly.break_end:
            if start_time < weekly.break_end and end_time > weekly.break_start:
                raise ValidationError("Selected slot overlaps with provider break hours.")

    capacity = weekly.max_bookings_per_slot if weekly else 1
    slot_override = ProviderTimeSlot.objects.filter(
        provider=provider, date=preferred_date, start_time=start_time
    ).first()
    if slot_override:
        if not slot_override.is_available:
            raise ValidationError("This time slot has been marked unavailable by the provider.")
        capacity = slot_override.capacity

    overlapping = Booking.objects.filter(
        provider=provider,
        preferred_date=preferred_date,
        status__in=Booking.ACTIVE_SLOT_STATUSES,
        time_slot_start__lt=end_time,
        time_slot_end__gt=start_time,
    )
    if exclude_booking_id:
        overlapping = overlapping.exclude(pk=exclude_booking_id)
    if overlapping.count() >= capacity:
        raise ValidationError("Selected time slot is already booked for this provider.")


@transaction.atomic
def create_booking(
    *,
    customer,
    provider: ProviderProfile,
    service: Service,
    preferred_date,
    time_slot_start: time,
    time_slot_end: time,
    problem_description: str,
    address: CustomerAddress | None = None,
    manual_address_data: dict | None = None,
    additional_instructions: str = "",
    coupon_code: str = "",
    payment_method: str = Booking.PaymentMethod.CASH,
    submission_token: str = "",
) -> Booking:
    """Create a validated booking atomically with duplicate & slot conflict protection."""
    if submission_token:
        existing = Booking.objects.filter(customer=customer, submission_token=submission_token).first()
        if existing:
            return existing

    # Prevent duplicate active booking for exact same customer/provider/service/date/slot
    duplicate = Booking.objects.filter(
        customer=customer,
        provider=provider,
        service=service,
        preferred_date=preferred_date,
        time_slot_start=time_slot_start,
        status__in=Booking.ACTIVE_SLOT_STATUSES,
    ).exists()
    if duplicate:
        raise ValidationError("You already have an active booking for this service and time slot.")

    validate_provider_slot(provider, preferred_date, time_slot_start, time_slot_end)
    pricing = compute_booking_pricing(provider, service, customer, coupon_code=coupon_code)

    if address:
        snapshot = address.formatted_address()
        loc = {
            "district": address.district,
            "town": address.town,
            "village": address.village,
            "area": address.area,
            "pincode": address.pincode,
            "latitude": address.latitude,
            "longitude": address.longitude,
        }
    else:
        manual = manual_address_data or {}
        parts = [manual.get("address_line", ""), manual.get("area", ""), manual.get("village", ""), manual.get("town", ""), manual.get("district", ""), manual.get("pincode", "")]
        snapshot = ", ".join(p for p in parts if p)
        loc = {
            "district": manual.get("district", ""),
            "town": manual.get("town", ""),
            "village": manual.get("village", ""),
            "area": manual.get("area", ""),
            "pincode": manual.get("pincode", ""),
            "latitude": manual.get("latitude") or None,
            "longitude": manual.get("longitude") or None,
        }

    booking = Booking.objects.create(
        reference_number=generate_booking_reference(),
        customer=customer,
        provider=provider,
        service=service,
        address=address,
        service_address_snapshot=snapshot,
        district=loc["district"],
        town=loc["town"],
        village=loc["village"],
        area=loc["area"],
        pincode=loc["pincode"],
        latitude=loc["latitude"],
        longitude=loc["longitude"],
        preferred_date=preferred_date,
        time_slot_start=time_slot_start,
        time_slot_end=time_slot_end,
        problem_description=problem_description,
        additional_instructions=additional_instructions,
        status=Booking.Status.PENDING,
        estimated_amount=pricing["estimated_amount"],
        discount_amount=pricing["discount_amount"],
        tax_amount=pricing["tax_amount"],
        final_amount=pricing["final_amount"],
        platform_commission_amount=pricing["platform_commission_amount"],
        provider_net_amount=pricing["provider_net_amount"],
        coupon=pricing["coupon"],
        payment_method=payment_method,
        submission_token=submission_token,
    )

    BookingStatusHistory.objects.create(
        booking=booking,
        previous_status="",
        new_status=Booking.Status.PENDING,
        changed_by=customer,
        note="Booking created by customer.",
    )

    if pricing["coupon"]:
        CouponUsage.objects.create(
            coupon=pricing["coupon"],
            user=customer,
            booking=booking,
            discount_applied=pricing["discount_amount"],
        )
        Coupon.objects.filter(pk=pricing["coupon"].pk).update(used_count=pricing["coupon"].used_count + 1)

    Invoice.objects.create(
        booking=booking,
        invoice_number=f"INV-{booking.reference_number}",
        subtotal=booking.estimated_amount,
        discount_amount=booking.discount_amount,
        tax_amount=booking.tax_amount,
        total_amount=booking.final_amount,
    )

    notify_user(
        customer,
        "Booking Created",
        f"Your booking {booking.reference_number} for {service.name} has been submitted.",
        notification_type="BOOKING",
        link_url=f"/bookings/{booking.reference_number}/",
    )
    notify_user(
        provider.user,
        "New Booking Request",
        f"New booking {booking.reference_number} for {service.name} on {preferred_date}.",
        notification_type="BOOKING",
        link_url=f"/provider/bookings/{booking.reference_number}/",
    )
    return booking


@transaction.atomic
def transition_booking_status(booking: Booking, new_status: str, actor, note: str = "", final_amount_override: Decimal | None = None) -> Booking:
    """Safely transition booking status, update financials if needed, and notify participants."""
    if new_status not in ALLOWED_TRANSITIONS.get(booking.status, set()):
        raise ValidationError(f"Cannot change booking status from {booking.status} to {new_status}.")

    previous = booking.status
    booking.status = new_status
    if new_status == Booking.Status.REJECTED and note:
        booking.rejection_reason = note
    if new_status == Booking.Status.CANCELLED:
        booking.cancellation_reason = note
        booking.cancelled_by = actor

    if final_amount_override is not None and new_status == Booking.Status.COMPLETED:
        pricing = compute_booking_pricing(
            booking.provider,
            booking.service,
            booking.customer,
            custom_base_amount=final_amount_override,
        )
        booking.estimated_amount = pricing["estimated_amount"]
        booking.tax_amount = pricing["tax_amount"]
        booking.final_amount = pricing["final_amount"]
        booking.platform_commission_amount = pricing["platform_commission_amount"]
        booking.provider_net_amount = pricing["provider_net_amount"]
        if hasattr(booking, "invoice"):
            booking.invoice.subtotal = booking.estimated_amount
            booking.invoice.tax_amount = booking.tax_amount
            booking.invoice.total_amount = booking.final_amount
            booking.invoice.save()

    booking.save()

    BookingStatusHistory.objects.create(
        booking=booking,
        previous_status=previous,
        new_status=new_status,
        changed_by=actor,
        note=note,
    )

    # Refund trigger if paid online and cancelled
    if new_status == Booking.Status.CANCELLED:
        paid_payment = booking.payments.filter(status=Payment.Status.SUCCESS).first()
        if paid_payment:
            settings_obj = PlatformSettings.get_solo()
            slot_dt = timezone.make_aware(datetime.combine(booking.preferred_date, booking.time_slot_start))
            hours_until = (slot_dt - timezone.now()).total_seconds() / 3600.0
            refund_amount = paid_payment.amount
            if hours_until < settings_obj.cancellation_window_hours:
                fee = (paid_payment.amount * settings_obj.cancellation_fee_percent / Decimal("100.00")).quantize(Decimal("0.01"))
                refund_amount = max(paid_payment.amount - fee, Decimal("0.00"))
            booking.status = Booking.Status.REFUND_PENDING
            booking.save(update_fields=["status", "updated_at"])
            BookingStatusHistory.objects.create(
                booking=booking,
                previous_status=Booking.Status.CANCELLED,
                new_status=Booking.Status.REFUND_PENDING,
                changed_by=actor,
                note=f"Refund initiated for ₹{refund_amount}.",
            )
            Refund.objects.create(
                payment=paid_payment,
                booking=booking,
                refund_reference=f"RF-{booking.reference_number}",
                amount=refund_amount,
                reason=note or "Booking cancelled",
                status=Refund.Status.REQUESTED,
            )

    label = booking.get_status_display()
    notify_user(
        booking.customer,
        f"Booking {label}",
        f"Booking {booking.reference_number} is now {label}.",
        notification_type="BOOKING",
        link_url=f"/bookings/{booking.reference_number}/",
    )
    notify_user(
        booking.provider.user,
        f"Booking {label}",
        f"Booking {booking.reference_number} updated to {label}.",
        notification_type="BOOKING",
        link_url=f"/provider/bookings/{booking.reference_number}/",
    )
    return booking


@transaction.atomic
def reschedule_booking(booking: Booking, new_date, new_start: time, new_end: time, actor) -> Booking:
    """Reschedule an eligible booking after verifying slot availability."""
    if not booking.can_reschedule:
        raise ValidationError("This booking can no longer be rescheduled.")
    validate_provider_slot(booking.provider, new_date, new_start, new_end, exclude_booking_id=booking.pk)
    old_slot = f"{booking.preferred_date} {booking.time_slot_start}"
    booking.preferred_date = new_date
    booking.time_slot_start = new_start
    booking.time_slot_end = new_end
    booking.save(update_fields=["preferred_date", "time_slot_start", "time_slot_end", "updated_at"])
    BookingStatusHistory.objects.create(
        booking=booking,
        previous_status=booking.status,
        new_status=booking.status,
        changed_by=actor,
        note=f"Rescheduled from {old_slot} to {new_date} {new_start}.",
    )
    notify_user(
        booking.provider.user,
        "Booking Rescheduled",
        f"Booking {booking.reference_number} moved to {new_date} at {new_start.strftime('%H:%M')}.",
        notification_type="BOOKING",
        link_url=f"/provider/bookings/{booking.reference_number}/",
    )
    return booking
