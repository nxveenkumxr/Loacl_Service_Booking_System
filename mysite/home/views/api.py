"""Fetch API polling endpoints, protected KYC document download, and chat views."""

import json
from datetime import datetime, time, timedelta
from decimal import Decimal
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.http import FileResponse, Http404, HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render

from ..models import (
    Booking,
    ChatMessage,
    Conversation,
    Notification,
    ProviderAvailability,
    ProviderDocument,
    ProviderProfile,
    ProviderTimeSlot,
    Service,
    User,
)
from ..services.audit_service import notify_user
from ..services.booking_service import compute_booking_pricing


@login_required
def protected_document_download(request, doc_id):
    """Serve private KYC documents ONLY to the owning provider or an Admin."""
    doc = get_object_or_404(ProviderDocument.objects.select_related("provider__user"), pk=doc_id)
    is_owner = doc.provider.user_id == request.user.id
    is_admin = request.user.role == User.Role.ADMIN or request.user.is_superuser
    if not (is_owner or is_admin):
        return HttpResponseForbidden("Access denied: private verification document.")
    if not doc.file:
        raise Http404("Document file not found.")
    return FileResponse(doc.file.open("rb"), as_attachment=False)


@login_required
def notifications_poll(request):
    """Return unread notifications count and recent items for Fetch API polling."""
    qs = Notification.objects.filter(user=request.user)[:10]
    unread = Notification.objects.filter(user=request.user, is_read=False).count()
    items = [
        {
            "id": n.id,
            "title": n.title,
            "message": n.message,
            "type": n.notification_type,
            "link_url": n.link_url,
            "is_read": n.is_read,
            "created_at": n.created_at.strftime("%d %b, %I:%M %p"),
        }
        for n in qs
    ]
    return JsonResponse({"unread_count": unread, "items": items})


@login_required
def notifications_mark_read(request):
    if request.method != "POST":
        return JsonResponse({"error": "Method not allowed"}, status=405)
    Notification.objects.filter(user=request.user, is_read=False).update(is_read=True)
    return JsonResponse({"ok": True})


@login_required
def booking_status_poll(request, reference):
    """Live status polling endpoint for booking tracking page."""
    booking = get_object_or_404(
        Booking.objects.select_related("provider__user"),
        reference_number=reference,
    )
    is_allowed = (
        booking.customer_id == request.user.id
        or booking.provider.user_id == request.user.id
        or request.user.role == User.Role.ADMIN
    )
    if not is_allowed:
        return HttpResponseForbidden("Access denied.")
    history = [
        {
            "status": h.new_status,
            "note": h.note,
            "at": h.created_at.strftime("%d %b %Y, %I:%M %p"),
        }
        for h in booking.status_history.exclude(new_status__in=["ON_THE_WAY", "IN_PROGRESS"])
    ]
    return JsonResponse(
        {
            "status": booking.status,
            "status_display": booking.get_status_display(),
            "history": history,
        }
    )


def provider_slots_api(request, provider_id):
    """Return available booking start times for a provider on a selected date."""
    provider = get_object_or_404(ProviderProfile, pk=provider_id, is_deleted=False)
    date_str = request.GET.get("date") or ""
    try:
        target_date = datetime.strptime(date_str, "%Y-%m-%d").date()
    except ValueError:
        return JsonResponse({"slots": [], "message": "Select a valid date."})

    if ProviderTimeSlot.objects.filter(provider=provider, date=target_date, is_holiday=True).exists():
        return JsonResponse({"slots": [], "message": "Provider is on holiday on this date."})

    weekly = ProviderAvailability.objects.filter(provider=provider, day_of_week=target_date.weekday()).first()
    if weekly and not weekly.is_working:
        return JsonResponse({"slots": [], "message": "Provider is not working on this day."})

    start_h = weekly.start_time.hour if weekly else 9
    end_h = weekly.end_time.hour if weekly else 19
    capacity = weekly.max_bookings_per_slot if weekly else 1

    booked_starts = list(
        Booking.objects.filter(
            provider=provider,
            preferred_date=target_date,
            status__in=Booking.ACTIVE_SLOT_STATUSES,
        ).values_list("time_slot_start", flat=True)
    )

    slots = []
    for hour in range(start_h, end_h):
        slot_t = time(hour, 0)
        if weekly and weekly.break_start and weekly.break_end:
            if weekly.break_start <= slot_t < weekly.break_end:
                continue
        override = ProviderTimeSlot.objects.filter(provider=provider, date=target_date, start_time=slot_t).first()
        if override and not override.is_available:
            continue
        slot_cap = override.capacity if override else capacity
        used = sum(1 for bt in booked_starts if bt.hour == hour)
        if used < slot_cap:
            slots.append({"value": f"{hour:02d}:00", "label": datetime.combine(target_date, slot_t).strftime("%I:%M %p")})

    return JsonResponse({"slots": slots})


def search_suggestions_api(request):
    """Provide instant search suggestions for services and categories."""
    q = (request.GET.get("q") or "").strip()
    if len(q) < 2:
        return JsonResponse({"suggestions": []})
    services = Service.objects.filter(
        Q(name__icontains=q) | Q(category__name__icontains=q),
        is_active=True,
        is_deleted=False,
    ).select_related("category")[:8]
    suggestions = [{"name": s.name, "category": s.category.name, "slug": s.slug} for s in services]
    return JsonResponse({"suggestions": suggestions})


@login_required
def coupon_validate_api(request):
    if request.method != "POST":
        return JsonResponse({"error": "Method not allowed"}, status=405)
    try:
        payload = json.loads(request.body or "{}")
    except json.JSONDecodeError:
        return JsonResponse({"valid": False, "error": "Invalid JSON"}, status=400)

    provider = get_object_or_404(ProviderProfile, pk=payload.get("provider_id"))
    service = get_object_or_404(Service, pk=payload.get("service_id"))
    code = payload.get("coupon_code") or ""
    try:
        pricing = compute_booking_pricing(provider, service, request.user, coupon_code=code)
        return JsonResponse(
            {
                "valid": True,
                "estimated_amount": str(pricing["estimated_amount"]),
                "discount_amount": str(pricing["discount_amount"]),
                "tax_amount": str(pricing["tax_amount"]),
                "final_amount": str(pricing["final_amount"]),
            }
        )
    except ValidationError as exc:
        return JsonResponse({"valid": False, "error": "; ".join(exc.messages)}, status=400)


@login_required
def chat_inbox(request):
    """Unified chat inbox: customer-provider threads + optional AI help assistant."""
    conversations = (
        Conversation.objects.filter(Q(customer=request.user) | Q(provider=request.user))
        .select_related("customer", "provider", "booking")
        .order_by("-updated_at")
    )
    return render(request, "home/Chat.html", {"conversations": conversations, "active_conversation": None})


@login_required
def chat_thread(request, conversation_id):
    conv = get_object_or_404(Conversation.objects.select_related("customer", "provider", "booking"), pk=conversation_id)
    if request.user.id not in {conv.customer_id, conv.provider_id} and request.user.role != User.Role.ADMIN:
        return HttpResponseForbidden("Access denied.")
    conv.messages.exclude(sender=request.user).filter(is_read=False).update(is_read=True)
    conversations = (
        Conversation.objects.filter(Q(customer=request.user) | Q(provider=request.user))
        .select_related("customer", "provider", "booking")
        .order_by("-updated_at")
    )
    return render(
        request,
        "home/Chat.html",
        {"conversations": conversations, "active_conversation": conv, "thread_messages": conv.messages.select_related("sender")},
    )


@login_required
def chat_messages_poll(request, conversation_id):
    conv = get_object_or_404(Conversation, pk=conversation_id)
    if request.user.id not in {conv.customer_id, conv.provider_id} and request.user.role != User.Role.ADMIN:
        return HttpResponseForbidden("Access denied.")
    conv.messages.exclude(sender=request.user).filter(is_read=False).update(is_read=True)
    msgs = [
        {
            "id": m.id,
            "sender": m.sender.full_name,
            "is_mine": m.sender_id == request.user.id,
            "message": m.message,
            "created_at": m.created_at.strftime("%I:%M %p"),
        }
        for m in conv.messages.select_related("sender")
    ]
    return JsonResponse({"messages": msgs})


@login_required
def chat_send_message(request, conversation_id):
    if request.method != "POST":
        return JsonResponse({"error": "Method not allowed"}, status=405)
    conv = get_object_or_404(Conversation, pk=conversation_id)
    if request.user.id not in {conv.customer_id, conv.provider_id} and request.user.role != User.Role.ADMIN:
        return HttpResponseForbidden("Access denied.")
    try:
        body = json.loads(request.body or "{}")
    except json.JSONDecodeError:
        return JsonResponse({"error": "Invalid payload"}, status=400)
    text = (body.get("message") or "").strip()
    if not text:
        return JsonResponse({"error": "Message cannot be empty"}, status=400)
    msg = ChatMessage.objects.create(conversation=conv, sender=request.user, message=text)
    conv.save(update_fields=["updated_at"])
    recipient = conv.provider if request.user.id == conv.customer_id else conv.customer
    if recipient:
        notify_user(recipient, "New Chat Message", f"{request.user.full_name}: {text[:80]}", "CHAT", f"/chat/thread/{conv.id}/")
    return JsonResponse(
        {
            "id": msg.id,
            "sender": request.user.full_name,
            "is_mine": True,
            "message": msg.message,
            "created_at": msg.created_at.strftime("%I:%M %p"),
        }
    )


def ai_chat_api(request):
    """Preserve /chat AI helper endpoint using GEMINI_API_KEY from env (or smart offline service guide)."""
    if request.method != "POST":
        return JsonResponse({"reply": "Method not allowed."}, status=405)
    try:
        body = json.loads(request.body or "{}")
    except json.JSONDecodeError:
        return JsonResponse({"reply": "Invalid request payload."}, status=400)

    user_message = (body.get("message") or "").strip()
    if not user_message:
        return JsonResponse({"reply": "Please enter a message."}, status=400)

    api_key = getattr(settings, "GEMINI_API_KEY", "")
    if not api_key:
        msg = user_message.lower()
        if any(w in msg for w in ("hi", "hello", "hey", "vanakkam")):
            reply = (
                "Hello! Welcome to 24X7 HomeService. Ask me about booking a service, finding nearby providers, "
                "cancellations/refunds, payments, or raising a complaint."
            )
        elif any(w in msg for w in ("issue", "problem", "complaint", "help", "support", "not working", "damaged")):
            reply = (
                "Sorry to hear you are facing an issue! You can raise a booking complaint at /customer/complaints/ "
                "(with photo evidence) or open a support ticket at /customer/support/ for our admin team."
            )
        elif any(w in msg for w in ("book", "plumber", "electric", "ac", "clean", "repair", "carpenter", "paint")):
            reply = (
                "To book a verified provider: 1) Go to /Search/ and choose your service & district/pincode, "
                "2) Pick an available time slot, and 3) Confirm your booking. You can track live status on /UserBookInfo/."
            )
        elif any(w in msg for w in ("cancel", "refund", "reschedule")):
            reply = (
                "You can cancel or reschedule any active booking from /UserBookInfo/ -> Track/Details. "
                "Eligible paid bookings automatically trigger a refund request tracked by Admin."
            )
        elif any(w in msg for w in ("pay", "price", "invoice", "bill")):
            reply = (
                "You can pay via Cash on Completion or Online Test Mode on your booking details page, "
                "and download a PDF tax invoice anytime."
            )
        else:
            reply = (
                "I can help with: browsing services (/USearch/), finding local providers (/Search/), "
                "tracking bookings (/UserBookInfo/), complaints (/customer/complaints/), or support tickets (/customer/support/)."
            )
        return JsonResponse({"reply": reply})

    try:
        import google.generativeai as genai

        genai.configure(api_key=api_key)
        model = genai.GenerativeModel("gemini-2.5-flash")
        response = model.generate_content(user_message)
        return JsonResponse({"reply": response.text})
    except Exception as exc:
        return JsonResponse({"reply": f"Assistant error: {str(exc)}"})
