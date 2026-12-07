from django import forms

from users.image_editing import PhotoEditorFormMixin, strip_metadata

from .categories import CATEGORY_GROUPS
from .models import MAX_TAGS, Listing, Report, SellerRating

MAX_PHOTO_BYTES = 5 * 1024 * 1024


class ListingForm(PhotoEditorFormMixin, forms.ModelForm):
    image_fields = ("photo",)
    photo_title = "Listing photo"
    output_size = (1200, 900)
    max_photo_mb = 5
    photo_crop = forms.JSONField(required=False, widget=forms.HiddenInput)

    class Meta:
        model = Listing
        fields = ["photo", "title", "category", "price", "condition", "description", "tags"]
        labels = {
            "title": "Item",
            "price": "Price ($)",
            "tags": "Tags",
            "category": "Category",
        }
        help_texts = {
            "tags": f"Optional extra keywords, comma separated, up to {MAX_TAGS}.",
            "price": "Enter 0 to give it away for free.",
        }
        widgets = {
            "photo": forms.ClearableFileInput(attrs={"accept": "image/*"}),
            "title": forms.TextInput(attrs={"placeholder": "e.g. TI-84 Plus graphing calculator"}),
            "price": forms.NumberInput(attrs={"min": 0, "max": 10000, "step": "0.01", "placeholder": "0"}),
            "description": forms.Textarea(attrs={"rows": 4, "placeholder": "What are you selling, and why?"}),
            "tags": forms.TextInput(attrs={"placeholder": "e.g. TI-84, graphing, STEM"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Make students pick a category instead of silently defaulting to "Other"
        self.fields["category"].choices = [("", "Choose a category")] + CATEGORY_GROUPS
        if not self.instance.pk:
            self.fields["category"].initial = ""

    def clean_photo(self):
        photo = self.cleaned_data.get("photo")
        if photo and getattr(photo, "size", 0) > MAX_PHOTO_BYTES:
            raise forms.ValidationError("Photos can be at most 5 MB.")
        # Only new uploads; a photo already saved on the listing was cleaned when it was added
        if photo and hasattr(photo, "content_type"):
            photo = strip_metadata(photo)
        return photo

    def clean_tags(self):
        tags = []
        for raw in self.cleaned_data["tags"].split(","):
            tag = " ".join(raw.split())[:24]
            if tag and tag.casefold() not in (t.casefold() for t in tags):
                tags.append(tag)
        if len(tags) > MAX_TAGS:
            raise forms.ValidationError(f"Use at most {MAX_TAGS} tags.")
        return ",".join(tags)


class RatingForm(forms.ModelForm):
    stars = forms.TypedChoiceField(choices=[(n, f"{n} star{'s' if n > 1 else ''}") for n in range(5, 0, -1)],
                                   coerce=int, widget=forms.RadioSelect)

    class Meta:
        model = SellerRating
        fields = ["stars", "note"]
        widgets = {
            "note": forms.TextInput(attrs={"placeholder": "Add a note for their rating (optional)"}),
        }


class ReportForm(forms.ModelForm):
    class Meta:
        model = Report
        fields = ["reason", "details"]
        labels = {"reason": "What's wrong?", "details": "Details"}
        help_texts = {"details": "Optional. What happened, and when? Moderators read every report."}
        widgets = {
            "reason": forms.RadioSelect,
            "details": forms.Textarea(attrs={"rows": 4, "maxlength": 1000}),
        }

    def __init__(self, *args, about_listing=True, **kwargs):
        super().__init__(*args, **kwargs)
        choices = [c for c in Report.Reason.choices if c[0]]
        if not about_listing:
            # A student report has no item to be fake or prohibited
            excluded = {Report.Reason.MISREPRESENTED, Report.Reason.PROHIBITED}
            choices = [c for c in choices if c[0] not in excluded]
        self.fields["reason"].choices = choices
