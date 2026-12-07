import shutil
import tempfile
from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from messaging.models import Connection, Conversation, Message
from messaging.permissions import can_message
from users.models import User

from messaging.safety import LINK_WARNING, PAYMENT_WARNING

from .models import REPORTS_TO_HIDE, Inquiry, Listing, Report, SellerRating, seller_rating_summary
from .recommendations import recommended_listings
from .views import MAX_NEW_INQUIRIES_PER_DAY, MAX_REPORTS_PER_DAY

MEDIA = tempfile.mkdtemp()


def make_student(username, class_year=2028):
    user = User.objects.create_user(username=username, email=f"{username}@bc.edu", first_name=username.title())
    user.profile.class_year = class_year
    user.profile.major_1 = "Computer Science"
    user.profile.save()
    return user


def connect(a, b):
    Connection.objects.create(requester=a, receiver=b, status="ACCEPTED")


def tiny_png(size=(4, 4)):
    buffer = BytesIO()
    Image.new("RGB", size, "red").save(buffer, "PNG")
    return SimpleUploadedFile("item.png", buffer.getvalue(), content_type="image/png")


@override_settings(MEDIA_ROOT=MEDIA)
class ListingPageTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    def setUp(self):
        self.seller = make_student("seller")
        self.buyer = make_student("buyer")
        self.listing = Listing.objects.create(
            seller=self.seller, title="TI-84 Plus", price=50, description="Barely used.",
            condition="like_new", tags="Electronics,Calculators,STEM",
        )

    def test_marketplace_requires_login(self):
        response = self.client.get(reverse("marketplace:list"))
        self.assertEqual(response.status_code, 302)

    def test_incomplete_profile_is_sent_to_profile_page(self):
        self.client.force_login(User.objects.create_user(username="new", email="new@bc.edu"))
        response = self.client.get(reverse("marketplace:list"))
        self.assertRedirects(response, reverse("profile_edit"))

    def test_post_listing_with_photo_and_tags(self):
        self.client.force_login(self.seller)
        response = self.client.post(reverse("marketplace:create"), {
            "title": "Desk lamp", "category": "lighting", "price": "10", "condition": "good",
            "description": "Works great.", "tags": " Dorm ,  lighting, dorm,", "photo": tiny_png(),
        })
        listing = Listing.objects.get(title="Desk lamp")
        self.assertRedirects(response, reverse("marketplace:detail", args=[listing.pk]))
        self.assertEqual(listing.seller, self.seller)
        self.assertEqual(listing.tag_list, ["Dorm", "lighting"])
        self.assertEqual(listing.category, "lighting")
        self.assertTrue(listing.photo.name.startswith("listing_photos/"))

    def test_editor_applies_listing_crop_and_rejects_wrong_ratio(self):
        self.client.force_login(self.seller)
        url = reverse("marketplace:edit", args=[self.listing.pk])
        self.assertContains(self.client.get(url), 'data-image-field="photo"')
        data = {"title": "Desk lamp", "category": "lighting", "price": "10",
                "condition": "good", "description": "x",
                "photo_crop": '{"x":0.25,"y":0.25,"width":0.5,"height":0.375}'}
        response = self.client.post(url, {**data, "photo": tiny_png((400, 400))},
                                    HTTP_X_IMAGE_EDITOR="1")
        self.assertEqual(response.json()["redirect"], reverse("marketplace:detail", args=[self.listing.pk]))
        self.listing.refresh_from_db()
        self.assertEqual((self.listing.photo.width, self.listing.photo.height), (200, 150))
        self.assertEqual(self.listing.photo_original.width, 400)
        data["photo_crop"] = '{"x":0,"y":0,"width":1,"height":1}'
        response = self.client.post(url, data, HTTP_X_IMAGE_EDITOR="1")
        self.assertEqual(response.status_code, 422)
        self.assertIn("photo", response.json()["errors"])

    def test_too_many_tags_is_rejected(self):
        self.client.force_login(self.seller)
        response = self.client.post(reverse("marketplace:create"), {
            "title": "Lamp", "price": "10", "condition": "good", "description": "x", "tags": "a,b,c,d,e,f",
        })
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Listing.objects.filter(title="Lamp").exists())

    def test_search_and_whole_tag_filter(self):
        Listing.objects.create(seller=self.seller, title="Party lights", price=5, description="x", tags="Party")
        self.client.force_login(self.buyer)

        response = self.client.get(reverse("marketplace:list"), {"q": "ti-84"})
        self.assertEqual([l.title for l in response.context["listings"]], ["TI-84 Plus"])

        Listing.objects.create(seller=self.seller, title="Easel", price=5, description="x", tags="Art")
        response = self.client.get(reverse("marketplace:list"), {"tag": "art"})
        self.assertEqual([l.title for l in response.context["listings"]], ["Easel"])

    def test_sold_listings_are_hidden_from_browse(self):
        self.listing.status = Listing.Status.SOLD
        self.listing.save()
        self.client.force_login(self.buyer)
        response = self.client.get(reverse("marketplace:list"))
        self.assertNotContains(response, "TI-84 Plus")

    def test_only_seller_can_edit_or_delete(self):
        self.client.force_login(self.buyer)
        self.assertEqual(self.client.get(reverse("marketplace:edit", args=[self.listing.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse("marketplace:delete", args=[self.listing.pk])).status_code, 403)

        self.client.force_login(self.seller)
        self.client.post(reverse("marketplace:delete", args=[self.listing.pk]))
        self.assertFalse(Listing.objects.filter(pk=self.listing.pk).exists())



class ExchangeTests(TestCase):
    def setUp(self):
        self.seller = make_student("seller")
        self.buyer = make_student("buyer")
        self.listing = Listing.objects.create(seller=self.seller, title="Shin guards", price=5, description="x")

    def post(self, user, action, data=None):
        self.client.force_login(user)
        return self.client.post(reverse(f"marketplace:{action}", args=[self.listing.pk]), data or {})

    def ask(self, user=None):
        return self.post(user or self.buyer, "message")

    def test_seller_can_only_reserve_for_someone_who_asked(self):
        # Being connected isn't enough; the buyer has to have asked about this item
        connect(self.seller, self.buyer)
        self.post(self.seller, "reserve", {"buyer": self.buyer.pk})
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, Listing.Status.ACTIVE)

        self.ask()
        self.post(self.seller, "reserve", {"buyer": self.buyer.pk})
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, Listing.Status.RESERVED)
        self.assertEqual(self.listing.buyer, self.buyer)

    def test_cannot_reserve_for_a_closed_inquiry(self):
        self.ask()
        inquiry = self.listing.inquiries.get()
        inquiry.is_closed = True
        inquiry.save()
        self.post(self.seller, "reserve", {"buyer": self.buyer.pk})
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, Listing.Status.ACTIVE)

    def test_reserve_dropdown_lists_only_people_who_asked(self):
        friend = make_student("friend")
        connect(self.seller, friend)
        self.ask()
        self.client.force_login(self.seller)
        response = self.client.get(reverse("marketplace:detail", args=[self.listing.pk]))
        self.assertEqual(list(response.context["buyer_choices"]), [self.buyer])

    def test_both_sides_confirm_then_buyer_rates_once(self):
        self.ask()
        self.post(self.seller, "reserve", {"buyer": self.buyer.pk})

        self.post(self.buyer, "confirm")
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, Listing.Status.RESERVED)

        # Buyer can't rate before the exchange is complete
        self.assertEqual(self.post(self.buyer, "rate", {"stars": 5}).status_code, 403)

        self.post(self.seller, "confirm")
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, Listing.Status.SOLD)
        self.assertIsNotNone(self.listing.sold_at)

        self.post(self.buyer, "rate", {"stars": 4, "note": "Accurate listing"})
        self.post(self.buyer, "rate", {"stars": 1})
        self.assertEqual(SellerRating.objects.count(), 1)
        self.assertEqual(seller_rating_summary(self.seller), (4.0, 1))

    def test_seller_cannot_rate_and_strangers_cannot_confirm(self):
        self.ask()
        self.post(self.seller, "reserve", {"buyer": self.buyer.pk})
        stranger = make_student("stranger")
        self.assertEqual(self.post(stranger, "confirm").status_code, 403)

        self.post(self.buyer, "confirm")
        self.post(self.seller, "confirm")
        self.assertEqual(self.post(self.seller, "rate", {"stars": 5}).status_code, 403)

    def test_release_puts_item_back_on_market(self):
        self.ask()
        self.post(self.seller, "reserve", {"buyer": self.buyer.pk})
        self.post(self.buyer, "confirm")
        self.post(self.seller, "release")
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, Listing.Status.ACTIVE)
        self.assertIsNone(self.listing.buyer)
        self.assertFalse(self.listing.buyer_confirmed)

    def test_pages_render_through_each_stage(self):
        self.ask()
        detail = reverse("marketplace:detail", args=[self.listing.pk])
        for user in (self.seller, self.buyer):
            self.client.force_login(user)
            self.assertEqual(self.client.get(detail).status_code, 200)

        self.post(self.seller, "reserve", {"buyer": self.buyer.pk})
        self.client.force_login(self.buyer)
        self.assertContains(self.client.get(detail), "I got the item")
        self.assertContains(self.client.get(reverse("marketplace:mine")), "Shin guards")

        self.post(self.buyer, "confirm")
        self.post(self.seller, "confirm")
        self.client.force_login(self.buyer)
        self.assertContains(self.client.get(detail), "Rate Seller as a seller")


class MarketplaceMessagingTests(TestCase):
    """Buyers can DM a seller they aren't connected to, but only through a listing and only while it's for sale."""

    def setUp(self):
        self.seller = make_student("seller")
        self.buyer = make_student("buyer")
        self.listing = Listing.objects.create(seller=self.seller, title="TI-84 Plus", price=50, description="x")

    def ask(self, user=None, listing=None):
        self.client.force_login(user or self.buyer)
        return self.client.post(reverse("marketplace:message", args=[(listing or self.listing).pk]))

    def thread(self):
        return Conversation.objects.filter(participants=self.buyer).filter(participants=self.seller).get()

    def test_buyer_can_message_unconnected_seller(self):
        response = self.ask()
        conversation = self.thread()
        self.assertRedirects(response, reverse("conversation_detail", args=[conversation.pk]))
        self.assertTrue(can_message(self.buyer, self.seller))
        self.assertTrue(can_message(self.seller, self.buyer))

        card = conversation.messages.get()
        self.assertEqual(card.listing, self.listing)
        self.assertEqual(card.sender, self.buyer)

        # Seller can open the thread and reply; it shows in both inboxes
        self.client.force_login(self.seller)
        detail = reverse("conversation_detail", args=[conversation.pk])
        self.assertContains(self.client.get(detail), "Asking about")
        self.client.post(detail, {"content": "Still available!"})
        self.assertEqual(conversation.messages.count(), 2)
        self.assertContains(self.client.get(reverse("inbox")), "About: TI-84 Plus")

    def test_asking_again_reuses_the_thread_and_card(self):
        self.ask()
        self.ask()
        self.assertEqual(Inquiry.objects.count(), 1)
        self.assertEqual(Message.objects.count(), 1)

    def test_second_listing_from_same_seller_adds_a_card_to_the_same_thread(self):
        other = Listing.objects.create(seller=self.seller, title="Desk lamp", price=10, description="x")
        self.ask()
        self.ask(listing=other)
        conversation = self.thread()
        self.assertEqual(Conversation.objects.count(), 1)
        self.assertEqual([m.listing for m in conversation.messages.all()], [self.listing, other])

    def test_seller_cannot_start_a_chat_with_a_non_connection(self):
        self.assertFalse(can_message(self.seller, self.buyer))
        response = self.ask(user=self.seller)
        self.assertRedirects(response, reverse("marketplace:detail", args=[self.listing.pk]))
        self.assertFalse(Inquiry.objects.exists())
        self.client.force_login(self.seller)
        self.assertEqual(self.client.get(reverse("message_connection", args=[self.buyer.pk])).status_code, 403)

    def test_chat_stays_open_while_reserved_and_locks_once_sold(self):
        self.ask()
        conversation = self.thread()
        self.listing.reserve_for(self.buyer)
        self.assertTrue(can_message(self.buyer, self.seller))

        self.listing.confirm(self.buyer)
        self.listing.confirm(self.seller)
        self.assertFalse(can_message(self.buyer, self.seller))

        self.client.force_login(self.buyer)
        self.assertRedirects(self.client.get(reverse("conversation_detail", args=[conversation.pk])), reverse("inbox"))
        self.assertEqual(self.client.get(reverse("conversation_poll", args=[conversation.pk])).status_code, 403)
        self.assertNotContains(self.client.get(reverse("inbox")), "TI-84 Plus")

    def test_deleting_the_listing_locks_the_chat_but_keeps_history(self):
        self.ask()
        conversation = self.thread()
        self.listing.delete()
        self.assertFalse(can_message(self.buyer, self.seller))
        self.assertEqual(conversation.messages.count(), 1)

    def test_connected_students_keep_chatting_after_the_sale(self):
        connect(self.buyer, self.seller)
        self.ask()
        self.listing.reserve_for(self.buyer)
        self.listing.confirm(self.buyer)
        self.listing.confirm(self.seller)
        self.assertTrue(can_message(self.buyer, self.seller))

    def test_seller_can_close_an_inquiry(self):
        self.ask()
        inquiry = Inquiry.objects.get()
        close_url = reverse("marketplace:close_inquiry", args=[inquiry.pk])

        self.client.force_login(self.buyer)
        self.assertEqual(self.client.post(close_url).status_code, 403)

        self.client.force_login(self.seller)
        self.client.post(close_url)
        self.assertFalse(can_message(self.buyer, self.seller))

        # Buyer can't reopen it by asking again
        self.ask()
        self.assertEqual(Message.objects.count(), 1)
        self.assertContains(self.client.get(reverse("marketplace:detail", args=[self.listing.pk])),
                            "The seller closed this inquiry")

    def test_new_inquiries_are_rate_limited(self):
        for n in range(MAX_NEW_INQUIRIES_PER_DAY):
            seller = make_student(f"seller{n}")
            self.ask(listing=Listing.objects.create(seller=seller, title=f"Item {n}", price=1, description="x"))
        self.ask()
        self.assertEqual(Inquiry.objects.filter(buyer=self.buyer).count(), MAX_NEW_INQUIRIES_PER_DAY)

    def test_cannot_start_an_inquiry_on_a_reserved_item(self):
        other = make_student("other")
        self.listing.reserve_for(other)
        self.ask()
        self.assertFalse(Inquiry.objects.exists())

    def test_seller_can_reserve_for_someone_who_asked(self):
        self.ask()
        self.client.force_login(self.seller)
        detail = self.client.get(reverse("marketplace:detail", args=[self.listing.pk]))
        self.assertContains(detail, "Asked about this item")
        self.assertContains(detail, f'<option value="{self.buyer.pk}">')
        self.client.post(reverse("marketplace:reserve", args=[self.listing.pk]), {"buyer": self.buyer.pk})
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.buyer, self.buyer)

    def test_unread_inquiry_counts_toward_sellers_badge(self):
        self.ask()
        self.client.force_login(self.seller)
        response = self.client.get(reverse("marketplace:list"))
        self.assertEqual(response.context["messaging_badge"], 1)

    def test_poll_includes_listing_card(self):
        self.ask()
        self.client.force_login(self.seller)
        data = self.client.get(reverse("conversation_poll", args=[self.thread().pk])).json()
        self.assertEqual(data["messages"][0]["listing"]["title"], "TI-84 Plus")

    def reserve(self, buyer=None):
        self.client.force_login(self.seller)
        self.client.post(reverse("marketplace:reserve", args=[self.listing.pk]), {"buyer": (buyer or self.buyer).pk})

    def test_reserving_posts_a_reserved_card_in_the_chat(self):
        self.ask()
        self.reserve()
        card = self.thread().messages.last()
        self.assertEqual((card.listing_event, card.sender, card.is_read), ("reserved", self.seller, False))

        # Each side sees it from their own point of view
        self.client.force_login(self.buyer)
        self.assertContains(self.client.get(reverse("conversation_detail", args=[self.thread().pk])), "Reserved for you")
        self.client.force_login(self.seller)
        data = self.client.get(reverse("conversation_poll", args=[self.thread().pk])).json()
        self.assertEqual(data["messages"][-1]["listing"]["kicker"], "Reserved for Buyer")

    def test_cancelling_a_reservation_posts_a_card(self):
        self.ask()
        self.reserve()
        self.client.post(reverse("marketplace:release", args=[self.listing.pk]))
        events = list(self.thread().messages.values_list("listing_event", flat=True))
        self.assertEqual(events, ["inquiry", "reserved", "released"])

    def test_cannot_reserve_for_a_connection_who_never_asked(self):
        connect(self.seller, self.buyer)
        self.reserve()
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, Listing.Status.ACTIVE)
        self.assertFalse(Message.objects.exists())

    def test_other_buyers_hear_when_item_is_reserved_and_available_again(self):
        other = make_student("other")
        closed = make_student("closed")
        self.ask()
        self.ask(user=other)
        self.ask(user=closed)
        Inquiry.objects.filter(buyer=closed).update(is_closed=True)

        def events_for(user):
            thread = Conversation.objects.filter(participants=user).filter(participants=self.seller).get()
            return list(thread.messages.values_list("listing_event", flat=True))

        self.reserve()
        self.assertEqual(events_for(other), ["inquiry", "reserved_other"])
        self.assertEqual(events_for(self.buyer), ["inquiry", "reserved"])
        self.assertEqual(events_for(closed), ["inquiry"])  # closed inquiries get nothing

        self.client.force_login(other)
        thread = Conversation.objects.filter(participants=other).filter(participants=self.seller).get()
        self.assertContains(self.client.get(reverse("conversation_detail", args=[thread.pk])), "Reserved for someone else")

        self.client.force_login(self.seller)
        self.client.post(reverse("marketplace:release", args=[self.listing.pk]))
        self.assertEqual(events_for(other), ["inquiry", "reserved_other", "available"])
        self.assertEqual(events_for(self.buyer), ["inquiry", "reserved", "released"])


class CategoryTests(TestCase):
    def test_every_mapped_interest_exists(self):
        import json
        from pathlib import Path
        from .categories import CATEGORY_INTERESTS, CATEGORY_LABELS

        fixture = Path(__file__).resolve().parent.parent / "users" / "fixtures" / "interest_tags.json"
        names = {row["fields"]["name"] for row in json.loads(fixture.read_text())}
        for category, interests in CATEGORY_INTERESTS.items():
            self.assertIn(category, CATEGORY_LABELS)
            self.assertEqual(set(interests) - names, set(), category)

    def test_category_is_required_when_posting(self):
        self.client.force_login(make_student("seller"))
        response = self.client.post(reverse("marketplace:create"), {
            "title": "Lamp", "price": "10", "condition": "good", "description": "x",
        })
        self.assertEqual(response.status_code, 200)
        self.assertIn("category", response.context["form"].errors)

    def test_browse_by_category(self):
        seller = make_student("seller")
        Listing.objects.create(seller=seller, title="TI-84", price=50, description="x", category="calculators")
        Listing.objects.create(seller=seller, title="Futon", price=40, description="x", category="furniture")
        self.client.force_login(make_student("buyer"))
        response = self.client.get(reverse("marketplace:list"), {"category": "calculators"})
        self.assertEqual([l.title for l in response.context["listings"]], ["TI-84"])
        # Unknown categories are ignored rather than emptying the page
        response = self.client.get(reverse("marketplace:list"), {"category": "nope"})
        self.assertEqual(len(response.context["listings"]), 2)


class RecommendationTests(TestCase):
    def setUp(self):
        from users.models import InterestTag

        self.student = make_student("student")
        self.seller = make_student("seller")
        self.student.profile.interests.add(InterestTag.objects.create(name="Skiing"))

    def listing(self, title, category="other", seller=None, **kwargs):
        return Listing.objects.create(seller=seller or self.seller, title=title, price=10, description="x",
                                      category=category, **kwargs)

    def picks(self):
        from .recommendations import recommended_listings
        return [l.title for l in recommended_listings(self.student)]

    def test_ranks_interests_then_asked_categories_then_connections_then_newest(self):
        friend = make_student("friend")
        connect(self.student, friend)
        asked = self.listing("Old calculator", "calculators")
        conversation = Conversation.objects.create()
        Inquiry.objects.create(listing=asked, buyer=self.student, conversation=conversation)

        self.listing("Futon")
        self.listing("Friend's mug", seller=friend)
        self.listing("Skis", "winter_sports")
        self.listing("TI-84", "calculators")
        self.listing("Newest thing")

        self.assertEqual(self.picks(), ["Skis", "TI-84", "Friend's mug", "Newest thing"])

    def test_excludes_own_unavailable_asked_and_closed_sellers(self):
        rude = make_student("rude")
        self.listing("Mine", seller=self.student)
        self.listing("Reserved", status=Listing.Status.RESERVED)
        self.listing("Sold", status=Listing.Status.SOLD)
        asked = self.listing("Already asked")
        Inquiry.objects.create(listing=asked, buyer=self.student, conversation=Conversation.objects.create())
        closed = self.listing("Closed on me", seller=rude)
        Inquiry.objects.create(listing=closed, buyer=self.student, conversation=Conversation.objects.create(),
                               is_closed=True)
        self.listing("Other from rude seller", seller=rude)
        self.listing("Fine")

        self.assertEqual(self.picks(), ["Fine"])

    def test_home_page_shows_items(self):
        self.listing("Skis", "winter_sports")
        self.client.force_login(self.student)
        response = self.client.get(reverse("home"))
        self.assertContains(response, "Items You Might Like")
        self.assertContains(response, "Skis")


class ReportTests(TestCase):
    def setUp(self):
        self.seller = make_student("seller")
        self.buyer = make_student("buyer")
        self.listing = Listing.objects.create(seller=self.seller, title="MacBook Pro", price=80,
                                              description="Like new, pay first.")

    def report(self, user, reason="scam", details=""):
        self.client.force_login(user)
        return self.client.post(reverse("marketplace:report_listing", args=[self.listing.pk]),
                                {"reason": reason, "details": details})

    def test_report_form_renders(self):
        self.client.force_login(self.buyer)
        response = self.client.get(reverse("marketplace:report_listing", args=[self.listing.pk]))
        self.assertContains(response, "Report “MacBook Pro”")
        self.assertContains(response, "Fake, counterfeit or not as described")

    def test_reporting_a_listing_saves_the_report(self):
        response = self.report(self.buyer, details="Asked for Zelle up front")
        self.assertRedirects(response, reverse("marketplace:detail", args=[self.listing.pk]))
        report = Report.objects.get()
        self.assertEqual((report.reporter, report.reported_user, report.listing), (self.buyer, self.seller, self.listing))
        self.assertEqual(report.listing_title, "MacBook Pro")
        self.assertEqual(report.status, Report.Status.OPEN)

    def test_reason_is_required(self):
        self.client.force_login(self.buyer)
        response = self.client.post(reverse("marketplace:report_listing", args=[self.listing.pk]), {"reason": ""})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Report.objects.exists())

    def test_cannot_report_own_listing(self):
        self.report(self.seller)
        self.assertFalse(Report.objects.exists())

    def test_one_report_per_student_per_listing(self):
        self.report(self.buyer)
        self.report(self.buyer)
        self.assertEqual(Report.objects.count(), 1)

    def test_detail_page_shows_report_link_until_reported(self):
        self.client.force_login(self.buyer)
        url = reverse("marketplace:detail", args=[self.listing.pk])
        self.assertContains(self.client.get(url), "Report this listing")
        self.report(self.buyer)
        self.assertContains(self.client.get(url), "You reported this listing.")

    def test_enough_reports_hide_the_listing(self):
        for i in range(REPORTS_TO_HIDE - 1):
            self.report(make_student(f"reporter{i}"))
        self.listing.refresh_from_db()
        self.assertFalse(self.listing.hidden_for_review)

        self.report(make_student("last_straw"))
        self.listing.refresh_from_db()
        self.assertTrue(self.listing.hidden_for_review)

    def test_hidden_listing_is_off_the_marketplace(self):
        Listing.objects.filter(pk=self.listing.pk).update(hidden_for_review=True)
        self.client.force_login(self.buyer)
        self.assertNotContains(self.client.get(reverse("marketplace:list")), "MacBook Pro")
        self.assertEqual(self.client.get(reverse("marketplace:detail", args=[self.listing.pk])).status_code, 404)
        self.client.post(reverse("marketplace:message", args=[self.listing.pk]))
        self.assertFalse(Inquiry.objects.exists())
        self.assertEqual(recommended_listings(self.buyer), [])

    def test_seller_sees_hidden_listing_with_banner(self):
        Listing.objects.filter(pk=self.listing.pk).update(hidden_for_review=True)
        self.client.force_login(self.seller)
        response = self.client.get(reverse("marketplace:detail", args=[self.listing.pk]))
        self.assertContains(response, "hidden from the Marketplace while a moderator reviews")
        self.assertContains(self.client.get(reverse("marketplace:mine")), "Under review")

    def test_dismissed_reports_do_not_count_toward_hiding(self):
        reporters = [make_student(f"reporter{i}") for i in range(REPORTS_TO_HIDE)]
        for reporter in reporters[:-1]:
            self.report(reporter)
        Report.objects.update(status=Report.Status.DISMISSED)
        self.report(reporters[-1])
        self.listing.refresh_from_db()
        self.assertFalse(self.listing.hidden_for_review)

    def test_report_survives_listing_deletion(self):
        self.report(self.buyer)
        self.listing.delete()
        report = Report.objects.get()
        self.assertIsNone(report.listing)
        self.assertEqual(report.listing_title, "MacBook Pro")

    def test_daily_report_limit(self):
        self.client.force_login(self.buyer)
        for i in range(MAX_REPORTS_PER_DAY):
            listing = Listing.objects.create(seller=self.seller, title=f"Item {i}", price=5, description="x")
            self.client.post(reverse("marketplace:report_listing", args=[listing.pk]), {"reason": "scam"})
        self.report(self.buyer)
        self.assertEqual(Report.objects.count(), MAX_REPORTS_PER_DAY)

    def ask_about_listing(self):
        self.client.force_login(self.buyer)
        self.client.post(reverse("marketplace:message", args=[self.listing.pk]))

    def test_reporting_a_student(self):
        self.ask_about_listing()
        url = reverse("marketplace:report_user", args=[self.seller.pk])
        self.assertNotContains(self.client.get(url), "Prohibited item")
        response = self.client.post(url, {"reason": "harassment", "next": "/messages/"})
        self.assertRedirects(response, "/messages/", fetch_redirect_response=False)
        report = Report.objects.get()
        self.assertEqual((report.reported_user, report.listing), (self.seller, None))

    def test_seller_can_report_a_buyer(self):
        self.ask_about_listing()
        self.client.force_login(self.seller)
        self.client.post(reverse("marketplace:report_user", args=[self.buyer.pk]), {"reason": "harassment"})
        self.assertEqual(Report.objects.get().reported_user, self.buyer)

    def test_cannot_report_a_student_without_a_marketplace_inquiry(self):
        connect(self.buyer, self.seller)
        self.client.force_login(self.buyer)
        url = reverse("marketplace:report_user", args=[self.seller.pk])
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post(url, {"reason": "scam"}).status_code, 404)
        self.assertFalse(Report.objects.exists())

    def test_report_ignores_offsite_next(self):
        self.ask_about_listing()
        response = self.client.post(reverse("marketplace:report_user", args=[self.seller.pk]),
                                    {"reason": "scam", "next": "https://evil.example.com/"})
        self.assertRedirects(response, reverse("student_profile", args=[self.seller.pk]),
                             fetch_redirect_response=False)


class ChatSafetyTests(TestCase):
    def setUp(self):
        self.seller = make_student("seller")
        self.buyer = make_student("buyer")
        self.listing = Listing.objects.create(seller=self.seller, title="Mini fridge", price=70, description="Works.")
        self.client.force_login(self.buyer)
        self.client.post(reverse("marketplace:message", args=[self.listing.pk]))
        self.conversation = Inquiry.objects.get().conversation

    def say(self, sender, text):
        return Message.objects.create(conversation=self.conversation, sender=sender, content=text)

    def test_buyer_sees_warning_on_upfront_payment_request(self):
        self.say(self.seller, "Send $70 on Zelle first and I'll drop it off")
        response = self.client.get(reverse("conversation_detail", args=[self.conversation.pk]))
        self.assertContains(response, PAYMENT_WARNING)

    def test_sender_does_not_see_their_own_warning(self):
        self.say(self.seller, "Venmo me first")
        self.client.force_login(self.seller)
        response = self.client.get(reverse("conversation_detail", args=[self.conversation.pk]))
        self.assertNotContains(response, PAYMENT_WARNING)

    def test_poll_includes_link_warning(self):
        message = self.say(self.seller, "pay here: https://pay-me-now.xyz/fridge")
        response = self.client.get(reverse("conversation_poll", args=[self.conversation.pk]), {"after": 0})
        polled = {m["id"]: m for m in response.json()["messages"]}
        self.assertEqual(polled[message.pk]["warning"], LINK_WARNING)

    def test_ordinary_messages_get_no_warning(self):
        message = self.say(self.seller, "Sure, meet at the Rat at 3?")
        response = self.client.get(reverse("conversation_poll", args=[self.conversation.pk]), {"after": 0})
        self.assertTrue(all(m["warning"] == "" for m in response.json()["messages"]))
        self.assertIn(message.pk, [m["id"] for m in response.json()["messages"]])

    def test_report_button_only_in_marketplace_chats(self):
        response = self.client.get(reverse("conversation_detail", args=[self.conversation.pk]))
        self.assertContains(response, reverse("marketplace:report_user", args=[self.seller.pk]))

        a, b = make_student("friend_a"), make_student("friend_b")
        connect(a, b)
        conversation = Conversation.get_or_create_for_users(a, b)
        self.client.force_login(a)
        response = self.client.get(reverse("conversation_detail", args=[conversation.pk]))
        self.assertNotContains(response, reverse("marketplace:report_user", args=[b.pk]))

    def test_regular_dms_between_friends_get_no_warning(self):
        a, b = make_student("friend_a"), make_student("friend_b")
        connect(a, b)
        conversation = Conversation.get_or_create_for_users(a, b)
        Message.objects.create(conversation=conversation, sender=b, content="venmo me for pizza")
        self.client.force_login(a)
        response = self.client.get(reverse("conversation_detail", args=[conversation.pk]))
        self.assertNotContains(response, PAYMENT_WARNING)
