from django.conf import settings
from django.db import models


class Notification(models.Model):
    RSVP = "rsvp"
    WAITLIST_SPOT = "waitlist_spot"
    CONNECTION_REQUEST = "connection_request"
    CONNECTION_ACCEPTED = "connection_accepted"
    MESSAGE = "message"
    EVENT_CANCELLED = "event_cancelled"
    RESERVATION_CANCELLED = "reservation_cancelled"
    KIND_CHOICES = [
        (RSVP, "New RSVP"),
        (WAITLIST_SPOT, "Off the waitlist"),
        (CONNECTION_REQUEST, "Connection request"),
        (CONNECTION_ACCEPTED, "New connection"),
        (MESSAGE, "New message"),
        (EVENT_CANCELLED, "Event cancelled"),
        (RESERVATION_CANCELLED, "Reservation cancelled"),
    ]

    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notifications",
    )
    # The student whose action caused it, if there is one
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    kind = models.CharField(max_length=30, choices=KIND_CHOICES)
    text = models.CharField(max_length=200)
    # Where clicking the notification takes you
    url = models.CharField(max_length=200, blank=True)
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        indexes = [models.Index(fields=["recipient", "is_read"])]

    def __str__(self):
        return f"To {self.recipient}: {self.text}"
