"""Comprehensive Django test suite covering all 3 roles, security, booking engine, payments, and migration."""

import io
import json
import os
import tempfile
from datetime import time, timedelta
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import Client, TestCase, override_settings
from django.utils import timezone
from PIL import Image

from .models import (
    AdminAuditLog,
    Booking,
    Complaint,
    Conversation,
    Coupon,
    CustomerAddress,
    CustomerProfile,
    Notification,
    Payment,
    ProviderAvailability,
    ProviderDocument,
    ProviderProfile,
    ProviderService,
    ProviderServiceArea,
    ProviderTimeSlot,
    Refund,
    Review,
    Service,
    ServiceCategory,
    User,
)
from .services.location_service import haversine_km


def _make_test_image(name="photo.png") -> SimpleUploadedFile:
    buf = io.BytesIO()
    Image.new("RGB", (20, 20), color="blue").save(buf, format="PNG")
    return SimpleUploadedFile(name, buf.getvalue(), content_type="image/png")


class HomeServicePlatformTests(TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.override = override_settings(
            MEDIA_ROOT=os.path.join(self.tmpdir.name, "media"),
            PROTECTED_MEDIA_ROOT=os.path.join(self.tmpdir.name, "protected_media"),
            STATICFILES_DIRS=[],
        )
        self.override.enable()
        call_command("seed_platform")

        self.admin_user = User.objects.create_superuser(
            username="sysadmin",
            email="admin@homeservice.local",
            password="StrongPassword!123",
            full_name="System Admin",
            mobile="9999999999",
            role=User.Role.ADMIN,
        )
        self.customer_user = User.objects.create_user(
            username="cust1",
            email="cust1@example.com",
            password="StrongPassword!123",
            full_name="Arun Kumar",
            mobile="9876543210",
            role=User.Role.CUSTOMER,
        )
        self.customer_profile = CustomerProfile.objects.create(
            user=self.customer_user,
            default_address="12 Anna Salai",
            default_district="Chennai",
            default_pincode="600001",
            terms_accepted=True,
        )
        self.customer_addr = CustomerAddress.objects.create(
            customer=self.customer_profile,
            label="Home",
            address_line="12 Anna Salai",
            district="Chennai",
            area="Guindy",
            pincode="600032",
            latitude=Decimal("13.006700"),
            longitude=Decimal("80.220600"),
            is_default=True,
        )

        self.provider_user = User.objects.create_user(
            username="prov1",
            email="prov1@example.com",
            password="StrongPassword!123",
            full_name="Karthik Plumber",
            mobile="9876500001",
            role=User.Role.PROVIDER,
        )
        self.provider_profile = ProviderProfile.objects.create(
            user=self.provider_user,
            service_description="Expert Plumbing",
            skills="Plumbing, Leak Repair",
            experience_years=5,
            verification_status=ProviderProfile.VerificationStatus.APPROVED,
            is_available=True,
            district="Chennai",
            area="Guindy",
            pincode="600032",
            latitude=Decimal("13.010000"),
            longitude=Decimal("80.220000"),
        )
        self.other_provider_user = User.objects.create_user(
            username="prov2",
            email="prov2@example.com",
            password="StrongPassword!123",
            full_name="Madurai Electrician",
            mobile="9876500002",
            role=User.Role.PROVIDER,
        )
        self.other_provider_profile = ProviderProfile.objects.create(
            user=self.other_provider_user,
            service_description="Madurai Plumbing",
            skills="Plumbing",
            experience_years=4,
            verification_status=ProviderProfile.VerificationStatus.APPROVED,
            is_available=True,
            district="Madurai",
            pincode="625001",
            latitude=Decimal("9.925200"),
            longitude=Decimal("78.119800"),
        )

        self.service = Service.objects.filter(category__name="Plumbing").first()
        ProviderService.objects.create(provider=self.provider_profile, service=self.service, custom_price=Decimal("450.00"))
        ProviderService.objects.create(provider=self.other_provider_profile, service=self.service, custom_price=Decimal("400.00"))

        ProviderServiceArea.objects.create(
            provider=self.provider_profile,
            district="Chennai",
            area="Guindy",
            pincode="600032",
            latitude=Decimal("13.010000"),
            longitude=Decimal("80.220000"),
            radius_km=15,
        )
        ProviderServiceArea.objects.create(
            provider=self.other_provider_profile,
            district="Madurai",
            pincode="625001",
            latitude=Decimal("9.925200"),
            longitude=Decimal("78.119800"),
            radius_km=15,
        )
        for dow in range(7):
            ProviderAvailability.objects.create(
                provider=self.provider_profile,
                day_of_week=dow,
                is_working=True,
                start_time=time(9, 0),
                end_time=time(19, 0),
            )

        self.client = Client()

    def tearDown(self):
        self.override.disable()
        self.tmpdir.cleanup()

    def test_public_pages_and_catalog(self):
        for url in ["/", "/about/", "/contact/", "/terms/", "/privacy/", "/USearch/", "/Search/"]:
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 200, msg=f"Failed GET {url}")
        self.assertGreaterEqual(ServiceCategory.objects.count(), 16)

    def test_registration_login_lockout_and_role_isolation(self):
        # Customer registration + duplicate prevention
        reg_resp = self.client.post(
            "/NewUser/",
            {
                "full_name": "Priya",
                "email": "priya@example.com",
                "mobile": "9123456789",
                "password": "StrongPassword!123",
                "confirm_password": "StrongPassword!123",
                "address_line": "10 Main Rd",
                "district": "Coimbatore",
                "pincode": "641001",
                "terms_accepted": "on",
            },
        )
        self.assertEqual(reg_resp.status_code, 302)
        self.assertTrue(User.objects.filter(email="priya@example.com", role=User.Role.CUSTOMER).exists())

        # Login with mobile number & verify role isolation
        self.client.post("/UserLogin/", {"identifier": "9876543210", "password": "StrongPassword!123"})
        self.assertEqual(self.client.get("/UserHome/").status_code, 200)
        self.assertEqual(self.client.get("/ServicerHome/").status_code, 403)
        self.assertEqual(self.client.get("/AdminHome/").status_code, 403)
        self.client.get("/logout/")

        # Lockout after 5 failed attempts
        for _ in range(5):
            self.client.post("/UserLogin/", {"identifier": "cust1@example.com", "password": "WrongPassword!"})
        self.customer_user.refresh_from_db()
        self.assertIsNotNone(self.customer_user.locked_until)

    def test_location_search_and_haversine_strict_filtering(self):
        # Haversine sanity check Chennai -> Madurai (~420+ km)
        self.assertGreater(haversine_km(13.0067, 80.2206, 9.9252, 78.1198), 400)

        # Filtering by Chennai must NOT return Madurai provider
        resp = self.client.get("/Search/?category=plumbing&district=Chennai")
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Karthik Plumber")
        self.assertNotContains(resp, "Madurai Electrician")

        # Distance search within 10 km of Guindy, Chennai
        dist_resp = self.client.get("/Search/?lat=13.0067&lon=80.2206&radius=10")
        self.assertContains(dist_resp, "Karthik Plumber")
        self.assertNotContains(dist_resp, "Madurai Electrician")

    def test_kyc_document_protection_and_admin_approval(self):
        doc_file = _make_test_image("aadhaar.png")
        doc = ProviderDocument.objects.create(
            provider=self.provider_profile,
            document_type=ProviderDocument.DocType.AADHAAR,
            document_number="1234-5678-9012",
            file=doc_file,
        )

        # Customer must get 403 on provider KYC document
        self.client.force_login(self.customer_user)
        self.assertEqual(self.client.get(f"/protected-docs/{doc.id}/").status_code, 403)

        # Owning provider gets 200
        self.client.force_login(self.provider_user)
        prov_resp = self.client.get(f"/protected-docs/{doc.id}/")
        self.assertEqual(prov_resp.status_code, 200)
        for closer in getattr(prov_resp, "_resource_closers", []):
            closer()

        # Admin gets 200 and can approve KYC with audit log
        self.client.force_login(self.admin_user)
        adm_resp = self.client.get(f"/protected-docs/{doc.id}/")
        self.assertEqual(adm_resp.status_code, 200)
        for closer in getattr(adm_resp, "_resource_closers", []):
            closer()
        doc.file.close()
        self.client.post("/admin-portal/kyc/", {"provider_id": self.provider_profile.id, "decision": "APPROVED", "notes": "Verified"})
        self.assertTrue(AdminAuditLog.objects.filter(action="KYC_DECISION").exists())

    def test_booking_engine_slots_coupon_lifecycle_payment_review_and_invoice(self):
        Coupon.objects.create(
            code="SAVE50",
            discount_type=Coupon.DiscountType.FIXED,
            discount_value=Decimal("50.00"),
            min_booking_amount=Decimal("200.00"),
            is_active=True,
        )
        tomorrow = (timezone.localdate() + timedelta(days=1)).isoformat()

        self.client.force_login(self.customer_user)
        resp = self.client.post(
            f"/Book/?pid={self.provider_profile.id}",
            {
                "provider_id": self.provider_profile.id,
                "service_id": self.service.id,
                "preferred_date": tomorrow,
                "time_slot_start": "10:00",
                "address_id": self.customer_addr.id,
                "problem_description": "Bathroom tap leaking",
                "coupon_code": "SAVE50",
                "payment_method": "ONLINE",
                "submission_token": "tok123",
            },
        )
        self.assertEqual(resp.status_code, 302)
        booking = Booking.objects.get(customer=self.customer_user)
        self.assertTrue(booking.reference_number.startswith("HS"))
        self.assertEqual(booking.discount_amount, Decimal("50.00"))
        # Server computed price (450 - 50 = 400 + 18% tax = 472.00)
        self.assertEqual(booking.final_amount, Decimal("472.00"))

        # Overlapping slot booking by same/another customer must be rejected
        self.client.post(
            f"/Book/?pid={self.provider_profile.id}",
            {
                "provider_id": self.provider_profile.id,
                "service_id": self.service.id,
                "preferred_date": tomorrow,
                "time_slot_start": "10:00",
                "address_id": self.customer_addr.id,
                "problem_description": "Duplicate slot",
                "submission_token": "tok456",
            },
        )
        self.assertEqual(Booking.objects.count(), 1)

        # Customer cannot review before completion
        self.assertEqual(self.client.get(f"/bookings/{booking.reference_number}/review/").status_code, 302)

        # Customer pays online (test mode)
        self.client.post(f"/bookings/{booking.reference_number}/pay/", {"method": "ONLINE"})
        self.assertTrue(Payment.objects.filter(booking=booking, status=Payment.Status.SUCCESS).exists())

        # Provider executes streamlined lifecycle (no ON_THE_WAY or IN_PROGRESS)
        self.client.force_login(self.provider_user)
        for next_status in ["ACCEPTED", "ARRIVED", "COMPLETED"]:
            self.client.post(
                f"/provider/bookings/{booking.reference_number}/action/",
                {"status": next_status, "note": f"Step {next_status}"},
            )
        booking.refresh_from_db()
        self.assertEqual(booking.status, Booking.Status.COMPLETED)

        # Customer writes review & downloads PDF invoice
        self.client.force_login(self.customer_user)
        self.client.post(
            f"/bookings/{booking.reference_number}/review/",
            {
                "rating": 5,
                "service_quality_rating": 5,
                "professionalism_rating": 5,
                "punctuality_rating": 5,
                "comment": "Clean and prompt repair!",
            },
        )
        self.assertEqual(Review.objects.filter(booking=booking).count(), 1)
        self.provider_profile.refresh_from_db()
        self.assertEqual(self.provider_profile.average_rating, Decimal("5.00"))

        pdf_resp = self.client.get(f"/bookings/{booking.reference_number}/invoice/?format=pdf")
        self.assertEqual(pdf_resp.status_code, 200)
        self.assertEqual(pdf_resp["Content-Type"], "application/pdf")

    def test_cancellation_refund_complaints_chat_and_reports(self):
        tomorrow = (timezone.localdate() + timedelta(days=2)).isoformat()
        self.client.force_login(self.customer_user)
        self.client.post(
            f"/Book/?pid={self.provider_profile.id}",
            {
                "provider_id": self.provider_profile.id,
                "service_id": self.service.id,
                "preferred_date": tomorrow,
                "time_slot_start": "14:00",
                "address_id": self.customer_addr.id,
                "problem_description": "Sink choke",
                "payment_method": "ONLINE",
                "submission_token": "tok789",
            },
        )
        booking = Booking.objects.get(submission_token="tok789")
        self.client.post(f"/bookings/{booking.reference_number}/pay/", {"method": "ONLINE"})

        # Customer cancels -> triggers REFUND_PENDING + Refund record
        self.client.post(f"/bookings/{booking.reference_number}/cancel/", {"reason": "Plans changed"})
        booking.refresh_from_db()
        self.assertEqual(booking.status, Booking.Status.REFUND_PENDING)
        refund = Refund.objects.get(booking=booking)

        # Customer raises complaint and sends chat message
        self.client.post("/customer/complaints/", {"booking": booking.id, "category": "OTHER", "description": "Need refund status"})
        self.assertEqual(Complaint.objects.count(), 1)

        conv = Conversation.objects.create(booking=booking, customer=self.customer_user, provider=self.provider_user)
        chat_resp = self.client.post(
            f"/api/chat/{conv.id}/send/",
            data=json.dumps({"message": "Hello provider"}),
            content_type="application/json",
        )
        self.assertEqual(chat_resp.status_code, 200)
        self.assertTrue(Notification.objects.filter(user=self.provider_user, notification_type="CHAT").exists())

        # Admin processes refund & exports CSV report
        self.client.force_login(self.admin_user)
        self.client.post("/admin-portal/refunds/", {"refund_id": refund.id, "decision": "approve"})
        booking.refresh_from_db()
        self.assertEqual(booking.status, Booking.Status.REFUNDED)

        csv_resp = self.client.get("/admin-portal/reports/?type=cancellations&export=csv")
        self.assertEqual(csv_resp.status_code, 200)
        self.assertIn("text/csv", csv_resp["Content-Type"])
        self.assertIn(booking.reference_number, csv_resp.content.decode("utf-8"))

    def test_upload_validation_rejects_non_image_upload(self):
        self.client.force_login(self.provider_user)
        bad_file = SimpleUploadedFile("malware.exe", b"MZBAD", content_type="application/octet-stream")
        resp = self.client.post("/provider/kyc/", {"document_type": "AADHAAR", "file": bad_file})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(ProviderDocument.objects.count(), 0)
