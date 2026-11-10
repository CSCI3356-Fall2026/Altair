"""Who can direct message whom.

Students can DM their accepted connections. They can also DM through the Marketplace: a buyer who
asks about a listing can chat with its seller until the item is sold, the listing is deleted, or the
seller closes the inquiry. Sellers can only reply; they can't start a chat with a non-connection.
"""
from django.apps import apps
from django.db.models import Q

from .models import Connection


def _inquiries():
    # Looked up lazily so messaging doesn't import the marketplace app
    return apps.get_model("marketplace", "Inquiry").objects


def connected_user_ids(user):
    ids = set()
    for requester_id, receiver_id in Connection.objects.filter(
        Q(requester=user) | Q(receiver=user), status="ACCEPTED"
    ).values_list("requester_id", "receiver_id"):
        ids.add(receiver_id if requester_id == user.pk else requester_id)
    return ids


def marketplace_user_ids(user):
    """Students this user can currently message because of a live marketplace inquiry."""
    ids = set()
    for buyer_id, seller_id in _inquiries().live().involving(user).values_list("buyer_id", "listing__seller_id"):
        ids.add(seller_id if buyer_id == user.pk else buyer_id)
    return ids


def messageable_user_ids(user):
    return connected_user_ids(user) | marketplace_user_ids(user)


def can_message(user, other):
    if not other or user.pk == other.pk:
        return False
    return Connection.are_connected(user, other) or _inquiries().live().between(user, other).exists()


def live_inquiries_by_conversation(user):
    """{conversation_id: [Inquiry, ...]} for the user's live inquiries, buying or selling."""
    grouped = {}
    for inquiry in _inquiries().live().involving(user).select_related("listing"):
        grouped.setdefault(inquiry.conversation_id, []).append(inquiry)
    return grouped
