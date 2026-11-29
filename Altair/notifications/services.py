from django.utils import timezone

from .models import Notification


def notify(recipient, kind, text, url="", actor=None, group=False):
    """Creates a notification. With group=True, an unread one of the same kind from the same
    student is updated instead, so ten messages in a row don't make ten notifications."""
    if recipient is None or (actor is not None and actor.pk == recipient.pk):
        return None

    if group:
        existing = Notification.objects.filter(
            recipient=recipient, kind=kind, actor=actor, url=url, is_read=False
        ).first()
        if existing:
            existing.text = text
            existing.created_at = timezone.now()
            existing.save(update_fields=["text", "created_at"])
            return existing

    return Notification.objects.create(recipient=recipient, actor=actor, kind=kind, text=text, url=url)
