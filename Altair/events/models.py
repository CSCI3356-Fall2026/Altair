from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.db import models

from users.models import InterestTag


class EventQuerySet(models.QuerySet):
    def visible_to(self, user):
        if not user.is_authenticated:
            return self.none()
        return self.filter(
            models.Q(club__isnull=True) | models.Q(visibility="public")
            | models.Q(club__memberships__user=user)
        ).distinct()


class Event(models.Model):
    objects = EventQuerySet.as_manager()

    class Visibility(models.TextChoices):
        PUBLIC = "public", "Public"
        MEMBERS = "members", "Members only"

    club = models.ForeignKey("clubs.Club", null=True, blank=True,
                             on_delete=models.CASCADE, related_name="events")
    visibility = models.CharField(max_length=10, choices=Visibility, default=Visibility.PUBLIC)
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
        on_delete=models.SET_NULL,
        null=True,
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

    def going(self):
        return self.rsvps.filter(status=RSVP.GOING)

    def waitlist(self):
        return self.rsvps.filter(status=RSVP.WAITLIST)

    @property
    def going_count(self):
        return self.going().count()

    @property
    def is_full(self):
        return self.capacity is not None and self.going_count >= self.capacity

    @property
    def spots_left(self):
        if self.capacity is None:
            return None
        return max(self.capacity - self.going_count, 0)

    def add_rsvp(self, user):
        if not self.can_view(user):
            raise PermissionDenied
        status = RSVP.WAITLIST if self.is_full else RSVP.GOING
        rsvp, _ = RSVP.objects.get_or_create(event=self, user=user, defaults={"status": status})
        return rsvp

    def cancel_rsvp(self, user):
        rsvp = self.rsvps.filter(user=user).first()
        if rsvp is None:
            return

        was_going = rsvp.status == RSVP.GOING
        rsvp.delete()

        # A spot opened up, so the first person on the waitlist gets it
        if was_going:
            waiting = self.waitlist()
            if self.club_id and self.visibility == "members":
                waiting = waiting.filter(user__club_memberships__club_id=self.club_id)
            next_in_line = waiting.first()
            if next_in_line:
                next_in_line.status = RSVP.GOING
                next_in_line.save()

    def can_view(self, user):
        return user.is_authenticated and (
            not self.club_id or self.visibility == "public"
            or self.club.memberships.filter(user=user).exists()
        )

    def can_manage(self, user):
        if not self.club_id:
            return self.host_id == user.pk
        return self.club.memberships.filter(user=user, role__in=["admin", "mod"]).exists()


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
