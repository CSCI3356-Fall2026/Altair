"""Validate and render profile crops from retained originals, never client URLs."""
from io import BytesIO
import math
import warnings
from PIL import Image, ImageOps, UnidentifiedImageError
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile

MAX_BYTES = 10 * 1024 * 1024


def render_crop(source, crop, banner=False, *, output_size=None):
    try:
        source.open('rb')
        data = source.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise ValidationError('Choose an image under 10 MB.')
        with warnings.catch_warnings():
            warnings.simplefilter('error', Image.DecompressionBombWarning)
            image = Image.open(BytesIO(data))
            if image.format not in {'JPEG', 'PNG', 'WEBP'}:
                raise ValidationError('Choose a JPG, PNG, or WebP image.')
            image = ImageOps.exif_transpose(image)
            image.load()
        w, h = image.size
        target = output_size or ((1600, 400) if banner else (512, 512))
        ratio = target[0] / target[1]
        if not crop:
            cw, ch = min(w, h * ratio), min(h, w / ratio)
            crop = {'x': (w-cw)/2/w, 'y': (h-ch)/2/h, 'width': cw/w, 'height': ch/h}
        values = [float(crop[k]) for k in ('x', 'y', 'width', 'height')]
        x, y, cw, ch = values
        if (not all(math.isfinite(v) for v in values) or min(x, y) < 0 or min(cw, ch) <= 0
                or x+cw > 1.00001 or y+ch > 1.00001
                or not math.isclose(cw*w/(ch*h), ratio, rel_tol=0.01)):
            raise ValueError()
        image = image.crop((round(x*w), round(y*h), round((x+cw)*w), round((y+ch)*h)))
        if min(image.size) < 1:
            raise ValueError()
        image.thumbnail(target, Image.Resampling.LANCZOS)
        output = BytesIO()
        image.convert('RGB').save(output, format='JPEG', quality=90)
        return ContentFile(output.getvalue(), name='crop.jpg'), ContentFile(data, name='original' + { 'JPEG': '.jpg', 'PNG': '.png', 'WEBP': '.webp'}[Image.open(BytesIO(data)).format]), dict(zip(('x','y','width','height'), values))
    except ValidationError:
        raise
    except (ValueError, KeyError, TypeError, OSError, UnidentifiedImageError, Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise ValidationError('We could not process this image. Choose another image or reset the crop.')
    finally:
        source.close()


def strip_metadata(upload):
    """Re-encode an uploaded image so no EXIF (GPS location, time, device) or other metadata survives.

    Rotation from the EXIF orientation tag is applied first, so the picture still looks the same.
    Returns a new file named generically, so the student's original filename isn't published either.
    """
    try:
        upload.seek(0)
        with warnings.catch_warnings():
            warnings.simplefilter('error', Image.DecompressionBombWarning)
            image = Image.open(upload)
            source_format = image.format
            image = ImageOps.exif_transpose(image)
            image.load()
    except (OSError, UnidentifiedImageError, Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise ValidationError('We could not process this image. Choose another image.')
    finally:
        upload.seek(0)
    has_alpha = image.mode in ('RGBA', 'LA', 'PA') or (image.mode == 'P' and 'transparency' in image.info)
    output = BytesIO()
    # Only pixels are written: no exif=, pnginfo= or icc_profile= arguments, so nothing else is carried over
    if source_format == 'WEBP':
        image.save(output, format='WEBP', quality=90)
        name = 'photo.webp'
    elif has_alpha:
        image.convert('RGBA').save(output, format='PNG', optimize=True)
        name = 'photo.png'
    else:
        image.convert('RGB').save(output, format='JPEG', quality=90)
        name = 'photo.jpg'
    return ContentFile(output.getvalue(), name=name)


from django import forms


class ImageEditorFormMixin:
    banner_field = None
    output_size = None

    def clean(self):
        cleaned = super().clean()
        self.image_updates = {}
        for name in self.image_fields:
            if name in self.errors or name + "_crop" in self.errors:
                continue
            value = cleaned.get(name)
            if value is False:
                self.image_updates[name] = (None, {})
                continue
            uploaded = self.files.get(name)
            crop = cleaned.get(name + "_crop")
            if not uploaded and not crop:
                continue
            original = getattr(self.instance, name + "_original")
            source = value if uploaded else original or getattr(self.instance, name)
            if not source:
                self.add_error(name, "Choose an image before adjusting its crop.")
                continue
            try:
                rendered, retained, crop = render_crop(source, crop, name == self.banner_field,
                                                       output_size=self.output_size)
                cleaned[name] = rendered
                self.image_updates[name] = (retained if uploaded or not original else original, crop)
            except forms.ValidationError as error:
                self.add_error(name, error)
        return cleaned

    def save(self, commit=True):
        for name, (original, crop) in self.image_updates.items():
            setattr(self.instance, name + "_original", original or "")
            setattr(self.instance, name + "_crop", crop)
        return super().save(commit=commit)



class PhotoEditorFormMixin(ImageEditorFormMixin):
    @property
    def image_cards(self):
        name, = self.image_fields
        card, = image_cards(self.instance, ((name, self.photo_title, False),))
        width, height = self.output_size
        card.update(square=False, ratio=f"{width} / {height}", maxMB=self.max_photo_mb)
        return [card]


def image_cards(instance, fields):
    cards = []
    for name, title, banner in fields:
        image = getattr(instance, name)
        original = getattr(instance, name + "_original")
        cards.append({"name": name, "title": title, "banner": banner,
            "square": not banner,
            "url": image.url if image else "",
            "source": original.url if original else (image.url if image else ""),
            "crop": getattr(instance, name + "_crop")})
    return cards
