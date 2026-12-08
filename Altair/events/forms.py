from PIL import Image
from django import forms
from django.utils import timezone

from .models import Event
from clubs.models import Club
from users.forms import senior_class_year
from users.image_editing import PhotoEditorFormMixin, strip_metadata

MAX_IMAGE_BYTES = 10 * 1024 * 1024
ALLOWED_IMAGE_FORMATS = {"JPEG", "PNG", "WEBP"}


class EventForm(PhotoEditorFormMixin, forms.ModelForm):
    image_fields = ("image",)
    photo_title = "Event photo"
    output_size = (1500, 800)
    max_photo_mb = 10
    image_crop = forms.JSONField(required=False, widget=forms.HiddenInput)

    club = forms.ModelChoiceField(queryset=Club.objects.none(), required=False,
                                  empty_label="Personal event (no club)")
    visibility = forms.ChoiceField(choices=Event.Visibility.choices, required=False, initial="public",
                                   label="Who can see this")
    allowed_class_years = forms.MultipleChoiceField(
        required=False, widget=forms.CheckboxSelectMultiple, label="Class years",
        help_text="Only used when \"Certain class years\" is selected.")

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        # The four current classes, rolling over in August with the school year
        senior_year = senior_class_year()
        years = set(range(senior_year, senior_year + 4))
        if self.instance.pk:
            # Keep years this event already targets, even ones that have since graduated,
            # so saving an edit never silently changes who can see the event
            years.update(self.instance.class_year_list)
            self.initial["allowed_class_years"] = [str(y) for y in self.instance.class_year_list]
        self.fields["allowed_class_years"].choices = [(str(year), f"Class of {year}") for year in sorted(years)]
        if user:
            self.fields["club"].queryset = Club.objects.filter(
                memberships__user=user, memberships__role__in=["admin", "mod"])
        if self.instance.pk:
            self.fields.pop("club")
        # Lets the date picker grey out past days and times; clean_start_time still enforces it
        self.fields["start_time"].widget.attrs["min"] = timezone.localtime().strftime("%Y-%m-%dT%H:%M")

    class Meta:
        model = Event
        fields = ["club", "title", "category", "start_time", "location", "description", "image", "tags",
                  "capacity", "visibility"]
        labels = {
            "image": "Picture (optional)",
            "start_time": "Date and time",
            "tags": "Interest tags",
            "capacity": "Capacity (leave blank for no limit)",
        }
        widgets = {
            "image": forms.ClearableFileInput(attrs={"accept": "image/jpeg,image/png,image/webp"}),
            "title": forms.TextInput(attrs={"placeholder": "e.g. Eagles Tailgate: BC vs. Louisville"}),
            "start_time": forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
            "location": forms.TextInput(attrs={"placeholder": "e.g. Alumni Stadium Lot A"}),
            "description": forms.Textarea(attrs={"rows": 4, "placeholder": "What's the plan?"}),
            "tags": forms.CheckboxSelectMultiple(),
            "capacity": forms.NumberInput(attrs={"min": 1, "placeholder": "e.g. 50"}),
        }

    def clean_start_time(self):
        start_time = self.cleaned_data["start_time"]
        # Editing an event that already started is fine as long as its time isn't being changed.
        # The form only has minute precision, so compare to the minute.
        if self.instance.pk and self.instance.start_time and \
                abs(start_time - self.instance.start_time).total_seconds() < 60:
            return self.instance.start_time
        if start_time < timezone.now():
            raise forms.ValidationError("The event can't start in the past.")
        return start_time

    def clean_image(self):
        image = self.cleaned_data.get("image")
        # Only check new uploads; an image already saved on the event was checked when it was added
        if not image or not hasattr(image, "content_type"):
            return image
        if image.size > MAX_IMAGE_BYTES:
            raise forms.ValidationError("Choose a picture under 10 MB.")
        image.seek(0)
        if Image.open(image).format not in ALLOWED_IMAGE_FORMATS:
            raise forms.ValidationError("Choose a JPG, PNG, or WebP picture.")
        return strip_metadata(image)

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
        if data.get("visibility") == "class_years" and not data.get("allowed_class_years"):
            self.add_error("allowed_class_years", "Pick at least one class year.")
        return data

    def save(self, commit=True):
        event = super().save(commit=False)
        if event.visibility == Event.Visibility.CLASS_YEARS:
            event.allowed_class_years = ",".join(sorted(self.cleaned_data["allowed_class_years"]))
        else:
            event.allowed_class_years = ""
        if commit:
            event.save()
            self.save_m2m()
        return event
