from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from .models import Connection, Conversation, Message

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

        self.client.login(username="student_a", password="password123")
        users = {u.username: u for u in self.client.get(reverse("inbox")).context["other_users"]}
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
