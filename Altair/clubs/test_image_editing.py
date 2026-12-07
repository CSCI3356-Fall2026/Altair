import json
import tempfile
from io import BytesIO
from PIL import Image
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from .models import Club, ClubMembership
from .tests import student


class ClubImageEditorTests(TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        settings = override_settings(MEDIA_ROOT=directory.name, STORAGES={
            'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
            'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
        })
        settings.enable(); self.addCleanup(settings.disable)
        self.user = student('editor-admin'); self.client.force_login(self.user)

    def photo(self):
        output = BytesIO()
        Image.new('RGB',(800,400),'red').save(output,format='PNG')
        return SimpleUploadedFile('club.png',output.getvalue(),content_type='image/png')

    def data(self, **extra):
        data = {'name':'Image club','description':'A club','category':Club.Category.choices[0][0], 'join_policy':'open'}
        data.update(extra); return data

    def test_create_manage_recrop_and_remove(self):
        response = self.client.post(reverse('clubs:create'),self.data(logo=self.photo(),banner=self.photo()),HTTP_X_IMAGE_EDITOR='1')
        self.assertEqual(response.status_code,200,response.content)
        club = Club.objects.get(name='Image club')
        self.assertTrue(club.logo_original)
        self.assertTrue(club.banner_original)
        self.assertTrue(ClubMembership.objects.filter(club=club,user=self.user,role='admin').exists())
        url = reverse('clubs:manage',args=[club.slug])
        response = self.client.post(url,self.data(logo_crop=json.dumps({'x':0.5,'y':0,'width':0.5,'height':1})),HTTP_X_IMAGE_EDITOR='1')
        self.assertEqual(response.status_code,200,response.content)
        club.refresh_from_db(); self.assertEqual(club.logo_crop['x'],0.5)
        response = self.client.post(url,self.data(**{'logo-clear':'on','banner-clear':'on'}),HTTP_X_IMAGE_EDITOR='1')
        self.assertEqual(response.status_code,200,response.content)
        club.refresh_from_db(); self.assertFalse(club.logo); self.assertFalse(club.banner_original)

    def test_both_forms_render_shared_editor_and_invalid_form_returns_errors(self):
        club = Club.objects.create(name='Existing club',creator=self.user)
        ClubMembership.objects.create(club=club,user=self.user,role='admin')
        for url in (reverse('clubs:create'),reverse('clubs:manage',args=[club.slug])):
            response = self.client.get(url)
            self.assertContains(response,'id="image-editor"',count=1)
            self.assertContains(response,'data-image-field="logo"',count=1)
            self.assertNotContains(response,'Currently:')
            response = self.client.post(url,self.data(name='',logo=self.photo()),HTTP_X_IMAGE_EDITOR='1')
            self.assertEqual(response.status_code,422)
            self.assertIn('name',response.json()['errors'])

    def test_non_manager_cannot_change_images(self):
        club = Club.objects.create(name='Protected club',creator=self.user)
        self.client.force_login(student('outsider'))
        response = self.client.post(reverse('clubs:manage',args=[club.slug]),self.data(logo=self.photo()),HTTP_X_IMAGE_EDITOR='1')
        self.assertEqual(response.status_code,403)
        club.refresh_from_db(); self.assertFalse(club.logo)
