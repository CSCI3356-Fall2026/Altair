"""One shared room per club; current membership controls every endpoint."""
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.timezone import localtime
from django.views.decorators.http import require_GET, require_POST, require_http_methods

from .forms import ClubMessageForm
from .models import Club, ClubMembership

PAGE_SIZE = 50


def cursor(value):
    try:
        result = int(value)
        if 0 <= result <= 9223372036854775807:
            return result
    except (TypeError, ValueError):
        pass
    raise ValueError("Invalid message cursor.")


def serialize(message, user):
    return {
        "id": message.pk, "content": message.content,
        "sender": (message.sender.get_full_name() or message.sender.username) if message.sender else "Former member",
        "sent": message.sender_id == user.pk,
        "time": localtime(message.created_at).strftime("%b %d, %Y · %I:%M %p"),
    }


def denied():
    return JsonResponse({"error": "You must be a current club member to use this chat."}, status=403)


@login_required
@require_http_methods(["GET", "POST"])
def chat(request, slug):
    with transaction.atomic():
        club = get_object_or_404(Club.objects.select_for_update(), slug=slug)
        if not club.memberships.filter(user=request.user).exists():
            return denied()
        form = ClubMessageForm(request.POST if request.method == "POST" else None)
        ajax = request.headers.get("Accept") == "application/json"
        if request.method == "POST":
            if form.is_valid():
                message = club.chat_messages.create(sender=request.user, content=form.cleaned_data["content"])
                if ajax:
                    return JsonResponse({"id": message.pk}, status=201)
                return redirect("clubs:chat", slug=slug)
            if ajax:
                return JsonResponse({"error": "Enter a message between 1 and 2,000 characters."}, status=400)
        try:
            before = cursor(request.GET.get("before", 0))
        except ValueError as error:
            return JsonResponse({"error": str(error)}, status=400)
        history = club.chat_messages.select_related("sender")
        if before:
            history = history.filter(pk__lt=before)
        rows = list(history.order_by("-pk")[:PAGE_SIZE + 1])
        has_older = len(rows) > PAGE_SIZE
        rows = list(reversed(rows[:PAGE_SIZE]))
    return render(request, "clubs/chat.html", {
        "club": club, "form": form, "chat_messages": rows,
        "initial_messages": [serialize(m, request.user) for m in rows],
        "older_cursor": rows[0].pk if rows and has_older else None,
        "history_page": bool(before),
    }, status=400 if request.method == "POST" else 200)


@login_required
@require_GET
def poll(request, slug):
    club = get_object_or_404(Club, slug=slug)
    if not club.memberships.filter(user=request.user).exists():
        return denied()
    try:
        after = cursor(request.GET.get("after", 0))
    except ValueError as error:
        return JsonResponse({"error": str(error)}, status=400)
    rows = list(club.chat_messages.filter(pk__gt=after).select_related("sender")[:PAGE_SIZE + 1])
    return JsonResponse({"messages": [serialize(m, request.user) for m in rows[:PAGE_SIZE]],
                         "has_more": len(rows) > PAGE_SIZE})


@login_required
@require_POST
def mark_read(request, slug):
    with transaction.atomic():
        club = get_object_or_404(Club.objects.select_for_update(), slug=slug)
        member = club.memberships.filter(user=request.user).first()
        if not member:
            return denied()
        try:
            through = cursor(request.POST.get("through"))
        except ValueError as error:
            return JsonResponse({"error": str(error)}, status=400)
        if through and not club.chat_messages.filter(pk=through).exists():
            return JsonResponse({"error": "Unknown message."}, status=400)
        # Older tabs and history pages must never move the read position backwards.
        ClubMembership.objects.filter(pk=member.pk, last_read_message_id__lt=through).update(last_read_message_id=through)
    return JsonResponse({"ok": True})
