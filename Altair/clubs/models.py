from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils.text import slugify
import uuid


class Club(models.Model):
    class Category(models.TextChoices):
        ACADEMIC = "academic", "Academic & professional"
        ARTS = "arts", "Arts & performance"
        CULTURE = "culture", "Culture & identity"
        FAITH = "faith", "Faith & spirituality"
        SERVICE = "service", "Service & advocacy"
        SPORTS = "sports", "Sports & recreation"
        OTHER = "other", "Other"

    class JoinPolicy(models.TextChoices):
        OPEN = "open", "Open — join instantly"
        APPROVAL = "approval", "Approval required"

    name = models.CharField(max_length=150, unique=True)
    slug = models.SlugField(max_length=180, unique=True)
    description = models.TextField(max_length=3000, blank=True)
    logo = models.ImageField(upload_to="club_logos/", blank=True)
    banner = models.ImageField(upload_to="club_banners/", blank=True)
    logo_original = models.ImageField(upload_to="club_logo_originals/", blank=True)
    banner_original = models.ImageField(upload_to="club_banner_originals/", blank=True)
    logo_crop = models.JSONField(default=dict, blank=True)
    banner_crop = models.JSONField(default=dict, blank=True)
    category = models.CharField(max_length=20, choices=Category, default=Category.OTHER)
    tags = models.ManyToManyField("users.InterestTag", blank=True, related_name="clubs")
    join_policy = models.CharField(max_length=10, choices=JoinPolicy, default=JoinPolicy.APPROVAL)
    osi_verified = models.BooleanField(default=False)
    creator = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                on_delete=models.SET_NULL, related_name="created_clubs")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = f"{slugify(self.name)[:140] or 'club'}-{uuid.uuid4().hex[:12]}"
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("clubs:detail", args=[self.slug])

    def __str__(self):
        return self.name


class ClubMembership(models.Model):
    class Role(models.TextChoices):
        MEMBER = "member", "Member"
        MOD = "mod", "Mod"
        ADMIN = "admin", "Admin"

    club = models.ForeignKey(Club, on_delete=models.CASCADE, related_name="memberships")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="club_memberships")
    role = models.CharField(max_length=10, choices=Role, default=Role.MEMBER)
    title = models.CharField(max_length=100, blank=True)
    show_on_profile = models.BooleanField(default=True)
    joined_at = models.DateTimeField(auto_now_add=True)
    last_read_message_id = models.PositiveBigIntegerField(default=0)

    class Meta:
        ordering = ["joined_at", "pk"]
        constraints = [models.UniqueConstraint(fields=["club", "user"], name="unique_club_member")]

    @property
    def can_manage(self):
        return self.role in (self.Role.MOD, self.Role.ADMIN)

    @property
    def is_admin(self):
        return self.role == self.Role.ADMIN

    @property
    def rank(self):
        return {self.Role.MEMBER: 1, self.Role.MOD: 2, self.Role.ADMIN: 3}[self.role]

    def __str__(self):
        return f"{self.user} · {self.club} ({self.get_role_display()})"


class ClubJoinRequest(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        DECLINED = "declined", "Declined"
        CANCELLED = "cancelled", "Cancelled"

    club = models.ForeignKey(Club, on_delete=models.CASCADE, related_name="join_requests")
    applicant = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                  related_name="club_join_requests")
    status = models.CharField(max_length=10, choices=Status, default=Status.PENDING)
    requested_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                 on_delete=models.SET_NULL, related_name="reviewed_club_requests")

    class Meta:
        ordering = ["requested_at"]
        constraints = [models.UniqueConstraint(fields=["club", "applicant"], name="unique_club_request")]


class ClubAnnouncement(models.Model):
    club = models.ForeignKey(Club, on_delete=models.CASCADE, related_name="announcements")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    title = models.CharField(max_length=150)
    body = models.TextField(max_length=5000)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.title


class ClubMessage(models.Model):
    club = models.ForeignKey(Club, on_delete=models.CASCADE, related_name="chat_messages")
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    content = models.TextField(max_length=2000)
    is_pinned = models.BooleanField(default=False)
    pinned_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["pk"]
        indexes = [models.Index(fields=["club", "id"], name="club_chat_cursor_idx")]


class ClubMessageReaction(models.Model):
    EMOJIS = [("🔥", "Fire"), ("❤️", "Heart"), ("😂", "Laughing"), ("👍", "Thumbs up")]
    message = models.ForeignKey(ClubMessage, on_delete=models.CASCADE, related_name="reactions")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    emoji = models.CharField(max_length=8, choices=EMOJIS)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["message", "user"], name="unique_club_message_reaction")]


class OSIVerificationApplication(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        DECLINED = "declined", "Declined"

    club = models.ForeignKey(Club, on_delete=models.CASCADE, related_name="osi_applications")
    applicant = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL,
                                  related_name="osi_applications")
    asserted_osi_verified = models.BooleanField(default=False)
    member_count_at_submission = models.PositiveIntegerField()
    status = models.CharField(max_length=10, choices=Status, default=Status.PENDING)
    submitted_at = models.DateTimeField(auto_now_add=True)
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                 on_delete=models.SET_NULL, related_name="reviewed_osi_applications")
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-submitted_at", "-pk"]
        constraints = [models.UniqueConstraint(fields=["club"], condition=models.Q(status="pending"),
                                              name="one_pending_osi_application")]

    def __str__(self):
        return f"{self.club}: {self.get_status_display()}"
