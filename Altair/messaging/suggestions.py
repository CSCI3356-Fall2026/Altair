"""Ranks students in Find & Connect by what they have in common with you.

Each shared signal adds to a score: mutual connections count most, then shared clubs, then shared
interests and the same major. A short reason like "2 mutual connections · Both in Finance Club"
explains each suggestion.

Only what the other student already shows you is used. Clubs they hid from their profile never count,
and for a connections-only profile we use just the major, which stays visible to everyone.
"""
from collections import defaultdict

from django.apps import apps
from django.db.models import Q

from .models import Connection
from .permissions import connected_user_ids

MUTUAL_WEIGHT = 3
CLUB_WEIGHT = 2
INTEREST_WEIGHT = 1
MAJOR_WEIGHT = 1


def _mutual_counts(user):
    """{student_id: how many of your connections they are also connected to}"""
    mine = connected_user_ids(user)
    counts = defaultdict(int)
    for requester_id, receiver_id in Connection.objects.filter(status="ACCEPTED").filter(
        Q(requester_id__in=mine) | Q(receiver_id__in=mine)
    ).values_list("requester_id", "receiver_id"):
        if requester_id in mine:
            counts[receiver_id] += 1
        if receiver_id in mine:
            counts[requester_id] += 1
    return counts


def _shared_clubs(user):
    """{student_id: [club names you're both in]}, skipping clubs they hide from their profile"""
    memberships = apps.get_model("clubs", "ClubMembership").objects
    my_clubs = memberships.filter(user=user).values_list("club_id", flat=True)
    shared = defaultdict(list)
    for student_id, club_name in memberships.filter(
        club_id__in=my_clubs, show_on_profile=True
    ).exclude(user=user).values_list("user_id", "club__name"):
        shared[student_id].append(club_name)
    return shared


def _shared_interests(profile):
    """{student_id: [interest names you both picked]}"""
    shared = defaultdict(list)
    if profile is None:
        return shared
    picks = profile.interests.through.objects
    my_tags = profile.interests.values_list("id", flat=True)
    for student_id, tag_name in picks.filter(interesttag_id__in=my_tags).exclude(
        profile=profile
    ).values_list("profile__user_id", "interesttag__name"):
        shared[student_id].append(tag_name)
    return shared


def _majors(profile):
    if profile is None:
        return set()
    return {m.strip().lower() for m in (profile.major_1, profile.major_2) if m.strip()}


def _reasons(mutual, clubs, interests, major):
    reasons = []
    if mutual:
        reasons.append(f"{mutual} mutual connection{'s' if mutual != 1 else ''}")
    if clubs:
        more = f" +{len(clubs) - 1} more" if len(clubs) > 1 else ""
        reasons.append(f"Both in {clubs[0]}{more}")
    if interests:
        reasons.append("Shared interests: " + ", ".join(sorted(interests)[:2]))
    if major:
        reasons.append(f"Also {major}")
    # Two reasons keep the row to one line
    return " · ".join(reasons[:2])


def rank_students(user, students):
    """Sets .suggestion_score and .suggestion_reason on each student and returns them best match first."""
    profile = getattr(user, "profile", None)
    my_majors = _majors(profile)
    mutual = _mutual_counts(user)
    clubs = _shared_clubs(user)
    interests = _shared_interests(profile)

    for student in students:
        their_profile = getattr(student, "profile", None)
        shared_major = next(
            (m for m in (their_profile.major_1, their_profile.major_2) if m.strip().lower() in my_majors),
            "",
        ) if their_profile else ""
        if their_profile and their_profile.visibility == their_profile.Visibility.CONNECTIONS:
            # Their clubs and interests are hidden from non-connections, so they can't be used here
            student_mutual, student_clubs, student_interests = 0, [], []
        else:
            student_mutual = mutual.get(student.id, 0)
            student_clubs = clubs.get(student.id, [])
            student_interests = interests.get(student.id, [])

        student.suggestion_score = (
            MUTUAL_WEIGHT * student_mutual
            + CLUB_WEIGHT * len(student_clubs)
            + INTEREST_WEIGHT * len(student_interests)
            + (MAJOR_WEIGHT if shared_major else 0)
        )
        student.suggestion_reason = _reasons(student_mutual, student_clubs, student_interests, shared_major)

    return sorted(
        students,
        key=lambda s: (-s.suggestion_score, (s.get_full_name() or s.username).lower()),
    )
