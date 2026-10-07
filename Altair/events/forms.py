from django import forms
from django.utils import timezone

from .models import Event


class EventForm(forms.ModelForm):
    class Meta:
        model = Event
        fields = ["title", "category", "start_time", "location", "description", "tags", "capacity"]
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
