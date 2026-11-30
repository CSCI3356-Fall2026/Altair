from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from events.models import Event
from messaging.models import Connection, Conversation, Message
from users.models import User

from .models import Notification
from .services import notify


def make_student(username, first_name=""):
    user = User.objects.create_user(username=username, email=f"{username}@bc.edu", first_name=first_name)
    user.profile.class_year = 2028
    user.profile.major_1 = "Computer Science"
    user.profile.save()
    return user


class NotifyTests(TestCase):
    def setUp(self):
        self.me = make_student("me")
        self.other = make_student("other")

    def test_creates_a_notification(self):
        notify(self.me, Notification.RSVP, "Hello", url="/events/1/", actor=self.other)

        notification = Notification.objects.get()
        self.assertEqual(notification.recipient, self.me)
        self.assertFalse(notification.is_read)

    def test_no_notification_for_your_own_action(self):
        notify(self.me, Notification.RSVP, "Hello", actor=self.me)

        self.assertFalse(Notification.objects.exists())

    def test_grouping_updates_the_unread_one(self):
        notify(self.me, Notification.MESSAGE, "first", url="/c/1/", actor=self.other, group=True)
        notify(self.me, Notification.MESSAGE, "second", url="/c/1/", actor=self.other, group=True)

        self.assertEqual(Notification.objects.get().text, "second")

    def test_grouping_starts_fresh_after_it_was_read(self):
        notify(self.me, Notification.MESSAGE, "first", url="/c/1/", actor=self.other, group=True)
        Notification.objects.update(is_read=True)
        notify(self.me, Notification.MESSAGE, "second", url="/c/1/", actor=self.other, group=True)

        self.assertEqual(Notification.objects.count(), 2)


class RSVPNotificationTests(TestCase):
    def setUp(self):
        self.host = make_student("host", "Hana")
        self.guest = make_student("guest", "Gus")
        self.event = Event.objects.create(host=self.host, title="Tailgate", description="x", location="Lot A",
                                          start_time=timezone.now() + timedelta(days=2), capacity=1)

    def test_host_hears_about_new_rsvp(self):
        self.event.add_rsvp(self.guest)

        notification = Notification.objects.get(recipient=self.host)
        self.assertEqual(notification.kind, Notification.RSVP)
        self.assertIn("Gus is going to Tailgate", notification.text)
        self.assertEqual(notification.url, self.event.get_absolute_url())
        self.assertEqual(notification.actor, self.guest)

    def test_host_hears_about_waitlist(self):
        self.event.add_rsvp(self.guest)
        self.event.add_rsvp(make_student("late", "Lou"))

        self.assertTrue(Notification.objects.filter(recipient=self.host, text__contains="Lou joined the waitlist").exists())

    def test_no_notification_when_host_rsvps_to_own_event(self):
        self.event.add_rsvp(self.host)

        self.assertFalse(Notification.objects.exists())

    def test_rsvping_twice_only_notifies_once(self):
        self.event.add_rsvp(self.guest)
        self.event.add_rsvp(self.guest)

        self.assertEqual(Notification.objects.filter(recipient=self.host).count(), 1)

    def test_student_hears_when_they_get_off_the_waitlist(self):
        late = make_student("late", "Lou")
        self.event.add_rsvp(self.guest)
        self.event.add_rsvp(late)

        self.event.cancel_rsvp(self.guest)

        notification = Notification.objects.get(recipient=late)
        self.assertEqual(notification.kind, Notification.WAITLIST_SPOT)
        self.assertIn("You're now going to Tailgate", notification.text)


class NotificationPageTests(TestCase):
    def setUp(self):
        self.me = make_student("me")
        self.other = make_student("other")
        self.client.force_login(self.me)

    def test_requires_login(self):
        self.client.logout()

        response = self.client.get(reverse("notifications:list"))

        self.assertEqual(response.status_code, 302)

    def test_shows_only_your_notifications_newest_first(self):
        notify(self.me, Notification.RSVP, "older")
        notify(self.me, Notification.RSVP, "newer")
        notify(self.other, Notification.RSVP, "not yours")

        response = self.client.get(reverse("notifications:list"))

        self.assertEqual([n.text for n in response.context["notifications"]], ["newer", "older"])
        self.assertNotContains(response, "not yours")

    def test_opening_marks_it_read_and_follows_the_link(self):
        notification = notify(self.me, Notification.RSVP, "Hi", url="/events/")

        response = self.client.get(reverse("notifications:open", args=[notification.pk]))

        self.assertRedirects(response, "/events/", fetch_redirect_response=False)
        notification.refresh_from_db()
        self.assertTrue(notification.is_read)

    def test_cannot_open_someone_elses(self):
        notification = notify(self.other, Notification.RSVP, "Hi", url="/events/")

        response = self.client.get(reverse("notifications:open", args=[notification.pk]))

        self.assertEqual(response.status_code, 404)
        notification.refresh_from_db()
        self.assertFalse(notification.is_read)

    def test_outside_links_are_not_followed(self):
        notification = notify(self.me, Notification.RSVP, "Hi", url="https://example.com/")

        response = self.client.get(reverse("notifications:open", args=[notification.pk]))

        self.assertRedirects(response, reverse("notifications:list"))

    def test_mark_all_read_only_touches_yours(self):
        notify(self.me, Notification.RSVP, "a")
        notify(self.me, Notification.RSVP, "b")
        theirs = notify(self.other, Notification.RSVP, "c")

        self.client.post(reverse("notifications:read_all"))

        self.assertFalse(self.me.notifications.filter(is_read=False).exists())
        theirs.refresh_from_db()
        self.assertFalse(theirs.is_read)

    def test_brand_new_notification_says_just_now(self):
        notify(self.me, Notification.RSVP, "Hi")

        response = self.client.get(reverse("notifications:list"))

        self.assertContains(response, "Just now")
        self.assertNotContains(response, "0\xa0minutes ago")

    def test_sidebar_badge_counts_unread(self):
        notify(self.me, Notification.RSVP, "a")
        notify(self.me, Notification.RSVP, "b")

        response = self.client.get(reverse("notifications:list"))

        self.assertEqual(response.context["notifications_badge"], 2)


class MessagingNotificationTests(TestCase):
    def setUp(self):
        self.amy = make_student("amy", "Amy")
        self.ben = make_student("ben", "Ben")

    def test_connection_request(self):
        Connection.objects.create(requester=self.amy, receiver=self.ben)

        notification = Notification.objects.get(recipient=self.ben)
        self.assertEqual(notification.kind, Notification.CONNECTION_REQUEST)
        self.assertIn("Amy sent you a connection request", notification.text)

    def test_resending_a_declined_request_notifies_again(self):
        connection = Connection.objects.create(requester=self.amy, receiver=self.ben)
        connection.status = "DECLINED"
        connection.save()
        connection.status = "PENDING"
        connection.save()

        self.assertEqual(Notification.objects.filter(recipient=self.ben, kind=Notification.CONNECTION_REQUEST).count(), 2)

    def test_accepting_notifies_the_requester(self):
        connection = Connection.objects.create(requester=self.amy, receiver=self.ben)
        connection.status = "ACCEPTED"
        connection.save()

        notification = Notification.objects.get(recipient=self.amy)
        self.assertEqual(notification.kind, Notification.CONNECTION_ACCEPTED)
        self.assertIn("Ben accepted", notification.text)

    def test_messages_in_one_conversation_share_a_notification(self):
        Connection.objects.create(requester=self.amy, receiver=self.ben, status="ACCEPTED")
        Notification.objects.all().delete()
        conversation = Conversation.get_or_create_for_users(self.amy, self.ben)

        Message.objects.create(conversation=conversation, sender=self.amy, content="hi")
        Message.objects.create(conversation=conversation, sender=self.amy, content="you there?")

        notification = Notification.objects.get(recipient=self.ben)
        self.assertEqual(notification.kind, Notification.MESSAGE)
        self.assertEqual(notification.url, reverse("conversation_detail", args=[conversation.pk]))
        self.assertFalse(Notification.objects.filter(recipient=self.amy).exists())


class CancelledEventNotificationTests(TestCase):
    def setUp(self):
        self.host = make_student("host", "Hana")
        self.event = Event.objects.create(host=self.host, title="Movie night", description="x", location="Walsh",
                                          start_time=timezone.now() + timedelta(days=2), capacity=1)
        self.going = make_student("going")
        self.waiting = make_student("waiting")
        self.event.add_rsvp(self.going)
        self.event.add_rsvp(self.waiting)
        Notification.objects.all().delete()

    def test_everyone_who_rsvpd_is_told(self):
        self.client.force_login(self.host)

        self.client.post(reverse("event_delete", args=[self.event.pk]))

        told = set(Notification.objects.filter(kind=Notification.EVENT_CANCELLED).values_list("recipient__username", flat=True))
        self.assertEqual(told, {"going", "waiting"})
        self.assertIn("Movie night", Notification.objects.first().text)

    def test_host_is_not_told_about_their_own_cancel(self):
        self.event.add_rsvp(self.host)
        Notification.objects.all().delete()
        self.client.force_login(self.host)

        self.client.post(reverse("event_delete", args=[self.event.pk]))

        self.assertFalse(Notification.objects.filter(recipient=self.host).exists())

    def test_nobody_is_told_if_cancel_is_refused(self):
        self.client.force_login(self.going)

        response = self.client.post(reverse("event_delete", args=[self.event.pk]))

        self.assertEqual(response.status_code, 403)
        self.assertFalse(Notification.objects.exists())
