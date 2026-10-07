from datetime import date

from django import forms

from .models import Profile


class ProfileForm(forms.ModelForm):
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
            "student_organizations",
        ]
        labels = {
            "class_year": "Class year",
            "major_1": "First major",
            "major_2": "Second major",
            "profile_picture": "Profile picture",
            "profile_banner": "Profile banner",
            "interests": "Interest tags",
            "student_organizations": "Student organizations",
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
            "student_organizations": forms.CheckboxSelectMultiple(),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        current_year = date.today().year
        years = set(range(current_year - 1, current_year + 7))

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