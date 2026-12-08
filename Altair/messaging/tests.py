from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from .models import Block, Connection, Conversation, Message, MessageReaction
from .safety import LINK_WARNING, PAYMENT_WARNING, safety_warning

User = get_user_model()


class MessagingModelTestCase(TestCase):
    def setUp(self):
        self.user_a = User.objects.create_user(
            username="student_a", email="studenta@bc.edu", password="password123"
        )
        self.user_b = User.objects.create_user(
            username="student_b", email="studentb@bc.edu", password="password123"
        )
        self.user_c = User.objects.create_user(
            username="student_c", email="studentc@bc.edu", password="password123"
        )

    def test_chat_header_shares_profile_photo_with_bubbles_and_falls_back_to_initials(self):
        from unittest.mock import patch
        from django.core.files.storage import default_storage

        self.user_b.first_name = "Nicholas"
        self.user_b.last_name = "Patafio"
        self.user_b.save()
        Connection.objects.create(requester=self.user_a, receiver=self.user_b, status="ACCEPTED")
        conversation = Conversation.get_or_create_for_users(self.user_a, self.user_b)
        Message.objects.create(conversation=conversation, sender=self.user_b, content="Hello")
        self.client.force_login(self.user_a)
        url = reverse("conversation_detail", args=[conversation.pk])
        response = self.client.get(url)
        self.assertContains(response, '<span class="avatar avatar-lg" aria-hidden="true">NP</span>', html=True)

        self.user_b.profile.profile_picture = "profile_pictures/nicholas"
        self.user_b.profile.save()
        image_url = "https://res.cloudinary.com/test/image/upload/profile_pictures/nicholas"
        with patch.object(default_storage, "url", return_value=image_url):
            response = self.client.get(url)
        self.assertContains(response,
            f'<span class="avatar avatar-lg" aria-hidden="true"><img src="{image_url}" alt=""></span>',
            html=True)
        self.assertEqual(response.context["other_identity"]["avatar_url"], image_url)
        self.assertEqual(response.context["chat_messages"][0].identity["avatar_url"], image_url)

    def test_opening_or_polling_a_chat_clears_its_message_notification(self):
        Connection.objects.create(requester=self.user_a, receiver=self.user_b, status="ACCEPTED")
        Connection.objects.create(requester=self.user_a, receiver=self.user_c, status="ACCEPTED")
        conversation = Conversation.get_or_create_for_users(self.user_a, self.user_b)
        other_chat = Conversation.get_or_create_for_users(self.user_a, self.user_c)
        self.user_a.notifications.update(is_read=True)  # the "accepted your request" ones
        Message.objects.create(conversation=conversation, sender=self.user_b, content="Hello")
        Message.objects.create(conversation=other_chat, sender=self.user_c, content="Hi")
        notifications = self.user_a.notifications
        self.assertEqual(notifications.filter(is_read=False).count(), 2)

        self.client.force_login(self.user_a)
        response = self.client.get(reverse("conversation_detail", args=[conversation.pk]))
        # The sidebar badge on this very page already leaves this chat out
        self.assertEqual(response.context["notifications_badge"], 1)
        self.assertFalse(notifications.filter(actor=self.user_b, is_read=False).exists())
        self.assertTrue(notifications.filter(actor=self.user_c, is_read=False).exists())

        # A message that arrives while the chat is open is cleared by the next poll
        Message.objects.create(conversation=conversation, sender=self.user_b, content="Still there?")
        self.assertTrue(notifications.filter(actor=self.user_b, is_read=False).exists())
        self.client.get(reverse("conversation_poll", args=[conversation.pk]))
        self.assertFalse(notifications.filter(actor=self.user_b, is_read=False).exists())

    def test_inbox_and_directory_show_uploaded_profile_photos(self):
        for user in (self.user_a, self.user_b, self.user_c):
            user.profile.class_year = 2028
            user.profile.major_1 = "Computer Science"
            user.profile.profile_picture = f"profile_pictures/{user.username}.jpg"
            user.profile.save()
        Connection.objects.create(requester=self.user_a, receiver=self.user_b, status="ACCEPTED")
        conversation = Conversation.get_or_create_for_users(self.user_a, self.user_b)
        Message.objects.create(conversation=conversation, sender=self.user_b, content="Hello")
        self.client.force_login(self.user_a)
        response = self.client.get(reverse("inbox"))
        self.assertContains(response, f'src="{self.user_b.profile.profile_picture.url}"')
        response = self.client.get(reverse("inbox"), {"q": "student_c"})
        self.assertContains(response, f'src="{self.user_c.profile.profile_picture.url}"')

    def test_connection_request_with_optional_note(self):
        conn = Connection.objects.create(
            requester=self.user_a,
            receiver=self.user_b,
            request_note="Hey! Saw you are a CS Junior, let's connect!",
        )
        self.assertEqual(conn.status, "PENDING")
        self.assertEqual(conn.request_note, "Hey! Saw you are a CS Junior, let's connect!")
        self.assertFalse(Connection.are_connected(self.user_a, self.user_b))

    def test_direct_message_restriction_for_unconnected_users(self):
        # Unconnected users cannot initiate a conversation
        with self.assertRaises(ValidationError):
            Conversation.get_or_create_for_users(self.user_a, self.user_b)

    def test_accepted_connection_enables_direct_messaging(self):
        conn = Connection.objects.create(
            requester=self.user_a,
            receiver=self.user_b,
            status="ACCEPTED",
        )
        self.assertTrue(Connection.are_connected(self.user_a, self.user_b))

        conversation = Conversation.get_or_create_for_users(self.user_a, self.user_b)
        self.assertIn(self.user_a, conversation.participants.all())
        self.assertIn(self.user_b, conversation.participants.all())

        # Send a message
        msg = Message.objects.create(
            conversation=conversation,
            sender=self.user_a,
            content="Hey Student B! Excited for the career fair.",
        )
        self.assertEqual(conversation.messages.count(), 1)
        self.assertEqual(msg.content, "Hey Student B! Excited for the career fair.")

    def test_cannot_connect_to_self(self):
        conn = Connection(requester=self.user_a, receiver=self.user_a)
        with self.assertRaises(ValidationError):
            conn.full_clean()

    def test_messaging_views_flow(self):
        self.client.login(username="student_a", password="password123")

        # Send request with note
        response = self.client.post(
            reverse("send_connection_request", kwargs={"receiver_id": self.user_b.id}),
            {"request_note": "Let's work on the CS project together."},
        )
        self.assertEqual(response.status_code, 302)

        conn = Connection.objects.get(requester=self.user_a, receiver=self.user_b)
        self.assertEqual(conn.request_note, "Let's work on the CS project together.")

        # Log in as Student B and accept request
        self.client.login(username="student_b", password="password123")
        response = self.client.post(
            reverse("respond_connection_request", kwargs={"connection_id": conn.id}),
            {"action": "accept"},
        )
        self.assertEqual(response.status_code, 302)

        conn.refresh_from_db()
        self.assertEqual(conn.status, "ACCEPTED")

        # Verify conversation thread exists
        conv = Conversation.objects.filter(participants=self.user_a).filter(participants=self.user_b).first()
        self.assertIsNotNone(conv)

    def test_send_message_view_and_inbox_listing(self):
        Connection.objects.create(requester=self.user_a, receiver=self.user_b, status="ACCEPTED")
        conv = Conversation.get_or_create_for_users(self.user_a, self.user_b)

        # Posting a message through the chat view saves it with the right sender
        self.client.login(username="student_a", password="password123")
        response = self.client.post(
            reverse("conversation_detail", kwargs={"conversation_id": conv.id}),
            {"content": "Hey, want to grab lunch?"},
        )
        self.assertEqual(response.status_code, 302)
        msg = Message.objects.get(conversation=conv)
        self.assertEqual(msg.sender, self.user_a)

        # Inbox renders the active conversation with the other participant's name
        self.client.login(username="student_b", password="password123")
        response = self.client.get(reverse("inbox"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "student_a")
        self.assertContains(response, "Hey, want to grab lunch?")

    def test_unconnected_user_cannot_view_conversation(self):
        Connection.objects.create(requester=self.user_a, receiver=self.user_b, status="ACCEPTED")
        conv = Conversation.get_or_create_for_users(self.user_a, self.user_b)

        self.client.login(username="student_c", password="password123")
        response = self.client.get(
            reverse("conversation_detail", kwargs={"conversation_id": conv.id})
        )
        self.assertEqual(response.status_code, 403)

    def test_poll_returns_new_messages_and_read_receipts(self):
        Connection.objects.create(requester=self.user_a, receiver=self.user_b, status="ACCEPTED")
        conv = Conversation.get_or_create_for_users(self.user_a, self.user_b)
        first = Message.objects.create(conversation=conv, sender=self.user_a, content="First")
        second = Message.objects.create(conversation=conv, sender=self.user_a, content="Second")
        poll_url = reverse("conversation_poll", kwargs={"conversation_id": conv.id})

        # Recipient polling only gets messages after the given id, and marks them read
        self.client.login(username="student_b", password="password123")
        data = self.client.get(poll_url, {"after": first.id}).json()
        self.assertEqual([m["id"] for m in data["messages"]], [second.id])
        self.assertFalse(data["messages"][0]["sent"])
        second.refresh_from_db()
        self.assertTrue(second.is_read)

        # Sender sees both messages reported as read
        self.client.login(username="student_a", password="password123")
        data = self.client.get(poll_url).json()
        self.assertCountEqual(data["read_ids"], [first.id, second.id])

        # Non-participants are rejected
        self.client.login(username="student_c", password="password123")
        self.assertEqual(self.client.get(poll_url).status_code, 403)

    def test_inbox_shows_unread_count(self):
        Connection.objects.create(requester=self.user_a, receiver=self.user_b, status="ACCEPTED")
        conv = Conversation.get_or_create_for_users(self.user_a, self.user_b)
        Message.objects.create(conversation=conv, sender=self.user_a, content="One")
        Message.objects.create(conversation=conv, sender=self.user_a, content="Two")

        self.client.login(username="student_b", password="password123")
        self.assertContains(self.client.get(reverse("inbox")), "2 new")

        self.client.login(username="student_a", password="password123")
        self.assertNotContains(self.client.get(reverse("inbox")), " new</span>")

    def test_can_resend_request_after_decline(self):
        conn = Connection.objects.create(
            requester=self.user_a, receiver=self.user_b, status="DECLINED"
        )

        # The person who declined can now reach out instead
        self.client.login(username="student_b", password="password123")
        response = self.client.post(
            reverse("send_connection_request", kwargs={"receiver_id": self.user_a.id}),
            {"request_note": "Sorry I missed this, let's connect!"},
        )
        self.assertEqual(response.status_code, 302)

        conn.refresh_from_db()
        self.assertEqual(Connection.objects.count(), 1)
        self.assertEqual(conn.requester, self.user_b)
        self.assertEqual(conn.receiver, self.user_a)
        self.assertEqual(conn.status, "PENDING")
        self.assertEqual(conn.request_note, "Sorry I missed this, let's connect!")

    def test_remove_connection_locks_messaging_and_allows_reconnect(self):
        Connection.objects.create(requester=self.user_a, receiver=self.user_b, status="ACCEPTED")
        conv = Conversation.get_or_create_for_users(self.user_a, self.user_b)
        Message.objects.create(conversation=conv, sender=self.user_a, content="Hi!")
        remove_url = reverse("remove_connection", kwargs={"user_id": self.user_a.id})

        # The receiver can remove too; GET only shows the confirmation page
        self.client.login(username="student_b", password="password123")
        self.assertEqual(self.client.get(remove_url).status_code, 200)
        self.assertTrue(Connection.are_connected(self.user_a, self.user_b))

        response = self.client.post(remove_url)
        self.assertRedirects(response, reverse("inbox"))
        self.assertFalse(Connection.are_connected(self.user_a, self.user_b))

        # The thread is locked and hidden from the inbox
        detail_url = reverse("conversation_detail", kwargs={"conversation_id": conv.id})
        self.assertRedirects(self.client.get(detail_url), reverse("inbox"))
        poll_url = reverse("conversation_poll", kwargs={"conversation_id": conv.id})
        self.assertEqual(self.client.get(poll_url).status_code, 403)
        self.assertNotContains(self.client.get(reverse("inbox")), "Hi!")

        # Either student can send a fresh request afterwards
        self.client.post(
            reverse("send_connection_request", kwargs={"receiver_id": self.user_a.id}),
            {"request_note": ""},
        )
        self.assertTrue(
            Connection.objects.filter(requester=self.user_b, receiver=self.user_a, status="PENDING").exists()
        )

    def test_cannot_remove_connection_that_does_not_exist(self):
        Connection.objects.create(requester=self.user_a, receiver=self.user_b, status="PENDING")

        self.client.login(username="student_a", password="password123")
        response = self.client.post(reverse("remove_connection", kwargs={"user_id": self.user_b.id}))
        self.assertEqual(response.status_code, 404)

        # A third user can't remove someone else's connection either
        Connection.objects.filter(requester=self.user_a).update(status="ACCEPTED")
        self.client.login(username="student_c", password="password123")
        response = self.client.post(reverse("remove_connection", kwargs={"user_id": self.user_a.id}))
        self.assertEqual(response.status_code, 404)
        self.assertTrue(Connection.are_connected(self.user_a, self.user_b))

    def test_directory_distinguishes_sent_and_received_requests(self):
        Connection.objects.create(requester=self.user_a, receiver=self.user_b, status="PENDING")
        Connection.objects.create(requester=self.user_c, receiver=self.user_a, status="PENDING")
        for user in (self.user_b, self.user_c):
            user.profile.class_year = 2026
            user.profile.major_1 = "History"
            user.profile.save()

        self.client.login(username="student_a", password="password123")
        # Students with pending requests aren't suggested, but search still shows where you stand
        users = {u.username: u for u in self.client.get(reverse("inbox"), {"q": "student"}).context["other_users"]}
        self.assertEqual(users["student_b"].connection_status, "SENT")
        self.assertEqual(users["student_c"].connection_status, "RECEIVED")

    def test_withdraw_sent_request(self):
        conn = Connection.objects.create(requester=self.user_a, receiver=self.user_b, status="PENDING")
        cancel_url = reverse("cancel_connection_request", kwargs={"connection_id": conn.id})

        # Only the sender can withdraw
        self.client.login(username="student_b", password="password123")
        self.assertEqual(self.client.post(cancel_url).status_code, 404)

        self.client.login(username="student_a", password="password123")
        self.assertRedirects(self.client.post(cancel_url), reverse("inbox"))
        self.assertFalse(Connection.objects.filter(id=conn.id).exists())

    def test_sidebar_badge_counts_requests_and_unread_messages(self):
        Connection.objects.create(requester=self.user_a, receiver=self.user_b, status="ACCEPTED")
        Connection.objects.create(requester=self.user_c, receiver=self.user_b, status="PENDING")
        conv = Conversation.get_or_create_for_users(self.user_a, self.user_b)
        Message.objects.create(conversation=conv, sender=self.user_a, content="One")
        Message.objects.create(conversation=conv, sender=self.user_a, content="Two")

        self.client.login(username="student_b", password="password123")
        self.assertEqual(self.client.get(reverse("inbox")).context["messaging_badge"], 3)

        # Messages from a removed connection stop counting
        Connection.objects.filter(requester=self.user_a).delete()
        self.assertEqual(self.client.get(reverse("inbox")).context["messaging_badge"], 1)

    def test_only_newest_sent_message_shows_receipt(self):
        Connection.objects.create(requester=self.user_a, receiver=self.user_b, status="ACCEPTED")
        conv = Conversation.get_or_create_for_users(self.user_a, self.user_b)
        Message.objects.create(conversation=conv, sender=self.user_a, content="First")
        Message.objects.create(conversation=conv, sender=self.user_a, content="Second")

        self.client.login(username="student_a", password="password123")
        response = self.client.get(reverse("conversation_detail", kwargs={"conversation_id": conv.id}))
        self.assertContains(response, 'class="read-receipt"', count=1)

    def test_chat_uses_club_bubbles_grouping_quick_follow_ups(self):
        from datetime import timedelta

        Connection.objects.create(requester=self.user_a, receiver=self.user_b, status="ACCEPTED")
        conv = Conversation.get_or_create_for_users(self.user_a, self.user_b)
        first = Message.objects.create(conversation=conv, sender=self.user_a, content="First")
        quick = Message.objects.create(conversation=conv, sender=self.user_a, content="Quick follow-up")
        late = Message.objects.create(conversation=conv, sender=self.user_a, content="Much later")
        Message.objects.filter(pk=late.pk).update(timestamp=first.timestamp + timedelta(minutes=10))
        Message.objects.create(conversation=conv, sender=self.user_b, content="Reply")

        self.client.login(username="student_a", password="password123")
        response = self.client.get(reverse("conversation_detail", kwargs={"conversation_id": conv.id}))
        grouped = {m.content: m.continuation for m in response.context["chat_messages"]}
        self.assertEqual(grouped, {"First": False, "Quick follow-up": True, "Much later": False, "Reply": False})
        self.assertContains(response, 'class="club-chat-message own continuation"', count=1)

        data = self.client.get(reverse("conversation_poll", kwargs={"conversation_id": conv.id})).json()
        first_json = data["messages"][0]
        self.assertEqual(first_json["sender_id"], self.user_a.pk)
        self.assertEqual(first_json["sender"], self.user_a.get_full_name() or self.user_a.username)
        self.assertTrue(first_json["initials"])
        self.assertIn("datetime", first_json)
        self.assertEqual(quick.pk, data["messages"][1]["id"])


class MessageReactionTestCase(TestCase):
    def setUp(self):
        self.a = User.objects.create_user(username="student_a", email="a@bc.edu", password="password123")
        self.b = User.objects.create_user(username="student_b", email="b@bc.edu", password="password123")
        self.c = User.objects.create_user(username="student_c", email="c@bc.edu", password="password123")
        Connection.objects.create(requester=self.a, receiver=self.b, status="ACCEPTED")
        self.conv = Conversation.get_or_create_for_users(self.a, self.b)
        self.message = Message.objects.create(conversation=self.conv, sender=self.a, content="Hi")
        self.react_url = reverse("message_react", args=[self.conv.id, self.message.id])
        self.reactions_url = reverse("conversation_reactions", args=[self.conv.id])

    def react(self, emoji, action="add"):
        return self.client.post(self.react_url, {"emoji": emoji, "action": action})

    @staticmethod
    def counts(data):
        return {r["emoji"]: (r["count"], r["mine"]) for r in data["reactions"] if r["count"]}

    def test_add_switch_and_remove_reaction(self):
        self.client.login(username="student_b", password="password123")
        self.assertEqual(self.counts(self.react("🔥").json()), {"🔥": (1, True)})
        # One reaction per student: a new emoji replaces the old one
        self.assertEqual(self.counts(self.react("❤️").json()), {"❤️": (1, True)})
        self.assertEqual(MessageReaction.objects.count(), 1)
        self.assertEqual(self.counts(self.react("❤️", "remove").json()), {})

    def test_both_students_can_react_and_see_each_other(self):
        self.client.login(username="student_b", password="password123")
        self.react("👍")
        self.client.login(username="student_a", password="password123")
        self.react("👍")
        data = self.client.get(self.reactions_url, {"ids": str(self.message.id)}).json()
        self.assertEqual(self.counts(data["messages"][0]), {"👍": (2, True)})

    def test_page_and_poll_include_reactions(self):
        MessageReaction.objects.create(message=self.message, user=self.b, emoji="😂")
        self.client.login(username="student_a", password="password123")
        page = self.client.get(reverse("conversation_detail", args=[self.conv.id]))
        self.assertContains(page, self.react_url)
        self.assertContains(page, 'aria-pressed="false">😂 1</button>')
        polled = self.client.get(reverse("conversation_poll", args=[self.conv.id])).json()["messages"][0]
        self.assertEqual(polled["reaction_url"], self.react_url)
        self.assertEqual(self.counts(polled), {"😂": (1, False)})

    def test_rejects_unknown_emoji_and_action(self):
        self.client.login(username="student_b", password="password123")
        self.assertEqual(self.react("💩").status_code, 400)
        self.assertEqual(self.react("🔥", "toggle").status_code, 400)
        self.assertEqual(self.client.get(self.react_url).status_code, 405)
        self.assertEqual(self.client.get(self.reactions_url, {"ids": "x"}).status_code, 400)

    def test_outsiders_and_former_connections_cannot_react(self):
        self.client.login(username="student_c", password="password123")
        self.assertEqual(self.react("🔥").status_code, 403)
        self.assertEqual(self.client.get(self.reactions_url, {"ids": str(self.message.id)}).status_code, 403)
        # Once the connection is gone the chat is closed, reactions included
        Connection.objects.all().delete()
        self.client.login(username="student_b", password="password123")
        self.assertEqual(self.react("🔥").status_code, 403)
        self.assertFalse(MessageReaction.objects.exists())

    def test_message_from_another_conversation_is_not_found(self):
        Connection.objects.create(requester=self.a, receiver=self.c, status="ACCEPTED")
        other = Conversation.get_or_create_for_users(self.a, self.c)
        url = reverse("message_react", args=[other.id, self.message.id])
        self.client.login(username="student_c", password="password123")
        self.assertEqual(self.client.post(url, {"emoji": "🔥", "action": "add"}).status_code, 404)


class BlockTestCase(TestCase):
    def setUp(self):
        self.user_a = User.objects.create_user(username="student_a", first_name="Ann", password="password123")
        self.user_b = User.objects.create_user(username="student_b", first_name="Ben", password="password123")
        for user in (self.user_a, self.user_b):
            user.profile.class_year = 2026
            user.profile.major_1 = "Computer Science"
            user.profile.save()

    def block_b_as_a(self):
        self.client.login(username="student_a", password="password123")
        return self.client.post(reverse("block_user", args=[self.user_b.id]))

    def test_cannot_block_yourself(self):
        with self.assertRaises(ValidationError):
            Block(blocker=self.user_a, blocked=self.user_a).full_clean()

    def test_block_removes_connection_and_locks_chat(self):
        Connection.objects.create(requester=self.user_a, receiver=self.user_b, status="ACCEPTED")
        conversation = Conversation.get_or_create_for_users(self.user_a, self.user_b)

        self.block_b_as_a()
        self.assertFalse(Connection.objects.exists())
        self.assertTrue(Block.objects.filter(blocker=self.user_a, blocked=self.user_b).exists())

        # Neither side can open or poll the chat
        self.client.login(username="student_b", password="password123")
        self.assertRedirects(self.client.get(reverse("conversation_detail", args=[conversation.id])), reverse("inbox"))
        self.assertEqual(self.client.get(reverse("conversation_poll", args=[conversation.id])).status_code, 403)

    def test_block_removes_pending_request_from_them(self):
        Connection.objects.create(requester=self.user_b, receiver=self.user_a, request_note="hi")
        self.block_b_as_a()
        self.assertFalse(Connection.objects.exists())

    def test_blocked_student_cannot_send_request_either_way(self):
        self.block_b_as_a()
        self.client.post(reverse("send_connection_request", args=[self.user_b.id]))

        self.client.login(username="student_b", password="password123")
        response = self.client.post(reverse("send_connection_request", args=[self.user_a.id]), follow=True)
        self.assertFalse(Connection.objects.exists())
        # The blocked student isn't told they were blocked
        self.assertContains(response, "You can&#x27;t send a connection request to this student.")

    def test_blocked_students_hidden_from_each_other(self):
        self.block_b_as_a()
        self.assertNotContains(self.client.get(reverse("inbox"), {"q": "student"}), "student_b")
        self.assertEqual(self.client.get(reverse("student_profile", args=[self.user_b.id])).status_code, 404)

        self.client.login(username="student_b", password="password123")
        self.assertNotContains(self.client.get(reverse("inbox"), {"q": "student"}), "student_a")
        self.assertEqual(self.client.get(reverse("student_profile", args=[self.user_a.id])).status_code, 404)

    def test_settings_lists_blocked_students_and_unblock_allows_requests_again(self):
        self.block_b_as_a()
        self.assertContains(self.client.get(reverse("account_settings")), "Ben")

        self.client.post(reverse("unblock_user", args=[self.user_b.id]))
        self.assertFalse(Block.objects.exists())
        self.client.post(reverse("send_connection_request", args=[self.user_b.id]), {"request_note": ""})
        self.assertTrue(Connection.objects.filter(requester=self.user_a, receiver=self.user_b).exists())

    def test_only_the_blocker_can_unblock(self):
        self.block_b_as_a()
        self.client.login(username="student_b", password="password123")
        self.assertEqual(self.client.post(reverse("unblock_user", args=[self.user_a.id])).status_code, 404)
        self.assertTrue(Block.objects.exists())


class SuggestionTestCase(TestCase):
    def setUp(self):
        from clubs.models import Club, ClubMembership
        from users.models import InterestTag

        self.me = self.make("me", "Malek", "Computer Science")
        self.friend = self.make("friend", "Colin", "Computer Science")
        self.mutual = self.make("mutual", "Mia", "History")       # connected to my friend
        self.clubmate = self.make("clubmate", "Cara", "Finance")  # in my club
        self.interest = self.make("interest", "Ivy", "Biology")   # shares an interest
        self.major = self.make("major", "Max", "Computer Science")
        self.stranger = self.make("stranger", "Sam", "Art")

        Connection.objects.create(requester=self.me, receiver=self.friend, status="ACCEPTED")
        Connection.objects.create(requester=self.friend, receiver=self.mutual, status="ACCEPTED")

        self.club = Club.objects.create(name="Finance Club", slug="finance-club")
        ClubMembership.objects.create(club=self.club, user=self.me)
        self.club_membership = ClubMembership.objects.create(club=self.club, user=self.clubmate)

        hiking = InterestTag.objects.create(name="Hiking")
        self.me.profile.interests.add(hiking)
        self.interest.profile.interests.add(hiking)

        self.client.login(username="me", password="password123")

    def make(self, username, first_name, major):
        user = User.objects.create_user(username=username, first_name=first_name, password="password123")
        user.profile.class_year = 2026
        user.profile.major_1 = major
        user.profile.save()
        return user

    def suggestions(self):
        return [u.username for u in self.client.get(reverse("inbox")).context["other_users"]]

    def test_suggestions_ranked_by_shared_signals_and_exclude_connections(self):
        # Mutual connection (3) > shared club (2) > shared interest (1) = same major (1, then by name) > nothing
        self.assertEqual(self.suggestions(), ["mutual", "clubmate", "interest", "major", "stranger"])

    def test_suggestions_explain_why(self):
        response = self.client.get(reverse("inbox"))
        self.assertContains(response, "1 mutual connection")
        self.assertContains(response, "Both in Finance Club")
        self.assertContains(response, "Shared interests: Hiking")
        self.assertContains(response, "Also Computer Science")

    def test_hidden_clubs_and_private_profiles_are_not_used(self):
        self.club_membership.show_on_profile = False
        self.club_membership.save()
        self.interest.profile.visibility = "connections"
        self.interest.profile.save()

        response = self.client.get(reverse("inbox"))
        self.assertNotContains(response, "Both in Finance Club")
        self.assertNotContains(response, "Shared interests")

    def test_pending_requests_are_not_suggested(self):
        Connection.objects.create(requester=self.me, receiver=self.mutual)
        Connection.objects.create(requester=self.clubmate, receiver=self.me)
        self.assertNotIn("mutual", self.suggestions())
        self.assertNotIn("clubmate", self.suggestions())

    def test_search_leaves_out_existing_connections(self):
        response = self.client.get(reverse("inbox"), {"q": "colin"})
        self.assertEqual(response.context["other_users"], [])

    def test_search_finds_students_you_have_pending_requests_with(self):
        Connection.objects.create(requester=self.me, receiver=self.mutual)
        response = self.client.get(reverse("inbox"), {"q": "mia"})
        self.assertEqual([u.username for u in response.context["other_users"]], ["mutual"])

    def test_suggestions_show_top_five(self):
        for i in range(3):
            self.make(f"extra{i}", f"Extra{i}", "Art")
        self.assertEqual(len(self.suggestions()), 5)


class DirectoryTestCase(TestCase):
    """Find & Connect search and filters."""

    def setUp(self):
        from clubs.models import Club, ClubMembership
        from users.models import InterestTag

        self.me = self.make("me", "Fran", "Fresh", 2030, "Computer Science")
        self.senior = self.make("senior", "Sara", "Senior", 2027, "Computer Science", "Mathematics")
        self.junior = self.make("junior", "Jack", "Junior", 2028, "Economics")
        self.private = self.make("private", "Pat", "Private", 2027, "Computer Science")
        self.private.profile.visibility = "connections"
        self.private.profile.save()
        self.unfinished = User.objects.create_user(username="unfinished", first_name="Una", password="password123")

        self.robotics = Club.objects.create(name="Robotics Club", slug="robotics")
        self.chess = Club.objects.create(name="Chess Club", slug="chess")
        ClubMembership.objects.create(club=self.robotics, user=self.senior)
        ClubMembership.objects.create(club=self.robotics, user=self.private)
        ClubMembership.objects.create(club=self.chess, user=self.junior, show_on_profile=False)

        self.hiking = InterestTag.objects.create(name="Hiking")
        self.coding = InterestTag.objects.create(name="Coding")
        self.senior.profile.interests.add(self.coding)
        self.junior.profile.interests.add(self.hiking)
        self.private.profile.interests.add(self.coding)

        self.client.login(username="me", password="password123")

    def make(self, username, first_name, last_name, class_year, major_1, major_2=""):
        user = User.objects.create_user(
            username=username, first_name=first_name, last_name=last_name, password="password123"
        )
        user.profile.class_year = class_year
        user.profile.major_1 = major_1
        user.profile.major_2 = major_2
        user.profile.save()
        return user

    def results(self, **params):
        response = self.client.get(reverse("inbox"), params)
        return sorted(u.username for u in response.context["other_users"])

    def test_search_by_first_last_or_full_name(self):
        self.assertEqual(self.results(q="sara"), ["senior"])
        self.assertEqual(self.results(q="junior"), ["junior"])
        self.assertEqual(self.results(q="Sara Senior"), ["senior"])

    def test_search_ignores_email(self):
        self.senior.email = "sara@bc.edu"
        self.senior.save()
        self.assertEqual(self.results(q="sara@bc.edu"), [])

    def test_unfinished_profiles_are_hidden(self):
        self.assertEqual(self.results(q="una"), [])
        self.assertNotIn("unfinished", self.results())

    def test_my_connections_filters_and_removal(self):
        Connection.objects.create(requester=self.me, receiver=self.senior, status="ACCEPTED")
        Connection.objects.create(requester=self.private, receiver=self.me, status="ACCEPTED")
        Connection.objects.create(requester=self.junior, receiver=self.me, status="PENDING")
        self.assertEqual(self.results(tab="connections"), ["private", "senior"])
        params = {"tab": "connections", "q": "Pat", "year": 2027, "major": "computer",
                  "interest": self.coding.pk, "club": self.robotics.pk}
        self.assertEqual(self.results(**params), ["private"])
        self.assertEqual(self.results(q="Pat"), [])
        remove_url = reverse("remove_connection", args=[self.private.pk], query=params)
        response = self.client.get(reverse("inbox"), params)
        self.assertContains(response, f'<a href="{remove_url}" class="btn-primary btn-sm">Remove</a>', html=True)
        self.assertEqual(self.client.get(remove_url).status_code, 200)
        response = self.client.post(remove_url)
        self.assertRedirects(response, reverse("inbox", query=params, fragment="find-students"))
        self.assertEqual(self.results(tab="connections"), ["senior"])

    def test_filter_by_major_matches_either_major(self):
        self.assertEqual(self.results(major="computer science"), ["private", "senior"])
        self.assertEqual(self.results(major="math"), ["senior"])

    def test_major_filter_suggests_bc_majors(self):
        response = self.client.get(reverse("inbox"), {"major": "Economics"})
        self.assertContains(response, 'list="major-options"')
        self.assertContains(response, '<option value="Computer Science" label=', html=False)
        self.assertContains(response, '<option value="Undeclared" label=', html=False)
        self.assertContains(response, 'value="Economics"')  # keeps what was searched

    def test_official_major_matches_exactly_but_partial_text_still_works(self):
        self.make("general", "Gina", "General", 2028, "General Business")
        self.make("business", "Ben", "Biz", 2028, "Business")
        # Picked from BC's list: only that major, in any letter case
        self.assertEqual(self.results(major="business"), ["business"])
        # Not a full major name: part of a name still matches
        self.assertEqual(self.results(major="busin"), ["business", "general"])

    def test_filter_by_class_year(self):
        self.assertEqual(self.results(year=2028), ["junior"])

    def test_filters_combine(self):
        self.assertEqual(self.results(major="Computer Science", year=2027, q="sara"), ["senior"])

    def test_filter_by_interest_skips_connections_only_profiles(self):
        self.assertEqual(self.results(interest=self.coding.pk), ["senior"])
        self.assertEqual(self.results(interest=[self.coding.pk, self.hiking.pk]), ["junior", "senior"])

    def test_filter_by_club_skips_hidden_memberships_and_connections_only_profiles(self):
        self.assertEqual(self.results(club=self.robotics.pk), ["senior"])
        self.assertEqual(self.results(club=self.chess.pk), [])

    def test_connections_only_profiles_match_on_name_year_and_major(self):
        self.assertIn("private", self.results(q="pat"))
        self.assertIn("private", self.results(year=2027, major="computer"))

    def test_invalid_filter_values_are_ignored(self):
        response = self.client.get(reverse("inbox"), {"year": "abc", "club": "999", "major": "Economics"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual([u.username for u in response.context["other_users"]], ["junior"])

    def test_blocked_students_are_not_found(self):
        Block.objects.create(blocker=self.senior, blocked=self.me)
        self.assertEqual(self.results(major="math"), [])

    def test_year_filter_shows_class_standing(self):
        from datetime import date
        from .directory import class_standing

        today = date(2026, 12, 1)
        self.assertEqual(class_standing(2027, today), "Senior")
        self.assertEqual(class_standing(2030, today), "Freshman")
        self.assertEqual(class_standing(2031, today), "")
        self.assertEqual(class_standing(2027, date(2027, 4, 1)), "Senior")
        self.assertEqual(class_standing(2027, date(2027, 9, 1)), "")

    def test_school_year_rolls_over_in_august(self):
        from datetime import date
        from users.forms import senior_class_year

        self.assertEqual(senior_class_year(date(2027, 1, 1)), 2027)   # New Year changes nothing
        self.assertEqual(senior_class_year(date(2027, 7, 31)), 2027)  # summer still belongs to last year
        self.assertEqual(senior_class_year(date(2027, 8, 1)), 2028)   # new school year


class ClubChatsTestCase(TestCase):
    """Club group chats listed in Messages, with unread counts that also feed the sidebar badge."""

    def setUp(self):
        from clubs.models import Club, ClubMembership

        self.me = User.objects.create_user(username="me", first_name="Malek", password="password123")
        self.priya = User.objects.create_user(username="priya", first_name="Priya", password="password123")
        self.hack = Club.objects.create(name="Hack BC", slug="hack-bc")
        self.finance = Club.objects.create(name="Finance Club", slug="finance-club")
        self.other = Club.objects.create(name="Chess Club", slug="chess-club")  # I'm not in this one
        self.my_hack = ClubMembership.objects.create(club=self.hack, user=self.me)
        ClubMembership.objects.create(club=self.finance, user=self.me)
        for club in (self.hack, self.finance, self.other):
            ClubMembership.objects.create(club=club, user=self.priya)
        self.client.login(username="me", password="password123")

    def club_chats(self):
        return self.client.get(reverse("inbox")).context["club_chats"]

    def test_lists_only_my_clubs_newest_chat_first(self):
        self.finance.chat_messages.create(sender=self.priya, content="Meeting moved")
        self.hack.chat_messages.create(sender=self.priya, content="Hackathon Saturday")
        self.other.chat_messages.create(sender=self.priya, content="Not for me")

        self.assertEqual([c.club.name for c in self.club_chats()], ["Hack BC", "Finance Club"])

    def test_clubs_without_messages_still_listed_last(self):
        self.finance.chat_messages.create(sender=self.priya, content="Hi all")

        chats = self.club_chats()
        self.assertEqual([c.club.name for c in chats], ["Finance Club", "Hack BC"])
        self.assertIsNone(chats[1].last_message)
        self.assertContains(self.client.get(reverse("inbox")), "No messages yet. Start the conversation!")

    def test_preview_shows_latest_message_and_who_sent_it(self):
        self.hack.chat_messages.create(sender=self.priya, content="First")
        self.hack.chat_messages.create(sender=self.priya, content="See you at 7")

        response = self.client.get(reverse("inbox"))
        self.assertContains(response, "Priya: See you at 7")
        self.assertContains(response, f'href="{self.hack.get_absolute_url()}?tab=chat"')

        self.hack.chat_messages.create(sender=self.me, content="On my way")
        self.assertContains(self.client.get(reverse("inbox")), "You: On my way")

    def test_unread_counts_skip_my_messages_and_what_i_have_read(self):
        first = self.hack.chat_messages.create(sender=self.priya, content="One")
        self.hack.chat_messages.create(sender=self.priya, content="Two")
        self.hack.chat_messages.create(sender=self.me, content="Mine")  # never unread for me
        self.finance.chat_messages.create(sender=self.priya, content="Three")

        chats = {c.club.name: c for c in self.club_chats()}
        self.assertEqual(chats["Hack BC"].unread_count, 2)
        self.assertEqual(chats["Finance Club"].unread_count, 1)

        # Opening the club chat moves the read position forward (clubs' mark_read view)
        self.my_hack.last_read_message_id = first.pk
        self.my_hack.save()
        chats = {c.club.name: c for c in self.club_chats()}
        self.assertEqual(chats["Hack BC"].unread_count, 1)
        self.assertEqual(self.client.get(reverse("inbox")).context["club_unread"], 2)

    def test_sidebar_badge_includes_unread_club_messages(self):
        self.hack.chat_messages.create(sender=self.priya, content="One")
        self.other.chat_messages.create(sender=self.priya, content="Not my club")
        Connection.objects.create(requester=self.priya, receiver=self.me, status="PENDING")

        # 1 connection request + 1 unread club message
        self.assertEqual(self.client.get(reverse("inbox")).context["messaging_badge"], 2)

    def test_leaving_a_club_removes_its_chat(self):
        self.hack.chat_messages.create(sender=self.priya, content="One")
        self.my_hack.delete()

        self.assertEqual([c.club.name for c in self.club_chats()], ["Finance Club"])
        self.assertEqual(self.client.get(reverse("inbox")).context["messaging_badge"], 0)

    def test_empty_state_points_to_clubs(self):
        self.me.club_memberships.all().delete()

        response = self.client.get(reverse("inbox"))
        self.assertContains(response, "No club chats yet")
        self.assertContains(response, f'href="{reverse("clubs:hub")}?tab=find"')


class SafetyWarningTestCase(TestCase):
    def test_upfront_payment_phrases(self):
        for text in ["Venmo me $40", "can you zelle it", "Cash App works", "pay first please",
                     "I need a $20 deposit", "Pay me upfront", "Buy a gift card", "paypal?"]:
            with self.subTest(text=text):
                self.assertEqual(safety_warning(text), PAYMENT_WARNING)

    def test_links(self):
        for text in ["https://example.com/pay", "go to www.deals.com", "check bit.ly/abc", "fridge-deals.xyz"]:
            with self.subTest(text=text):
                self.assertEqual(safety_warning(text), LINK_WARNING)

    def test_ordinary_messages(self):
        for text in ["Is this still available?", "Meet at the Rat at 3", "my email is me@bc.edu",
                     "Can you do $50?", "I'll pay when we meet", ""]:
            with self.subTest(text=text):
                self.assertEqual(safety_warning(text), "")
