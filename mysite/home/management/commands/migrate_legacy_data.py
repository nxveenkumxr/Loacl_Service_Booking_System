"""Non-destructive migration command from legacy tables (regtb, employeetb, servicetb, booktb, reviewtb, feedtb)."""

import os
import re
import sqlite3
from datetime import date, time
from decimal import Decimal
from django.core.management.base import BaseCommand
from django.db import connection, transaction
from django.utils import timezone

from home.models import (
    Booking,
    BookingStatusHistory,
    Complaint,
    CustomerAddress,
    CustomerProfile,
    Payment,
    ProviderAvailability,
    ProviderProfile,
    ProviderService,
    ProviderServiceArea,
    Review,
    Service,
    ServiceCategory,
    SupportTicket,
    User,
)
from home.services.location_service import get_district_coords, normalize_district


def _clean_contact(col_a: str, col_b: str) -> tuple[str, str]:
    """Repair legacy rows where email and mobile columns were swapped."""
    a = (col_a or "").strip()
    b = (col_b or "").strip()
    email = a if "@" in a else (b if "@" in b else "")
    mobile_raw = b if "@" in a else (a if "@" in b else b)
    digits = re.sub(r"\D", "", mobile_raw)[-10:]
    return email, digits


class Command(BaseCommand):
    help = "Migrate legacy data from regtb/employeetb/servicetb/booktb/reviewtb/feedtb into ORM tables without dropping legacy tables."

    def add_arguments(self, parser):
        parser.add_argument(
            "--source",
            choices=["auto", "sqlite", "mysql"],
            default="auto",
            help="Legacy database source.",
        )

    def _fetch_legacy_rows(self, source: str) -> dict[str, list[tuple]]:
        tables = ["regtb", "employeetb", "servicetb", "booktb", "reviewtb", "feedtb"]
        result = {t: [] for t in tables}

        if source in ("auto", "mysql") and os.environ.get("LEGACY_DB_NAME"):
            try:
                import mysql.connector

                conn = mysql.connector.connect(
                    user=os.environ.get("LEGACY_DB_USER", "root"),
                    password=os.environ.get("LEGACY_DB_PASSWORD", ""),
                    host=os.environ.get("LEGACY_DB_HOST", "127.0.0.1"),
                    port=int(os.environ.get("LEGACY_DB_PORT", "3306")),
                    database=os.environ.get("LEGACY_DB_NAME", "1homeservicedj"),
                )
                cur = conn.cursor()
                for t in tables:
                    cur.execute(f"SELECT * FROM {t}")
                    result[t] = cur.fetchall()
                conn.close()
                return result
            except Exception as exc:
                if source == "mysql":
                    raise exc

        db_path = connection.settings_dict.get("NAME")
        if db_path and os.path.exists(str(db_path)):
            sconn = sqlite3.connect(str(db_path))
            existing = {
                r[0] for r in sconn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            }
            for t in tables:
                if t in existing:
                    result[t] = sconn.execute(f"SELECT * FROM {t}").fetchall()
            sconn.close()
        return result

    @transaction.atomic
    def handle(self, *args, **options):
        legacy = self._fetch_legacy_rows(options["source"])
        report = {
            "customers_migrated": 0,
            "providers_migrated": 0,
            "categories_migrated": 0,
            "bookings_migrated": 0,
            "reviews_migrated": 0,
            "feedback_migrated": 0,
        }

        # 1. Legacy servicetb -> ServiceCategory + default Service
        for row in legacy["servicetb"]:
            _, svc_name, info, img_path = row[0], (row[1] or "").strip(), (row[2] or "").strip(), (row[3] or "").strip()
            if not svc_name:
                continue
            cat, created = ServiceCategory.objects.get_or_create(
                name=svc_name,
                defaults={"description": info or svc_name, "legacy_image_path": img_path, "is_active": True},
            )
            if created:
                report["categories_migrated"] += 1
            Service.objects.get_or_create(
                category=cat,
                name=f"{svc_name} Standard Service",
                defaults={"description": info or svc_name, "starting_price": Decimal("499.00"), "legacy_image_path": img_path},
            )

        # 2. Legacy regtb -> User (CUSTOMER) + CustomerProfile + CustomerAddress
        customer_map = {}
        for idx, row in enumerate(legacy["regtb"], start=1):
            _, full_name, col_email, col_mobile, address, uname, _ = row[:7]
            uname = (uname or f"legacy_user_{idx}").strip()
            email, mobile = _clean_contact(col_email, col_mobile)
            if not email or User.objects.filter(email__iexact=email).exclude(username=uname).exists():
                email = f"{uname}@legacy.homeservice.local"
            if not mobile or len(mobile) != 10 or User.objects.filter(mobile=mobile).exclude(username=uname).exists():
                mobile = f"90000{idx:05d}"

            user, created = User.objects.get_or_create(
                username=uname,
                defaults={
                    "role": User.Role.CUSTOMER,
                    "full_name": (full_name or uname).strip(),
                    "email": email,
                    "mobile": mobile,
                    "requires_password_reset": True,
                },
            )
            if created:
                user.set_unusable_password()
                user.save(update_fields=["password"])
                report["customers_migrated"] += 1

            district = normalize_district(address or "Tiruchirappalli")
            profile, _ = CustomerProfile.objects.get_or_create(
                user=user,
                defaults={"default_address": address or "", "default_district": district, "terms_accepted": True},
            )
            if not profile.addresses.exists():
                coords = get_district_coords(district)
                CustomerAddress.objects.create(
                    customer=profile,
                    label="Primary",
                    address_line=address or district,
                    district=district,
                    pincode="620001",
                    latitude=Decimal(str(coords[0])) if coords else None,
                    longitude=Decimal(str(coords[1])) if coords else None,
                    is_default=True,
                )
            customer_map[uname] = user

        # 3. Legacy employeetb -> User (PROVIDER) + ProviderProfile + ServiceArea + Availability
        provider_map = {}
        for idx, row in enumerate(legacy["employeetb"], start=1):
            _, full_name, col_email, col_mobile, address, uname, _, ptype, img_path, _, status = row[:11]
            uname = (uname or f"legacy_provider_{idx}").strip()
            email, mobile = _clean_contact(col_email, col_mobile)
            if not email or User.objects.filter(email__iexact=email).exclude(username=uname).exists():
                email = f"{uname}@legacy.provider.local"
            if not mobile or len(mobile) != 10 or User.objects.filter(mobile=mobile).exclude(username=uname).exists():
                mobile = f"80000{idx:05d}"

            user, created = User.objects.get_or_create(
                username=uname,
                defaults={
                    "role": User.Role.PROVIDER,
                    "full_name": (full_name or uname).strip(),
                    "email": email,
                    "mobile": mobile,
                    "requires_password_reset": True,
                },
            )
            if created:
                user.set_unusable_password()
                user.save(update_fields=["password"])
                report["providers_migrated"] += 1

            district = normalize_district(address or "Tiruchirappalli")
            coords = get_district_coords(district)
            p_profile, _ = ProviderProfile.objects.get_or_create(
                user=user,
                defaults={
                    "service_description": f"Experienced {ptype} specialist",
                    "skills": ptype or "Home Service",
                    "experience_years": 3,
                    "verification_status": (
                        ProviderProfile.VerificationStatus.APPROVED
                        if (status or "").lower() == "active"
                        else ProviderProfile.VerificationStatus.PENDING
                    ),
                    "is_available": (status or "").lower() == "active",
                    "address_line": address or district,
                    "district": district,
                    "pincode": "620001",
                    "latitude": Decimal(str(coords[0])) if coords else None,
                    "longitude": Decimal(str(coords[1])) if coords else None,
                },
            )
            if ptype:
                cat, _ = ServiceCategory.objects.get_or_create(name=ptype.strip(), defaults={"description": ptype.strip()})
                svc, _ = Service.objects.get_or_create(
                    category=cat,
                    name=f"{ptype.strip()} Standard Service",
                    defaults={"starting_price": Decimal("499.00")},
                )
                ProviderService.objects.get_or_create(
                    provider=p_profile,
                    service=svc,
                    defaults={"custom_price": svc.starting_price},
                )
            if not p_profile.service_areas.exists():
                ProviderServiceArea.objects.create(
                    provider=p_profile,
                    district=district,
                    area=address or district,
                    pincode="620001",
                    latitude=Decimal(str(coords[0])) if coords else None,
                    longitude=Decimal(str(coords[1])) if coords else None,
                    radius_km=20,
                )
            if not p_profile.weekly_availability.exists():
                for dow in range(7):
                    ProviderAvailability.objects.create(
                        provider=p_profile,
                        day_of_week=dow,
                        is_working=(dow != 6),
                        start_time=time(9, 0),
                        end_time=time(19, 0),
                    )
            provider_map[uname] = p_profile

        # 4. Legacy booktb -> Booking + BookingStatusHistory + Payment
        status_lookup = {
            "waiting": Booking.Status.PENDING,
            "accepted": Booking.Status.ACCEPTED,
            "rejected": Booking.Status.REJECTED,
            "paid": Booking.Status.COMPLETED,
        }
        for idx, row in enumerate(legacy["booktb"], start=1):
            _, uname, sname, svc_name, bdate, addr, info, status_str, amount_str = row[:9]
            cust = customer_map.get(uname)
            prov = provider_map.get(sname)
            if not cust or not prov:
                continue
            cat, _ = ServiceCategory.objects.get_or_create(name=svc_name or "Other Services")
            svc = Service.objects.filter(category=cat).first() or Service.objects.create(
                category=cat, name=f"{cat.name} Standard Service", starting_price=Decimal("499.00")
            )
            ref = f"HSLEG{idx:06d}"
            if Booking.objects.filter(reference_number=ref).exists():
                continue
            mapped_status = status_lookup.get((status_str or "").lower(), Booking.Status.PENDING)
            try:
                amt = Decimal(re.sub(r"[^\d.]", "", str(amount_str or "500")) or "500")
            except Exception:
                amt = Decimal("500.00")
            booking = Booking.objects.create(
                reference_number=ref,
                customer=cust,
                provider=prov,
                service=svc,
                service_address_snapshot=addr or "Legacy Address",
                district=prov.district,
                preferred_date=timezone.localdate(),
                time_slot_start=time(10, 0),
                time_slot_end=time(11, 0),
                problem_description=info or "Migrated legacy booking",
                status=mapped_status,
                estimated_amount=amt,
                final_amount=amt,
            )
            BookingStatusHistory.objects.create(
                booking=booking,
                previous_status="",
                new_status=mapped_status,
                note="Migrated from legacy booktb.",
            )
            if (status_str or "").lower() == "paid":
                Payment.objects.create(
                    booking=booking,
                    transaction_reference=f"TXN-{ref}",
                    gateway_name="LEGACY",
                    payment_method="CASH",
                    amount=amt,
                    status=Payment.Status.SUCCESS,
                    is_test_mode=False,
                    paid_at=timezone.now(),
                )
            report["bookings_migrated"] += 1

        # 5. Legacy reviewtb -> Review
        for row in legacy["reviewtb"]:
            _, emp_id, _, stype, emp_name, _, uname, rate, review_txt = row[:9]
            cust = customer_map.get(uname)
            prov = provider_map.get(emp_name) or ProviderProfile.objects.filter(id=emp_id).first() if str(emp_id).isdigit() else provider_map.get(emp_name)
            if not cust or not prov:
                continue
            if not Review.objects.filter(customer=cust, provider=prov, comment=review_txt or "").exists():
                Review.objects.create(
                    customer=cust,
                    provider=prov,
                    rating=max(1, min(5, int(rate or 5))),
                    comment=review_txt or "",
                )
                prov.recalculate_rating()
                report["reviews_migrated"] += 1

        # 6. Legacy feedtb -> SupportTicket
        for idx, row in enumerate(legacy["feedtb"], start=1):
            _, uname, info = row[:3]
            cust = customer_map.get(uname)
            if cust and info:
                SupportTicket.objects.get_or_create(
                    ticket_reference=f"TKTLEG{idx:05d}",
                    defaults={"user": cust, "subject": "Legacy Feedback", "message": info},
                )
                report["feedback_migrated"] += 1

        self.stdout.write(self.style.SUCCESS(f"Legacy migration report: {report}"))
