"""Student directory behind Find & Connect: who you can find, and the search and filters to narrow it down.

Only students who finished their profile show up, and blocks hide students from each other both ways.
Interests and clubs only match on public profiles; a connections-only profile can still be found by
name, class year and major, which everyone can see.
"""
from django import forms
from django.apps import apps
from django.contrib.auth import get_user_model
from django.db.models import Q, Value
from django.db.models.functions import Concat

from users.forms import MajorInput, graduation_years, senior_class_year
from users.majors import official_major
from users.models import InterestTag, Profile

from .permissions import blocked_user_ids

User = get_user_model()

STANDINGS = ["Senior", "Junior", "Sophomore", "Freshman"]


def class_standing(class_year, today=None):
    """'Senior', 'Junior', ... for current undergrads, '' for anyone else (alumni, unusual years)."""
    if class_year is None:
        return ""
    years_left = class_year - senior_class_year(today)
    return STANDINGS[years_left] if 0 <= years_left < len(STANDINGS) else ""


def discoverable_students(viewer):
    """Active students with a finished profile, minus the viewer and anyone on either side of a block."""
    return (
        User.objects.filter(is_active=True, profile__class_year__isnull=False)
        .exclude(profile__major_1="")
        .exclude(pk=viewer.pk)
        .exclude(pk__in=blocked_user_ids(viewer))
        .select_related("profile")
    )


class DirectoryFilterForm(forms.Form):
    q = forms.CharField(required=False, max_length=100)
    # Suggests BC's majors as you type, the same list the profile form uses
    major = forms.CharField(required=False, max_length=100, widget=MajorInput(
        attrs={"placeholder": "e.g. Computer Science", "maxlength": 100}, include_undeclared=True))
    year = forms.TypedChoiceField(required=False, coerce=int, empty_value=None)
    club = forms.ModelChoiceField(required=False, queryset=None)
    interest = forms.ModelMultipleChoiceField(required=False, queryset=InterestTag.objects.all())

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Same years as the profile form's class year dropdown
        self.fields["year"].choices = [("", "Any year")] + [(y, str(y)) for y in graduation_years()]
        self.fields["club"].queryset = apps.get_model("clubs", "Club").objects.order_by("name")

    def filters(self):
        """The valid filters that were set; a bad value (like a deleted club) is ignored, not an error."""
        self.is_valid()
        data = getattr(self, "cleaned_data", {})
        return {
            "q": (data.get("q") or "").strip(),
            "major": (data.get("major") or "").strip(),
            "year": data.get("year"),
            "club": data.get("club"),
            "interests": list(data.get("interest") or []),
        }


def is_filtering(filters):
    return any(filters.values())


def filter_students(students, filters, *, connected=False):
    q, major = filters["q"], filters["major"]
    if q:
        students = students.annotate(
            directory_full_name=Concat("first_name", Value(" "), "last_name")
        ).filter(
            Q(first_name__icontains=q)
            | Q(last_name__icontains=q)
            | Q(directory_full_name__icontains=q)
            | Q(username__icontains=q)
        )
    if major:
        official = official_major(major)
        if official:
            # A major picked from BC's list matches only that major ("Business" not "General Business")
            students = students.filter(Q(profile__major_1__iexact=official) | Q(profile__major_2__iexact=official))
        else:
            # Anything else, like "Math", still matches part of a major's name
            students = students.filter(Q(profile__major_1__icontains=major) | Q(profile__major_2__icontains=major))
    if filters["year"]:
        students = students.filter(profile__class_year=filters["year"])

    visible_profile = Q() if connected else Q(profile__visibility=Profile.Visibility.ALL)
    if filters["interests"]:
        # Any of the picked interests; ranking still puts the closest matches first
        students = students.filter(visible_profile, profile__interests__in=filters["interests"])
    if filters["club"]:
        # Only memberships the student shows on their profile
        students = students.filter(
            visible_profile,
            club_memberships__club=filters["club"],
            club_memberships__show_on_profile=True,
        )
    return students.distinct()
