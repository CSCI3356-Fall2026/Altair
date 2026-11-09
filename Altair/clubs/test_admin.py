from django.test import TestCase
from django.urls import reverse

from users.models import User
from .models import Club, ClubMessage, ClubMessageReaction


class ClubMessageAdminTests(TestCase):
    def test_search_and_delete_message_with_reactions(self):
        admin = User.objects.create_superuser(username='siteadmin', password='test-password')
        club = Club.objects.create(name='Chess')
        message = ClubMessage.objects.create(club=club, sender=admin, content='Meeting tomorrow', is_pinned=True)
        reaction = ClubMessageReaction.objects.create(message=message, user=admin, emoji='👍')
        self.client.force_login(admin)
        listing = reverse('admin:clubs_clubmessage_changelist')
        self.assertContains(self.client.get(listing, {'q': 'Meeting'}), 'Meeting tomorrow')
        self.assertContains(self.client.get(listing, {'q': 'siteadmin'}), 'Meeting tomorrow')
        delete_url = reverse('admin:clubs_clubmessage_delete', args=[message.pk])
        self.assertEqual(self.client.get(delete_url).status_code, 200)
        self.assertTrue(ClubMessage.objects.filter(pk=message.pk).exists())
        self.assertRedirects(self.client.post(delete_url, {'post': 'yes'}), listing)
        self.assertFalse(ClubMessage.objects.filter(pk=message.pk).exists())
        self.assertFalse(ClubMessageReaction.objects.filter(pk=reaction.pk).exists())

    def test_staff_without_permissions_cannot_delete(self):
        staff = User.objects.create_user(username='staff', is_staff=True)
        message = ClubMessage.objects.create(club=Club.objects.create(name='Chess'), sender=staff, content='Hello')
        self.client.force_login(staff)
        self.assertEqual(self.client.post(reverse('admin:clubs_clubmessage_delete', args=[message.pk]), {'post': 'yes'}).status_code, 403)
        self.assertTrue(ClubMessage.objects.filter(pk=message.pk).exists())
