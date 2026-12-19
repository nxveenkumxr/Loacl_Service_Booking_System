"""Authentication views for Customer, Provider, and Admin portals."""

from datetime import time, timedelta
from decimal import Decimal
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache

from ..forms import CustomerRegistrationForm, LoginForm, ProviderRegistrationForm
from ..models import (
    CustomerAddress,
    CustomerProfile,
    ProviderAvailability,
    ProviderDocument,
    ProviderProfile,
    ProviderService,
    ProviderServiceArea,
    Service,
    User,
)
from ..services.location_service import get_district_coords, normalize_district


MAX_FAILED_ATTEMPTS = 5
LOCKOUT_MINUTES = 15


def _generate_unique_username(base: str) -> str:
    clean = "".join(ch for ch in (base or "user").lower() if ch.isalnum())[:20] or "user"
    candidate = clean
    idx = 1
    while User.objects.filter(username=candidate).exists():
        candidate = f"{clean}{idx}"
        idx += 1
    return candidate


def _handle_portal_login(request, expected_role: str, template_name: str, success_redirect: str):
    """Shared login flow with lockout protection, role enforcement, and remember-me."""
    if request.user.is_authenticated and request.user.role == expected_role:
        return redirect(success_redirect)

    form = LoginForm(request.POST or None)
    if request.method == "POST":
        # Preserve backwards compatibility with legacy form field names 'uname' & 'pas'
        identifier = (request.POST.get("identifier") or request.POST.get("uname") or "").strip()
        password = request.POST.get("password") or request.POST.get("pas") or ""
        remember_me = bool(request.POST.get("remember_me"))

        if not identifier or not password:
            messages.error(request, "Please enter your email/mobile/username and password.")
            return render(request, template_name, {"form": form, "debug_mode": settings.DEBUG})

        candidate = (
            User.objects.filter(
                Q(email__iexact=identifier) | Q(mobile=identifier) | Q(username__iexact=identifier),
                is_deleted=False,
            ).first()
        )
        if candidate and candidate.locked_until and candidate.locked_until > timezone.now():
            messages.error(request, "Too many failed login attempts. Please try again after 15 minutes.")
            return render(request, template_name, {"form": form, "debug_mode": settings.DEBUG})

        if candidate and candidate.requires_password_reset and not candidate.has_usable_password():
            request.session["legacy_reset_user_id"] = candidate.id
            messages.warning(request, "Please set a new secure password to activate your migrated account.")
            return redirect("legacy_reset")

        user = authenticate(request, username=identifier, password=password)
        if user is None:
            if candidate:
                candidate.failed_login_attempts += 1
                if candidate.failed_login_attempts >= MAX_FAILED_ATTEMPTS:
                    candidate.locked_until = timezone.now() + timedelta(minutes=LOCKOUT_MINUTES)
                candidate.save(update_fields=["failed_login_attempts", "locked_until", "updated_at"])
            messages.error(request, "Invalid credentials. Please try again.")
            return render(request, template_name, {"form": form, "debug_mode": settings.DEBUG})

        if user.role != expected_role and not (expected_role == User.Role.ADMIN and user.is_superuser):
            messages.error(request, f"This login portal is only for {expected_role.title()} accounts.")
            return render(request, template_name, {"form": form, "debug_mode": settings.DEBUG})

        if not user.is_active:
            messages.error(request, "Your account is currently deactivated.")
            return render(request, template_name, {"form": form, "debug_mode": settings.DEBUG})

        user.failed_login_attempts = 0
        user.locked_until = None
        user.save(update_fields=["failed_login_attempts", "locked_until", "updated_at"])

        login(request, user)
        if not remember_me:
            request.session.set_expiry(0)

        messages.success(request, f"Welcome back, {user.full_name}!")
        return redirect(success_redirect)

    return render(request, template_name, {"form": form, "debug_mode": settings.DEBUG})


@never_cache
def customer_login(request):
    return _handle_portal_login(request, User.Role.CUSTOMER, "home/UserLogin.html", "UserHome")


@never_cache
def provider_login(request):
    return _handle_portal_login(request, User.Role.PROVIDER, "home/ServicerLogin.html", "ServicerHome")


@never_cache
def admin_login(request):
    return _handle_portal_login(request, User.Role.ADMIN, "home/AdminLogin.html", "AdminHome")


@never_cache
@transaction.atomic
def customer_register(request):
    """Register a new customer with CustomerProfile and default CustomerAddress."""
    form = CustomerRegistrationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        cd = form.cleaned_data
        username = _generate_unique_username(cd["email"].split("@")[0])
        user = User.objects.create_user(
            username=username,
            email=cd["email"],
            password=cd["password"],
            full_name=cd["full_name"],
            mobile=cd["mobile"],
            role=User.Role.CUSTOMER,
        )
        district = normalize_district(cd["district"])
        coords = get_district_coords(district)
        profile = CustomerProfile.objects.create(
            user=user,
            default_address=cd["address_line"],
            default_district=district,
            default_town=cd.get("town", ""),
            default_village=cd.get("village", ""),
            default_area=cd.get("area", ""),
            default_pincode=cd["pincode"],
            terms_accepted=True,
            terms_accepted_at=timezone.now(),
        )
        CustomerAddress.objects.create(
            customer=profile,
            label="Home",
            address_line=cd["address_line"],
            district=district,
            town=cd.get("town", ""),
            village=cd.get("village", ""),
            area=cd.get("area", ""),
            pincode=cd["pincode"],
            latitude=Decimal(str(coords[0])) if coords else None,
            longitude=Decimal(str(coords[1])) if coords else None,
            is_default=True,
        )
        messages.success(request, "Registration successful! You can now sign in with your email or mobile.")
        return redirect("UserLogin")

    return render(request, "home/NewUser.html", {"form": form})


@never_cache
@transaction.atomic
def provider_register(request):
    """Register a new service provider with KYC submission (Pending Admin approval)."""
    form = ProviderRegistrationForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        cd = form.cleaned_data
        username = _generate_unique_username(cd["email"].split("@")[0])
        user = User.objects.create_user(
            username=username,
            email=cd["email"],
            password=cd["password"],
            full_name=cd["full_name"],
            mobile=cd["mobile"],
            role=User.Role.PROVIDER,
            profile_image=cd.get("profile_image"),
        )
        district = normalize_district(cd["district"])
        coords = get_district_coords(district)
        doc_file = cd.get("document_file")
        kyc_status = (
            ProviderProfile.VerificationStatus.PENDING
            if doc_file
            else ProviderProfile.VerificationStatus.NOT_SUBMITTED
        )
        provider = ProviderProfile.objects.create(
            user=user,
            service_description=cd["service_description"],
            skills=cd["skills"],
            experience_years=cd["experience_years"],
            verification_status=kyc_status,
            is_available=True,
            address_line=cd["address_line"],
            district=district,
            town=cd.get("town", ""),
            village=cd.get("village", ""),
            area=cd.get("area", ""),
            pincode=cd["pincode"],
            latitude=Decimal(str(coords[0])) if coords else None,
            longitude=Decimal(str(coords[1])) if coords else None,
        )
        if doc_file:
            ProviderDocument.objects.create(
                provider=provider,
                document_type=cd.get("document_type") or ProviderDocument.DocType.AADHAAR,
                document_number=cd.get("document_number") or "",
                file=doc_file,
                status=ProviderDocument.DocStatus.PENDING,
            )

        ProviderServiceArea.objects.create(
            provider=provider,
            district=district,
            town=cd.get("town", ""),
            village=cd.get("village", ""),
            area=cd.get("area", ""),
            pincode=cd["pincode"],
            latitude=Decimal(str(coords[0])) if coords else None,
            longitude=Decimal(str(coords[1])) if coords else None,
            radius_km=15,
        )

        services = Service.objects.filter(category__in=cd["categories"], is_active=True, is_deleted=False)
        for svc in services:
            ProviderService.objects.get_or_create(
                provider=provider,
                service=svc,
                defaults={"custom_price": svc.starting_price},
            )

        for dow in range(7):
            ProviderAvailability.objects.create(
                provider=provider,
                day_of_week=dow,
                is_working=(dow != 6),
                start_time=time(9, 0),
                end_time=time(19, 0),
            )

        messages.success(
            request,
            "Provider account created! An Admin will verify your KYC profile before you receive normal bookings.",
        )
        return redirect("ServicerLogin")

    return render(request, "home/NewServicer.html", {"form": form})


def logout_view(request):
    """Securely log out the current user and flush session."""
    logout(request)
    messages.info(request, "You have been logged out securely.")
    return redirect("index")


def forgot_password(request):
    """Allow users to look up their account by email/mobile and reset password securely."""
    if request.method == "POST":
        identifier = (request.POST.get("identifier") or "").strip()
        new_password = request.POST.get("new_password") or ""
        confirm_password = request.POST.get("confirm_password") or ""
        user = User.objects.filter(
            Q(email__iexact=identifier) | Q(mobile=identifier),
            is_deleted=False,
        ).first()
        if not user:
            messages.error(request, "No account found matching that email or mobile.")
            return render(request, "home/forgot_password.html")
        if new_password != confirm_password:
            messages.error(request, "Passwords do not match.")
            return render(request, "home/forgot_password.html")
        try:
            validate_password(new_password, user=user)
        except ValidationError as exc:
            for err in exc.messages:
                messages.error(request, err)
            return render(request, "home/forgot_password.html")
        user.set_password(new_password)
        user.requires_password_reset = False
        user.failed_login_attempts = 0
        user.locked_until = None
        user.save()
        messages.success(request, "Password reset successfully. Please log in with your new password.")
        if user.role == User.Role.PROVIDER:
            return redirect("ServicerLogin")
        if user.role == User.Role.ADMIN:
            return redirect("AdminLogin")
        return redirect("UserLogin")

    return render(request, "home/forgot_password.html")


def legacy_reset(request):
    """Force migrated legacy users without usable password to set a strong PBKDF2 password."""
    user_id = request.session.get("legacy_reset_user_id")
    user = User.objects.filter(pk=user_id, is_deleted=False).first() if user_id else None
    if not user:
        messages.info(request, "Use forgot password or login normally.")
        return redirect("UserLogin")

    if request.method == "POST":
        mobile_check = (request.POST.get("mobile") or "").strip()
        new_password = request.POST.get("new_password") or ""
        confirm_password = request.POST.get("confirm_password") or ""
        if mobile_check != user.mobile:
            messages.error(request, "Registered mobile number verification failed.")
            return render(request, "home/legacy_reset.html", {"target_user": user})
        if new_password != confirm_password:
            messages.error(request, "Passwords do not match.")
            return render(request, "home/legacy_reset.html", {"target_user": user})
        try:
            validate_password(new_password, user=user)
        except ValidationError as exc:
            for err in exc.messages:
                messages.error(request, err)
            return render(request, "home/legacy_reset.html", {"target_user": user})

        user.set_password(new_password)
        user.requires_password_reset = False
        user.save()
        request.session.pop("legacy_reset_user_id", None)
        messages.success(request, "Account password updated securely. Please sign in.")
        return redirect("ServicerLogin" if user.role == User.Role.PROVIDER else "UserLogin")

    return render(request, "home/legacy_reset.html", {"target_user": user})
