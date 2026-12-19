"""Public pages, service catalog, and location-aware provider search."""

from decimal import Decimal
from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Min, Q
from django.shortcuts import get_object_or_404, redirect, render

from ..models import (
    Favourite,
    ProviderProfile,
    ProviderService,
    Review,
    Service,
    ServiceCategory,
)
from ..services.location_service import (
    DISTRICT_CHOICES,
    get_district_coords,
    haversine_km,
    matches_location_hierarchy,
    normalize_district,
)


def index(request):
    """Homepage displaying active categories, popular services, and verified providers."""
    categories = ServiceCategory.objects.filter(is_active=True, is_deleted=False)
    featured_services = (
        Service.objects.filter(is_active=True, is_deleted=False, category__is_active=True)
        .select_related("category")[:8]
    )
    top_providers = (
        ProviderProfile.objects.filter(
            verification_status=ProviderProfile.VerificationStatus.APPROVED,
            is_available=True,
            is_deleted=False,
            user__is_active=True,
        )
        .select_related("user")
        .order_by("-average_rating", "-total_reviews")[:6]
    )
    return render(
        request,
        "home/index.html",
        {
            "categories": categories,
            "featured_services": featured_services,
            "top_providers": top_providers,
            "districts": DISTRICT_CHOICES,
        },
    )


def about(request):
    return render(request, "home/about.html")


def contact(request):
    return render(request, "home/contact.html")


def terms(request):
    return render(request, "home/terms.html")


def privacy(request):
    return render(request, "home/privacy.html")


def services_catalog(request):
    """Browse all categories and services (preserves /USearch/ route)."""
    cat_slug = request.GET.get("category") or ""
    q = (request.GET.get("q") or "").strip()
    categories = ServiceCategory.objects.filter(is_active=True, is_deleted=False)
    services_qs = Service.objects.filter(
        is_active=True, is_deleted=False, category__is_active=True
    ).select_related("category")
    if cat_slug:
        services_qs = services_qs.filter(Q(category__slug=cat_slug) | Q(category__name__iexact=cat_slug))
    if q:
        services_qs = services_qs.filter(
            Q(name__icontains=q) | Q(description__icontains=q) | Q(category__name__icontains=q)
        )
    return render(
        request,
        "home/USearch.html",
        {
            "categories": categories,
            "services": services_qs,
            "selected_category": cat_slug,
            "query": q,
            "districts": DISTRICT_CHOICES,
        },
    )


def service_detail(request, slug):
    """Detailed view of a single service with verified providers offering it."""
    service = get_object_or_404(
        Service.objects.select_related("category"),
        slug=slug,
        is_active=True,
        is_deleted=False,
    )
    offerings = (
        ProviderService.objects.filter(
            service=service,
            is_active=True,
            provider__verification_status=ProviderProfile.VerificationStatus.APPROVED,
            provider__is_available=True,
            provider__is_deleted=False,
            provider__user__is_active=True,
        )
        .select_related("provider", "provider__user")
        .order_by("-provider__average_rating")
    )
    return render(request, "home/service_detail.html", {"service": service, "offerings": offerings})


def provider_search(request):
    """Location-aware, multi-filter service provider search with pagination and Haversine radius."""
    # Support legacy ?id=<CategoryName> parameter seamlessly
    legacy_cat = (request.GET.get("id") or "").strip()
    category_param = (request.GET.get("category") or legacy_cat or "").strip()
    service_param = (request.GET.get("service") or "").strip()
    q = (request.GET.get("q") or "").strip()
    district = normalize_district(request.GET.get("district") or "")
    town = (request.GET.get("town") or "").strip()
    village = (request.GET.get("village") or "").strip()
    area = (request.GET.get("area") or "").strip()
    pincode = (request.GET.get("pincode") or "").strip()
    min_rating = request.GET.get("min_rating") or ""
    max_price = request.GET.get("max_price") or ""
    min_exp = request.GET.get("min_exp") or ""
    only_available = request.GET.get("available", "1")
    radius_km = request.GET.get("radius") or ""
    lat_str = request.GET.get("lat") or ""
    lon_str = request.GET.get("lon") or ""
    sort_by = request.GET.get("sort") or "rating"

    providers_qs = (
        ProviderProfile.objects.filter(
            verification_status=ProviderProfile.VerificationStatus.APPROVED,
            is_deleted=False,
            user__is_active=True,
        )
        .select_related("user")
        .prefetch_related("offered_services__service__category", "service_areas")
        .annotate(min_price=Min("offered_services__custom_price"))
    )

    if only_available == "1":
        providers_qs = providers_qs.filter(is_available=True)

    if category_param:
        providers_qs = providers_qs.filter(
            Q(offered_services__service__category__slug=category_param)
            | Q(offered_services__service__category__name__iexact=category_param),
            offered_services__is_active=True,
        ).distinct()

    if service_param:
        providers_qs = providers_qs.filter(
            Q(offered_services__service__slug=service_param)
            | Q(offered_services__service__name__icontains=service_param),
            offered_services__is_active=True,
        ).distinct()

    if q:
        providers_qs = providers_qs.filter(
            Q(user__full_name__icontains=q)
            | Q(skills__icontains=q)
            | Q(service_description__icontains=q)
            | Q(offered_services__service__name__icontains=q)
        ).distinct()

    if min_rating:
        try:
            providers_qs = providers_qs.filter(average_rating__gte=Decimal(min_rating))
        except Exception:
            pass

    if max_price:
        try:
            providers_qs = providers_qs.filter(offered_services__custom_price__lte=Decimal(max_price)).distinct()
        except Exception:
            pass

    if min_exp:
        try:
            providers_qs = providers_qs.filter(experience_years__gte=int(min_exp))
        except Exception:
            pass

    user_lat = user_lon = None
    distance_mode = False
    distance_notice = ""
    if lat_str and lon_str:
        try:
            user_lat = float(lat_str)
            user_lon = float(lon_str)
            distance_mode = True
        except ValueError:
            pass
    elif district and radius_km:
        coords = get_district_coords(district)
        if coords:
            user_lat, user_lon = coords
            distance_mode = True
        else:
            distance_notice = "Precise coordinates are unavailable; results are matched using the selected location hierarchy."
    elif any([district, town, village, area, pincode]):
        distance_notice = "Distance-based filtering is inactive without coordinates; showing exact location hierarchy matches."

    radius_val = None
    if radius_km:
        try:
            radius_val = float(radius_km)
        except ValueError:
            radius_val = None

    filtered_results = []
    has_location_filter = any([district, town, village, area, pincode])

    for provider in providers_qs:
        areas = [a for a in provider.service_areas.all() if a.is_active]
        candidates = areas or [provider]

        # Strict location enforcement: never display unrelated locations when filters are set
        if has_location_filter:
            matched_hierarchy = any(
                matches_location_hierarchy(c, district=district, town=town, village=village, area=area, pincode=pincode)
                for c in candidates
            )
            if not matched_hierarchy and not (distance_mode and radius_val):
                continue

        computed_dist = None
        if distance_mode:
            best_dist = None
            for c in candidates:
                c_lat = getattr(c, "latitude", None) or provider.latitude
                c_lon = getattr(c, "longitude", None) or provider.longitude
                if c_lat is not None and c_lon is not None:
                    d_km = haversine_km(user_lat, user_lon, float(c_lat), float(c_lon))
                    if best_dist is None or d_km < best_dist:
                        best_dist = d_km
            if best_dist is None:
                if radius_val:
                    continue
            else:
                if radius_val and best_dist > radius_val:
                    continue
                computed_dist = best_dist

        provider.distance_km = computed_dist
        filtered_results.append(provider)

    if sort_by == "price_asc":
        filtered_results.sort(key=lambda p: p.min_price or Decimal("999999"))
    elif sort_by == "price_desc":
        filtered_results.sort(key=lambda p: p.min_price or Decimal("0"), reverse=True)
    elif sort_by == "experience":
        filtered_results.sort(key=lambda p: p.experience_years, reverse=True)
    elif sort_by == "distance" and distance_mode:
        filtered_results.sort(key=lambda p: p.distance_km if p.distance_km is not None else 99999)
    else:
        filtered_results.sort(key=lambda p: (p.average_rating, p.total_reviews), reverse=True)

    paginator = Paginator(filtered_results, 9)
    page_obj = paginator.get_page(request.GET.get("page"))

    favourite_ids = set()
    if request.user.is_authenticated:
        favourite_ids = set(
            Favourite.objects.filter(customer=request.user).values_list("provider_id", flat=True)
        )

    return render(
        request,
        "home/Search.html",
        {
            "page_obj": page_obj,
            "categories": ServiceCategory.objects.filter(is_active=True, is_deleted=False),
            "services": Service.objects.filter(is_active=True, is_deleted=False),
            "districts": DISTRICT_CHOICES,
            "favourite_ids": favourite_ids,
            "distance_mode": distance_mode,
            "distance_notice": distance_notice,
            "filters": {
                "category": category_param,
                "service": service_param,
                "q": q,
                "district": district,
                "town": town,
                "village": village,
                "area": area,
                "pincode": pincode,
                "min_rating": min_rating,
                "max_price": max_price,
                "min_exp": min_exp,
                "available": only_available,
                "radius": radius_km,
                "lat": lat_str,
                "lon": lon_str,
                "sort": sort_by,
            },
        },
    )


def provider_detail(request, provider_id=None):
    """Display full provider profile, offered services, service areas, and moderated reviews."""
    pid = provider_id or request.GET.get("pid")
    provider = get_object_or_404(
        ProviderProfile.objects.select_related("user").prefetch_related(
            "offered_services__service__category",
            "service_areas",
            "weekly_availability",
        ),
        pk=pid,
        is_deleted=False,
    )
    reviews = (
        Review.objects.filter(provider=provider, is_hidden=False)
        .select_related("customer", "service")
        .order_by("-created_at")
    )
    is_favourite = False
    if request.user.is_authenticated:
        is_favourite = Favourite.objects.filter(customer=request.user, provider=provider).exists()

    return render(
        request,
        "home/fullInfo.html",
        {
            "provider": provider,
            "reviews": reviews,
            "is_favourite": is_favourite,
        },
    )


def custom_403(request, exception=None):
    return render(request, "home/errors/403.html", status=403)


def custom_404(request, exception=None):
    return render(request, "home/errors/404.html", status=404)


def custom_500(request):
    return render(request, "home/errors/500.html", status=500)


def csrf_failure_view(request, reason=""):
    """Handle stale CSRF tokens (e.g. Back button after login/logout) gracefully."""
    messages.warning(request, "Your form session expired or was outdated. Please try again.")
    path = request.path.lower()
    if "admin" in path:
        return redirect("AdminLogin")
    if "servicer" in path or "provider" in path:
        return redirect("ServicerLogin")
    if "userlogin" in path or "newuser" in path:
        return redirect("UserLogin")
    return render(request, "home/errors/403.html", {"csrf_reason": reason}, status=403)
