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
