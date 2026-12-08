from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from clubs.models import Club
from clubs.services import require_manager
from messaging.permissions import connected_user_ids
from users.models import InterestTag, Profile
from .forms import EventForm
from .models import RSVP, Event, SignupSlot

HAPPENING_NOW_HOURS = 2
MAX_SLOTS_PER_EVENT = 15


def attach_friends_going(events, user):
    """Sets event.friends_going on each event: the user's connections who RSVP'd as going."""
    friend_ids = connected_user_ids(user)
    by_event = {event.pk: [] for event in events}
    rsvps = RSVP.objects.filter(
        event_id__in=by_event, status=RSVP.GOING, user_id__in=friend_ids
    ).select_related("user__profile")
    for rsvp in rsvps:
        by_event[rsvp.event_id].append(rsvp.user)
    for event in events:
        event.friends_going = by_event[event.pk]


def profile_is_complete(user):
    profile, _ = Profile.objects.get_or_create(user=user)
    return profile.is_complete


@login_required
def event_list(request):
    if not profile_is_complete(request.user):
        return redirect("profile_edit")
    now = timezone.now()
    visible = Event.objects.visible_to(request.user)
    events = visible.filter(start_time__gte=now)
    search = request.GET.get("q", "").strip()
    category = request.GET.get("category", "")
    tag = request.GET.get("tag", "")
    day = request.GET.get("date", "")

    # Spontaneous plans: started in the last two hours or starting in the next two
    happening_now = []
    if not (search or category or tag or day):
        window = timedelta(hours=HAPPENING_NOW_HOURS)
        happening_now = visible.filter(start_time__gte=now - window, start_time__lte=now + window)
        events = events.filter(start_time__gt=now + window)
    if search:
        events = events.filter(Q(title__icontains=search) | Q(description__icontains=search) | Q(location__icontains=search))
    if category:
        events = events.filter(category=category)
    if tag:
        events = events.filter(tags__name=tag)
    if day:
        try:
            from datetime import date
            parsed_day = date.fromisoformat(day)
        except ValueError:
            events = events.none()
        else:
            events = events.filter(start_time__date=parsed_day)
    events = list(events.select_related("club"))
    happening_now = list(happening_now)
    attach_friends_going(events + happening_now, request.user)
    return render(request, "events/event_list.html", {
        "events": events, "happening_now": happening_now, "now": now,
        "categories": Event.CATEGORY_CHOICES,
        "tags": InterestTag.objects.all(), "search": search, "selected_category": category,
        "selected_tag": tag, "selected_date": day,
    })


@login_required
def event_detail(request, pk):
    if not profile_is_complete(request.user):
        return redirect("profile_edit")
    event = get_object_or_404(Event.objects.visible_to(request.user).select_related("club", "host"), pk=pk)

    # Your connections go at the top of the attendee list
    friend_ids = connected_user_ids(request.user)
    going = sorted(event.going().select_related("user__profile"), key=lambda rsvp: rsvp.user_id not in friend_ids)
    friends_going = [rsvp.user for rsvp in going if rsvp.user_id in friend_ids]

    return render(request, "events/event_detail.html", {
        "event": event, "my_rsvp": event.rsvps.filter(user=request.user).first(),
        "can_manage": event.can_manage(request.user),
        "going": going, "friend_ids": friend_ids, "friends_going": friends_going,
        "clear_draft": request.session.pop("clear_draft", None),
    })


@login_required
@require_POST
@transaction.atomic
def event_rsvp(request, pk):
    if not profile_is_complete(request.user):
        return redirect("profile_edit")
    event = get_object_or_404(Event, pk=pk)
    if event.club_id:
        Club.objects.select_for_update().get(pk=event.club_id)
    Event.objects.select_for_update().get(pk=pk)
    if not event.can_view(request.user):
        raise PermissionDenied
    if event.has_started:
        messages.error(request, "This event has already started, so RSVPs are closed.")
        return redirect("event_detail", pk=pk)
    event.add_rsvp(request.user)
    return redirect("event_detail", pk=pk)


@login_required
@require_POST
@transaction.atomic
def event_cancel_rsvp(request, pk):
    event = get_object_or_404(Event, pk=pk)
    if event.club_id:
        Club.objects.select_for_update().get(pk=event.club_id)
    Event.objects.select_for_update().get(pk=pk)
    if not event.can_view(request.user):
        raise PermissionDenied
    if event.has_started:
        # The guest list is final once it starts; cancelling now would also pull people off the waitlist
        messages.error(request, "This event has already started, so your RSVP can't be changed.")
        return redirect("event_detail", pk=pk)
    event.cancel_rsvp(request.user)
    return redirect("event_detail", pk=pk)


@login_required
@require_POST
@transaction.atomic
def event_delete(request, pk):
    event = get_object_or_404(Event, pk=pk)
    if event.club_id:
        Club.objects.select_for_update().get(pk=event.club_id)
    if not event.can_manage(request.user):
        raise PermissionDenied
    club = event.club
    event.notify_cancelled(request.user)
    event.delete()
    if club:
        return redirect(f"{club.get_absolute_url()}?tab=events")
    return redirect("event_list")


@login_required
def event_create(request):
    if not profile_is_complete(request.user):
        return redirect("profile_edit")
    initial = {}
    if club_id := request.GET.get("club"):
        try:
            club_id = int(club_id)
        except ValueError:
            raise PermissionDenied
        club = get_object_or_404(Club, pk=club_id)
        require_manager(club, request.user)
        initial["club"] = club
    form = EventForm(request.POST if request.method == "POST" else None, request.FILES or None,
                     user=request.user, initial=initial)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            event = form.save(commit=False)
            if event.club_id:
                Club.objects.select_for_update().get(pk=event.club_id)
                require_manager(event.club, request.user)
            event.host = request.user
            event.save()
            form.save_m2m()
        request.session["clear_draft"] = "event-new"
        response = redirect("event_detail", pk=event.pk)
        if request.headers.get("X-Image-Editor") == "1":
            return JsonResponse({"redirect": response.url})
        return response
    if request.method == "POST" and request.headers.get("X-Image-Editor") == "1":
        return JsonResponse({"errors": form.errors.get_json_data()}, status=422)
    return render(request, "events/event_form.html", {"form": form})


@login_required
def event_edit(request, pk):
    if not profile_is_complete(request.user):
        return redirect("profile_edit")
    with transaction.atomic():
        event = get_object_or_404(Event, pk=pk)
        if event.club_id:
            Club.objects.select_for_update().get(pk=event.club_id)
        if not event.can_manage(request.user):
            raise PermissionDenied
        form = EventForm(request.POST if request.method == "POST" else None, request.FILES or None,
                         instance=event, user=request.user)
        if request.method == "POST" and form.is_valid():
            form.save()
            # If the audience got narrower, drop RSVPs from students who can no longer see it
            for rsvp in list(event.rsvps.select_related("user")):
                if not event.can_view(rsvp.user):
                    event.cancel_rsvp(rsvp.user)
            # A higher or removed capacity opens spots for people on the waitlist
            event.fill_open_spots()
            messages.success(request, "Event updated.")
            response = redirect("event_detail", pk=pk)
            if request.headers.get("X-Image-Editor") == "1":
                return JsonResponse({"redirect": response.url})
            return response
    if request.method == "POST" and request.headers.get("X-Image-Editor") == "1":
        return JsonResponse({"errors": form.errors.get_json_data()}, status=422)
    return render(request, "events/event_form.html", {"form": form, "editing": True, "event": event})


def viewable_event(request, pk):
    return get_object_or_404(Event.objects.visible_to(request.user), pk=pk)


@login_required
@require_POST
def slot_add(request, pk):
    event = viewable_event(request, pk)
    if not event.can_manage(request.user):
        raise PermissionDenied
    item = request.POST.get("item", "").strip()[:80]
    if not item:
        messages.error(request, "Type what you need people to bring.")
    elif event.slots.count() >= MAX_SLOTS_PER_EVENT:
        messages.error(request, f"Events can have up to {MAX_SLOTS_PER_EVENT} items.")
    else:
        event.slots.create(item=item)
    return redirect("event_detail", pk=pk)


@login_required
@require_POST
def slot_remove(request, pk, slot_id):
    event = viewable_event(request, pk)
    if not event.can_manage(request.user):
        raise PermissionDenied
    event.slots.filter(pk=slot_id).delete()
    return redirect("event_detail", pk=pk)


@login_required
@require_POST
def slot_claim(request, pk, slot_id):
    event = viewable_event(request, pk)
    if not event.rsvps.filter(user=request.user, status=RSVP.GOING).exists():
        messages.error(request, "RSVP to the event before claiming something to bring.")
        return redirect("event_detail", pk=pk)
    # Only claims the slot if nobody else got it first
    claimed = SignupSlot.objects.filter(pk=slot_id, event=event, claimed_by__isnull=True).update(claimed_by=request.user)
    if not claimed:
        messages.error(request, "Someone already claimed that item.")
    return redirect("event_detail", pk=pk)


@login_required
@require_POST
def slot_unclaim(request, pk, slot_id):
    event = viewable_event(request, pk)
    SignupSlot.objects.filter(pk=slot_id, event=event, claimed_by=request.user).update(claimed_by=None)
    return redirect("event_detail", pk=pk)
