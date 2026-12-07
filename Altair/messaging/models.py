from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models


class Connection(models.Model):
    STATUS_CHOICES = [
        ("PENDING", "Pending"),
        ("ACCEPTED", "Accepted"),
        ("DECLINED", "Declined"),
    ]

    requester = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="sent_connections",
        on_delete=models.CASCADE,
    )
    receiver = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="received_connections",
        on_delete=models.CASCADE,
    )
    status = models.CharField(
        max_length=10, choices=STATUS_CHOICES, default="PENDING"
    )
    request_note = models.CharField(
        max_length=300,
        blank=True,
        default="",
        help_text="Optional note sent with connection request (max 300 chars)",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["requester", "receiver"], name="unique_connection_request"
            )
        ]
        ordering = ["-created_at"]

    def clean(self):
        super().clean()
        if self.requester_id and self.receiver_id and self.requester_id == self.receiver_id:
            raise ValidationError("You cannot send a connection request to yourself.")

    @classmethod
    def are_connected(cls, user1, user2):
        if not user1 or not user2 or user1 == user2:
            return False
        return cls.objects.filter(
            status="ACCEPTED"
        ).filter(
            models.Q(requester=user1, receiver=user2) | models.Q(requester=user2, receiver=user1)
        ).exists()

    def __str__(self):
        return f"{self.requester} -> {self.receiver} ({self.status})"


class Block(models.Model):
    """One student blocking another: no requests or messages either way, and neither sees the other in Find & Connect."""

    blocker = models.ForeignKey(
        settings.AUTH_USER_MODEL, related_name="blocks_made", on_delete=models.CASCADE
    )
    blocked = models.ForeignKey(
        settings.AUTH_USER_MODEL, related_name="blocked_by", on_delete=models.CASCADE
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["blocker", "blocked"], name="unique_block")
        ]
        ordering = ["-created_at"]

    def clean(self):
        super().clean()
        if self.blocker_id and self.blocked_id and self.blocker_id == self.blocked_id:
            raise ValidationError("You cannot block yourself.")

    @classmethod
    def exists_between(cls, user1, user2):
        return cls.objects.filter(
            models.Q(blocker=user1, blocked=user2) | models.Q(blocker=user2, blocked=user1)
        ).exists()

    def __str__(self):
        return f"{self.blocker} blocked {self.blocked}"


class Conversation(models.Model):
    participants = models.ManyToManyField(
        settings.AUTH_USER_MODEL, related_name="conversations"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]

    @classmethod
    def get_or_create_for_users(cls, user1, user2, require_connection=True):
        # Marketplace inquiries pass require_connection=False; see messaging/permissions.py
        if require_connection and not Connection.are_connected(user1, user2):
            raise ValidationError("Direct messages are restricted to accepted connections only.")
        
        conversations = cls.objects.filter(participants=user1).filter(participants=user2)
        if conversations.exists():
            return conversations.first()
        
        conversation = cls.objects.create()
        conversation.participants.add(user1, user2)
        return conversation

    def get_other_participant(self, user):
        return self.participants.exclude(id=user.id).first()

    def __str__(self):
        usernames = ", ".join([u.username for u in self.participants.all()])
        return f"Conversation ({usernames})"


class ListingEvent(models.TextChoices):
    INQUIRY = "inquiry", "Asking about"
    RESERVED = "reserved", "Reserved"
    RELEASED = "released", "Reservation cancelled"
    # Sent to everyone else who asked about the item
    RESERVED_OTHER = "reserved_other", "Reserved for someone else"
    AVAILABLE = "available", "Available again"


class Message(models.Model):
    conversation = models.ForeignKey(
        Conversation, related_name="messages", on_delete=models.CASCADE
    )
    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL, related_name="sent_messages", on_delete=models.CASCADE
    )
    content = models.TextField(max_length=2000)
    # Marketplace cards: a listing plus what happened to it ("Asking about", "Reserved", ...)
    listing = models.ForeignKey(
        "marketplace.Listing", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    listing_event = models.CharField(max_length=20, choices=ListingEvent, blank=True)
    is_read = models.BooleanField(default=False)
    timestamp = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["timestamp"]

    def clean(self):
        super().clean()
        if self.sender not in self.conversation.participants.all():
            raise ValidationError("Sender is not a participant in this conversation.")

    @property
    def is_listing_card(self):
        return bool(self.listing_event)

    def __str__(self):
        return f"Message from {self.sender} at {self.timestamp.strftime('%Y-%m-%d %H:%M')}"


class MessageReaction(models.Model):
    """One emoji per student per message, the same set club chat offers."""

    EMOJIS = [("🔥", "Fire"), ("❤️", "Heart"), ("😂", "Laughing"), ("👍", "Thumbs up")]
    message = models.ForeignKey(Message, on_delete=models.CASCADE, related_name="reactions")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    emoji = models.CharField(max_length=8, choices=EMOJIS)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["message", "user"], name="unique_message_reaction")]

    def __str__(self):
        return f"{self.user} reacted {self.emoji} to message {self.message_id}"
