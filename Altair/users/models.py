from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models


class User(AbstractUser):
    pass


class InterestTag(models.Model):
    name = models.CharField(max_length=50, unique=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


# Access identity information through profile.user.get_full_name() or profile.user.email

class Profile(models.Model):
    class Visibility(models.TextChoices):
        ALL = "all", "All students can view profile"
        CONNECTIONS = "connections", "Only connections can view profile"

    visibility = models.CharField(max_length=12, choices=Visibility.choices, default=Visibility.ALL)

    class PictureVisibility(models.TextChoices):
        ALL = "all", "All students"
        CONNECTIONS = "connections", "Only my connections"

    # Who sees the profile picture anywhere on the site; everyone else gets initials (see users/privacy.py)
    picture_visibility = models.CharField(
        max_length=12, choices=PictureVisibility.choices, default=PictureVisibility.ALL
    )

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="profile",
    )

    # Allows incomplete profiles after Google signup
    # Requires these fields when the student completes profile creation
    class_year = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        validators=[
            MinValueValidator(1900),
            MaxValueValidator(2200),
        ],
    )
    major_1 = models.CharField(max_length=100, blank=True)
    major_2 = models.CharField(max_length=100, blank=True)

    profile_picture = models.ImageField(
        upload_to="profile_pictures/",
        blank=True,
    )

    profile_banner = models.ImageField(
        upload_to="profile_banners/",
        blank=True,
    )
    
    profile_picture_original = models.ImageField(upload_to="profile_originals/", blank=True)
    profile_banner_original = models.ImageField(upload_to="banner_originals/", blank=True)
    profile_picture_crop = models.JSONField(default=dict, blank=True)
    profile_banner_crop = models.JSONField(default=dict, blank=True)

    bio = models.TextField(max_length=1000, blank=True)

    interests = models.ManyToManyField(
        InterestTag,
        blank=True,
        related_name="profiles",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    @property
    def is_complete(self):
        return self.class_year is not None and bool(self.major_1.strip())

    def clean(self):
        super().clean()

        self.major_1 = self.major_1.strip()
        self.major_2 = self.major_2.strip()

        if self.major_2 and not self.major_1:
            raise ValidationError({
                "major_1": "Enter your first major before a second major.",
            })

        if (
            self.major_1
            and self.major_2
            and self.major_1.casefold() == self.major_2.casefold()
        ):
            raise ValidationError({
                "major_2": "Choose a different second major.",
            })

    def __str__(self):
        return self.user.get_full_name() or self.user.email
