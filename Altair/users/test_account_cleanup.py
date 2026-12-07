"""Deleting an account or a club cleans up after itself, like the single-item actions do."""
from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from clubs.models import Club, ClubMembership
from events.models import RSVP, Event
from events.tests import make_student
from marketplace.models import Inquiry, Listing
from messaging.models import Conversation, ListingEvent, Message
from notifications.models import Notification


def make_event(host, title, days=3, **fields):
    return Event.objects.create(host=host, title=title, description="x", location="Gasson",
                                start_time=timezone.now() + timedelta(days=days), **fields)


class AccountDeletionCleanupTests(TestCase):
    def setUp(self):
        self.leaver = make_student("leaver")

    def delete_account(self):
        self.client.force_login(self.leaver)
        self.client.post(reverse("delete_account"), {"confirmation": "DELETE"})
        self.assertFalse(type(self.leaver).objects.filter(pk=self.leaver.pk).exists())

    def test_their_spot_goes_to_the_waitlist(self):
        host, waiting = make_student("host"), make_student("waiting")
        event = make_event(host, "Ski trip", capacity=1)
        event.add_rsvp(self.leaver)
        event.add_rsvp(waiting)
        self.delete_account()
        self.assertEqual(event.rsvps.get(user=waiting).status, RSVP.GOING)
        self.assertTrue(waiting.notifications.filter(kind=Notification.WAITLIST_SPOT).exists())

    def test_items_reserved_for_them_go_back_on_the_market(self):
        seller, other = make_student("seller"), make_student("other")
        listing = Listing.objects.create(seller=seller, title="Desk lamp", price=5, description="x")
        for buyer in (self.leaver, other):
            conversation = Conversation.get_or_create_for_users(buyer, seller, require_connection=False)
            Inquiry.objects.create(listing=listing, buyer=buyer, conversation=conversation)
        listing.reserve_for(self.leaver)

        self.delete_account()
        listing.refresh_from_db()
        self.assertEqual(listing.status, Listing.Status.ACTIVE)
        self.assertIsNone(listing.buyer)
        self.assertTrue(seller.notifications.filter(kind=Notification.RESERVATION_CANCELLED,
                                                    text__contains="Desk lamp").exists())
        # The other buyer still asking about it hears it's available again
        self.assertTrue(Message.objects.filter(conversation__participants=other, listing=listing,
                                               listing_event=ListingEvent.AVAILABLE).exists())

    def test_guests_hear_their_upcoming_personal_events_are_cancelled(self):
        guest = make_student("guest")
        upcoming = make_event(self.leaver, "Movie night")
        past = make_event(self.leaver, "Last week's dinner", days=-7)
        RSVP.objects.create(event=upcoming, user=guest)
        RSVP.objects.create(event=past, user=guest)
        self.delete_account()
        cancelled = guest.notifications.filter(kind=Notification.EVENT_CANCELLED)
        self.assertEqual([n.text.split(" on ")[0] for n in cancelled], ["Movie night"])
        self.assertFalse(Event.objects.filter(pk__in=[upcoming.pk, past.pk]).exists())

    def test_their_club_events_survive(self):
        club = Club.objects.create(name="Chess Club", creator=self.leaver)
        ClubMembership.objects.create(club=club, user=self.leaver, role="admin")
        ClubMembership.objects.create(club=club, user=make_student("other_admin"), role="admin")
        event = make_event(self.leaver, "Tournament", club=club)
        self.delete_account()
        event.refresh_from_db()
        self.assertIsNone(event.host)


class ClubDeletionCleanupTests(TestCase):
    def test_guests_hear_the_clubs_upcoming_events_are_cancelled(self):
        admin, guest = make_student("admin"), make_student("guest")
        club = Club.objects.create(name="Chess Club", creator=admin)
        ClubMembership.objects.create(club=club, user=admin, role="admin")
        upcoming = make_event(admin, "Tournament", club=club)
        past = make_event(admin, "Last month's meetup", days=-30, club=club)
        RSVP.objects.create(event=upcoming, user=guest)
        RSVP.objects.create(event=past, user=guest)

        self.client.force_login(admin)
        response = self.client.post(reverse("clubs:delete", args=[club.slug]), {"confirmation": "Chess Club"})
        self.assertRedirects(response, reverse("clubs:hub"))
        self.assertFalse(Club.objects.filter(pk=club.pk).exists())
        cancelled = guest.notifications.filter(kind=Notification.EVENT_CANCELLED)
        self.assertEqual([n.text.split(" on ")[0] for n in cancelled], ["Tournament"])
