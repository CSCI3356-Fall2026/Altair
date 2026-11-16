from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from clubs.models import Club
from clubs.services import require_manager
from users.models import InterestTag, Profile
from .forms import EventForm
from .models import RSVP, Event, EventDraft, SignupSlot

HAPPENING_NOW_HOURS = 2
MAX_SLOTS_PER_EVENT = 15
PENDING_DRAFT = "pending_event_draft"


def typed_values(post):
    """What the student typed in a form, as {field name: [values]}, ready to store."""
    return {name: values for name, values in post.lists() if name not in ("csrfmiddlewaretoken", "action")}


def draft_initial(form, data):
    """Turns stored values back into starting values for the form's boxes."""
    initial = {}
    for name, values in data.items():
        field = form.fields.get(name)
        if field is None or not values:
            continue
        # Checkbox lists keep every value; single boxes take the one value
        initial[name] = values if getattr(field.widget, "allow_multiple_selected", False) else values[0]
    return initial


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
    return render(request, "events/event_list.html", {
        "events": events.select_related("club"), "happening_now": happening_now, "now": now,
        "categories": Event.CATEGORY_CHOICES,
        "tags": InterestTag.objects.all(), "search": search, "selected_category": category,
        "selected_tag": tag, "selected_date": day,
    })


@login_required
def event_detail(request, pk):
    if not profile_is_complete(request.user):
        return redirect("profile_edit")
    event = get_object_or_404(Event.objects.visible_to(request.user).select_related("club", "host"), pk=pk)
    return render(request, "events/event_detail.html", {
        "event": event, "my_rsvp": event.rsvps.filter(user=request.user).first(),
        "can_manage": event.can_manage(request.user),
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
    event.delete()
    if club:
        return redirect(f"{club.get_absolute_url()}?tab=events")
    return redirect("event_list")


def event_create(request):
    if not request.user.is_authenticated:
        # Their login ran out while filling in the form, so hold what they typed until they sign back in
        if request.method == "POST":
            request.session[PENDING_DRAFT] = typed_values(request.POST)
        return redirect_to_login(request.get_full_path())

    if pending := request.session.pop(PENDING_DRAFT, None):
        EventDraft.objects.update_or_create(user=request.user, defaults={"data": pending})
        messages.info(request, "You were signed out before you finished, so we saved what you typed as a draft.")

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

    action = request.POST.get("action")
    if request.method == "POST" and action == "save_draft":
        EventDraft.objects.update_or_create(user=request.user, defaults={"data": typed_values(request.POST)})
        messages.success(request, "Draft saved. Come back to Post an Event any time to finish it.")
        return redirect("event_create")
    if request.method == "POST" and action == "discard_draft":
        EventDraft.objects.filter(user=request.user).delete()
        return redirect("event_create")

    form = EventForm(request.POST if request.method == "POST" else None, user=request.user, initial=initial)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            event = form.save(commit=False)
            if event.club_id:
                Club.objects.select_for_update().get(pk=event.club_id)
                require_manager(event.club, request.user)
            event.host = request.user
            event.save()
            form.save_m2m()
        EventDraft.objects.filter(user=request.user).delete()
        return redirect("event_detail", pk=event.pk)

    draft = None
    if request.method == "GET":
        draft = EventDraft.objects.filter(user=request.user).first()
        if draft:
            form.initial.update(draft_initial(form, draft.data))
    return render(request, "events/event_form.html", {"form": form, "draft": draft})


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
        form = EventForm(request.POST if request.method == "POST" else None, instance=event, user=request.user)
        if request.method == "POST" and form.is_valid():
            form.save()
            # If the audience got narrower, drop RSVPs from students who can no longer see it
            for rsvp in list(event.rsvps.select_related("user")):
                if not event.can_view(rsvp.user):
                    event.cancel_rsvp(rsvp.user)
            messages.success(request, "Event updated.")
            return redirect("event_detail", pk=pk)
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
