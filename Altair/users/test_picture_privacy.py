"""Issue #13: students can hide their profile picture from everyone but their connections."""
from django.test import TestCase
from django.urls import reverse

from clubs.chat_views import serialize
from clubs.models import Club, ClubMembership, ClubMessage
from messaging.models import Connection
from messaging.views import chat_identity
from notifications.models import Notification
from users.models import Profile, User
from users.privacy import visible_picture_url

PHOTO = 'profile_pictures/owner-photo.jpg'


class PicturePrivacyTests(TestCase):
    def student(self, name):
        user = User.objects.create_user(username=name, first_name=name, last_name='Student',
                                        email=f'{name}@bc.edu')
        user.profile.class_year = 2028
        user.profile.major_1 = 'Mathematics'
        user.profile.save()
        return user

    def setUp(self):
        self.owner = self.student('Owner')
        self.friend = self.student('Friend')
        self.stranger = self.student('Stranger')
        Connection.objects.create(requester=self.owner, receiver=self.friend, status='ACCEPTED')
        profile = self.owner.profile
        profile.profile_picture = PHOTO
        profile.picture_visibility = Profile.PictureVisibility.CONNECTIONS
        profile.save()

    def fresh(self, user):
        # A new object per check, like a new request, so the per-viewer connection cache starts empty
        return User.objects.get(pk=user.pk)

    def test_connections_only_picture(self):
        self.assertIn(PHOTO, visible_picture_url(self.fresh(self.owner), self.owner))
        self.assertIn(PHOTO, visible_picture_url(self.fresh(self.friend), self.owner))
        self.assertEqual(visible_picture_url(self.fresh(self.stranger), self.owner), '')

    def test_everyone_sees_it_by_default(self):
        self.owner.profile.picture_visibility = Profile.PictureVisibility.ALL
        self.owner.profile.save()
        self.assertIn(PHOTO, visible_picture_url(self.fresh(self.stranger), self.owner))

    def test_pending_request_is_not_a_connection(self):
        Connection.objects.create(requester=self.stranger, receiver=self.owner, status='PENDING')
        self.assertEqual(visible_picture_url(self.fresh(self.stranger), self.owner), '')

    def test_profile_page_shows_initials_to_strangers(self):
        url = reverse('student_profile', args=[self.owner.pk])
        self.client.force_login(self.stranger)
        page = self.client.get(url)
        self.assertNotContains(page, 'owner-photo.jpg')
        self.assertContains(page, '<span>O</span>', html=True)
        self.client.force_login(self.friend)
        self.assertContains(self.client.get(url), 'owner-photo.jpg')

    def test_notifications_hide_the_actor_picture_from_strangers(self):
        for recipient in (self.stranger, self.friend):
            Notification.objects.create(recipient=recipient, actor=self.owner,
                                        kind=Notification.CONNECTION_REQUEST, text='Owner wants to connect')
        self.client.force_login(self.stranger)
        self.assertNotContains(self.client.get(reverse('notifications:list')), 'owner-photo.jpg')
        self.client.force_login(self.friend)
        self.assertContains(self.client.get(reverse('notifications:list')), 'owner-photo.jpg')

    def test_club_chat_and_member_list_hide_it_from_club_mates(self):
        club = Club.objects.create(name='Chess Club', creator=self.owner)
        for user in (self.owner, self.stranger):
            ClubMembership.objects.create(club=club, user=user)
        message = ClubMessage.objects.create(club=club, sender=self.owner, content='Hi all')
        self.assertEqual(serialize(message, self.fresh(self.stranger))['avatar_url'], '')
        self.assertIn(PHOTO, serialize(message, self.fresh(self.friend))['avatar_url'])

        self.client.force_login(self.stranger)
        poll = self.client.get(reverse('clubs:chat_poll', args=[club.slug])).json()
        self.assertEqual(poll['messages'][0]['avatar_url'], '')
        self.assertNotContains(self.client.get(club.get_absolute_url() + '?tab=members'), 'owner-photo.jpg')

    def test_direct_message_identity_follows_the_setting(self):
        # Marketplace chats can be with students you aren't connected to
        self.assertEqual(chat_identity(self.owner, self.fresh(self.stranger))['avatar_url'], '')
        self.assertIn(PHOTO, chat_identity(self.owner, self.fresh(self.friend))['avatar_url'])
        self.assertEqual(chat_identity(self.owner, self.fresh(self.stranger))['initials'], 'OS')

    def test_settings_page_offers_the_choice(self):
        self.client.force_login(self.owner)
        page = self.client.get(reverse('account_settings'))
        self.assertContains(page, 'Who can see your profile picture?')
        self.assertContains(page, 'Only my connections')
