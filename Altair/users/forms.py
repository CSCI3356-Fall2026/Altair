from datetime import date

from django import forms
from clubs.models import ClubMembership

from .models import Profile
from .image_editing import ImageEditorFormMixin


def graduation_years():
    """Class years students can pick: last year through six years out."""
    current_year = date.today().year
    return list(range(current_year - 1, current_year + 7))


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
            "major_1": forms.TextInput(
                attrs={"placeholder": "Enter your first major"}
            ),
            "major_2": forms.TextInput(
                attrs={"placeholder": "Enter your second major"}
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

    def _save_m2m(self):
        super()._save_m2m()
        selected = self.cleaned_data["profile_clubs"].values_list("pk", flat=True)
        memberships = ClubMembership.objects.filter(user_id=self.instance.user_id)
        memberships.filter(pk__in=selected).update(show_on_profile=True)
        memberships.exclude(pk__in=selected).update(show_on_profile=False)


class ProfilePrivacyForm(forms.ModelForm):
    class Meta:
        model = Profile
        fields = ["visibility"]
        labels = {"visibility": "Who can view your profile?"}
        widgets = {"visibility": forms.Select(attrs={"aria-describedby": "visibility-help"})}
