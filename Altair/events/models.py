from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import models
from django.urls import reverse
from django.utils import timezone

from notifications.models import Notification
from notifications.services import notify
from users.models import InterestTag, Profile


def class_year_of(user):
    return Profile.objects.filter(user=user).values_list("class_year", flat=True).first()


class EventQuerySet(models.QuerySet):
    def visible_to(self, user):
        if not user.is_authenticated:
            return self.none()

        Q = models.Q
        visible = (
            Q(host=user)
            | Q(visibility="public")
            | Q(visibility="members", club__memberships__user=user)
        )
        year = class_year_of(user)
        if year:
            visible |= Q(visibility="class_years", allowed_class_years__contains=str(year))
        return self.filter(visible).distinct()


class Event(models.Model):
    objects = EventQuerySet.as_manager()

    class Visibility(models.TextChoices):
        PUBLIC = "public", "Public"
        MEMBERS = "members", "Members only"
        CLASS_YEARS = "class_years", "Certain class years"

    club = models.ForeignKey("clubs.Club", null=True, blank=True,
                             on_delete=models.CASCADE, related_name="events")
    visibility = models.CharField(max_length=20, choices=Visibility, default=Visibility.PUBLIC)

    # Comma-separated graduation years, e.g. "2027,2028", used when visibility is class_years
    allowed_class_years = models.CharField(max_length=50, blank=True)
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

    image = models.ImageField(upload_to="event_images/", blank=True)
    image_original = models.ImageField(upload_to="event_images/originals/", blank=True)
    image_crop = models.JSONField(default=dict, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["start_time"]

    def __str__(self):
        return self.title

    def notify_cancelled(self, cancelled_by):
        """Tells everyone who RSVP'd, going or waitlisted, that the event won't happen."""
        start = timezone.localtime(self.start_time)
        when = f"{start:%a, %b} {start.day}"
        for rsvp in self.rsvps.select_related("user"):
            notify(rsvp.user, Notification.EVENT_CANCELLED, f"{self.title} on {when} was cancelled",
                   url=reverse("event_list"), actor=cancelled_by)

    def get_absolute_url(self):
        return reverse("event_detail", args=[self.pk])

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

    @property
    def has_started(self):
        return self.start_time <= timezone.now()

    def add_rsvp(self, user):
        if not self.can_view(user):
            raise PermissionDenied
        if self.has_started:
            raise ValidationError("This event has already started, so RSVPs are closed.")
        status = RSVP.WAITLIST if self.is_full else RSVP.GOING
        rsvp, created = RSVP.objects.get_or_create(event=self, user=user, defaults={"status": status})

        if created:
            name = user.get_full_name() or user.email
            if rsvp.status == RSVP.GOING:
                text = f"{name} is going to {self.title}"
            else:
                text = f"{name} joined the waitlist for {self.title}"
            notify(self.host, Notification.RSVP, text, url=self.get_absolute_url(), actor=user)
        return rsvp

    def cancel_rsvp(self, user):
        rsvp = self.rsvps.filter(user=user).first()
        if rsvp is None:
            return

        was_going = rsvp.status == RSVP.GOING
        rsvp.delete()

        # Anything they said they'd bring is open again for someone else
        self.slots.filter(claimed_by=user).update(claimed_by=None)

        # A spot opened up, so the first eligible person on the waitlist gets it
        if was_going:
            self.fill_open_spots()

    def fill_open_spots(self):
        """Moves waitlisted students to going, oldest first, while there's room.

        Runs when someone cancels and when the host raises or removes the capacity.
        Skips students who can no longer see the event, and does nothing once it has started.
        """
        if self.has_started:
            return
        for waiting in self.waitlist().order_by("created_at", "pk").select_related("user"):
            if self.is_full:
                break
            if not self.can_view(waiting.user):
                continue
            waiting.status = RSVP.GOING
            waiting.save(update_fields=["status"])
            notify(waiting.user, Notification.WAITLIST_SPOT,
                   f"A spot opened up. You're now going to {self.title}",
                   url=self.get_absolute_url())

    @property
    def class_year_list(self):
        return [int(year) for year in self.allowed_class_years.split(",") if year]

    @property
    def audience_label(self):
        if self.visibility == self.Visibility.CLASS_YEARS:
            return "Class of " + ", ".join(str(year) for year in self.class_year_list)
        if self.visibility == self.Visibility.MEMBERS:
            return "Members only"
        return ""

    def can_view(self, user):
        if not user.is_authenticated:
            return False
        if self.host_id == user.pk or self.visibility == self.Visibility.PUBLIC:
            return True
        if self.visibility == self.Visibility.MEMBERS:
            return bool(self.club_id) and self.club.memberships.filter(user=user).exists()
        if self.visibility == self.Visibility.CLASS_YEARS:
            return class_year_of(user) in self.class_year_list
        return False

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


class SignupSlot(models.Model):
    """Something the host needs for the event, like a cooler, that an attendee can claim."""

    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="slots")
    item = models.CharField(max_length=80)
    claimed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="claimed_slots",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return f"{self.item} ({self.event})"


# Bulk cleanup for when a club or an account is deleted, so those deletes do what deleting one
# event or cancelling one RSVP does instead of silently dropping rows.

def notify_upcoming_cancelled(events, cancelled_by):
    """Sends "was cancelled" notices for the events that haven't started yet, before they're deleted."""
    for event in events.filter(start_time__gt=timezone.now()):
        event.notify_cancelled(cancelled_by)


def withdraw_all_rsvps(user):
    """Cancels every RSVP a student has, so each freed spot goes to the next person on the waitlist."""
    for rsvp in list(user.rsvps.select_related("event")):
        rsvp.event.cancel_rsvp(user)
