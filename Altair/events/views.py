from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from users.models import InterestTag, Profile

from .forms import EventForm
from .models import Event


def profile_is_complete(user):
    profile, _ = Profile.objects.get_or_create(user=user)
    return profile.is_complete


@login_required
def event_list(request):
    if not profile_is_complete(request.user):
        return redirect("profile_edit")

    events = Event.objects.filter(start_time__gte=timezone.now())

    search = request.GET.get("q", "").strip()
    category = request.GET.get("category", "")
    tag = request.GET.get("tag", "")
    day = request.GET.get("date", "")

    if search:
        events = events.filter(
            Q(title__icontains=search)
            | Q(description__icontains=search)
            | Q(location__icontains=search)
        )
    if category:
        events = events.filter(category=category)
    if tag:
        events = events.filter(tags__name=tag)
    if day:
        events = events.filter(start_time__date=day)

    return render(request, "events/event_list.html", {
        "events": events,
        "categories": Event.CATEGORY_CHOICES,
        "tags": InterestTag.objects.all(),
        "search": search,
        "selected_category": category,
        "selected_tag": tag,
        "selected_date": day,
    })


@login_required
def event_detail(request, pk):
    if not profile_is_complete(request.user):
        return redirect("profile_edit")

    event = get_object_or_404(Event, pk=pk)
    my_rsvp = event.rsvps.filter(user=request.user).first()

    return render(request, "events/event_detail.html", {
        "event": event,
        "my_rsvp": my_rsvp,
    })


@login_required
@require_POST
def event_rsvp(request, pk):
    if not profile_is_complete(request.user):
        return redirect("profile_edit")

    event = get_object_or_404(Event, pk=pk)
    event.add_rsvp(request.user)
    return redirect("event_detail", pk=pk)


@login_required
@require_POST
def event_cancel_rsvp(request, pk):
    event = get_object_or_404(Event, pk=pk)
    event.cancel_rsvp(request.user)
    return redirect("event_detail", pk=pk)


@login_required
@require_POST
def event_delete(request, pk):
    event = get_object_or_404(Event, pk=pk)
    # Only the host can cancel their event
    if event.host != request.user:
        raise PermissionDenied
    event.delete()
    return redirect("event_list")


@login_required
def event_create(request):
    if not profile_is_complete(request.user):
        return redirect("profile_edit")

    if request.method == "POST":
        form = EventForm(request.POST)
        if form.is_valid():
            event = form.save(commit=False)
            event.host = request.user
            event.save()
            form.save_m2m()
            return redirect("event_detail", pk=event.pk)
    else:
        form = EventForm()

    return render(request, "events/event_form.html", {"form": form})
