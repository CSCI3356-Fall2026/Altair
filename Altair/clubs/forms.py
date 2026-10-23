from django import forms

from .models import Club, ClubAnnouncement


class ClubForm(forms.ModelForm):
    class Meta:
        model = Club
        fields = ["name", "description", "logo", "banner", "category", "tags", "join_policy"]
        labels = {"tags": "Interests", "join_policy": "Membership"}
        widgets = {"description": forms.Textarea(attrs={"rows": 5}),
                   "tags": forms.CheckboxSelectMultiple()}


class AnnouncementForm(forms.ModelForm):
    class Meta:
        model = ClubAnnouncement
        fields = ["title", "body"]
        widgets = {"body": forms.Textarea(attrs={"rows": 6})}
