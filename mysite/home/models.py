"""Normalized relational database models for HomeService (29 entities)."""

from decimal import Decimal
from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models
from django.utils.text import slugify

from .storage import protected_storage
from .validators import validate_document_file, validate_image_file


phone_validator = RegexValidator(r"^[6-9]\d{9}$|^\d{10}$", "Enter a valid 10-digit mobile number.")
pincode_validator = RegexValidator(r"^\d{6}$", "Enter a valid 6-digit pincode.")


class TimeStampedModel(models.Model):
    """Abstract base providing creation and update timestamps."""

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


# 1. User
class User(AbstractUser):
    """Custom user supporting Customer, Service Provider, and Admin roles."""

    class Role(models.TextChoices):
        CUSTOMER = "CUSTOMER", "Customer"
        PROVIDER = "PROVIDER", "Service Provider"
        ADMIN = "ADMIN", "Admin"

    role = models.CharField(max_length=20, choices=Role.choices, default=Role.CUSTOMER, db_index=True)
    full_name = models.CharField(max_length=150)
    email = models.EmailField(max_length=191, unique=True)
    mobile = models.CharField(max_length=15, unique=True, validators=[phone_validator])
    profile_image = models.ImageField(
        upload_to="profiles/",
        blank=True,
        null=True,
        validators=[validate_image_file],
    )
    is_email_verified = models.BooleanField(default=False)
    is_mobile_verified = models.BooleanField(default=False)
    requires_password_reset = models.BooleanField(default=False)
    legacy_password_hash_pending = models.CharField(max_length=128, blank=True, default="")
    failed_login_attempts = models.PositiveSmallIntegerField(default=0)
    locked_until = models.DateTimeField(blank=True, null=True)
    is_deleted = models.BooleanField(default=False, db_index=True)
    deleted_at = models.DateTimeField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["role", "is_active"]),
        ]

    def save(self, *args, **kwargs):
        if self.is_superuser:
            self.role = self.Role.ADMIN
        if not self.full_name:
            self.full_name = self.get_full_name() or self.username
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.full_name} ({self.role})"


# 2. CustomerProfile
class CustomerProfile(TimeStampedModel):
    """Extended profile data for customer accounts."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="customer_profile")
    default_address = models.CharField(max_length=255, blank=True)
    default_state = models.CharField(max_length=100, default="Tamil Nadu")
    default_district = models.CharField(max_length=100, blank=True, db_index=True)
    default_town = models.CharField(max_length=100, blank=True)
    default_village = models.CharField(max_length=100, blank=True)
    default_area = models.CharField(max_length=120, blank=True)
    default_pincode = models.CharField(max_length=10, blank=True, validators=[pincode_validator])
    terms_accepted = models.BooleanField(default=False)
    terms_accepted_at = models.DateTimeField(blank=True, null=True)

    def __str__(self):
        return f"Customer: {self.user.full_name}"


# 3. ProviderProfile
class ProviderProfile(TimeStampedModel):
    """Service provider profile, KYC verification state, and rating summary."""

    class VerificationStatus(models.TextChoices):
        NOT_SUBMITTED = "NOT_SUBMITTED", "Not Submitted"
        PENDING = "PENDING", "Pending Review"
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Rejected"
        RESUBMISSION_REQUIRED = "RESUBMISSION_REQUIRED", "Resubmission Required"

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="provider_profile")
    service_description = models.TextField(blank=True)
    skills = models.CharField(max_length=255, blank=True)
    experience_years = models.PositiveSmallIntegerField(default=0)
    verification_status = models.CharField(
        max_length=30,
        choices=VerificationStatus.choices,
        default=VerificationStatus.NOT_SUBMITTED,
        db_index=True,
    )
    verification_notes = models.TextField(blank=True)
    verified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="verified_providers",
    )
    verified_at = models.DateTimeField(blank=True, null=True)
    is_available = models.BooleanField(default=True, db_index=True)
    average_rating = models.DecimalField(max_digits=3, decimal_places=2, default=Decimal("0.00"))
    total_reviews = models.PositiveIntegerField(default=0)
    address_line = models.CharField(max_length=255, blank=True)
    country = models.CharField(max_length=80, default="India")
    state = models.CharField(max_length=100, default="Tamil Nadu", db_index=True)
    district = models.CharField(max_length=100, blank=True, db_index=True)
    town = models.CharField(max_length=100, blank=True)
    village = models.CharField(max_length=100, blank=True)
    area = models.CharField(max_length=120, blank=True)
    pincode = models.CharField(max_length=10, blank=True, db_index=True)
    latitude = models.DecimalField(max_digits=9, decimal_places=6, blank=True, null=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, blank=True, null=True)
    is_deleted = models.BooleanField(default=False, db_index=True)

    class Meta:
        indexes = [
            models.Index(fields=["verification_status", "is_available", "district"]),
        ]

    @property
    def is_verified(self) -> bool:
        return self.verification_status == self.VerificationStatus.APPROVED

    def recalculate_rating(self) -> None:
        agg = self.reviews.filter(is_hidden=False).aggregate(
            avg=models.Avg("rating"),
            cnt=models.Count("id"),
        )
        self.average_rating = round(Decimal(agg["avg"] or 0), 2)
        self.total_reviews = agg["cnt"] or 0
        self.save(update_fields=["average_rating", "total_reviews", "updated_at"])

    def __str__(self):
        return f"Provider: {self.user.full_name} ({self.verification_status})"


# 4. ProviderDocument
class ProviderDocument(TimeStampedModel):
    """Protected government identity and qualification documents for KYC."""

    class DocType(models.TextChoices):
        AADHAAR = "AADHAAR", "Aadhaar Card"
        PAN = "PAN", "PAN Card"
        DRIVING_LICENSE = "DRIVING_LICENSE", "Driving License"
        CERTIFICATE = "CERTIFICATE", "Skill Certificate"
        OTHER = "OTHER", "Other Document"

    class DocStatus(models.TextChoices):
        PENDING = "PENDING", "Pending"
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Rejected"
        RESUBMISSION_REQUIRED = "RESUBMISSION_REQUIRED", "Resubmission Required"

    provider = models.ForeignKey(ProviderProfile, on_delete=models.CASCADE, related_name="documents")
    document_type = models.CharField(max_length=30, choices=DocType.choices, default=DocType.AADHAAR)
    document_number = models.CharField(max_length=80, blank=True)
    file = models.FileField(
        upload_to="kyc_docs/",
        storage=protected_storage,
        validators=[validate_document_file],
    )
    status = models.CharField(max_length=30, choices=DocStatus.choices, default=DocStatus.PENDING)
    admin_remarks = models.TextField(blank=True)
    reviewed_at = models.DateTimeField(blank=True, null=True)

    def __str__(self):
        return f"{self.provider.user.full_name} - {self.document_type}"


# 5. ServiceCategory
class ServiceCategory(TimeStampedModel):
    """Top-level home service category (e.g., Plumbing, Electrical, AC Repair)."""

    name = models.CharField(max_length=120, unique=True)
    slug = models.SlugField(max_length=140, unique=True, blank=True)
    description = models.TextField(blank=True)
    image = models.ImageField(
        upload_to="categories/",
        blank=True,
        null=True,
        validators=[validate_image_file],
    )
    legacy_image_path = models.CharField(max_length=255, blank=True)
    is_active = models.BooleanField(default=True, db_index=True)
    display_order = models.PositiveSmallIntegerField(default=0)
    is_deleted = models.BooleanField(default=False, db_index=True)

    class Meta:
        ordering = ["display_order", "name"]
        verbose_name_plural = "Service Categories"

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


# 6. Service
class Service(TimeStampedModel):
    """Individual bookable service belonging to a ServiceCategory."""

    category = models.ForeignKey(ServiceCategory, on_delete=models.PROTECT, related_name="services")
    name = models.CharField(max_length=150)
    slug = models.SlugField(max_length=170, unique=True, blank=True)
    description = models.TextField(blank=True)
    starting_price = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("299.00"))
    estimated_duration_minutes = models.PositiveIntegerField(default=60)
    image = models.ImageField(
        upload_to="services/",
        blank=True,
        null=True,
        validators=[validate_image_file],
    )
    legacy_image_path = models.CharField(max_length=255, blank=True)
    is_active = models.BooleanField(default=True, db_index=True)
    is_deleted = models.BooleanField(default=False, db_index=True)

    class Meta:
        ordering = ["category__display_order", "name"]
        constraints = [
            models.UniqueConstraint(fields=["category", "name"], name="uniq_service_per_category"),
        ]

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(f"{self.category.name}-{self.name}")[:160]
            self.slug = base
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.name} ({self.category.name})"


# 7. ProviderService
class ProviderService(TimeStampedModel):
    """Many-to-many link with provider-specific pricing for each service offered."""

    provider = models.ForeignKey(ProviderProfile, on_delete=models.CASCADE, related_name="offered_services")
    service = models.ForeignKey(Service, on_delete=models.PROTECT, related_name="provider_offerings")
    custom_price = models.DecimalField(max_digits=10, decimal_places=2)
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["provider", "service"], name="uniq_provider_service"),
        ]

    def __str__(self):
        return f"{self.provider.user.full_name} -> {self.service.name} (₹{self.custom_price})"


# 8. CustomerAddress
class CustomerAddress(TimeStampedModel):
    """Saved customer service addresses with Tamil Nadu & national location hierarchy."""

    customer = models.ForeignKey(CustomerProfile, on_delete=models.CASCADE, related_name="addresses")
    label = models.CharField(max_length=50, default="Home")
    address_line = models.CharField(max_length=255)
    country = models.CharField(max_length=80, default="India")
    state = models.CharField(max_length=100, default="Tamil Nadu")
    district = models.CharField(max_length=100, db_index=True)
    town = models.CharField(max_length=100, blank=True)
    village = models.CharField(max_length=100, blank=True)
    area = models.CharField(max_length=120, blank=True)
    pincode = models.CharField(max_length=10, validators=[pincode_validator])
    latitude = models.DecimalField(max_digits=9, decimal_places=6, blank=True, null=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, blank=True, null=True)
    is_default = models.BooleanField(default=False)
    is_deleted = models.BooleanField(default=False)

    def formatted_address(self) -> str:
        parts = [self.address_line, self.area, self.village, self.town, self.district, self.state, self.pincode]
        return ", ".join(p for p in parts if p)

    def __str__(self):
        return f"{self.label}: {self.district} - {self.pincode}"


# 9. ProviderServiceArea
class ProviderServiceArea(TimeStampedModel):
    """Geographic coverage areas served by a provider."""

    provider = models.ForeignKey(ProviderProfile, on_delete=models.CASCADE, related_name="service_areas")
    country = models.CharField(max_length=80, default="India")
    state = models.CharField(max_length=100, default="Tamil Nadu", db_index=True)
    district = models.CharField(max_length=100, db_index=True)
    town = models.CharField(max_length=100, blank=True, db_index=True)
    village = models.CharField(max_length=100, blank=True)
    area = models.CharField(max_length=120, blank=True, db_index=True)
    pincode = models.CharField(max_length=10, blank=True, db_index=True)
    latitude = models.DecimalField(max_digits=9, decimal_places=6, blank=True, null=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, blank=True, null=True)
    radius_km = models.PositiveSmallIntegerField(default=15)
    is_active = models.BooleanField(default=True)

    class Meta:
        indexes = [
            models.Index(fields=["state", "district", "is_active"]),
            models.Index(fields=["pincode", "is_active"]),
        ]

    def __str__(self):
        return f"{self.provider.user.full_name} - {self.district} ({self.area or self.town or 'All'})"


# 10. ProviderAvailability
class ProviderAvailability(TimeStampedModel):
    """Weekly recurring schedule for a service provider."""

    DAYS_OF_WEEK = [
        (0, "Monday"),
        (1, "Tuesday"),
        (2, "Wednesday"),
        (3, "Thursday"),
        (4, "Friday"),
        (5, "Saturday"),
        (6, "Sunday"),
    ]

    provider = models.ForeignKey(ProviderProfile, on_delete=models.CASCADE, related_name="weekly_availability")
    day_of_week = models.PositiveSmallIntegerField(choices=DAYS_OF_WEEK)
    is_working = models.BooleanField(default=True)
    start_time = models.TimeField(default="09:00")
    end_time = models.TimeField(default="19:00")
    break_start = models.TimeField(blank=True, null=True)
    break_end = models.TimeField(blank=True, null=True)
    max_bookings_per_slot = models.PositiveSmallIntegerField(default=1)

    class Meta:
        ordering = ["day_of_week"]
        constraints = [
            models.UniqueConstraint(fields=["provider", "day_of_week"], name="uniq_provider_weekday"),
        ]

    def __str__(self):
        return f"{self.provider.user.full_name} - {self.get_day_of_week_display()}"


# 11. ProviderTimeSlot
class ProviderTimeSlot(TimeStampedModel):
    """Date-specific slot capacity, overrides, and holiday blocks."""

    provider = models.ForeignKey(ProviderProfile, on_delete=models.CASCADE, related_name="time_slots")
    date = models.DateField(db_index=True)
    start_time = models.TimeField()
    end_time = models.TimeField()
    is_holiday = models.BooleanField(default=False)
    is_available = models.BooleanField(default=True)
    capacity = models.PositiveSmallIntegerField(default=1)
    booked_count = models.PositiveSmallIntegerField(default=0)
    note = models.CharField(max_length=150, blank=True)

    class Meta:
        ordering = ["date", "start_time"]
        constraints = [
            models.UniqueConstraint(fields=["provider", "date", "start_time"], name="uniq_provider_slot"),
        ]

    def __str__(self):
        return f"{self.provider.user.full_name} {self.date} {self.start_time}-{self.end_time}"


# 26. Coupon (placed before Booking for FK)
class Coupon(TimeStampedModel):
    """Promotional discount coupon with per-user and global usage controls."""

    class DiscountType(models.TextChoices):
        PERCENTAGE = "PERCENTAGE", "Percentage"
        FIXED = "FIXED", "Fixed Amount"

    code = models.CharField(max_length=40, unique=True)
    description = models.CharField(max_length=200, blank=True)
    discount_type = models.CharField(max_length=20, choices=DiscountType.choices, default=DiscountType.PERCENTAGE)
    discount_value = models.DecimalField(max_digits=10, decimal_places=2)
    max_discount = models.DecimalField(max_digits=10, decimal_places=2, blank=True, null=True)
    min_booking_amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    expiry_date = models.DateField(blank=True, null=True)
    usage_limit = models.PositiveIntegerField(default=100)
    per_user_limit = models.PositiveSmallIntegerField(default=1)
    used_count = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True, db_index=True)

    def save(self, *args, **kwargs):
        self.code = self.code.strip().upper()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.code} ({self.discount_value})"


# 12. Booking
class Booking(TimeStampedModel):
    """Core service booking lifecycle record with server-calculated financials."""

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        ACCEPTED = "ACCEPTED", "Accepted"
        REJECTED = "REJECTED", "Rejected"
        CONFIRMED = "CONFIRMED", "Confirmed"
        PROVIDER_ASSIGNED = "PROVIDER_ASSIGNED", "Provider Assigned"
        ON_THE_WAY = "ON_THE_WAY", "On the Way"
        ARRIVED = "ARRIVED", "Arrived"
        IN_PROGRESS = "IN_PROGRESS", "In Progress"
        COMPLETED = "COMPLETED", "Completed"
        CANCELLED = "CANCELLED", "Cancelled"
        REFUND_PENDING = "REFUND_PENDING", "Refund Pending"
        REFUNDED = "REFUNDED", "Refunded"

    class PaymentMethod(models.TextChoices):
        CASH = "CASH", "Cash on Completion"
        ONLINE = "ONLINE", "Online Payment"

    ACTIVE_SLOT_STATUSES = {
        Status.PENDING,
        Status.ACCEPTED,
        Status.CONFIRMED,
        Status.PROVIDER_ASSIGNED,
        Status.ON_THE_WAY,
        Status.ARRIVED,
        Status.IN_PROGRESS,
    }

    reference_number = models.CharField(max_length=32, unique=True, db_index=True)
    customer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="customer_bookings")
    provider = models.ForeignKey(ProviderProfile, on_delete=models.PROTECT, related_name="provider_bookings")
    service = models.ForeignKey(Service, on_delete=models.PROTECT, related_name="bookings")
    address = models.ForeignKey(CustomerAddress, on_delete=models.SET_NULL, null=True, blank=True, related_name="bookings")
    service_address_snapshot = models.TextField()
    district = models.CharField(max_length=100, blank=True, db_index=True)
    town = models.CharField(max_length=100, blank=True)
    village = models.CharField(max_length=100, blank=True)
    area = models.CharField(max_length=120, blank=True)
    pincode = models.CharField(max_length=10, blank=True)
    latitude = models.DecimalField(max_digits=9, decimal_places=6, blank=True, null=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, blank=True, null=True)

    preferred_date = models.DateField(db_index=True)
    time_slot_start = models.TimeField()
    time_slot_end = models.TimeField()
    problem_description = models.TextField()
    additional_instructions = models.TextField(blank=True)
    service_notes = models.TextField(blank=True)

    status = models.CharField(max_length=25, choices=Status.choices, default=Status.PENDING, db_index=True)
    rejection_reason = models.TextField(blank=True)
    cancellation_reason = models.TextField(blank=True)
    cancelled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="cancelled_bookings",
    )

    estimated_amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    discount_amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    tax_amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    final_amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    platform_commission_amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    provider_net_amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    coupon = models.ForeignKey(Coupon, on_delete=models.SET_NULL, null=True, blank=True, related_name="bookings")
    payment_method = models.CharField(max_length=15, choices=PaymentMethod.choices, default=PaymentMethod.CASH)
    completion_confirmed_by_customer = models.BooleanField(default=False)
    submission_token = models.CharField(max_length=64, blank=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["provider", "preferred_date", "time_slot_start", "status"]),
            models.Index(fields=["customer", "status"]),
        ]

    @property
    def can_cancel(self) -> bool:
        return self.status in {self.Status.PENDING, self.Status.ACCEPTED, self.Status.CONFIRMED, self.Status.PROVIDER_ASSIGNED}

    @property
    def can_reschedule(self) -> bool:
        return self.status in {self.Status.PENDING, self.Status.ACCEPTED, self.Status.CONFIRMED}

    @property
    def can_review(self) -> bool:
        return self.status == self.Status.COMPLETED and not hasattr(self, "review")

    def __str__(self):
        return f"{self.reference_number} ({self.service.name} - {self.status})"


# 13. BookingStatusHistory
class BookingStatusHistory(models.Model):
    """Immutable audit trail of booking state transitions."""

    booking = models.ForeignKey(Booking, on_delete=models.CASCADE, related_name="status_history")
    previous_status = models.CharField(max_length=25, blank=True)
    new_status = models.CharField(max_length=25)
    changed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]


# 14. BookingAttachment
class BookingAttachment(models.Model):
    """Issue photos uploaded by customer and before/after photos uploaded by provider."""

    class AttachmentType(models.TextChoices):
        CUSTOMER_ISSUE = "CUSTOMER_ISSUE", "Customer Issue Photo"
        BEFORE_SERVICE = "BEFORE_SERVICE", "Before Service Photo"
        AFTER_SERVICE = "AFTER_SERVICE", "After Service Photo"

    booking = models.ForeignKey(Booking, on_delete=models.CASCADE, related_name="attachments")
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    attachment_type = models.CharField(max_length=20, choices=AttachmentType.choices)
    file = models.ImageField(upload_to="booking_attachments/", validators=[validate_image_file])
    caption = models.CharField(max_length=150, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


# 15. Payment
class Payment(TimeStampedModel):
    """Payment transaction records (cash or online gateway)."""

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        SUCCESS = "SUCCESS", "Success"
        FAILED = "FAILED", "Failed"
        REFUND_REQUESTED = "REFUND_REQUESTED", "Refund Requested"
        REFUNDED = "REFUNDED", "Refunded"

    booking = models.ForeignKey(Booking, on_delete=models.PROTECT, related_name="payments")
    transaction_reference = models.CharField(max_length=64, unique=True, db_index=True)
    gateway_name = models.CharField(max_length=50, default="CASH")
    payment_method = models.CharField(max_length=20, default="CASH")
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    status = models.CharField(max_length=25, choices=Status.choices, default=Status.PENDING, db_index=True)
    is_test_mode = models.BooleanField(default=True)
    gateway_response_code = models.CharField(max_length=64, blank=True)
    paid_at = models.DateTimeField(blank=True, null=True)

    def __str__(self):
        return f"{self.transaction_reference} ({self.status})"


# 16. Refund
class Refund(TimeStampedModel):
    """Refund requests and processing log linked to a payment and booking."""

    class Status(models.TextChoices):
        REQUESTED = "REQUESTED", "Requested"
        APPROVED = "APPROVED", "Approved"
        PROCESSED = "PROCESSED", "Processed"
        REJECTED = "REJECTED", "Rejected"

    payment = models.ForeignKey(Payment, on_delete=models.PROTECT, related_name="refunds")
    booking = models.ForeignKey(Booking, on_delete=models.PROTECT, related_name="refunds")
    refund_reference = models.CharField(max_length=64, unique=True)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    reason = models.TextField()
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.REQUESTED, db_index=True)
    processed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    processed_at = models.DateTimeField(blank=True, null=True)


# 17. ProviderPayout
class ProviderPayout(TimeStampedModel):
    """Settlement payouts to providers after platform commission deduction."""

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        PROCESSING = "PROCESSING", "Processing"
        COMPLETED = "COMPLETED", "Completed"

    provider = models.ForeignKey(ProviderProfile, on_delete=models.PROTECT, related_name="payouts")
    payout_reference = models.CharField(max_length=64, unique=True)
    gross_amount = models.DecimalField(max_digits=10, decimal_places=2)
    commission_amount = models.DecimalField(max_digits=10, decimal_places=2)
    net_amount = models.DecimalField(max_digits=10, decimal_places=2)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING, db_index=True)
    period_start = models.DateField()
    period_end = models.DateField()
    paid_at = models.DateTimeField(blank=True, null=True)
    notes = models.TextField(blank=True)


# 18. Invoice
class Invoice(TimeStampedModel):
    """Generated tax invoice for a booking."""

    booking = models.OneToOneField(Booking, on_delete=models.CASCADE, related_name="invoice")
    invoice_number = models.CharField(max_length=40, unique=True)
    subtotal = models.DecimalField(max_digits=10, decimal_places=2)
    discount_amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    tax_amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    total_amount = models.DecimalField(max_digits=10, decimal_places=2)
    issued_at = models.DateTimeField(auto_now_add=True)


# 19. Review
class Review(TimeStampedModel):
    """Verified customer review linked to a completed booking."""

    booking = models.OneToOneField(Booking, on_delete=models.SET_NULL, null=True, blank=True, related_name="review")
    customer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="reviews_written")
    provider = models.ForeignKey(ProviderProfile, on_delete=models.CASCADE, related_name="reviews")
    service = models.ForeignKey(Service, on_delete=models.SET_NULL, null=True, blank=True, related_name="reviews")
    rating = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(5)])
    service_quality_rating = models.PositiveSmallIntegerField(
        default=5, validators=[MinValueValidator(1), MaxValueValidator(5)]
    )
    professionalism_rating = models.PositiveSmallIntegerField(
        default=5, validators=[MinValueValidator(1), MaxValueValidator(5)]
    )
    punctuality_rating = models.PositiveSmallIntegerField(
        default=5, validators=[MinValueValidator(1), MaxValueValidator(5)]
    )
    comment = models.TextField()
    image = models.ImageField(
        upload_to="reviews/",
        blank=True,
        null=True,
        validators=[validate_image_file],
    )
    is_hidden = models.BooleanField(default=False, db_index=True)
    is_reported = models.BooleanField(default=False)
    moderation_note = models.TextField(blank=True)
    moderated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="moderated_reviews",
    )

    class Meta:
        ordering = ["-created_at"]


# 20. Favourite
class Favourite(models.Model):
    """Customer's saved favourite service providers."""

    customer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="favourites")
    provider = models.ForeignKey(ProviderProfile, on_delete=models.CASCADE, related_name="favourited_by")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["customer", "provider"], name="uniq_customer_favourite"),
        ]


# 21. Complaint
class Complaint(TimeStampedModel):
    """Customer booking complaint with evidence attachment and admin resolution."""

    class Category(models.TextChoices):
        SERVICE_QUALITY = "SERVICE_QUALITY", "Service Quality"
        BEHAVIOUR = "BEHAVIOUR", "Provider Behaviour"
        OVERCHARGING = "OVERCHARGING", "Overcharging / Billing"
        NO_SHOW = "NO_SHOW", "Provider No Show"
        DAMAGE = "DAMAGE", "Property Damage"
        OTHER = "OTHER", "Other"

    class Status(models.TextChoices):
        OPEN = "OPEN", "Open"
        IN_REVIEW = "IN_REVIEW", "In Review"
        RESOLVED = "RESOLVED", "Resolved"
        CLOSED = "CLOSED", "Closed"

    complaint_reference = models.CharField(max_length=40, unique=True)
    booking = models.ForeignKey(Booking, on_delete=models.PROTECT, related_name="complaints")
    customer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="complaints")
    category = models.CharField(max_length=30, choices=Category.choices, default=Category.SERVICE_QUALITY)
    description = models.TextField()
    attachment = models.ImageField(
        upload_to="complaints/",
        blank=True,
        null=True,
        validators=[validate_image_file],
    )
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.OPEN, db_index=True)
    admin_response = models.TextField(blank=True)
    resolved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="resolved_complaints",
    )
    resolved_at = models.DateTimeField(blank=True, null=True)


# 22. SupportTicket
class SupportTicket(TimeStampedModel):
    """General support tickets raised by customers or providers."""

    class Status(models.TextChoices):
        OPEN = "OPEN", "Open"
        IN_PROGRESS = "IN_PROGRESS", "In Progress"
        RESOLVED = "RESOLVED", "Resolved"
        CLOSED = "CLOSED", "Closed"

    ticket_reference = models.CharField(max_length=40, unique=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="support_tickets")
    subject = models.CharField(max_length=150)
    category = models.CharField(max_length=60, default="General")
    message = models.TextField()
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.OPEN, db_index=True)
    admin_reply = models.TextField(blank=True)
    replied_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="replied_tickets",
    )


# 23. Notification
class Notification(models.Model):
    """In-app notifications polled by customers, providers, and admins."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications")
    title = models.CharField(max_length=150)
    message = models.TextField()
    notification_type = models.CharField(max_length=40, default="BOOKING")
    link_url = models.CharField(max_length=255, blank=True)
    is_read = models.BooleanField(default=False, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["user", "is_read"]),
        ]


# 24. Conversation
class Conversation(TimeStampedModel):
    """Direct messaging thread between customer, provider, or support."""

    booking = models.ForeignKey(Booking, on_delete=models.SET_NULL, null=True, blank=True, related_name="conversations")
    customer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="customer_conversations")
    provider = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="provider_conversations",
    )
    subject = models.CharField(max_length=150, default="Booking Chat")
    is_support = models.BooleanField(default=False)


# 25. ChatMessage
class ChatMessage(models.Model):
    """Individual message inside a Conversation."""

    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name="messages")
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="sent_messages")
    message = models.TextField()
    is_read = models.BooleanField(default=False, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["created_at"]


# 27. CouponUsage
class CouponUsage(models.Model):
    """Tracks per-user redemption of coupons."""

    coupon = models.ForeignKey(Coupon, on_delete=models.CASCADE, related_name="usages")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="coupon_usages")
    booking = models.ForeignKey(Booking, on_delete=models.CASCADE, related_name="coupon_usages")
    discount_applied = models.DecimalField(max_digits=10, decimal_places=2)
    used_at = models.DateTimeField(auto_now_add=True)


# 28. PlatformSettings
class PlatformSettings(TimeStampedModel):
    """Singleton-style platform configuration for commission, tax, and policies."""

    site_name = models.CharField(max_length=120, default="24X7 Local Home Service")
    default_commission_percent = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("15.00"))
    tax_percent = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("18.00"))
    cancellation_window_hours = models.PositiveSmallIntegerField(default=2)
    cancellation_fee_percent = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("10.00"))
    payment_gateway_mode = models.CharField(max_length=30, default="TEST_GATEWAY")
    support_email = models.EmailField(default="support@homeservice.local")
    support_phone = models.CharField(max_length=20, default="1800-000-247")

    @classmethod
    def get_solo(cls) -> "PlatformSettings":
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj


# 29. AdminAuditLog
class AdminAuditLog(models.Model):
    """Immutable audit log for all administrative actions."""

    admin_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="audit_logs",
    )
    action = models.CharField(max_length=100, db_index=True)
    target_model = models.CharField(max_length=80)
    target_id = models.CharField(max_length=64)
    previous_value = models.TextField(blank=True)
    new_value = models.TextField(blank=True)
    ip_address = models.GenericIPAddressField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
