from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from users.models import User

from .models import RSVP, Event


def make_student(username):
    user = User.objects.create_user(username=username, email=f"{username}@bc.edu")
    user.profile.class_year = 2028
    user.profile.major_1 = "Computer Science"
    user.profile.save()
    return user


class RSVPTests(TestCase):
    def setUp(self):
        self.host = make_student("host")
        self.event = Event.objects.create(
            host=self.host,
            title="Tailgate",
            description="Before kickoff",
            location="Lot A",
            start_time=timezone.now() + timedelta(days=2),
            category="tailgate",
            capacity=1,
        )

    def test_rsvp_goes_to_waitlist_when_full(self):
        first = self.event.add_rsvp(make_student("a"))
        second = self.event.add_rsvp(make_student("b"))

        self.assertEqual(first.status, RSVP.GOING)
        self.assertEqual(second.status, RSVP.WAITLIST)
        self.assertTrue(self.event.is_full)

    def test_cancel_moves_first_waitlisted_student_to_going(self):
        a, b, c = make_student("a"), make_student("b"), make_student("c")
        self.event.add_rsvp(a)
        self.event.add_rsvp(b)
        self.event.add_rsvp(c)

        self.event.cancel_rsvp(a)

        self.assertEqual(self.event.rsvps.get(user=b).status, RSVP.GOING)
        self.assertEqual(self.event.rsvps.get(user=c).status, RSVP.WAITLIST)

    def test_rsvp_twice_does_not_duplicate(self):
        a = make_student("a")
        self.event.add_rsvp(a)
        self.event.add_rsvp(a)

        self.assertEqual(self.event.rsvps.count(), 1)


class EventPageTests(TestCase):
    def setUp(self):
        self.student = make_student("student")

    def test_events_require_login(self):
        response = self.client.get(reverse("event_list"))
        self.assertEqual(response.status_code, 302)

    def test_incomplete_profile_is_sent_to_profile_page(self):
        user = User.objects.create_user(username="new", email="new@bc.edu")
        self.client.force_login(user)

        response = self.client.get(reverse("event_list"))
        self.assertRedirects(response, reverse("profile_edit"))

    def test_create_event(self):
        self.client.force_login(self.student)
        # Use 3 PM so the test never lands in the ambiguous hour when clocks fall back
        start = (timezone.localtime() + timedelta(days=3)).replace(hour=15, minute=0).strftime("%Y-%m-%dT%H:%M")

        response = self.client.post(reverse("event_create"), {
            "title": "Study group",
            "category": "academic",
            "start_time": start,
            "location": "O'Neill Library",
            "description": "CS 3356 review",
        })

        event = Event.objects.get(title="Study group")
        self.assertEqual(event.host, self.student)
        self.assertRedirects(response, reverse("event_detail", args=[event.pk]))

    def test_cannot_create_event_in_the_past(self):
        self.client.force_login(self.student)
        start = (timezone.now() - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M")

        self.client.post(reverse("event_create"), {
            "title": "Old event",
            "category": "other",
            "start_time": start,
            "location": "Gasson",
            "description": "Already happened",
        })

        self.assertFalse(Event.objects.filter(title="Old event").exists())

    def test_filter_by_category(self):
        self.client.force_login(self.student)
        soon = timezone.now() + timedelta(days=1)
        Event.objects.create(host=self.student, title="Mass", description="x",
                             location="St. Ignatius", start_time=soon, category="faith")
        Event.objects.create(host=self.student, title="Pickup soccer", description="x",
                             location="Turf", start_time=soon, category="sports")

        response = self.client.get(reverse("event_list"), {"category": "faith"})

        self.assertContains(response, "Mass")
        self.assertNotContains(response, "Pickup soccer")

    def test_host_can_cancel_event(self):
        self.client.force_login(self.student)
        event = Event.objects.create(host=self.student, title="Movie night", description="x",
                                     location="Walsh", start_time=timezone.now() + timedelta(days=1))

        response = self.client.post(reverse("event_delete", args=[event.pk]))

        self.assertRedirects(response, reverse("event_list"))
        self.assertFalse(Event.objects.filter(pk=event.pk).exists())

    def test_only_host_can_cancel_event(self):
        event = Event.objects.create(host=self.student, title="Movie night", description="x",
                                     location="Walsh", start_time=timezone.now() + timedelta(days=1))
        self.client.force_login(make_student("other"))

        response = self.client.post(reverse("event_delete", args=[event.pk]))

        self.assertEqual(response.status_code, 403)
        self.assertTrue(Event.objects.filter(pk=event.pk).exists())
