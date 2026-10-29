from django.db.models import Q

from .models import Connection, Message


def messaging_badge(request):
    """Count of new connection requests and unread messages, shown on the sidebar's Messages link."""
    user = getattr(request, "user", None)
    if not user or not user.is_authenticated:
        return {}

    pending_requests = Connection.objects.filter(receiver=user, status="PENDING").count()

    # Unread messages only count while you're still connected to the sender
    connected_ids = set()
    for requester_id, receiver_id in Connection.objects.filter(
        Q(requester=user) | Q(receiver=user), status="ACCEPTED"
    ).values_list("requester_id", "receiver_id"):
        connected_ids.add(receiver_id if requester_id == user.id else requester_id)
    unread_messages = Message.objects.filter(
        conversation__participants=user, is_read=False, sender_id__in=connected_ids
    ).count()

    return {"messaging_badge": pending_requests + unread_messages}
