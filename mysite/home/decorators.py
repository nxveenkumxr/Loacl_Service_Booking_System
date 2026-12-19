"""Role-based access control decorators for Customer, Provider, and Admin portals."""

from functools import wraps
from django.contrib import messages
from django.http import HttpResponseForbidden
from django.shortcuts import redirect

from .models import User


def _login_url_for_roles(roles):
    if User.Role.ADMIN in roles and len(roles) == 1:
        return "AdminLogin"
    if User.Role.PROVIDER in roles and len(roles) == 1:
        return "ServicerLogin"
    return "UserLogin"


def role_required(*allowed_roles):
    """Ensure user is authenticated, active, and holds one of allowed_roles."""

    def decorator(view_func):
        @wraps(view_func)
        def wrapper(request, *args, **kwargs):
            if not request.user.is_authenticated:
                messages.error(request, "Please sign in to continue.")
                return redirect(_login_url_for_roles(allowed_roles))
            if not request.user.is_active or request.user.is_deleted:
                messages.error(request, "Your account is inactive. Please contact support.")
                return redirect(_login_url_for_roles(allowed_roles))
            if request.user.role not in allowed_roles and not (
                User.Role.ADMIN in allowed_roles and request.user.is_superuser
            ):
                return HttpResponseForbidden("Access denied: insufficient role permissions.")
            return view_func(request, *args, **kwargs)

        return wrapper

    return decorator


customer_required = role_required(User.Role.CUSTOMER)
provider_required = role_required(User.Role.PROVIDER)
admin_required = role_required(User.Role.ADMIN)
