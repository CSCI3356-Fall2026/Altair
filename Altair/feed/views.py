import calendar
from collections import defaultdict
from datetime import date, timedelta

from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q
from django.shortcuts import redirect, render
from django.utils import timezone

from events.models import Event, RSVP
from users.models import Profile
from clubs.models import Club, ClubMembership, ClubJoinRequest
from marketplace.recommendations import recommended_listings


def _selected_month(value, today):
    """Parse YYYY-MM; fall back to the current local month."""
    try:
        if value and len(value) == 7:
            year, month = map(int, value.split("-"))
            if 1 <= year <= 9999:
                return date(year, month, 1)
    except (TypeError, ValueError):
        pass
    return today.replace(day=1)


def _shift_month(first, offset):
    month_index = first.year * 12 + first.month - 1 + offset
    year, month_index = divmod(month_index, 12)
    if not 1 <= year <= 9999:
        return first
    return date(year, month_index + 1, 1)


@login_required
def home(request):
    profile, _ = Profile.objects.get_or_create(user=request.user)
    if not profile.is_complete:
        return redirect("profile_edit")

    now = timezone.now()
    today = timezone.localdate()
    first = _selected_month(request.GET.get("month"), today)
    next_first = _shift_month(first, 1)
    prev_first = _shift_month(first, -1)

    # Recommendation: matching profile tags first, then soonest event.
    interest_ids = list(profile.interests.values_list("id", flat=True))
    # Discovery only: exclude events where this student already has an RSVP,
    # including both confirmed and waitlisted registrations.
    upcoming = (Event.objects.visible_to(request.user)
                .filter(start_time__gte=now)
                .exclude(host=request.user)
                .exclude(rsvps__user=request.user)
                .prefetch_related("tags"))
    if interest_ids:
        upcoming = upcoming.annotate(
            match_score=Count(
                "tags", filter=Q(tags__id__in=interest_ids), distinct=True
            )
        ).order_by("-match_score", "start_time", "pk")
    else:
        upcoming = upcoming.order_by("start_time", "pk")

    recommended_events = list(upcoming[:3])
    event_ids = [event.pk for event in recommended_events]
    rsvp_statuses = dict(RSVP.objects.filter(
        user=request.user, event_id__in=event_ids
    ).values_list("event_id", "status"))
    for event in recommended_events:
        event.home_rsvp_status = rsvp_statuses.get(event.pk)

    # Month's upcoming events and the signed-in student's confirmed RSVPs.
    monthly_events = list(Event.objects.visible_to(request.user).filter(
        start_time__gte=now,
        start_time__date__gte=first,
        start_time__date__lt=next_first,
    ).only("id", "title", "start_time", "location").order_by("start_time", "pk"))
    event_dates = defaultdict(list)
    for event in monthly_events:
        event_dates[timezone.localtime(event.start_time).date()].append(event)

    going_ids = set(RSVP.objects.filter(
        user=request.user,
        status=RSVP.GOING,
        event_id__in=[event.pk for event in monthly_events],
    ).values_list("event_id", flat=True))

    weeks = []
    for week in calendar.Calendar(firstweekday=6).monthdatescalendar(first.year, first.month):
        row = []
        for day in week:
            day_events = event_dates.get(day, [])
            row.append({
                "date": day,
                "iso": day.isoformat(),
                "in_month": day.month == first.month,
                "is_today": day == today,
                "has_events": bool(day_events),
                "is_going": any(event.pk in going_ids for event in day_events),
                "event_count": len(day_events),
                "events": [
                    {"event": event, "is_going": event.pk in going_ids}
                    for event in day_events
                ],
            })
        weeks.append(row)

    # Recommend real clubs, ranked by matching interests then member count.
    # Do not recommend clubs the student already belongs to or has applied to.
    # Keep pending applications out of discovery until resolved.
    clubs_qs = (Club.objects
        .exclude(memberships__user=request.user)
        .exclude(join_requests__applicant=request.user,
                 join_requests__status=ClubJoinRequest.Status.PENDING)
        .annotate(member_count=Count("memberships", distinct=True)))
    if interest_ids:
        clubs_qs = clubs_qs.annotate(
            interest_matches=Count(
                "tags", filter=Q(tags__id__in=interest_ids), distinct=True
            )
        ).order_by("-interest_matches", "-member_count", "name")
    else:
        clubs_qs = clubs_qs.order_by("-member_count", "name")
    clubs = list(clubs_qs[:3])
    club_ids = [club.pk for club in clubs]
    joined_ids = set(ClubMembership.objects.filter(
        user=request.user, club_id__in=club_ids
    ).values_list("club_id", flat=True))
    pending_ids = set(ClubJoinRequest.objects.filter(
        applicant=request.user,
        club_id__in=club_ids,
        status=ClubJoinRequest.Status.PENDING,
    ).values_list("club_id", flat=True))
    for club in clubs:
        club.home_joined = club.pk in joined_ids
        club.home_pending = club.pk in pending_ids

    return render(request, "feed/home.html", {
        "recommended_events": recommended_events,
        "calendar_weeks": weeks,
        "calendar_month": first,
        "previous_month": prev_first.strftime("%Y-%m"),
        "next_month": next_first.strftime("%Y-%m"),
        "clubs": clubs,
        "recommended_items": recommended_listings(request.user, limit=4),
    })
