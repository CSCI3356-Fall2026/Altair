from django import forms
from django.utils import timezone
from django.utils.html import format_html, format_html_join
from clubs.models import ClubMembership

from .models import Profile
from .image_editing import ImageEditorFormMixin
from .majors import MAJORS, UNDECLARED, official_major

# The school year runs August to May, so a new senior class starts in August
SCHOOL_YEAR_START_MONTH = 8


def senior_class_year(today=None):
    """The class year of this school year's seniors. Uses the campus date, not the server's (UTC) one."""
    today = today or timezone.localdate()
    return today.year + 1 if today.month >= SCHOOL_YEAR_START_MONTH else today.year


def graduation_years():
    """Class years students can pick: last year through six years out."""
    current_year = timezone.localdate().year
    return list(range(current_year - 1, current_year + 7))


class MajorInput(forms.TextInput):
    """A text box that suggests BC majors as you type, using the browser's built-in datalist (no JavaScript)."""

    def __init__(self, attrs=None, include_undeclared=False):
        super().__init__(attrs)
        self.include_undeclared = include_undeclared

    def render(self, name, value, attrs=None, renderer=None):
        list_id = f"{name}-options"
        box = super().render(name, value, {**(attrs or {}), "list": list_id, "autocomplete": "off"}, renderer)
        choices = sorted(MAJORS.items())
        if self.include_undeclared:
            choices = [(UNDECLARED, "Haven't picked yet")] + choices
        options = format_html_join("", '<option value="{}" label="{}"></option>', choices)
        return format_html('{}<datalist id="{}">{}</datalist>', box, list_id, options)


class ProfileClubChoiceField(forms.ModelMultipleChoiceField):
    def label_from_instance(self, membership):
        return f"{membership.club.name} · {membership.title or 'Member'}"


class ProfileForm(ImageEditorFormMixin, forms.ModelForm):
    image_fields = ("profile_picture", "profile_banner")
    banner_field = "profile_banner"
    profile_picture_crop = forms.JSONField(required=False, widget=forms.HiddenInput)
    profile_banner_crop = forms.JSONField(required=False, widget=forms.HiddenInput)

    profile_clubs = ProfileClubChoiceField(
        queryset=ClubMembership.objects.none(),
        required=False,
        widget=forms.CheckboxSelectMultiple,
        label="Clubs to show on your profile",
    )

    class Meta:
        model = Profile
        fields = [
            "class_year",
            "major_1",
            "major_2",
            "profile_picture",
            "profile_banner",
            "bio",
            "interests",
            "profile_clubs",
        ]
        labels = {
            "class_year": "Class year",
            "major_1": "First major",
            "major_2": "Second major",
            "profile_picture": "Profile picture",
            "profile_banner": "Profile banner",
            "interests": "Interest tags",
        }
        widgets = {
            "major_1": MajorInput(
                attrs={"placeholder": "Start typing, e.g. Finance"}, include_undeclared=True
            ),
            "major_2": MajorInput(
                attrs={"placeholder": "Start typing, e.g. Economics"}
            ),
            "bio": forms.Textarea(attrs={
                "rows": 4,
                "placeholder": "What should other Eagles know about you?",
            }),
            "interests": forms.CheckboxSelectMultiple(),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        memberships = ClubMembership.objects.none()
        if self.instance.user_id:
            memberships = ClubMembership.objects.filter(
                user_id=self.instance.user_id
            ).select_related("club").order_by("club__name")
        self.fields["profile_clubs"].queryset = memberships
        if not self.is_bound:
            self.initial["profile_clubs"] = list(
                memberships.filter(show_on_profile=True).values_list("pk", flat=True)
            )

        years = set(graduation_years())

        # Preserve an existing graduation year outside the usual range.
        if self.instance.class_year:
            years.add(self.instance.class_year)

        self.fields["class_year"] = forms.TypedChoiceField(
            label="Class year",
            choices=[
                ("", "Select your graduation year"),
                *[(year, str(year)) for year in sorted(years)],
            ],
            coerce=int,
            empty_value=None,
            required=True,
        )
        self.fields["major_1"].required = True

    def clean_major_1(self):
        return self._official_major(self.cleaned_data["major_1"], allow_undeclared=True)

    def clean_major_2(self):
        if not self.cleaned_data["major_2"].strip():
            return ""
        return self._official_major(self.cleaned_data["major_2"], allow_undeclared=False)

    def _official_major(self, typed, allow_undeclared):
        # Only BC's own major names are saved, so the same major is always spelled the same way
        major = official_major(typed)
        if major is None or (major == UNDECLARED and not allow_undeclared):
            raise forms.ValidationError("Pick a major from BC's list. Start typing to see the options.")
        return major

    def _save_m2m(self):
        super()._save_m2m()
        selected = self.cleaned_data["profile_clubs"].values_list("pk", flat=True)
        memberships = ClubMembership.objects.filter(user_id=self.instance.user_id)
        memberships.filter(pk__in=selected).update(show_on_profile=True)
        memberships.exclude(pk__in=selected).update(show_on_profile=False)


class ProfilePrivacyForm(forms.ModelForm):
    class Meta:
        model = Profile
        fields = ["visibility", "picture_visibility"]
        labels = {
            "visibility": "Who can view your profile?",
            "picture_visibility": "Who can see your profile picture?",
        }
        widgets = {
            "visibility": forms.Select(attrs={"aria-describedby": "visibility-help"}),
            "picture_visibility": forms.Select(attrs={"aria-describedby": "picture-visibility-help"}),
        }
