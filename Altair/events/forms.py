from django import forms
from django.utils import timezone

from .models import Event
from clubs.models import Club


class EventForm(forms.ModelForm):
    club = forms.ModelChoiceField(queryset=Club.objects.none(), required=False,
                                  empty_label="Personal event (no club)")
    visibility = forms.ChoiceField(choices=Event.Visibility.choices, required=False, initial="public")

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        if user:
            self.fields["club"].queryset = Club.objects.filter(
                memberships__user=user, memberships__role__in=["admin", "mod"])
        if self.instance.pk:
            self.fields.pop("club")

    class Meta:
        model = Event
        fields = ["club", "title", "category", "start_time", "location", "description", "tags", "capacity", "visibility"]
        labels = {
            "start_time": "Date and time",
            "tags": "Interest tags",
            "capacity": "Capacity (leave blank for no limit)",
        }
        widgets = {
            "title": forms.TextInput(attrs={"placeholder": "e.g. Eagles Tailgate: BC vs. Louisville"}),
            "start_time": forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
            "location": forms.TextInput(attrs={"placeholder": "e.g. Alumni Stadium Lot A"}),
            "description": forms.Textarea(attrs={"rows": 4, "placeholder": "What's the plan?"}),
            "tags": forms.CheckboxSelectMultiple(),
            "capacity": forms.NumberInput(attrs={"min": 1, "placeholder": "e.g. 50"}),
        }

    def clean_start_time(self):
        start_time = self.cleaned_data["start_time"]
        if start_time < timezone.now():
            raise forms.ValidationError("The event can't start in the past.")
        return start_time

    def clean_capacity(self):
        capacity = self.cleaned_data["capacity"]
        if capacity == 0:
            raise forms.ValidationError("Capacity must be at least 1.")
        return capacity

    def clean(self):
        data = super().clean()
        data["visibility"] = data.get("visibility") or "public"
        club = self.instance.club if self.instance.pk else data.get("club")
        if data["visibility"] == "members" and not club:
            self.add_error("visibility", "Members-only visibility requires a club.")
        return data
