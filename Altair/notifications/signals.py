"""Turns things that happen in other apps into notifications, without those apps knowing about it."""
from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver
from django.urls import reverse

from messaging.models import Connection, Message

from .models import Notification
from .services import notify


def display_name(user):
    return user.get_full_name() or user.email


@receiver(pre_save, sender=Connection)
def remember_old_status(sender, instance, **kwargs):
    # A declined request can be sent again on the same row, so compare with what was saved before
    instance._old_status = (
        Connection.objects.filter(pk=instance.pk).values_list("status", flat=True).first()
        if instance.pk else None
    )


@receiver(post_save, sender=Connection)
def connection_changed(sender, instance, created, **kwargs):
    old_status = getattr(instance, "_old_status", None)
    if instance.status == old_status:
        return

    if instance.status == "PENDING":
        notify(instance.receiver, Notification.CONNECTION_REQUEST,
               f"{display_name(instance.requester)} sent you a connection request",
               url=reverse("inbox"), actor=instance.requester)
    elif instance.status == "ACCEPTED":
        notify(instance.requester, Notification.CONNECTION_ACCEPTED,
               f"{display_name(instance.receiver)} accepted your connection request",
               url=reverse("student_profile", args=[instance.receiver_id]), actor=instance.receiver)


@receiver(post_save, sender=Message)
def new_message(sender, instance, created, **kwargs):
    if not created:
        return
    conversation = instance.conversation
    if instance.listing_id:
        text = f"{display_name(instance.sender)} messaged you about {instance.listing.title}"
    else:
        text = f"{display_name(instance.sender)} sent you a message"
    url = reverse("conversation_detail", args=[conversation.pk])
    for other in conversation.participants.exclude(pk=instance.sender_id):
        # One unread notification per conversation, even if they send several messages
        notify(other, Notification.MESSAGE, text, url=url, actor=instance.sender, group=True)
