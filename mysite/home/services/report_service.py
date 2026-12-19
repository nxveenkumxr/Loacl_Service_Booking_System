"""Reporting queries and standard-library CSV export utilities."""

import csv
from django.db.models import Avg, Count, Q, Sum
from django.db.models.functions import TruncDate, TruncMonth
from django.http import HttpResponse

from ..models import Booking, Payment, ProviderProfile, ServiceCategory, User


def build_report_data(report_type: str) -> tuple[str, list[str], list[list]]:
    """Return (title, headers, rows) for the requested admin report."""
    if report_type == "daily_bookings":
        qs = (
            Booking.objects.annotate(day=TruncDate("created_at"))
            .values("day")
            .annotate(
                total=Count("id"),
                completed=Count("id", filter=Q(status=Booking.Status.COMPLETED)),
                cancelled=Count("id", filter=Q(status=Booking.Status.CANCELLED)),
                revenue=Sum("final_amount", filter=Q(status=Booking.Status.COMPLETED)),
            )
            .order_by("-day")
        )
        headers = ["Date", "Total Bookings", "Completed", "Cancelled", "Completed Revenue"]
        rows = [[str(r["day"]), r["total"], r["completed"], r["cancelled"], r["revenue"] or 0] for r in qs]
        return "Daily Booking Report", headers, rows

    if report_type == "monthly_bookings":
        qs = (
            Booking.objects.annotate(month=TruncMonth("created_at"))
            .values("month")
            .annotate(
                total=Count("id"),
                completed=Count("id", filter=Q(status=Booking.Status.COMPLETED)),
                revenue=Sum("final_amount", filter=Q(status=Booking.Status.COMPLETED)),
            )
            .order_by("-month")
        )
        headers = ["Month", "Total Bookings", "Completed", "Revenue"]
        rows = [[r["month"].strftime("%Y-%m") if r["month"] else "", r["total"], r["completed"], r["revenue"] or 0] for r in qs]
        return "Monthly Booking Report", headers, rows

    if report_type == "revenue":
        qs = Payment.objects.filter(status=Payment.Status.SUCCESS).select_related("booking", "booking__service")
        headers = ["Transaction Ref", "Booking Ref", "Service", "Method", "Amount", "Paid At"]
        rows = [
            [
                p.transaction_reference,
                p.booking.reference_number,
                p.booking.service.name,
                p.payment_method,
                p.amount,
                p.paid_at.strftime("%Y-%m-%d %H:%M") if p.paid_at else "",
            ]
            for p in qs
        ]
        return "Revenue Report", headers, rows

    if report_type == "provider_performance":
        qs = ProviderProfile.objects.select_related("user").annotate(
            booking_count=Count("provider_bookings"),
            completed_count=Count("provider_bookings", filter=Q(provider_bookings__status=Booking.Status.COMPLETED)),
            net_earned=Sum("provider_bookings__provider_net_amount", filter=Q(provider_bookings__status=Booking.Status.COMPLETED)),
        )
        headers = ["Provider", "District", "KYC Status", "Avg Rating", "Total Bookings", "Completed", "Net Earnings"]
        rows = [
            [p.user.full_name, p.district, p.verification_status, p.average_rating, p.booking_count, p.completed_count, p.net_earned or 0]
            for p in qs
        ]
        return "Provider Performance Report", headers, rows

    if report_type == "customer_activity":
        qs = User.objects.filter(role=User.Role.CUSTOMER).annotate(
            total_bookings=Count("customer_bookings"),
            total_spent=Sum("customer_bookings__final_amount", filter=Q(customer_bookings__status=Booking.Status.COMPLETED)),
        )
        headers = ["Customer", "Email", "Mobile", "Total Bookings", "Total Spent", "Active"]
        rows = [[u.full_name, u.email, u.mobile, u.total_bookings, u.total_spent or 0, u.is_active] for u in qs]
        return "Customer Activity Report", headers, rows

    if report_type == "category":
        qs = ServiceCategory.objects.annotate(
            service_count=Count("services", distinct=True),
            booking_count=Count("services__bookings", distinct=True),
            revenue=Sum("services__bookings__final_amount", filter=Q(services__bookings__status=Booking.Status.COMPLETED)),
        )
        headers = ["Category", "Services", "Bookings", "Completed Revenue"]
        rows = [[c.name, c.service_count, c.booking_count, c.revenue or 0] for c in qs]
        return "Service Category Report", headers, rows

    if report_type == "cancellations":
        qs = Booking.objects.filter(status__in=[Booking.Status.CANCELLED, Booking.Status.REFUND_PENDING, Booking.Status.REFUNDED]).select_related("customer", "provider__user", "service")
        headers = ["Reference", "Customer", "Provider", "Service", "Status", "Reason", "Date"]
        rows = [[b.reference_number, b.customer.full_name, b.provider.user.full_name, b.service.name, b.status, b.cancellation_reason, b.preferred_date] for b in qs]
        return "Cancellation Report", headers, rows

    # commission report default
    qs = Booking.objects.filter(status=Booking.Status.COMPLETED).select_related("provider__user", "service")
    headers = ["Booking Ref", "Provider", "Service", "Final Amount", "Platform Commission", "Provider Net"]
    rows = [[b.reference_number, b.provider.user.full_name, b.service.name, b.final_amount, b.platform_commission_amount, b.provider_net_amount] for b in qs]
    return "Commission Report", headers, rows


def export_report_csv(report_type: str) -> HttpResponse:
    """Stream any report as a UTF-8 CSV attachment using Python stdlib csv."""
    title, headers, rows = build_report_data(report_type)
    response = HttpResponse(content_type="text/csv")
    filename = title.lower().replace(" ", "_") + ".csv"
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    writer = csv.writer(response)
    writer.writerow(headers)
    writer.writerows(rows)
    return response
