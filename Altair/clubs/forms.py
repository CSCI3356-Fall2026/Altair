from django import forms

from users.image_editing import ImageEditorFormMixin

from .models import Club, ClubAnnouncement


class ClubForm(ImageEditorFormMixin, forms.ModelForm):
    image_fields = ("logo", "banner")
    banner_field = "banner"
    logo_crop = forms.JSONField(required=False, widget=forms.HiddenInput)
    banner_crop = forms.JSONField(required=False, widget=forms.HiddenInput)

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


class ClubMessageForm(forms.Form):
    content = forms.CharField(max_length=2000, widget=forms.TextInput(attrs={
        "placeholder": "Message your club…", "autocomplete": "off",
        "aria-label": "Message your club",
    }))


class OSIVerificationForm(forms.Form):
    asserted_osi_verified = forms.BooleanField(
        label="I confirm that this club is already recognized by OSI.",
        error_messages={"required": "Confirm that your club is already recognized by OSI before applying."},
    )
