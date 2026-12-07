import json
from pathlib import Path

from datetime import timedelta

from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from clubs.models import Club
from events.models import RSVP, Event
from users.models import User

from .views import CLUB_CATEGORY_INTERESTS, EVENT_CATEGORY_INTERESTS


class InterestMappingTests(SimpleTestCase):
    def test_every_mapped_interest_exists(self):
        fixture = Path(__file__).resolve().parent.parent / "users" / "fixtures" / "interest_tags.json"
        names = {row["fields"]["name"] for row in json.loads(fixture.read_text())}
        for mapping in (EVENT_CATEGORY_INTERESTS, CLUB_CATEGORY_INTERESTS):
            for category, interests in mapping.items():
                self.assertEqual(set(interests) - names, set(), category)

    def test_fixture_names_are_unique(self):
        fixture = Path(__file__).resolve().parent.parent / "users" / "fixtures" / "interest_tags.json"
        rows = json.loads(fixture.read_text())
        names = [row["fields"]["name"].casefold() for row in rows]
        self.assertEqual(len(names), len(set(names)))
        self.assertEqual(len({row["pk"] for row in rows}), len(rows))


class HomeCalendarTests(TestCase):
    """The home calendar shows every upcoming event you can see: RSVP'd days maroon, the rest grey."""

    def setUp(self):
        self.student = self.make_student("student")
        self.host = self.make_student("host")
        self.when = timezone.now() + timedelta(days=40)
        self.client.force_login(self.student)

    @staticmethod
    def make_student(username):
        user = User.objects.create_user(username=username, email=f"{username}@bc.edu")
        user.profile.class_year = 2028
        user.profile.major_1 = "Computer Science"
        user.profile.save()
        return user

    def make_event(self, title, **fields):
        fields.setdefault("start_time", self.when)
        return Event.objects.create(host=self.host, title=title, description="x", location="Gasson", **fields)

    def calendar_day(self, when=None):
        day = timezone.localtime(when or self.when).date()
        response = self.client.get(reverse("home"), {"month": day.strftime("%Y-%m")})
        return next(cell for week in response.context["calendar_weeks"] for cell in week if cell["date"] == day)

    def titles(self, day):
        return [item["event"].title for item in day["events"]]

    def test_public_event_from_a_stranger_shows_as_available(self):
        # Not RSVP'd and not from a club you're in: the case issue #17 was about
        self.make_event("Open mic")
        day = self.calendar_day()
        self.assertEqual(self.titles(day), ["Open mic"])
        self.assertTrue(day["has_events"])
        self.assertFalse(day["is_going"])
        self.assertContains(self.client.get(reverse("home"), {"month": timezone.localtime(self.when).strftime("%Y-%m")}),
                            "calendar-day has-events")

    def test_rsvpd_event_marks_the_day_going(self):
        event = self.make_event("Tailgate")
        self.make_event("Open mic")
        RSVP.objects.create(event=event, user=self.student, status=RSVP.GOING)
        day = self.calendar_day()
        self.assertTrue(day["is_going"])
        self.assertEqual({item["event"].title: item["is_going"] for item in day["events"]},
                         {"Tailgate": True, "Open mic": False})

    def test_events_you_cannot_see_stay_off_the_calendar(self):
        club = Club.objects.create(name="Eagle Climbing", creator=self.host)
        self.make_event("Members meeting", club=club, visibility=Event.Visibility.MEMBERS)
        self.make_event("Seniors night", visibility=Event.Visibility.CLASS_YEARS, allowed_class_years="2027")
        self.make_event("Sophomore social", visibility=Event.Visibility.CLASS_YEARS, allowed_class_years="2028")
        self.assertEqual(self.titles(self.calendar_day()), ["Sophomore social"])

    def test_past_events_are_left_off(self):
        earlier = timezone.now() - timedelta(minutes=5)
        self.make_event("Already started", start_time=earlier)
        self.assertEqual(self.titles(self.calendar_day(earlier)), [])
