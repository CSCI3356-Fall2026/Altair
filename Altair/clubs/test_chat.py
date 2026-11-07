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

    def pin_url(self, message, club=None):
        return reverse('clubs:chat_pin', args=[(club or self.club).slug, message.pk])

    def test_admin_pins_and_unpins_messages_visible_to_members(self):
        message = self.message(self.bob, 'Important club update')
        self.client.force_login(self.alice)
        response = self.client.post(self.pin_url(message), {'action': 'pin'})
        self.assertRedirects(response, self.url('detail') + "?tab=chat")
        message.refresh_from_db()
        self.assertTrue(message.is_pinned)
        self.client.force_login(self.bob)
        page = self.client.get(self.url('chat'))
        self.assertEqual(list(page.context['pinned_messages']), [message])
        self.assertNotContains(page, 'class="chat-pin-form"')
        data = self.client.get(self.url('chat_poll'), {'after': message.pk}).json()
        self.assertEqual(data['messages'], [])
        self.assertEqual(data['pinned_messages'][0]['id'], message.pk)
        self.assertFalse(data['can_pin'])
        self.client.force_login(self.alice)
        self.client.post(self.pin_url(message), {'action': 'unpin'})
        self.assertEqual(self.client.get(self.url('chat_poll')).json()['pinned_messages'], [])

    def test_only_current_admins_can_pin_and_only_in_their_club(self):
        message = self.message()
        for role in ('member', 'mod'):
            self.club.memberships.filter(user=self.bob).update(role=role)
            for action in ('pin', 'unpin'):
                self.assertEqual(self.client.post(self.pin_url(message), {'action': action}).status_code, 403)
        self.client.force_login(self.outsider)
        self.assertEqual(self.client.post(self.pin_url(message), {'action': 'pin'}).status_code, 403)
        self.client.force_login(self.alice)
        other = Club.objects.create(name='Different club')
        foreign = ClubMessage.objects.create(club=other, sender=self.alice, content='Elsewhere')
        self.assertEqual(self.client.post(self.pin_url(foreign), {'action': 'pin'}).status_code, 404)
        self.assertEqual(self.client.get(self.pin_url(message)).status_code, 405)
        self.assertEqual(self.client.post(self.pin_url(message), {'action': 'invalid'}).status_code, 400)
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.alice)
        self.assertEqual(csrf_client.post(self.pin_url(message), {'action': 'pin'}).status_code, 403)
        self.alice_member.role = 'member'
        self.alice_member.save()
        self.assertEqual(self.client.post(self.pin_url(message), {'action': 'pin'}).status_code, 403)
        message.refresh_from_db()
        self.assertFalse(message.is_pinned)

    def test_old_pins_survive_pagination_and_heading_is_updated(self):
        old = self.message(content='Old but important')
        old.is_pinned = True
        old.save()
        ClubMessage.objects.bulk_create([ClubMessage(club=self.club, sender=self.alice, content='Recent') for _ in range(51)])
        self.client.force_login(self.alice)
        page = self.client.get(self.url('chat'))
        self.assertNotIn(old, page.context['chat_messages'])
        self.assertIn(old, page.context['pinned_messages'])
        self.assertNotContains(page, '<h2>Chat</h2>', html=True)
        self.assertNotContains(page, 'A shared room for club members')
        history = self.client.get(self.url('chat'), {'before': page.context['older_cursor']})
        self.assertContains(history, self.pin_url(old))

    def test_message_metadata_includes_photo_and_dates_only_for_older_messages(self):
        from datetime import timedelta
        from django.utils import timezone
        from .chat_views import serialize

        self.alice.profile.profile_picture = 'profile_pictures/alice.jpg'
        self.alice.profile.save()
        today = self.message()
        data = serialize(today, self.bob)
        self.assertEqual(data['avatar_url'], self.alice.profile.profile_picture.url)
        self.assertNotIn(' · ', data['time'])
        today.created_at = timezone.now() - timedelta(days=1)
        self.assertIn(' · ', serialize(today, self.bob)['time'])
        self.client.force_login(self.alice)
        page = self.client.get(self.url('chat'))
        self.assertContains(page, 'profile_pictures/alice.jpg')
        self.assertContains(page, 'aria-label="Pin message"')
        self.assertContains(page, 'class="chat-message-meta"')

    def test_reactions_persist_count_and_remove_only_your_own(self):
        message = self.message()
        url = reverse('clubs:chat_react', args=[self.club.slug, message.pk])
        for _ in range(2):
            response = self.client.post(url, {'emoji': '🔥', 'action': 'add'})
            self.assertEqual(response.status_code, 200)
        fire = response.json()['reactions'][0]
        self.assertEqual(fire['count'], 1)
        self.assertTrue(fire['mine'])
        self.client.force_login(self.alice)
        self.client.post(url, {'emoji': '🔥', 'action': 'add'})
        self.client.post(url, {'emoji': '❤️', 'action': 'add'})
        self.assertEqual(message.reactions.filter(user=self.alice).count(), 1)
        self.assertEqual(message.reactions.get(user=self.alice).emoji, '❤️')
        self.client.post(url, {'emoji': '🔥', 'action': 'remove'})
        self.assertEqual(message.reactions.filter(emoji='🔥').count(), 1)
        self.assertEqual(message.reactions.get(emoji='🔥').user, self.bob)
        data = self.client.get(reverse('clubs:chat_reactions', args=[self.club.slug]), {'ids': message.pk}).json()
        self.assertEqual(data['messages'][0]['reactions'][0]['count'], 1)
        self.assertFalse(data['messages'][0]['reactions'][0]['mine'])
        self.assertTrue(data['messages'][0]['reactions'][1]['mine'])
        self.assertContains(self.client.get(self.url('chat')), 'chat-reaction has-reactions')
        self.client.post(url, {'emoji': '❤️', 'action': 'remove'})
        self.assertFalse(message.reactions.filter(user=self.alice).exists())
        self.assertEqual(message.reactions.filter(user=self.bob).count(), 1)

    def test_reactions_require_membership_valid_emoji_and_same_club(self):
        message = self.message()
        url = reverse('clubs:chat_react', args=[self.club.slug, message.pk])
        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertEqual(self.client.post(url, {'emoji': '❌', 'action': 'add'}).status_code, 400)
        self.assertEqual(self.client.post(url, {'emoji': '👍', 'action': 'bad'}).status_code, 400)
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.bob)
        self.assertEqual(csrf_client.post(url, {'emoji': '👍', 'action': 'add'}).status_code, 403)
        other = Club.objects.create(name='Other reactions')
        foreign = ClubMessage.objects.create(club=other, sender=self.alice, content='Private')
        foreign_url = reverse('clubs:chat_react', args=[self.club.slug, foreign.pk])
        self.assertEqual(self.client.post(foreign_url, {'emoji': '👍', 'action': 'add'}).status_code, 404)
        read_url = reverse('clubs:chat_reactions', args=[self.club.slug])
        self.assertEqual(self.client.get(read_url, {'ids': foreign.pk}).json()['messages'], [])
        services.leave(self.club, self.bob)
        self.assertEqual(self.client.post(url, {'emoji': '👍', 'action': 'add'}).status_code, 403)
        self.assertEqual(self.client.get(read_url, {'ids': message.pk}).status_code, 403)


    def test_chat_tab_keeps_club_header_and_navigation(self):
        self.message(content="Within the club page")
        response = self.client.get(self.url('detail'), {'tab': 'chat'})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'class="club-heading"')
        self.assertContains(response, 'Within the club page')
        self.assertContains(response, 'aria-current="page">Chat')
        self.assertContains(response, 'action="' + self.url('chat') + '"')
        self.client.force_login(self.outsider)
        response = self.client.get(self.url('detail'), {'tab': 'chat'})
        self.assertContains(response, 'Become a member')
        self.assertNotContains(response, 'Within the club page')

    def test_consecutive_messages_group_only_within_two_minutes(self):
        from datetime import timedelta
        from django.utils import timezone
        from .chat_views import grouped_messages
        start = timezone.now()
        rows = []
        for sender, seconds in [(self.alice, 0), (self.alice, 120), (self.alice, 241),
                                (self.bob, 242), (self.alice, 243), (self.alice, 244)]:
            message = self.message(sender)
            message.created_at = start + timedelta(seconds=seconds)
            message.save(update_fields=['created_at'])
            rows.append(message)
        grouped = grouped_messages(rows, self.bob)
        self.assertEqual([m['continuation'] for m in grouped], [False, True, False, False, False, True])
        # A history page starts with full identity even if earlier messages are not loaded.
        self.assertFalse(grouped_messages(rows[1:], self.bob)[0]['continuation'])
        page = self.client.get(self.url('detail'), {'tab': 'chat'})
        self.assertEqual(sum(m['continuation'] for m in page.context['display_messages']), 2)
        poll = self.client.get(self.url('chat_poll'), {'after': rows[-2].pk}).json()
        self.assertEqual(poll['messages'][0]['sender_id'], self.alice.pk)

    def test_pins_order_by_sent_time_regardless_of_pin_time(self):
        first, second = self.message(content='First'), self.message(content='Second')
        self.client.force_login(self.alice)
        for message in (second, first):
            self.client.post(self.pin_url(message), {'action': 'pin'})
        data = self.client.get(self.url('chat_poll')).json()
        self.assertEqual([m['id'] for m in data['pinned_messages']], [second.pk, first.pk])
        first.refresh_from_db()
        original_time = first.pinned_at
        self.client.post(self.pin_url(first), {'action': 'pin'})
        first.refresh_from_db()
        self.assertEqual(first.pinned_at, original_time)
        self.client.post(self.pin_url(first), {'action': 'unpin'})
        self.client.post(self.pin_url(first), {'action': 'pin'})
        page = self.client.get(self.url('detail'), {'tab': 'chat'})
        self.assertEqual([m['id'] for m in page.context['display_pins']], [second.pk, first.pk])
        self.assertContains(page, 'chat-pin-indicator')

    def test_jump_to_pinned_message_loads_original_history_and_checks_club(self):
        target = self.message(content='Original pinned message')
        ClubMessage.objects.bulk_create([ClubMessage(club=self.club, sender=self.alice, content='Later') for _ in range(60)])
        response = self.client.get(self.url('detail'), {'tab': 'chat', 'message': target.pk})
        self.assertEqual(response.status_code, 200)
        self.assertIn(target, response.context['chat_messages'])
        self.assertEqual(response.context['target_message_id'], target.pk)
        self.assertTrue(response.context['history_page'])
        other = Club.objects.create(name='Private other club')
        foreign = ClubMessage.objects.create(club=other, sender=self.alice, content='Hidden')
        self.assertEqual(self.client.get(self.url('detail'), {'tab': 'chat', 'message': foreign.pk}).status_code, 404)

    def test_pin_ajax_returns_json_without_page_redirect(self):
        message = self.message()
        self.client.force_login(self.alice)
        for action, pinned in [('pin', True), ('unpin', False)]:
            response = self.client.post(self.pin_url(message), {'action': action}, HTTP_ACCEPT='application/json')
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json(), {'id': message.pk, 'is_pinned': pinned})
            message.refresh_from_db()
            self.assertEqual(message.is_pinned, pinned)
