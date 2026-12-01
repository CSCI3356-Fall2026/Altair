from io import BytesIO
import json
import tempfile
from PIL import Image
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from .models import User


class ProfileImageEditorTests(TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.settings_override = override_settings(MEDIA_ROOT=self.directory.name, STORAGES={
            'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
            'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
        })
        self.settings_override.enable()
        self.addCleanup(self.settings_override.disable)
        self.user = User.objects.create_user(username='image-editor')
        self.client.force_login(self.user)

    def photo(self):
        image = Image.new('RGB', (800,400), 'red')
        image.paste('blue',(400,0,800,400))
        output = BytesIO(); image.save(output,format='PNG')
        return SimpleUploadedFile('test.png',output.getvalue(),content_type='image/png')

    def post(self, **changes):
        from .forms import graduation_years
        data = {'class_year': graduation_years()[1], 'major_1':'Computer Science'}
        data.update(changes)
        return self.client.post(reverse('profile_edit'),data,HTTP_X_IMAGE_EDITOR='1')

    def test_upload_recrop_original_and_remove(self):
        crop = {'x':0.5,'y':0,'width':0.5,'height':1}
        response = self.post(profile_picture=self.photo(),profile_picture_crop=json.dumps(crop))
        self.assertEqual(response.status_code,200,response.content)
        self.user.profile.refresh_from_db(); profile = self.user.profile
        self.assertEqual(profile.profile_picture_crop,crop)
        with profile.profile_picture_original.open('rb') as file:
            self.assertEqual(Image.open(file).size,(800,400))
        with profile.profile_picture.open('rb') as file:
            self.assertGreater(Image.open(file).getpixel((100,100))[2],240)
        crop['x'] = 0
        response = self.post(profile_picture_crop=json.dumps(crop))
        self.assertEqual(response.status_code,200,response.content)
        profile.refresh_from_db()
        with profile.profile_picture.open('rb') as file:
            self.assertGreater(Image.open(file).getpixel((100,100))[0],240)
        response = self.post(**{'profile_picture-clear':'on'})
        self.assertEqual(response.status_code,200)
        profile.refresh_from_db()
        self.assertFalse(profile.profile_picture)
        self.assertFalse(profile.profile_picture_original)
        self.assertEqual(profile.profile_picture_crop,{})

    def test_invalid_form_does_not_save_image_and_returns_field_errors(self):
        response = self.post(major_1='',profile_picture=self.photo())
        self.assertEqual(response.status_code,422)
        self.assertIn('major_1',response.json()['errors'])
        self.user.profile.refresh_from_db()
        self.assertFalse(self.user.profile.profile_picture)

    def test_bad_crop_rejected(self):
        response = self.post(profile_picture=self.photo(),profile_picture_crop=json.dumps({'x':-1,'y':0,'width':1,'height':1}))
        self.assertEqual(response.status_code,422)
        self.assertIn('profile_picture',response.json()['errors'])

    def test_banner_has_four_to_one_ratio(self):
        response = self.post(profile_banner=self.photo())
        self.assertEqual(response.status_code,200,response.content)
        self.user.profile.refresh_from_db()
        with self.user.profile.profile_banner.open('rb') as file:
            image = Image.open(file)
            self.assertEqual(image.width/image.height,4)

    def test_form_renders_editor_without_storage_paths(self):
        response = self.client.get(reverse('profile_edit'))
        self.assertContains(response,'id="image-editor"')
        self.assertContains(response,'data-image-field="profile_picture"')
        self.assertNotContains(response,'Currently:')
