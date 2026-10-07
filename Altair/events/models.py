from django.conf import settings
from django.db import models

from users.models import InterestTag


class Event(models.Model):
    CATEGORY_CHOICES = [
        ("party", "Party"),
        ("tailgate", "Tailgate"),
        ("academic", "Academic"),
        ("faith", "Faith"),
        ("sports", "Sports"),
        ("club", "Club"),
        ("other", "Other"),
    ]

    host = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="hosted_events",
    )
    title = models.CharField(max_length=150)
    description = models.TextField(max_length=1000)
    location = models.CharField(max_length=150)
    start_time = models.DateTimeField()
    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES, default="other")
    tags = models.ManyToManyField(InterestTag, blank=True, related_name="events")

    # Leave blank for no limit
    capacity = models.PositiveIntegerField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["start_time"]

    def __str__(self):
        return self.title


class RSVP(models.Model):
    GOING = "going"
    WAITLIST = "waitlist"
    STATUS_CHOICES = [
        (GOING, "Going"),
        (WAITLIST, "Waitlist"),
    ]

    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="rsvps")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="rsvps",
    )
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=GOING)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]
        constraints = [
            models.UniqueConstraint(fields=["event", "user"], name="one_rsvp_per_user"),
        ]

    def __str__(self):
        return f"{self.user} - {self.event} ({self.status})"
