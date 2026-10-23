"""Membership mutations serialize on the club row to protect the last admin."""
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from .models import Club, ClubJoinRequest, ClubMembership


def membership(club, user):
    return club.memberships.filter(user=user).first()


def require_manager(club, user, admin=False):
    member = membership(club, user)
    if not member or not (member.is_admin if admin else member.can_manage):
        raise PermissionDenied
    return member


def protect_last_admin(member):
    if member.is_admin and not member.club.memberships.filter(role="admin").exclude(pk=member.pk).exists():
        raise ValidationError("Appoint another admin before leaving or changing the last admin's role.")


def remove_membership(member):
    protect_last_admin(member)
    # Leaving also cancels members-only RSVPs, freeing spots for eligible waitlisted members.
    for event in member.club.events.filter(visibility="members", rsvps__user=member.user):
        event.cancel_rsvp(member.user)
    member.delete()


@transaction.atomic
def join(club, user):
    club = Club.objects.select_for_update().get(pk=club.pk)
    if membership(club, user):
        return "You already belong to this club."
    pending = club.join_requests.filter(applicant=user, status="pending").exists()
    if pending:
        return "Your request is awaiting approval."
    if club.join_policy == Club.JoinPolicy.OPEN:
        ClubMembership.objects.create(club=club, user=user)
        club.join_requests.filter(applicant=user).update(status="approved", reviewed_at=timezone.now())
        return "You're now a member!"
    ClubJoinRequest.objects.update_or_create(club=club, applicant=user, defaults={
        "status": "pending", "requested_at": timezone.now(), "reviewer": None, "reviewed_at": None,
    })
    return "Your request has been sent."


@transaction.atomic
def cancel_request(club, user):
    Club.objects.select_for_update().get(pk=club.pk)
    club.join_requests.filter(applicant=user, status="pending").update(
        status="cancelled", reviewed_at=timezone.now())


@transaction.atomic
def review_request(club, user, request_id, approve):
    Club.objects.select_for_update().get(pk=club.pk)
    require_manager(club, user)
    application = club.join_requests.get(pk=request_id, status="pending")
    if approve:
        ClubMembership.objects.get_or_create(club=club, user=application.applicant)
    application.status = "approved" if approve else "declined"
    application.reviewer = user
    application.reviewed_at = timezone.now()
    application.save()


@transaction.atomic
def leave(club, user):
    Club.objects.select_for_update().get(pk=club.pk)
    member = membership(club, user)
    if member:
        remove_membership(member)


@transaction.atomic
def manage_member(club, user, member_id, action, role=None, title=""):
    Club.objects.select_for_update().get(pk=club.pk)
    actor = require_manager(club, user, admin=action == "update")
    target = club.memberships.get(pk=member_id)
    if action == "remove":
        if actor.rank <= target.rank:
            raise PermissionDenied("You can only remove members with a lower permission role.")
        remove_membership(target)
    elif action == "update":
        if role not in ClubMembership.Role.values:
            raise ValidationError("Choose a valid permission role.")
        if len(title.strip()) > 100:
            raise ValidationError("Titles must be 100 characters or fewer.")
        if role != "admin":
            protect_last_admin(target)
        target.role, target.title = role, title.strip()
        target.save()
    else:
        raise ValidationError("Choose a valid action.")
