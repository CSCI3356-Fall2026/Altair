from .club_chats import club_unread_total
from .models import Connection, Message
from .permissions import messageable_user_ids


def messaging_badge(request):
    """Count of new connection requests, unread messages and unread club chat messages, shown on the sidebar's Messages link."""
    user = getattr(request, "user", None)
    if not user or not user.is_authenticated:
        return {}

    pending_requests = Connection.objects.filter(receiver=user, status="PENDING").count()

    # Unread messages only count while you can still message the sender:
    # a current connection, or a live marketplace inquiry
    unread_messages = Message.objects.filter(
        conversation__participants=user, is_read=False, sender_id__in=messageable_user_ids(user)
    ).count()

    # Club group chats are listed in Messages too, so their unread messages count here
    return {"messaging_badge": pending_requests + unread_messages + club_unread_total(user)}
