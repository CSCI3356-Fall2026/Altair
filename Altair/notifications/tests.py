from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from events.models import Event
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
