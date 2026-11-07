from django.test import Client, TestCase
from django.urls import reverse

from . import services
from .models import Club, ClubJoinRequest, ClubMembership, ClubMessage
from .tests import student


class ClubChatTests(TestCase):
    def setUp(self):
        self.alice, self.bob, self.outsider = [student(n) for n in ('alice', 'bob', 'outsider')]
        self.club = Club.objects.create(name='Chess', join_policy='open')
        self.alice_member = ClubMembership.objects.create(club=self.club, user=self.alice, role='admin')
        self.bob_member = ClubMembership.objects.create(club=self.club, user=self.bob)
        self.client.force_login(self.bob)

    def url(self, name, club=None):
        return reverse('clubs:' + name, args=[(club or self.club).slug])

    def message(self, sender=None, content='Hello'):
        return ClubMessage.objects.create(club=self.club, sender=sender or self.alice, content=content)

    def test_send_poll_and_safe_rendering(self):
        response = self.client.post(self.url('chat'), {'content': '<script>alert(1)</script>', 'sender': self.alice.pk}, HTTP_ACCEPT='application/json')
        self.assertEqual(response.status_code, 201)
        message = self.club.chat_messages.get()
        self.assertEqual(message.sender, self.bob)
        data = self.client.get(self.url('chat_poll')).json()['messages'][0]
        self.assertEqual(data['sender'], 'bob')
        self.assertTrue(data['sent'])
        self.assertContains(self.client.get(self.url('chat')), '&lt;script&gt;alert(1)&lt;/script&gt;')
        self.assertEqual(self.client.get(self.url('chat_poll'), {'after': message.pk}).json()['messages'], [])
        for content in (' ', 'x' * 2001):
            self.assertEqual(self.client.post(self.url('chat'), {'content': content}, HTTP_ACCEPT='application/json').status_code, 400)
        self.assertEqual(self.club.chat_messages.count(), 1)

    def test_nonmembers_pending_and_logged_out_are_denied(self):
        ClubJoinRequest.objects.create(club=self.club, applicant=self.outsider)
        self.client.force_login(self.outsider)
        for name, method in [('chat', 'get'), ('chat', 'post'), ('chat_poll', 'get'), ('chat_read', 'post')]:
            self.assertEqual(getattr(self.client, method)(self.url(name), {'content': 'secret', 'through': 0}).status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.get(self.url('chat')).status_code, 302)

    def test_join_removal_and_rejoin(self):
        old = self.message()
        services.leave(self.club, self.bob)
        for name, method in [('chat', 'get'), ('chat', 'post'), ('chat_poll', 'get'), ('chat_read', 'post')]:
            self.assertEqual(getattr(self.client, method)(self.url(name), {'content': 'blocked', 'through': old.pk}).status_code, 403)
        services.join(self.club, self.bob)
        self.assertContains(self.client.get(self.url('chat')), 'Hello')
        services.manage_member(self.club, self.alice, self.club.memberships.get(user=self.bob).pk, 'remove')
        self.assertEqual(self.client.get(self.url('chat_poll')).status_code, 403)

    def test_read_counts_are_personal_monotonic_and_exclude_own(self):
        first = self.message()
        own = self.message(self.bob, 'Reply')
        self.assertEqual(self.client.get(self.url('detail')).context['chat_unread'], 1)
        memberships = self.client.get(reverse('clubs:hub')).context['memberships']
        self.assertEqual(list(memberships)[0].chat_unread, 1)
        self.client.get(self.url('chat'))
        self.client.get(self.url('chat_poll'))
        self.bob_member.refresh_from_db()
        self.assertEqual(self.bob_member.last_read_message_id, 0)
        self.assertEqual(self.client.post(self.url('chat_read'), {'through': own.pk}).status_code, 200)
        self.client.post(self.url('chat_read'), {'through': first.pk})
        self.bob_member.refresh_from_db()
        self.alice_member.refresh_from_db()
        self.assertEqual(self.bob_member.last_read_message_id, own.pk)
        self.assertEqual(self.alice_member.last_read_message_id, 0)
        self.assertEqual(self.client.get(self.url('detail')).context['chat_unread'], 0)
        self.client.force_login(self.alice)
        self.assertEqual(self.client.get(self.url('detail')).context['chat_unread'], 1)

    def test_club_isolation_and_invalid_cursors(self):
        other = Club.objects.create(name='Other')
        hidden = ClubMessage.objects.create(club=other, sender=self.alice, content='Private elsewhere')
        self.message()
        self.assertNotContains(self.client.get(self.url('chat')), hidden.content)
        self.assertEqual(len(self.client.get(self.url('chat_poll')).json()['messages']), 1)
        self.assertEqual(self.client.post(self.url('chat_read'), {'through': hidden.pk}).status_code, 400)
        for bad in ('abc', '-1', str(2**100)):
            self.assertEqual(self.client.get(self.url('chat_poll'), {'after': bad}).status_code, 400)
            self.assertEqual(self.client.post(self.url('chat_read'), {'through': bad}).status_code, 400)
        self.assertEqual(self.client.get(self.url('chat_read')).status_code, 405)

    def test_history_and_poll_are_bounded(self):
        ClubMessage.objects.bulk_create([ClubMessage(club=self.club, sender=self.alice, content=f'Message {i}') for i in range(55)])
        page = self.client.get(self.url('chat'))
        self.assertEqual(len(page.context['chat_messages']), 50)
        older = self.client.get(self.url('chat'), {'before': page.context['older_cursor']})
        self.assertEqual(len(older.context['chat_messages']), 5)
        data = self.client.get(self.url('chat_poll')).json()
        self.assertEqual(len(data['messages']), 50)
        self.assertTrue(data['has_more'])
        tail = self.client.get(self.url('chat_poll'), {'after': data['messages'][-1]['id']}).json()
        self.assertEqual(len(tail['messages']), 5)
        self.assertFalse(tail['has_more'])

    def test_csrf_and_deletion(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.bob)
        self.assertEqual(client.post(self.url('chat'), {'content': 'No token'}).status_code, 403)
        message = self.message(self.bob)
        self.bob.delete()
        message.refresh_from_db()
        self.assertIsNone(message.sender)
        self.client.force_login(self.alice)
        self.assertContains(self.client.get(self.url('chat')), 'Former member')
        self.club.delete()
        self.assertFalse(ClubMessage.objects.filter(pk=message.pk).exists())
