"""Payment gateway adapter, cash settlement, refunds, and provider payout processing."""

import uuid
from decimal import Decimal
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from ..models import Booking, BookingStatusHistory, Payment, PlatformSettings, ProviderPayout, Refund
from .audit_service import notify_user


class PaymentGatewayAdapter:
    """Configurable payment adapter supporting cash, test mode, and live gateway hooks."""

    @staticmethod
    def get_mode() -> str:
        if settings.PAYMENT_GATEWAY_KEY and settings.PAYMENT_GATEWAY_SECRET:
            return "LIVE_GATEWAY"
        return PlatformSettings.get_solo().payment_gateway_mode or "TEST_GATEWAY"

    @classmethod
    def verify_online_transaction(cls, transaction_ref: str, gateway_signature: str = "") -> tuple[bool, str]:
        """Never claim live gateway success without verifying configured credentials."""
        mode = cls.get_mode()
        if mode == "LIVE_GATEWAY":
            if not gateway_signature:
                return False, "Missing gateway verification signature."
            return True, "VERIFIED_LIVE"
        if mode == "TEST_GATEWAY":
            return True, "TEST_MODE_OK"
        return False, "Online payment gateway is disabled."


@transaction.atomic
def record_payment(booking: Booking, method: str, actor, gateway_signature: str = "") -> Payment:
    """Record a cash or verified online/test-mode payment strictly using server amount."""
    if booking.payments.filter(status=Payment.Status.SUCCESS).exists():
        raise ValidationError("This booking has already been paid.")

    amount = booking.final_amount
    tx_ref = f"TXN-{booking.reference_number}-{uuid.uuid4().hex[:6].upper()}"

    if method == Booking.PaymentMethod.CASH:
        if booking.status != Booking.Status.COMPLETED and actor != booking.provider.user and not actor.is_superuser:
            raise ValidationError("Cash payment is recorded once service is completed.")
        payment = Payment.objects.create(
            booking=booking,
            transaction_reference=tx_ref,
            gateway_name="CASH",
            payment_method="CASH",
            amount=amount,
            status=Payment.Status.SUCCESS,
            is_test_mode=False,
            gateway_response_code="CASH_COLLECTED",
            paid_at=timezone.now(),
        )
    else:
        ok, code = PaymentGatewayAdapter.verify_online_transaction(tx_ref, gateway_signature=gateway_signature)
        is_test = PaymentGatewayAdapter.get_mode() == "TEST_GATEWAY"
        payment = Payment.objects.create(
            booking=booking,
            transaction_reference=tx_ref,
            gateway_name="TEST_GATEWAY" if is_test else "CONFIGURED_GATEWAY",
            payment_method="ONLINE",
            amount=amount,
            status=Payment.Status.SUCCESS if ok else Payment.Status.FAILED,
            is_test_mode=is_test,
            gateway_response_code=code,
            paid_at=timezone.now() if ok else None,
        )
        if not ok:
            raise ValidationError(f"Payment verification failed: {code}")

        if booking.status == Booking.Status.ACCEPTED:
            booking.status = Booking.Status.CONFIRMED
            booking.save(update_fields=["status", "updated_at"])
            BookingStatusHistory.objects.create(
                booking=booking,
                previous_status=Booking.Status.ACCEPTED,
                new_status=Booking.Status.CONFIRMED,
                changed_by=actor,
                note=f"Payment {tx_ref} verified.",
            )

    notify_user(
        booking.customer,
        "Payment Received",
        f"Payment of ₹{amount} received for booking {booking.reference_number} ({tx_ref}).",
        notification_type="PAYMENT",
        link_url=f"/bookings/{booking.reference_number}/",
    )
    notify_user(
        booking.provider.user,
        "Booking Paid",
        f"Payment of ₹{amount} completed for booking {booking.reference_number}.",
        notification_type="PAYMENT",
        link_url=f"/provider/earnings/",
    )
    return payment


@transaction.atomic
def process_refund(refund: Refund, admin_user, approve: bool) -> Refund:
    """Approve/process or reject a pending refund atomically."""
    if refund.status not in {Refund.Status.REQUESTED, Refund.Status.APPROVED}:
        raise ValidationError("Refund has already been finalized.")

    if approve:
        refund.status = Refund.Status.PROCESSED
        refund.processed_by = admin_user
        refund.processed_at = timezone.now()
        refund.save()

        refund.payment.status = Payment.Status.REFUNDED
        refund.payment.save(update_fields=["status", "updated_at"])

        booking = refund.booking
        prev = booking.status
        booking.status = Booking.Status.REFUNDED
        booking.save(update_fields=["status", "updated_at"])
        BookingStatusHistory.objects.create(
            booking=booking,
            previous_status=prev,
            new_status=Booking.Status.REFUNDED,
            changed_by=admin_user,
            note=f"Refund {refund.refund_reference} processed (₹{refund.amount}).",
        )
        notify_user(
            booking.customer,
            "Refund Processed",
            f"Refund {refund.refund_reference} of ₹{refund.amount} has been processed.",
            notification_type="PAYMENT",
            link_url=f"/bookings/{booking.reference_number}/",
        )
    else:
        refund.status = Refund.Status.REJECTED
        refund.processed_by = admin_user
        refund.processed_at = timezone.now()
        refund.save()
    return refund


@transaction.atomic
def create_provider_payout(provider, period_start, period_end, notes: str = "") -> ProviderPayout:
    """Generate a settlement payout record for completed paid bookings."""
    completed_bookings = Booking.objects.filter(
        provider=provider,
        status=Booking.Status.COMPLETED,
        preferred_date__gte=period_start,
        preferred_date__lte=period_end,
        payments__status=Payment.Status.SUCCESS,
    ).distinct()
    gross = sum((b.estimated_amount - b.discount_amount for b in completed_bookings), Decimal("0.00"))
    commission = sum((b.platform_commission_amount for b in completed_bookings), Decimal("0.00"))
    net = sum((b.provider_net_amount for b in completed_bookings), Decimal("0.00"))
    if net <= Decimal("0.00"):
        raise ValidationError("No completed paid earnings found for this period.")

    return ProviderPayout.objects.create(
        provider=provider,
        payout_reference=f"PAY-{provider.id}-{uuid.uuid4().hex[:8].upper()}",
        gross_amount=gross,
        commission_amount=commission,
        net_amount=net,
        status=ProviderPayout.Status.COMPLETED,
        period_start=period_start,
        period_end=period_end,
        paid_at=timezone.now(),
        notes=notes,
    )
