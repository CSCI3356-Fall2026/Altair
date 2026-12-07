"""Club group chats shown in Messages, next to one-on-one conversations.

The chats themselves belong to the clubs app (ClubMessage, and the read position kept on
ClubMembership). This module only reads them, so Messages can list every club chat you're in
and link to the club's own chat tab. It loads the clubs models lazily, like permissions.py.
"""
from django.apps import apps
from django.db.models import Count, F, Max, Q


def _unread_filter(user):
    # Same rule as the Clubs page: messages after your read position that someone else sent
    return Q(club__chat_messages__pk__gt=F("last_read_message_id")) & ~Q(club__chat_messages__sender=user)


def club_chats_for(user):
    """Your club memberships, each with .club, .unread_count and .last_message, most recent chat first."""
    memberships = list(
        user.club_memberships.select_related("club")
        .annotate(
            unread_count=Count("club__chat_messages", filter=_unread_filter(user)),
            last_message_id=Max("club__chat_messages__pk"),
        )
    )

    message_ids = [m.last_message_id for m in memberships if m.last_message_id]
    last_messages = apps.get_model("clubs", "ClubMessage").objects.select_related("sender").in_bulk(message_ids)
    for membership in memberships:
        membership.last_message = last_messages.get(membership.last_message_id)

    # Busiest chats first (newest message id is the newest message); clubs with no messages yet go last, by name
    return sorted(memberships, key=lambda m: (-(m.last_message_id or 0), m.club.name.lower()))


def club_unread_total(user):
    """Unread club chat messages across all your clubs, for the sidebar badge."""
    return user.club_memberships.aggregate(
        total=Count("club__chat_messages", filter=_unread_filter(user))
    )["total"] or 0
