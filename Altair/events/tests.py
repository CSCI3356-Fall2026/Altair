import tempfile
from datetime import timedelta
from io import BytesIO
from unittest import mock

from PIL import Image
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from messaging.models import Connection
from notifications.models import Notification
from users.forms import senior_class_year
from users.models import User

from .models import RSVP, Event


def make_student(username, class_year=2028):
    user = User.objects.create_user(username=username, email=f"{username}@bc.edu")
    user.profile.class_year = class_year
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


class HappeningNowTests(TestCase):
    def setUp(self):
        self.student = make_student("student")
        self.client.force_login(self.student)

    def event(self, title, starts_in):
        return Event.objects.create(host=self.student, title=title, description="x",
                                    location="Campus", start_time=timezone.now() + starts_in)

    def test_soon_and_recent_events_are_happening_now(self):
        soon = self.event("Study group", timedelta(minutes=30))
        started = self.event("Pickup soccer", timedelta(hours=-1))
        later = self.event("Career fair", timedelta(days=2))

        response = self.client.get(reverse("event_list"))

        self.assertEqual(set(response.context["happening_now"]), {soon, started})
        self.assertEqual(list(response.context["events"]), [later])

    def test_old_events_are_not_happening_now(self):
        self.event("Yesterday's party", timedelta(hours=-5))

        response = self.client.get(reverse("event_list"))

        self.assertEqual(list(response.context["happening_now"]), [])

    def test_happening_now_is_hidden_while_filtering(self):
        soon = self.event("Study group", timedelta(minutes=30))

        response = self.client.get(reverse("event_list"), {"q": "study"})

        self.assertEqual(list(response.context["happening_now"]), [])
        self.assertEqual(list(response.context["events"]), [soon])


class ClassYearVisibilityTests(TestCase):
    def setUp(self):
        self.seniors = senior_class_year()
        self.host = make_student("host", class_year=2027)
        self.junior = make_student("junior", class_year=2028)
        self.sophomore = make_student("sophomore", class_year=2029)
        self.event = Event.objects.create(
            host=self.host, title="Formal pregame", description="x", location="Gabelli",
            start_time=timezone.now() + timedelta(days=3), visibility="class_years",
            allowed_class_years="2027,2028",
        )

    def test_only_allowed_years_see_the_event_in_the_feed(self):
        self.assertTrue(Event.objects.visible_to(self.junior).filter(pk=self.event.pk).exists())
        self.assertFalse(Event.objects.visible_to(self.sophomore).filter(pk=self.event.pk).exists())

    def test_other_years_cannot_open_or_rsvp(self):
        self.client.force_login(self.sophomore)

        detail = self.client.get(reverse("event_detail", args=[self.event.pk]))
        rsvp = self.client.post(reverse("event_rsvp", args=[self.event.pk]))

        self.assertEqual(detail.status_code, 404)
        self.assertEqual(rsvp.status_code, 403)
        self.assertFalse(self.event.rsvps.exists())

    def test_host_always_sees_their_event(self):
        self.event.allowed_class_years = "2030"
        self.event.save()

        self.assertTrue(self.event.can_view(self.host))

    def test_create_event_for_certain_class_years(self):
        self.client.force_login(self.host)
        start = (timezone.localtime() + timedelta(days=3)).replace(hour=15, minute=0).strftime("%Y-%m-%dT%H:%M")

        self.client.post(reverse("event_create"), {
            "title": "Senior week planning", "category": "other", "start_time": start,
            "location": "Gasson", "description": "x", "visibility": "class_years",
            "allowed_class_years": [str(self.seniors), str(self.seniors + 1)],
        })

        event = Event.objects.get(title="Senior week planning")
        self.assertEqual(event.allowed_class_years, f"{self.seniors},{self.seniors + 1}")
        self.assertEqual(event.audience_label, f"Class of {self.seniors}, {self.seniors + 1}")

    def test_editing_keeps_a_class_year_that_has_since_graduated(self):
        graduated = self.seniors - 1
        event = Event.objects.create(
            host=self.host, title="Reunion", description="x", location="Gasson",
            start_time=timezone.now() + timedelta(days=3), visibility="class_years",
            allowed_class_years=str(graduated),
        )
        self.client.force_login(self.host)
        page = self.client.get(reverse("event_edit", args=[event.pk]))
        self.assertContains(page, f"Class of {graduated}")

        start = timezone.localtime(event.start_time).strftime("%Y-%m-%dT%H:%M")
        self.client.post(reverse("event_edit", args=[event.pk]), {
            "title": "Reunion (updated)", "category": "other", "start_time": start,
            "location": "Gasson", "description": "x", "visibility": "class_years",
            "allowed_class_years": [str(graduated)],
        })
        event.refresh_from_db()
        self.assertEqual(event.title, "Reunion (updated)")
        self.assertEqual(event.allowed_class_years, str(graduated))

    def test_new_events_offer_only_the_four_current_classes(self):
        from .forms import EventForm
        with mock.patch("events.forms.senior_class_year", return_value=2028):
            choices = [value for value, _ in EventForm().fields["allowed_class_years"].choices]
        self.assertEqual(choices, ["2028", "2029", "2030", "2031"])

    def test_class_years_option_needs_at_least_one_year(self):
        self.client.force_login(self.host)
        start = (timezone.localtime() + timedelta(days=3)).replace(hour=15, minute=0).strftime("%Y-%m-%dT%H:%M")

        self.client.post(reverse("event_create"), {
            "title": "No years", "category": "other", "start_time": start,
            "location": "Gasson", "description": "x", "visibility": "class_years",
        })

        self.assertFalse(Event.objects.filter(title="No years").exists())

    def test_waitlist_promotion_skips_students_who_lost_access(self):
        event = Event.objects.create(host=self.host, title="Tailgate", description="x", location="Lot A",
                                     start_time=timezone.now() + timedelta(days=2), capacity=1)
        senior = make_student("senior", class_year=2027)
        event.add_rsvp(self.junior)
        event.add_rsvp(self.sophomore)
        event.add_rsvp(senior)

        event.visibility = "class_years"
        event.allowed_class_years = "2027,2028"
        event.save()
        event.cancel_rsvp(self.junior)

        self.assertEqual(event.rsvps.get(user=senior).status, RSVP.GOING)
        self.assertEqual(event.rsvps.get(user=self.sophomore).status, RSVP.WAITLIST)


class SignupSlotTests(TestCase):
    def setUp(self):
        self.host = make_student("host")
        self.guest = make_student("guest")
        self.event = Event.objects.create(host=self.host, title="Tailgate", description="x", location="Lot A",
                                          start_time=timezone.now() + timedelta(days=2))

    def test_host_adds_and_removes_items(self):
        self.client.force_login(self.host)

        self.client.post(reverse("slot_add", args=[self.event.pk]), {"item": "Cooler"})
        slot = self.event.slots.get()
        self.client.post(reverse("slot_remove", args=[self.event.pk, slot.pk]))

        self.assertEqual(slot.item, "Cooler")
        self.assertFalse(self.event.slots.exists())

    def test_only_host_can_add_items(self):
        self.client.force_login(self.guest)

        response = self.client.post(reverse("slot_add", args=[self.event.pk]), {"item": "Cooler"})

        self.assertEqual(response.status_code, 403)
        self.assertFalse(self.event.slots.exists())

    def test_must_rsvp_before_claiming(self):
        slot = self.event.slots.create(item="Speaker")
        self.client.force_login(self.guest)

        self.client.post(reverse("slot_claim", args=[self.event.pk, slot.pk]))
        slot.refresh_from_db()
        self.assertIsNone(slot.claimed_by)

        self.event.add_rsvp(self.guest)
        self.client.post(reverse("slot_claim", args=[self.event.pk, slot.pk]))
        slot.refresh_from_db()
        self.assertEqual(slot.claimed_by, self.guest)

    def test_cannot_take_an_item_someone_else_claimed(self):
        other = make_student("other")
        slot = self.event.slots.create(item="Cooler", claimed_by=other)
        self.event.add_rsvp(self.guest)
        self.client.force_login(self.guest)

        self.client.post(reverse("slot_claim", args=[self.event.pk, slot.pk]))

        slot.refresh_from_db()
        self.assertEqual(slot.claimed_by, other)

    def test_unclaim_and_cancelling_rsvp_free_the_item(self):
        speaker = self.event.slots.create(item="Speaker", claimed_by=self.guest)
        cooler = self.event.slots.create(item="Cooler", claimed_by=self.guest)
        self.event.add_rsvp(self.guest)
        self.client.force_login(self.guest)

        self.client.post(reverse("slot_unclaim", args=[self.event.pk, speaker.pk]))
        self.event.cancel_rsvp(self.guest)

        speaker.refresh_from_db()
        cooler.refresh_from_db()
        self.assertIsNone(speaker.claimed_by)
        self.assertIsNone(cooler.claimed_by)

    def test_item_limit(self):
        self.client.force_login(self.host)
        for i in range(16):
            self.client.post(reverse("slot_add", args=[self.event.pk]), {"item": f"Item {i}"})

        self.assertEqual(self.event.slots.count(), 15)


class EventDraftTests(TestCase):
    def setUp(self):
        self.student = make_student("student")
        self.client.force_login(self.student)

    def test_create_form_saves_drafts(self):
        response = self.client.get(reverse("event_create"))

        self.assertContains(response, 'data-draft-key="event-new"')
        self.assertContains(response, "users/form_drafts.")  # hashed outside debug

    def test_draft_is_cleared_after_posting(self):
        start = (timezone.localtime() + timedelta(days=3)).replace(hour=15, minute=0).strftime("%Y-%m-%dT%H:%M")
        response = self.client.post(reverse("event_create"), {
            "title": "Study break", "category": "academic", "start_time": start,
            "location": "Bapst", "description": "x",
        }, follow=True)

        self.assertContains(response, 'data-clear-draft="event-new"')

        # Only the first page after posting clears it
        detail = self.client.get(response.request["PATH_INFO"])
        self.assertNotContains(detail, "data-clear-draft")


class ConnectionsGoingTests(TestCase):
    def setUp(self):
        self.me = make_student("me")
        self.friend = make_student("friend")
        self.stranger = make_student("stranger")
        Connection.objects.create(requester=self.me, receiver=self.friend, status="ACCEPTED")
        self.event = Event.objects.create(host=self.stranger, title="Tailgate", description="x",
                                          location="Lot A", start_time=timezone.now() + timedelta(days=2))
        self.client.force_login(self.me)

    def test_event_page_counts_connections_and_lists_them_first(self):
        self.event.add_rsvp(self.stranger)
        self.event.add_rsvp(self.friend)

        response = self.client.get(reverse("event_detail", args=[self.event.pk]))

        self.assertEqual(response.context["friends_going"], [self.friend])
        self.assertEqual([rsvp.user for rsvp in response.context["going"]], [self.friend, self.stranger])
        self.assertContains(response, "1 of your connections is going")

    def test_pending_request_does_not_count(self):
        pending = make_student("pending")
        Connection.objects.create(requester=self.me, receiver=pending, status="PENDING")
        self.event.add_rsvp(pending)

        response = self.client.get(reverse("event_detail", args=[self.event.pk]))

        self.assertEqual(response.context["friends_going"], [])
        self.assertNotContains(response, "of your connection")

    def test_waitlisted_connection_is_not_going(self):
        self.event.capacity = 1
        self.event.save()
        self.event.add_rsvp(self.stranger)
        self.event.add_rsvp(self.friend)

        response = self.client.get(reverse("event_detail", args=[self.event.pk]))

        self.assertEqual(response.context["friends_going"], [])

    def test_connection_works_in_either_direction(self):
        other = make_student("other")
        Connection.objects.create(requester=other, receiver=self.me, status="ACCEPTED")
        self.event.add_rsvp(other)

        response = self.client.get(reverse("event_detail", args=[self.event.pk]))

        self.assertEqual(response.context["friends_going"], [other])

    def test_feed_cards_show_connections_going(self):
        self.event.add_rsvp(self.friend)
        self.event.add_rsvp(self.stranger)

        response = self.client.get(reverse("event_list"))

        card = next(event for event in response.context["events"] if event.pk == self.event.pk)
        self.assertEqual(card.friends_going, [self.friend])
        self.assertContains(response, "1 connection going")


def png_upload(name="pic.png", size=(40, 30)):
    buffer = BytesIO()
    Image.new("RGB", size, "maroon").save(buffer, format="PNG")
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/png")


class EventImageTests(TestCase):
    def setUp(self):
        media = tempfile.TemporaryDirectory()
        self.addCleanup(media.cleanup)
        settings_override = override_settings(MEDIA_ROOT=media.name)
        settings_override.enable()
        self.addCleanup(settings_override.disable)

        self.student = make_student("student")
        self.client.force_login(self.student)
        self.start = (timezone.localtime() + timedelta(days=3)).replace(hour=15, minute=0).strftime("%Y-%m-%dT%H:%M")

    def post(self, **extra):
        data = {"title": "Picnic", "category": "other", "start_time": self.start,
                "location": "Middle Campus", "description": "x", **extra}
        return self.client.post(reverse("event_create"), data)

    def test_picture_is_saved_and_shown(self):
        self.post(image=png_upload())

        event = Event.objects.get(title="Picnic")
        self.assertTrue(event.image.name.startswith("event_images/"))
        page = self.client.get(reverse("event_detail", args=[event.pk]))
        self.assertContains(page, event.image.url)

    def test_editor_recrops_saved_original_and_removes_image(self):
        self.post(image=png_upload(size=(600, 400)))
        event = Event.objects.get(title="Picnic")
        edit = reverse("event_edit", args=[event.pk])
        self.assertContains(self.client.get(edit), 'data-image-field="image"')
        original = event.image_original.name
        data = {"title": event.title, "category": "other", "start_time": self.start,
                "location": event.location, "description": "x",
                "image_crop": '{"x":0.5,"y":0,"width":0.5,"height":0.4}'}
        response = self.client.post(edit, data, HTTP_X_IMAGE_EDITOR="1")
        self.assertEqual(response.json()["redirect"], event.get_absolute_url())
        event.refresh_from_db()
        self.assertEqual((event.image.width, event.image.height), (300, 160))
        self.assertEqual(event.image_original.name, original)
        self.assertEqual(event.image_crop["x"], 0.5)
        del data["image_crop"]
        self.client.post(edit, {**data, "image-clear": "on"}, HTTP_X_IMAGE_EDITOR="1")
        event.refresh_from_db()
        self.assertFalse(event.image or event.image_original or event.image_crop)

    def test_picture_is_optional(self):
        self.post()

        self.assertFalse(Event.objects.get(title="Picnic").image)

    def test_non_image_is_rejected(self):
        response = self.post(image=SimpleUploadedFile("notes.png", b"not really a picture", content_type="image/png"))

        self.assertFalse(Event.objects.exists())
        self.assertIn("image", response.context["form"].errors)

    def test_picture_over_10_mb_is_rejected(self):
        with mock.patch("events.forms.MAX_IMAGE_BYTES", 10):
            response = self.post(image=png_upload())

        self.assertFalse(Event.objects.exists())
        self.assertIn("under 10 MB", str(response.context["form"].errors["image"]))

    def test_gif_is_rejected(self):
        buffer = BytesIO()
        Image.new("RGB", (10, 10)).save(buffer, format="GIF")
        response = self.post(image=SimpleUploadedFile("a.gif", buffer.getvalue(), content_type="image/gif"))

        self.assertFalse(Event.objects.exists())
        self.assertIn("JPG, PNG, or WebP", str(response.context["form"].errors["image"]))


class CapacityChangeTests(TestCase):
    """Raising or removing capacity moves people off the waitlist, oldest first."""

    def setUp(self):
        self.host = make_student("host")
        self.event = Event.objects.create(host=self.host, title="Ski trip", description="x", location="Lot A",
                                          start_time=timezone.now() + timedelta(days=3), capacity=1)
        self.a, self.b, self.c = make_student("a"), make_student("b"), make_student("c")
        for student in (self.a, self.b, self.c):
            self.event.add_rsvp(student)
        self.client.force_login(self.host)

    def edit(self, capacity, start_time=None):
        start = timezone.localtime(start_time or self.event.start_time).strftime("%Y-%m-%dT%H:%M")
        return self.client.post(reverse("event_edit", args=[self.event.pk]), {
            "title": "Ski trip", "category": "other", "location": "Lot A", "description": "x",
            "start_time": start, "capacity": capacity, "visibility": "public"})

    def status(self, student):
        return self.event.rsvps.get(user=student).status

    def test_raising_capacity_promotes_in_order_and_notifies(self):
        self.assertRedirects(self.edit(2), reverse("event_detail", args=[self.event.pk]))
        self.assertEqual(self.status(self.b), RSVP.GOING)
        self.assertEqual(self.status(self.c), RSVP.WAITLIST)
        self.assertTrue(self.b.notifications.filter(kind=Notification.WAITLIST_SPOT).exists())
        self.assertFalse(self.c.notifications.filter(kind=Notification.WAITLIST_SPOT).exists())

    def test_removing_capacity_promotes_everyone(self):
        self.edit("")
        self.assertFalse(self.event.waitlist().exists())

    def test_lowering_capacity_leaves_people_going(self):
        self.edit(5)
        self.edit(1)
        self.assertEqual(self.event.going().count(), 3)
        # Someone cancelling doesn't promote anyone while it's still over capacity
        d = make_student("d")
        self.event.add_rsvp(d)
        self.event.cancel_rsvp(self.a)
        self.assertEqual(self.status(d), RSVP.WAITLIST)


class StartedEventTests(TestCase):
    """Once an event starts, its guest list is final, but the host can still fix its details."""

    def setUp(self):
        self.host = make_student("host")
        self.student = make_student("student")
        self.event = Event.objects.create(host=self.host, title="Open mic", description="x", location="Gasson",
                                          start_time=timezone.now() - timedelta(hours=1))

    def test_cannot_rsvp_after_it_starts(self):
        self.client.force_login(self.student)
        page = self.client.get(reverse("event_detail", args=[self.event.pk]))
        self.assertNotContains(page, reverse("event_rsvp", args=[self.event.pk]))
        self.assertContains(page, "This event has already started, so RSVPs are closed.")
        self.client.post(reverse("event_rsvp", args=[self.event.pk]))
        self.assertFalse(self.event.rsvps.exists())
        self.assertFalse(self.host.notifications.exists())

    def test_cannot_cancel_after_it_starts(self):
        RSVP.objects.create(event=self.event, user=self.student, status=RSVP.GOING)
        self.client.force_login(self.student)
        page = self.client.get(reverse("event_detail", args=[self.event.pk]))
        self.assertContains(page, "You're going. This event has already started")
        self.client.post(reverse("event_cancel_rsvp", args=[self.event.pk]))
        self.assertTrue(self.event.rsvps.filter(user=self.student).exists())

    def test_host_can_edit_details_without_touching_the_time(self):
        self.client.force_login(self.host)
        start = timezone.localtime(self.event.start_time)
        response = self.client.post(reverse("event_edit", args=[self.event.pk]), {
            "title": "Open mic", "category": "other", "location": "Gasson 100", "description": "x",
            "start_time": start.strftime("%Y-%m-%dT%H:%M"), "visibility": "public"})
        self.assertRedirects(response, reverse("event_detail", args=[self.event.pk]))
        self.event.refresh_from_db()
        self.assertEqual(self.event.location, "Gasson 100")
        # The seconds the form can't show are kept, not rounded off
        self.assertEqual(self.event.start_time, start)

    def test_host_still_cannot_move_it_into_the_past(self):
        self.client.force_login(self.host)
        earlier = timezone.localtime(self.event.start_time) - timedelta(hours=2)
        response = self.client.post(reverse("event_edit", args=[self.event.pk]), {
            "title": "Open mic", "category": "other", "location": "Gasson", "description": "x",
            "start_time": earlier.strftime("%Y-%m-%dT%H:%M"), "visibility": "public"})
        self.assertContains(response, "The event can&#x27;t start in the past.")
