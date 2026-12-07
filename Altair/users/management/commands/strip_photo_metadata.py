"""Remove EXIF and other metadata (GPS location, capture time, device) from photos already uploaded.

    python manage.py strip_photo_metadata --dry-run   # list what would change, touch nothing
    python manage.py strip_photo_metadata             # clean them

New uploads are cleaned by strip_metadata() in users/image_editing.py when the form is submitted;
this command is for marketplace listing photos and event images that were saved before that.

Each photo with metadata is re-encoded and saved as a new file. The row is pointed at the new file
with a queryset update, so save() side effects and signals are skipped. Only then is the old file
deleted. Photos that are already clean are skipped, so running it again is safe.
"""
from io import BytesIO

from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand
from PIL import Image, UnidentifiedImageError

from events.models import Event
from marketplace.models import Listing
from users.image_editing import strip_metadata

# What an image can carry beyond its pixels that might identify a person or place
METADATA_KEYS = {"exif", "icc_profile", "xmp", "XML:com.adobe.xmp", "comment", "photoshop"}

TARGETS = (
    (Listing, "photo"),
    (Event, "image"),
)


def has_metadata(data):
    image = Image.open(BytesIO(data))
    if image.getexif():
        return True
    if METADATA_KEYS & set(image.info):
        return True
    # PNG text chunks (tEXt/iTXt/zTXt) can hold a location or a name
    return bool(getattr(image, "text", None))


class Command(BaseCommand):
    help = "Strip EXIF/GPS and other metadata from existing marketplace photos and event images."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Report what would be cleaned without changing anything.")

    def handle(self, *args, dry_run=False, **options):
        totals = {"cleaned": 0, "clean": 0, "failed": 0}
        for model, field_name in TARGETS:
            label = f"{model._meta.label}.{field_name}"
            rows = model.objects.exclude(**{field_name: ""}).exclude(**{f"{field_name}__isnull": True})
            for obj in rows.iterator():
                result = self.process(model, obj, field_name, label, dry_run)
                totals[result] += 1

        verb = "Would clean" if dry_run else "Cleaned"
        style = self.style.WARNING if totals["failed"] else self.style.SUCCESS
        self.stdout.write(style(
            f"{verb} {totals['cleaned']}; already clean {totals['clean']}; failed {totals['failed']}."
        ))

    def process(self, model, obj, field_name, label, dry_run):
        field_file = getattr(obj, field_name)
        old_name = field_file.name
        storage = field_file.storage
        try:
            with storage.open(old_name, "rb") as handle:
                data = handle.read()
            if not has_metadata(data):
                return "clean"
            if dry_run:
                self.stdout.write(f"{label} #{obj.pk}: {old_name} has metadata")
                return "cleaned"
            cleaned = strip_metadata(BytesIO(data))
        except (OSError, UnidentifiedImageError, ValidationError) as error:
            self.stderr.write(f"{label} #{obj.pk}: could not read {old_name} ({error})")
            return "failed"

        # Save the new file first, point the row at it, and only then remove the old one,
        # so a failure part way never leaves the row pointing at a missing file.
        field = model._meta.get_field(field_name)
        new_name = storage.save(field.generate_filename(obj, cleaned.name), cleaned)
        model.objects.filter(pk=obj.pk).update(**{field_name: new_name})
        try:
            storage.delete(old_name)
        except Exception as error:  # storage backends raise their own error types
            self.stderr.write(f"{label} #{obj.pk}: cleaned, but could not delete old file {old_name} ({error})")
        self.stdout.write(f"{label} #{obj.pk}: {old_name} -> {new_name}")
        return "cleaned"
