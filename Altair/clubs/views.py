from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Count, Q, F
from django.http import Http404, HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from events.models import Event, notify_upcoming_cancelled
from users.models import InterestTag
from users.image_editing import image_cards
from .forms import AnnouncementForm, ClubForm, OSIVerificationForm
from .models import Club, ClubAnnouncement, ClubJoinRequest, ClubMembership
from . import services


def student_required(view):
    @login_required
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        if not request.user.profile.is_complete:
            return redirect("profile_edit")
        return view(request, *args, **kwargs)
    return wrapped


@student_required
def hub(request):
    tab = "find" if request.GET.get("tab") == "find" else "mine"
    memberships = request.user.club_memberships.select_related("club").annotate(
        chat_unread=Count("club__chat_messages", filter=(
            Q(club__chat_messages__pk__gt=F("last_read_message_id")) &
            ~Q(club__chat_messages__sender=request.user)
        ), distinct=True),
        member_count=Count("club__memberships", distinct=True),
    ).order_by("club__name")
    clubs = Club.objects.annotate(member_count=Count("memberships", distinct=True)).order_by("name")
    query = request.GET.get("q", "").strip()
    category = request.GET.get("category", "")
    interest = request.GET.get("interest", "")
    verified = request.GET.get("verified") == "1"
    if query:
        clubs = clubs.filter(Q(name__icontains=query) | Q(description__icontains=query))
    if category:
        clubs = clubs.filter(category=category)
    if interest:
        clubs = clubs.filter(tags__name=interest)
    if verified:
        clubs = clubs.filter(osi_verified=True)
    member_map = {m.club_id: m for m in memberships}
    pending_ids = set(request.user.club_join_requests.filter(status="pending").values_list("club_id", flat=True))
    for club in clubs:
        club.viewer_membership = member_map.get(club.pk)
        club.pending = club.pk in pending_ids
    upcoming = Event.objects.visible_to(request.user).filter(
        club_id__in=member_map, start_time__gte=timezone.now()).select_related("club")
    return render(request, "clubs/hub.html", {
        "tab": tab, "memberships": memberships, "clubs": clubs,
        "upcoming": upcoming, "query": query, "category": category,
        "interest": interest, "verified": verified,
        "categories": Club.Category.choices, "interests": InterestTag.objects.all(),
    })


@student_required
def create(request):
    # Existing authentication only permits Google-verified BC accounts.
    if not request.user.is_active or not request.user.email.lower().endswith("@bc.edu"):
        raise PermissionDenied("A verified BC account is required to create a club.")
    form = ClubForm(request.POST if request.method == "POST" else None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            club = form.save(commit=False)
            club.creator = request.user
            club.save()
            form.save_m2m()
            ClubMembership.objects.create(club=club, user=request.user, role="admin")
        messages.success(request, "Your club is ready. You're its first admin.")
        if request.headers.get("X-Image-Editor") == "1":
            return JsonResponse({"redirect": club.get_absolute_url()})
        return redirect(club)
    if request.method == "POST" and request.headers.get("X-Image-Editor") == "1":
        return JsonResponse({"errors": form.errors.get_json_data()}, status=422)
    return render(request, "clubs/form.html", {"form": form, "heading": "Create a club",
        "image_cards": image_cards(form.instance, (("logo", "Club logo", False), ("banner", "Club banner", True)))})


@student_required
def detail(request, slug):
    club = get_object_or_404(Club, slug=slug)
    member = services.membership(club, request.user)
    tab = request.GET.get("tab", "about")
    if tab not in ("about", "announcements", "chat", "events", "members"):
        tab = "about"
    if tab == "chat" and member:
        from .chat_views import chat
        return chat(request, slug=slug)
    leaders = club.memberships.filter(role__in=["admin", "mod"]).select_related("user__profile").order_by("role", "joined_at")
    visible_events = club.events.visible_to(request.user)
    upcoming = visible_events.filter(start_time__gte=timezone.now())
    return render(request, "clubs/detail.html", {
        "club": club, "membership": member, "tab": tab,
        "chat_unread": club.chat_messages.filter(pk__gt=member.last_read_message_id).exclude(sender=request.user).count() if member else 0,
        "pending": club.join_requests.filter(applicant=request.user, status="pending").exists(),
        "leaders": leaders, "member_count": club.memberships.count(),
        "events": upcoming.select_related("club"),
        "members": club.memberships.select_related("user__profile") if member and tab == "members" else [],
        "announcements": club.announcements.select_related("author") if member and tab == "announcements" else [],
    })


@student_required
@require_POST
def membership_action(request, slug, action):
    club = get_object_or_404(Club, slug=slug)
    try:
        if action == "join":
            messages.success(request, services.join(club, request.user))
        elif action == "cancel":
            services.cancel_request(club, request.user)
            messages.success(request, "Join request cancelled.")
        elif action == "leave":
            services.leave(club, request.user)
            messages.success(request, "You have left the club.")
        else:
            return HttpResponseBadRequest("Unknown membership action.")
    except ValidationError as error:
        messages.error(request, " ".join(error.messages))
    return redirect(club)


@student_required
def manage(request, slug):
    with transaction.atomic():
        club = get_object_or_404(Club.objects.select_for_update(), slug=slug)
        member = services.require_manager(club, request.user)
        previous_images = [(field.storage, field.name) for field in (
            club.logo, club.banner, club.logo_original, club.banner_original) if field.name]
        form = ClubForm(request.POST if request.method == "POST" else None, request.FILES or None, instance=club)
        if request.method == "POST" and form.is_valid():
            form.save()
            current_names = {field.name for field in (club.logo, club.banner, club.logo_original, club.banner_original)}
            def clean_replaced_images():
                import logging
                for storage, name in previous_images:
                    if name not in current_names:
                        try:
                            storage.delete(name)
                        except Exception:
                            logging.getLogger(__name__).warning("Could not delete replaced club image", exc_info=True)
            transaction.on_commit(clean_replaced_images)
            messages.success(request, "Club details saved.")
            if request.headers.get("X-Image-Editor") == "1":
                from django.urls import reverse
                return JsonResponse({"redirect": reverse("clubs:manage", kwargs={"slug": slug})})
            return redirect("clubs:manage", slug=slug)
    if request.method == "POST" and request.headers.get("X-Image-Editor") == "1":
        return JsonResponse({"errors": form.errors.get_json_data()}, status=422)
    members = list(club.memberships.select_related("user"))
    for target in members:
        target.removable = member.rank > target.rank
    return render(request, "clubs/manage.html", {
        "club": club, "membership": member, "form": form, "members": members,
        "image_cards": image_cards(club, (("logo", "Club logo", False), ("banner", "Club banner", True))),
        "requests": club.join_requests.filter(status="pending").select_related("applicant"),
        "roles": ClubMembership.Role.choices,
        "osi_form": OSIVerificationForm(),
        "osi_application": club.osi_applications.first(),
        "osi_eligible": len(members) >= 10,
    })


@student_required
@require_POST
def review_request(request, slug, pk):
    club = get_object_or_404(Club, slug=slug)
    action = request.POST.get("action")
    if action not in ("approve", "decline"):
        return HttpResponseBadRequest("Choose approve or decline.")
    try:
        services.review_request(club, request.user, pk, action == "approve")
    except ClubJoinRequest.DoesNotExist:
        raise Http404("This request is no longer pending.")
    messages.success(request, "Join request reviewed.")
    return redirect("clubs:manage", slug=slug)


@student_required
@require_POST
def member_action(request, slug, pk):
    club = get_object_or_404(Club, slug=slug)
    try:
        services.manage_member(club, request.user, pk, request.POST.get("action"),
                               request.POST.get("role"), request.POST.get("title", ""))
    except ClubMembership.DoesNotExist:
        raise Http404
    except ValidationError as error:
        messages.error(request, " ".join(error.messages))
    else:
        messages.success(request, "Membership updated.")
    # An admin may have just demoted themselves.
    current = services.membership(club, request.user)
    if not current or not current.can_manage:
        return redirect(club)
    return redirect("clubs:manage", slug=slug)


@student_required
def delete(request, slug):
    with transaction.atomic():
        club = get_object_or_404(Club.objects.select_for_update(), slug=slug)
        services.require_manager(club, request.user, admin=True)
        error = None
        if request.method == "POST":
            if request.POST.get("confirmation") == club.name:
                # The club's events go with it, so tell everyone who RSVP'd to an upcoming one
                notify_upcoming_cancelled(club.events.all(), request.user)
                club.delete()
                messages.success(request, "Club deleted.")
                return redirect("clubs:hub")
            error = "Enter the club's name exactly to confirm deletion."
    return render(request, "clubs/delete.html", {"club": club, "error": error}, status=400 if error else 200)


@student_required
def announcement_edit(request, slug, pk=None):
    with transaction.atomic():
        club = get_object_or_404(Club.objects.select_for_update(), slug=slug)
        services.require_manager(club, request.user)
        announcement = get_object_or_404(club.announcements, pk=pk) if pk else ClubAnnouncement(club=club, author=request.user)
        form = AnnouncementForm(request.POST if request.method == "POST" else None, instance=announcement)
        if request.method == "POST" and form.is_valid():
            form.save()
            messages.success(request, "Announcement saved.")
            return redirect(f"{club.get_absolute_url()}?tab=announcements")
    return render(request, "clubs/form.html", {
        "club": club, "form": form, "heading": "Edit announcement" if pk else "Post announcement",
    })


@student_required
@require_POST
def announcement_delete(request, slug, pk):
    with transaction.atomic():
        club = get_object_or_404(Club.objects.select_for_update(), slug=slug)
        services.require_manager(club, request.user)
        get_object_or_404(club.announcements, pk=pk).delete()
    messages.success(request, "Announcement deleted.")
    return redirect(f"{club.get_absolute_url()}?tab=announcements")


@student_required
@require_POST
def apply_osi(request, slug):
    club = get_object_or_404(Club, slug=slug)
    services.require_manager(club, request.user)
    form = OSIVerificationForm(request.POST)
    if form.is_valid():
        try:
            services.apply_for_osi_verification(club, request.user, form.cleaned_data["asserted_osi_verified"])
        except ValidationError as error:
            messages.error(request, " ".join(error.messages))
        else:
            messages.success(request, "Your OSI verification application has been submitted for administrator review.")
    else:
        messages.error(request, "Confirm that your club is already recognized by OSI before applying.")
    return redirect("clubs:manage", slug=slug)
