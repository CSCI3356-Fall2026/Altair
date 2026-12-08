from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone

from .categories import CATEGORY_CHOICES

MAX_TAGS = 5
# Reports from this many different students hide a listing until a moderator reviews it
REPORTS_TO_HIDE = 3


class Listing(models.Model):
    class Condition(models.TextChoices):
        NEW = "new", "New"
        LIKE_NEW = "like_new", "Like new"
        GOOD = "good", "Good"
        FAIR = "fair", "Fair"

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        RESERVED = "reserved", "Reserved"
        SOLD = "sold", "Sold"

    seller = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="listings")
    title = models.CharField(max_length=100)
    price = models.DecimalField(max_digits=7, decimal_places=2,
                                validators=[MinValueValidator(0), MaxValueValidator(10000)])
    description = models.TextField(max_length=1000)
    condition = models.CharField(max_length=10, choices=Condition, default=Condition.GOOD)
    category = models.CharField(max_length=30, choices=CATEGORY_CHOICES, default="other")
    # Comma-separated, e.g. "Electronics,Calculators,STEM"
    tags = models.CharField(max_length=150, blank=True)
    photo = models.ImageField(upload_to="listing_photos/", blank=True)
    photo_original = models.ImageField(upload_to="listing_photos/originals/", blank=True)
    photo_crop = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=10, choices=Status, default=Status.ACTIVE)
    # Set automatically once enough students report it; cleared by a moderator in the admin
    hidden_for_review = models.BooleanField(default=False)

    # Set when the seller reserves the item for someone; both sides confirm the handoff
    buyer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                              related_name="purchases")
    buyer_confirmed = models.BooleanField(default=False)
    seller_confirmed = models.BooleanField(default=False)
    sold_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.title

    @property
    def tag_list(self):
        return [tag for tag in self.tags.split(",") if tag]

    @property
    def price_label(self):
        if self.price == 0:
            return "Free"
        if self.price == int(self.price):
            return f"${int(self.price)}"
        return f"${self.price}"

    def reserve_for(self, buyer):
        self.status = self.Status.RESERVED
        self.buyer = buyer
        self.buyer_confirmed = False
        self.seller_confirmed = False
        self.save()

    def release(self):
        self.status = self.Status.ACTIVE
        self.buyer = None
        self.buyer_confirmed = False
        self.seller_confirmed = False
        self.save()

    def confirm(self, user):
        """Record that one side of the exchange happened. Returns True once both sides have confirmed."""
        if self.status != self.Status.RESERVED:
            return False
        if user.pk == self.seller_id:
            self.seller_confirmed = True
        elif user.pk == self.buyer_id:
            self.buyer_confirmed = True
        else:
            return False
        if self.buyer_confirmed and self.seller_confirmed:
            self.status = self.Status.SOLD
            self.sold_at = timezone.now()
        self.save()
        return self.status == self.Status.SOLD


    def visible_to(self, user):
        """Hidden listings stay visible to the seller, the reserved buyer and staff, and nobody else."""
        if not self.hidden_for_review:
            return True
        return user.is_staff or user.pk in (self.seller_id, self.buyer_id)

    def hide_if_reported(self):
        """Hides the listing once enough different students have open reports on it. Returns True if it hid."""
        if self.hidden_for_review:
            return False
        reporters = self.reports.filter(status=Report.Status.OPEN).values("reporter").distinct().count()
        if reporters < REPORTS_TO_HIDE:
            return False
        self.hidden_for_review = True
        self.save(update_fields=["hidden_for_review"])
        return True


class InquiryQuerySet(models.QuerySet):
    def live(self):
        """Inquiries that still let buyer and seller message: not closed, and the item is still on the market."""
        return self.filter(is_closed=False, listing__status__in=[Listing.Status.ACTIVE, Listing.Status.RESERVED])

    def between(self, user, other):
        Q = models.Q
        return self.filter(Q(buyer=user, listing__seller=other) | Q(buyer=other, listing__seller=user))

    def involving(self, user):
        return self.filter(models.Q(buyer=user) | models.Q(listing__seller=user))


class Inquiry(models.Model):
    """A buyer asking a seller about a listing. Lets them DM without being connected while the item is for sale."""

    objects = InquiryQuerySet.as_manager()

    listing = models.ForeignKey(Listing, on_delete=models.CASCADE, related_name="inquiries")
    buyer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="inquiries")
    conversation = models.ForeignKey("messaging.Conversation", on_delete=models.CASCADE, related_name="inquiries")
    # The seller can close an inquiry to stop unwanted messages
    is_closed = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]
        verbose_name_plural = "inquiries"
        constraints = [
            models.UniqueConstraint(fields=["listing", "buyer"], name="one_inquiry_per_buyer_per_listing"),
        ]

    def __str__(self):
        return f"{self.buyer} asking about {self.listing}"

    @property
    def is_live(self):
        return not self.is_closed and self.listing.status in (Listing.Status.ACTIVE, Listing.Status.RESERVED)


class SellerRating(models.Model):
    """The buyer's rating of the seller after a completed exchange. One per listing."""

    listing = models.OneToOneField(Listing, on_delete=models.CASCADE, related_name="rating")
    seller = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="seller_ratings")
    rater = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="given_ratings")
    stars = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(5)])
    note = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.stars}★ for {self.seller} ({self.listing})"


def seller_rating_summary(user):
    """(average stars rounded to one decimal, count) for a seller, or (None, 0)."""
    stats = SellerRating.objects.filter(seller=user).aggregate(avg=models.Avg("stars"), count=models.Count("id"))
    if not stats["count"]:
        return None, 0
    return round(stats["avg"], 1), stats["count"]


class Report(models.Model):
    """A student flagging a listing or another student for a moderator to review in the admin."""

    class Reason(models.TextChoices):
        SCAM = "scam", "Scam or fraud"
        PAYMENT = "payment", "Asked me to pay before the handoff"
        MISREPRESENTED = "misrepresented", "Fake, counterfeit or not as described"
        PROHIBITED = "prohibited", "Prohibited item"
        HARASSMENT = "harassment", "Harassment or abuse"
        OTHER = "other", "Something else"

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        DISMISSED = "dismissed", "Dismissed"
        ACTIONED = "actioned", "Action taken"

    reporter = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="reports_made")
    reported_user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                      related_name="reports_received")
    # Empty for a report about a student rather than a listing. Kept if the seller deletes the listing.
    listing = models.ForeignKey(Listing, on_delete=models.SET_NULL, null=True, blank=True, related_name="reports")
    listing_title = models.CharField(max_length=100, blank=True)
    reason = models.CharField(max_length=20, choices=Reason)
    details = models.TextField(max_length=1000, blank=True)
    status = models.CharField(max_length=10, choices=Status, default=Status.OPEN)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name="+")
    reviewed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["reporter", "listing"], condition=models.Q(listing__isnull=False),
                                    name="one_report_per_listing_per_student"),
        ]

    def __str__(self):
        about = f"“{self.listing_title}”" if self.listing_title else str(self.reported_user)
        return f"{self.reporter} reported {about}: {self.get_reason_display()}"
