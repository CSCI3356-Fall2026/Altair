from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.contrib.auth.decorators import login_required
from django.contrib.auth import logout
from django.db import transaction
from django.db.models import Q
from messaging.models import Block, Connection
from messaging.permissions import connected_user_ids, blocked_user_ids
from messaging.suggestions import rank_students
from django.views.decorators.http import require_POST
from django.core.exceptions import ValidationError
from clubs.models import Club
from clubs.services import protect_last_admin
from events.models import notify_upcoming_cancelled, withdraw_all_rsvps
from marketplace.services import release_reservations_for

from .forms import ProfileForm, ProfilePrivacyForm
from .models import Profile, User

@login_required
def profile_edit(request):
    profile, _ = Profile.objects.get_or_create(user=request.user)
    is_onboarding = not profile.is_complete

    previous_images = [
        (field.storage, field.name) for field in (
            profile.profile_picture, profile.profile_banner,
            profile.profile_picture_original, profile.profile_banner_original,
        ) if field.name
    ]
    if request.method == "POST":
        form = ProfileForm(request.POST, request.FILES, instance=profile)
        
        if form.is_valid():
            with transaction.atomic():
                form.save()
                current_names = {getattr(profile, name).name for name in (
                    "profile_picture", "profile_banner", "profile_picture_original", "profile_banner_original"
                )}
                def clean_replaced_images():
                    import logging
                    for storage, name in previous_images:
                        if name not in current_names:
                            try:
                                storage.delete(name)
                            except Exception:
                                logging.getLogger(__name__).warning("Could not delete replaced profile image", exc_info=True)
                transaction.on_commit(clean_replaced_images)
            destination = "home" if is_onboarding else "profile"
            if request.headers.get("X-Image-Editor") == "1":
                from django.urls import reverse
                return JsonResponse({"redirect": reverse(destination)})
            return redirect(destination)
        
    else:
        form = ProfileForm(instance=profile)

    if request.method == "POST" and request.headers.get("X-Image-Editor") == "1":
        return JsonResponse({"errors": form.errors.get_json_data()}, status=422)
    image_cards = []
    for name, title in (
        ("profile_picture", "Profile picture"),
        ("profile_banner", "Profile banner"),
    ):
        image = getattr(profile, name)
        original = getattr(profile, name + "_original")
        image_cards.append({"name": name, "title": title,
            "url": image.url if image else "", "source": original.url if original else (image.url if image else ""),
            "crop": getattr(profile, name + "_crop"), "banner": name == "profile_banner"})
    return render(request, "users/profile_form.html", {"form": form, "is_onboarding": is_onboarding, "image_cards": image_cards})

@login_required
def profile_view(request, user_id=None):
    viewer_profile, _ = Profile.objects.get_or_create(user=request.user)

    if not viewer_profile.is_complete:
        return redirect("profile_edit")
    
    target_id = request.user.pk if user_id is None else user_id

    profile = get_object_or_404(
        Profile.objects
        .select_related("user")
        .prefetch_related("interests"),
        user_id = target_id,
        user__is_active = True,
    )

    #unfinished profiles are not visible to other students:
    if not profile.is_complete:
        from django.http import Http404
        raise Http404("Profile unavailable.")

    # Blocked students can't see each other's profiles, in either direction
    if profile.user_id != request.user.pk and Block.exists_between(request.user, profile.user):
        from django.http import Http404
        raise Http404("Profile unavailable.")
    
    relationship = None
    if profile.user_id != request.user.pk:
        connections = Connection.objects.filter(
            Q(requester=request.user, receiver=profile.user) |
            Q(requester=profile.user, receiver=request.user)
        )
        if connections.filter(status="ACCEPTED").exists():
            relationship = "connected"
        else:
            pending = connections.filter(status="PENDING").first()
            if pending:
                relationship = "sent" if pending.requester_id == request.user.pk else "received"
    restricted = (
        profile.visibility == Profile.Visibility.CONNECTIONS
        and profile.user_id != request.user.pk
        and relationship != "connected"
    )
    connection_ids = set()
    mutual_connections = []
    if not restricted:
        connection_ids = connected_user_ids(profile.user) - blocked_user_ids(profile.user)
        if profile.user_id != request.user.pk:
            mutual_ids = connection_ids & connected_user_ids(request.user)
            mutual_ids -= blocked_user_ids(request.user)
            mutual_connections = [
                user for user in User.objects.filter(pk__in=mutual_ids, is_active=True)
                .select_related("profile").order_by("first_name", "last_name", "username", "pk")
                if user.profile.is_complete
            ]
            mutual_connections = rank_students(request.user, mutual_connections)
    return render(
        request,
        "users/profile_detail.html",
        {
            "profile": profile, "relationship": relationship, "restricted": restricted,
            "connection_count": len(connection_ids),
            "mutual_connections": mutual_connections,
            "profile_clubs": profile.user.club_memberships.filter(
                show_on_profile=True
            ).select_related("club") if not restricted else [],
            "is_owner": profile.user_id == request.user.pk,
            "display_name": (profile.user.get_full_name() or profile.user.username),
            "heading_name": (profile.user.first_name or profile.user.username),
        },
    )

@login_required
def account_settings(request):
    profile, _ = Profile.objects.get_or_create(user=request.user)
    form = ProfilePrivacyForm(request.POST if request.method == "POST" else None, instance=profile)
    if request.method == "POST" and form.is_valid():
        form.save()
        return redirect("account_settings")
    return render(request, "users/account_settings.html", {"privacy_form": form},
                  status=400 if request.method == "POST" else 200)

@login_required
@require_POST
def delete_account(request):
    if request.POST.get("confirmation") != "DELETE":
        return render(
            request, 
            "users/account_settings.html", 
            {"delete_error": "Type 'DELETE' to confirm account deletion.", "privacy_form": ProfilePrivacyForm(instance=request.user.profile)},
                      status=400,
        )
    
    with transaction.atomic():
        # Use the same lock order as club membership mutations. A simultaneous
        # departure or demotion cannot leave a surviving club without an admin.
        clubs = list(Club.objects.select_for_update().filter(
            memberships__user=request.user).order_by("pk"))
        try:
            for club in clubs:
                member = club.memberships.get(user=request.user)
                protect_last_admin(member)
        except ValidationError:
            return render(request, "users/account_settings.html", {
                "privacy_form": ProfilePrivacyForm(instance=request.user.profile),
                "delete_error": f"You are the last admin of {club.name}. Appoint another admin or delete the club first.",
            }, status=400)
        # Club events survive their creator's account; personal events do not, so tell their guests.
        personal_events = request.user.hosted_events.filter(club__isnull=True)
        notify_upcoming_cancelled(personal_events, request.user)
        personal_events.delete()
        from clubs.services import remove_membership
        for member in list(request.user.club_memberships.select_related("club")):
            remove_membership(member)
        # Free their spots at other events and the items reserved for them, instead of leaving both stuck
        withdraw_all_rsvps(request.user)
        release_reservations_for(request.user)
        request.user.delete()

    logout(request)
    return redirect("landing")
