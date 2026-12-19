"""Django Forms with server-side validation for Customer, Provider, and Admin flows."""

from decimal import Decimal
from django import forms
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError

from .models import (
    Booking,
    Complaint,
    Coupon,
    CustomerAddress,
    PlatformSettings,
    ProviderAvailability,
    ProviderDocument,
    ProviderProfile,
    ProviderServiceArea,
    ProviderTimeSlot,
    Review,
    Service,
    ServiceCategory,
    SupportTicket,
    User,
)
from .services.location_service import DISTRICT_CHOICES, normalize_district


def _apply_bs_classes(form):
    """Apply Bootstrap 5 classes to all form widgets uniformly."""
    for field in form.fields.values():
        widget = field.widget
        if isinstance(widget, (forms.CheckboxInput, forms.CheckboxSelectMultiple, forms.RadioSelect)):
            if isinstance(widget, forms.CheckboxInput):
                widget.attrs.setdefault("class", "form-check-input")
        elif isinstance(widget, forms.Select):
            widget.attrs.setdefault("class", "form-select")
        else:
            widget.attrs.setdefault("class", "form-control")


class CustomerRegistrationForm(forms.Form):
    full_name = forms.CharField(max_length=150)
    email = forms.EmailField(max_length=191)
    mobile = forms.RegexField(regex=r"^\d{10}$", error_messages={"invalid": "Enter a 10-digit mobile number."})
    password = forms.CharField(widget=forms.PasswordInput)
    confirm_password = forms.CharField(widget=forms.PasswordInput)
    address_line = forms.CharField(max_length=255)
    district = forms.ChoiceField(choices=[(d, d) for d in DISTRICT_CHOICES])
    town = forms.CharField(max_length=100, required=False)
    village = forms.CharField(max_length=100, required=False)
    area = forms.CharField(max_length=120, required=False)
    pincode = forms.RegexField(regex=r"^\d{6}$", error_messages={"invalid": "Enter a valid 6-digit pincode."})
    terms_accepted = forms.BooleanField(required=True, label="I accept the Terms & Conditions and Privacy Policy")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _apply_bs_classes(self)

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise ValidationError("An account with this email already exists.")
        return email

    def clean_mobile(self):
        mobile = self.cleaned_data["mobile"].strip()
        if User.objects.filter(mobile=mobile).exists():
            raise ValidationError("An account with this mobile number already exists.")
        return mobile

    def clean(self):
        cleaned = super().clean()
        pwd = cleaned.get("password")
        confirm = cleaned.get("confirm_password")
        if pwd and confirm and pwd != confirm:
            self.add_error("confirm_password", "Passwords do not match.")
        if pwd:
            validate_password(pwd)
        return cleaned


class LoginForm(forms.Form):
    identifier = forms.CharField(max_length=191, label="Email, Mobile, or Username")
    password = forms.CharField(widget=forms.PasswordInput)
    remember_me = forms.BooleanField(required=False, initial=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _apply_bs_classes(self)


class CustomerProfileForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ["full_name", "email", "mobile", "profile_image"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _apply_bs_classes(self)

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exclude(pk=self.instance.pk).exists():
            raise ValidationError("This email is already in use.")
        return email

    def clean_mobile(self):
        mobile = self.cleaned_data["mobile"].strip()
        if User.objects.filter(mobile=mobile).exclude(pk=self.instance.pk).exists():
            raise ValidationError("This mobile number is already in use.")
        return mobile


class CustomerAddressForm(forms.ModelForm):
    district = forms.ChoiceField(choices=[(d, d) for d in DISTRICT_CHOICES])

    class Meta:
        model = CustomerAddress
        fields = ["label", "address_line", "state", "district", "town", "village", "area", "pincode", "latitude", "longitude", "is_default"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _apply_bs_classes(self)


class ProviderRegistrationForm(forms.Form):
    full_name = forms.CharField(max_length=150)
    email = forms.EmailField(max_length=191)
    mobile = forms.RegexField(regex=r"^\d{10}$", error_messages={"invalid": "Enter a 10-digit mobile number."})
    password = forms.CharField(widget=forms.PasswordInput)
    confirm_password = forms.CharField(widget=forms.PasswordInput)
    profile_image = forms.ImageField(required=False)
    address_line = forms.CharField(max_length=255)
    district = forms.ChoiceField(choices=[(d, d) for d in DISTRICT_CHOICES])
    town = forms.CharField(max_length=100, required=False)
    village = forms.CharField(max_length=100, required=False)
    area = forms.CharField(max_length=120, required=False)
    pincode = forms.RegexField(regex=r"^\d{6}$", error_messages={"invalid": "Enter a valid 6-digit pincode."})
    experience_years = forms.IntegerField(min_value=0, max_value=60, initial=1)
    skills = forms.CharField(max_length=255)
    categories = forms.ModelMultipleChoiceField(
        queryset=ServiceCategory.objects.filter(is_active=True, is_deleted=False),
        widget=forms.CheckboxSelectMultiple,
        required=True,
    )
    service_description = forms.CharField(widget=forms.Textarea(attrs={"rows": 3}))
    document_type = forms.ChoiceField(choices=ProviderDocument.DocType.choices, required=False)
    document_number = forms.CharField(max_length=80, required=False)
    document_file = forms.FileField(required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _apply_bs_classes(self)

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise ValidationError("An account with this email already exists.")
        return email

    def clean_mobile(self):
        mobile = self.cleaned_data["mobile"].strip()
        if User.objects.filter(mobile=mobile).exists():
            raise ValidationError("An account with this mobile number already exists.")
        return mobile

    def clean(self):
        cleaned = super().clean()
        pwd = cleaned.get("password")
        confirm = cleaned.get("confirm_password")
        if pwd and confirm and pwd != confirm:
            self.add_error("confirm_password", "Passwords do not match.")
        if pwd:
            validate_password(pwd)
        return cleaned


class ProviderProfileForm(forms.ModelForm):
    full_name = forms.CharField(max_length=150)
    email = forms.EmailField(max_length=191)
    mobile = forms.RegexField(regex=r"^\d{10}$")
    profile_image = forms.ImageField(required=False)
    district = forms.ChoiceField(choices=[(d, d) for d in DISTRICT_CHOICES])

    class Meta:
        model = ProviderProfile
        fields = [
            "service_description",
            "skills",
            "experience_years",
            "is_available",
            "address_line",
            "district",
            "town",
            "village",
            "area",
            "pincode",
        ]

    def __init__(self, *args, user=None, **kwargs):
        self.user_instance = user
        super().__init__(*args, **kwargs)
        if user:
            self.fields["full_name"].initial = user.full_name
            self.fields["email"].initial = user.email
            self.fields["mobile"].initial = user.mobile
        _apply_bs_classes(self)


class ProviderDocumentForm(forms.ModelForm):
    class Meta:
        model = ProviderDocument
        fields = ["document_type", "document_number", "file"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _apply_bs_classes(self)


class ProviderServiceAreaForm(forms.ModelForm):
    district = forms.ChoiceField(choices=[(d, d) for d in DISTRICT_CHOICES])

    class Meta:
        model = ProviderServiceArea
        fields = ["state", "district", "town", "village", "area", "pincode", "radius_km", "is_active"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _apply_bs_classes(self)


class ProviderAvailabilityForm(forms.ModelForm):
    class Meta:
        model = ProviderAvailability
        fields = ["day_of_week", "is_working", "start_time", "end_time", "break_start", "break_end", "max_bookings_per_slot"]
        widgets = {
            "start_time": forms.TimeInput(attrs={"type": "time"}),
            "end_time": forms.TimeInput(attrs={"type": "time"}),
            "break_start": forms.TimeInput(attrs={"type": "time"}),
            "break_end": forms.TimeInput(attrs={"type": "time"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _apply_bs_classes(self)


class ProviderTimeSlotForm(forms.ModelForm):
    class Meta:
        model = ProviderTimeSlot
        fields = ["date", "start_time", "end_time", "is_holiday", "is_available", "capacity", "note"]
        widgets = {
            "date": forms.DateInput(attrs={"type": "date"}),
            "start_time": forms.TimeInput(attrs={"type": "time"}),
            "end_time": forms.TimeInput(attrs={"type": "time"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _apply_bs_classes(self)


class ServiceCategoryForm(forms.ModelForm):
    class Meta:
        model = ServiceCategory
        fields = ["name", "description", "image", "is_active", "display_order"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _apply_bs_classes(self)


class ServiceForm(forms.ModelForm):
    class Meta:
        model = Service
        fields = ["category", "name", "description", "starting_price", "estimated_duration_minutes", "image", "is_active"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _apply_bs_classes(self)


class CouponForm(forms.ModelForm):
    class Meta:
        model = Coupon
        fields = ["code", "description", "discount_type", "discount_value", "max_discount", "min_booking_amount", "expiry_date", "usage_limit", "per_user_limit", "is_active"]
        widgets = {"expiry_date": forms.DateInput(attrs={"type": "date"})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _apply_bs_classes(self)


class PlatformSettingsForm(forms.ModelForm):
    class Meta:
        model = PlatformSettings
        fields = [
            "site_name",
            "default_commission_percent",
            "tax_percent",
            "cancellation_window_hours",
            "cancellation_fee_percent",
            "payment_gateway_mode",
            "support_email",
            "support_phone",
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _apply_bs_classes(self)


class ReviewForm(forms.ModelForm):
    class Meta:
        model = Review
        fields = ["rating", "service_quality_rating", "professionalism_rating", "punctuality_rating", "comment", "image"]
        widgets = {
            "rating": forms.Select(choices=[(i, f"{i} Star{'s' if i > 1 else ''}") for i in range(5, 0, -1)]),
            "service_quality_rating": forms.Select(choices=[(i, f"{i}/5") for i in range(5, 0, -1)]),
            "professionalism_rating": forms.Select(choices=[(i, f"{i}/5") for i in range(5, 0, -1)]),
            "punctuality_rating": forms.Select(choices=[(i, f"{i}/5") for i in range(5, 0, -1)]),
            "comment": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _apply_bs_classes(self)


class ComplaintForm(forms.ModelForm):
    class Meta:
        model = Complaint
        fields = ["booking", "category", "description", "attachment"]
        widgets = {"description": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        if user:
            self.fields["booking"].queryset = Booking.objects.filter(customer=user).select_related("service", "provider__user")
        _apply_bs_classes(self)


class SupportTicketForm(forms.ModelForm):
    class Meta:
        model = SupportTicket
        fields = ["subject", "category", "message"]
        widgets = {"message": forms.Textarea(attrs={"rows": 4})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _apply_bs_classes(self)
