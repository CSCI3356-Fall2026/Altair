"""One shared room per club; current membership controls every endpoint."""
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.timezone import localtime, localdate, now
from django.urls import reverse
from django.views.decorators.http import require_GET, require_POST, require_http_methods

from .forms import ClubMessageForm
from .models import Club, ClubMembership, ClubMessageReaction

PAGE_SIZE = 50


def cursor(value):
    try:
        result = int(value)
        if 0 <= result <= 9223372036854775807:
            return result
    except (TypeError, ValueError):
        pass
    raise ValueError("Invalid message cursor.")


def reaction_summary(message, user):
    reactions = list(message.reactions.all())
    return [{"emoji": emoji, "label": label,
             "count": sum(r.emoji == emoji for r in reactions),
             "mine": any(r.emoji == emoji and r.user_id == user.pk for r in reactions)}
            for emoji, label in ClubMessageReaction.EMOJIS]


def serialize(message, user):
    sender = message.sender
    name = (sender.get_full_name() or sender.username) if sender else "Former member"
    profile = getattr(sender, "profile", None)
    picture = profile.profile_picture if profile else None
    timestamp = localtime(message.created_at)
    time_label = timestamp.strftime("%I:%M %p").lstrip("0")
    today = localdate()
    if timestamp.date() != today:
        date_label = f"{timestamp:%b} {timestamp.day}"
        if timestamp.year != today.year:
            date_label += f" {timestamp.year}"
        time_label = date_label + " · " + time_label
    return {
        "id": message.pk, "content": message.content,
        "reaction_url": reverse("clubs:chat_react", args=[message.club.slug, message.pk]),
        "reactions": reaction_summary(message, user),
        "is_pinned": message.is_pinned,
        "pin_url": reverse("clubs:chat_pin", args=[message.club.slug, message.pk]),
        "sender_id": message.sender_id,
        "sender": name, "avatar_url": picture.url if picture else "",
        "initials": "".join(word[0] for word in name.split()[:2]).upper(),
        "datetime": message.created_at.isoformat(),
        "sent": message.sender_id == user.pk,
        "time": time_label,
    }


def grouped_messages(rows, user):
    result = []
    previous = None
    for message in rows:
        data = serialize(message, user)
        data["continuation"] = bool(
            previous and message.sender_id is not None
            and message.sender_id == previous.sender_id
            and 0 <= (message.created_at - previous.created_at).total_seconds() <= 120
        )
        result.append(data)
        previous = message
    return result


def denied():
    return JsonResponse({"error": "You must be a current club member to use this chat."}, status=403)


@login_required
@require_http_methods(["GET", "POST"])
def chat(request, slug):
    with transaction.atomic():
        club = get_object_or_404(Club.objects.select_for_update(), slug=slug)
        member = club.memberships.filter(user=request.user).first()
        if not member:
            return denied()
        form = ClubMessageForm(request.POST if request.method == "POST" else None)
        ajax = request.headers.get("Accept") == "application/json"
        if request.method == "POST":
            if form.is_valid():
                message = club.chat_messages.create(sender=request.user, content=form.cleaned_data["content"])
                if ajax:
                    return JsonResponse({"id": message.pk}, status=201)
                return redirect(f"{club.get_absolute_url()}?tab=chat")
            if ajax:
                return JsonResponse({"error": "Enter a message between 1 and 2,000 characters."}, status=400)
        try:
            before = cursor(request.GET.get("before", 0))
            target_id = cursor(request.GET.get("message", 0))
            if target_id:
                target = get_object_or_404(club.chat_messages, pk=target_id)
                before = target.pk + 1
        except ValueError as error:
            return JsonResponse({"error": str(error)}, status=400)
        history = club.chat_messages.select_related("sender__profile", "club").prefetch_related("reactions")
        if before:
            history = history.filter(pk__lt=before)
        rows = list(history.order_by("-pk")[:PAGE_SIZE + 1])
        has_older = len(rows) > PAGE_SIZE
        rows = list(reversed(rows[:PAGE_SIZE]))
    return render(request, "clubs/detail.html", {
        "club": club, "form": form, "chat_messages": rows,
        "tab": "chat", "member_count": club.memberships.count(),
        "can_pin": member.is_admin, "membership": member,
        "pinned_messages": club.chat_messages.filter(is_pinned=True).order_by("-created_at", "-pk").select_related("sender__profile", "club").prefetch_related("reactions"),
        "display_messages": grouped_messages(rows, request.user),
        "display_pins": [serialize(m, request.user) for m in club.chat_messages.filter(is_pinned=True).order_by("-created_at", "-pk").select_related("sender__profile", "club").prefetch_related("reactions")],
        "initial_messages": [serialize(m, request.user) for m in rows],
        "older_cursor": rows[0].pk if rows and has_older else None,
        "history_page": bool(before), "target_message_id": target_id,
    }, status=400 if request.method == "POST" else 200)


@login_required
@require_GET
def poll(request, slug):
    club = get_object_or_404(Club, slug=slug)
    member = club.memberships.filter(user=request.user).first()
    if not member:
        return denied()
    try:
        after = cursor(request.GET.get("after", 0))
    except ValueError as error:
        return JsonResponse({"error": str(error)}, status=400)
    rows = list(club.chat_messages.filter(pk__gt=after).select_related("sender__profile", "club").prefetch_related("reactions")[:PAGE_SIZE + 1])
    return JsonResponse({"messages": [serialize(m, request.user) for m in rows[:PAGE_SIZE]],
                         "can_pin": member.is_admin,
                         "pinned_messages": [serialize(m, request.user) for m in club.chat_messages.filter(is_pinned=True).order_by("-created_at", "-pk").select_related("sender__profile", "club").prefetch_related("reactions")],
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


@login_required
@require_POST
def pin(request, slug, pk):
    with transaction.atomic():
        club = get_object_or_404(Club.objects.select_for_update(), slug=slug)
        member = club.memberships.filter(user=request.user).first()
        if not member or not member.is_admin:
            return JsonResponse({"error": "Only club administrators can pin messages."}, status=403)
        message = get_object_or_404(club.chat_messages, pk=pk)
        action = request.POST.get("action")
        if action not in ("pin", "unpin"):
            return JsonResponse({"error": "Choose pin or unpin."}, status=400)
        if action == "pin" and not message.is_pinned:
            message.pinned_at = now()
        elif action == "unpin":
            message.pinned_at = None
        message.is_pinned = action == "pin"
        message.save(update_fields=["is_pinned", "pinned_at"])
    if request.headers.get("Accept") == "application/json":
        return JsonResponse({"id": message.pk, "is_pinned": message.is_pinned})
    return redirect(f"{club.get_absolute_url()}?tab=chat")


@login_required
@require_POST
def react(request, slug, pk):
    with transaction.atomic():
        club = get_object_or_404(Club.objects.select_for_update(), slug=slug)
        if not club.memberships.filter(user=request.user).exists():
            return denied()
        message = get_object_or_404(club.chat_messages, pk=pk)
        emoji = request.POST.get("emoji")
        action = request.POST.get("action")
        if emoji not in dict(ClubMessageReaction.EMOJIS) or action not in ("add", "remove"):
            return JsonResponse({"error": "Choose a supported reaction and action."}, status=400)
        if action == "add":
            message.reactions.update_or_create(user=request.user, defaults={"emoji": emoji})
        else:
            message.reactions.filter(user=request.user, emoji=emoji).delete()
        return JsonResponse({"id": message.pk, "reactions": reaction_summary(message, request.user)})


@login_required
@require_GET
def reactions(request, slug):
    club = get_object_or_404(Club, slug=slug)
    if not club.memberships.filter(user=request.user).exists():
        return denied()
    try:
        ids = [cursor(value) for value in request.GET.get("ids", "").split(",") if value]
        if len(ids) > 100:
            raise ValueError("Too many messages.")
    except ValueError as error:
        return JsonResponse({"error": str(error)}, status=400)
    return JsonResponse({"messages": [
        {"id": message.pk, "reactions": reaction_summary(message, request.user)}
        for message in club.chat_messages.filter(pk__in=ids).prefetch_related("reactions")
    ]})
