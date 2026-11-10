import shutil
import tempfile
from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from messaging.models import Connection
from users.models import User

from .models import Listing, SellerRating, seller_rating_summary

MEDIA = tempfile.mkdtemp()


def make_student(username, class_year=2028):
    user = User.objects.create_user(username=username, email=f"{username}@bc.edu", first_name=username.title())
    user.profile.class_year = class_year
    user.profile.major_1 = "Computer Science"
    user.profile.save()
    return user


def connect(a, b):
    Connection.objects.create(requester=a, receiver=b, status="ACCEPTED")


def tiny_png():
    buffer = BytesIO()
    Image.new("RGB", (4, 4), "red").save(buffer, "PNG")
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
            "title": "Desk lamp", "price": "10", "condition": "good",
            "description": "Works great.", "tags": " Dorm ,  lighting, dorm,", "photo": tiny_png(),
        })
        listing = Listing.objects.get(title="Desk lamp")
        self.assertRedirects(response, reverse("marketplace:detail", args=[listing.pk]))
        self.assertEqual(listing.seller, self.seller)
        self.assertEqual(listing.tag_list, ["Dorm", "lighting"])
        self.assertTrue(listing.photo.name.startswith("listing_photos/"))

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

    def test_message_button_opens_dm_when_connected(self):
        self.client.force_login(self.buyer)
        url = reverse("marketplace:message", args=[self.listing.pk])
        self.assertRedirects(self.client.get(url), reverse("send_connection_request", args=[self.seller.pk]),
                             fetch_redirect_response=False)

        connect(self.buyer, self.seller)
        self.assertRedirects(self.client.get(url), reverse("message_connection", args=[self.seller.pk]),
                             fetch_redirect_response=False)


class ExchangeTests(TestCase):
    def setUp(self):
        self.seller = make_student("seller")
        self.buyer = make_student("buyer")
        self.listing = Listing.objects.create(seller=self.seller, title="Shin guards", price=5, description="x")

    def post(self, user, action, data=None):
        self.client.force_login(user)
        return self.client.post(reverse(f"marketplace:{action}", args=[self.listing.pk]), data or {})

    def test_seller_can_only_reserve_for_a_connection(self):
        self.post(self.seller, "reserve", {"buyer": self.buyer.pk})
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, Listing.Status.ACTIVE)

        connect(self.seller, self.buyer)
        self.post(self.seller, "reserve", {"buyer": self.buyer.pk})
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, Listing.Status.RESERVED)
        self.assertEqual(self.listing.buyer, self.buyer)

    def test_both_sides_confirm_then_buyer_rates_once(self):
        connect(self.seller, self.buyer)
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
        connect(self.seller, self.buyer)
        self.post(self.seller, "reserve", {"buyer": self.buyer.pk})
        stranger = make_student("stranger")
        self.assertEqual(self.post(stranger, "confirm").status_code, 403)

        self.post(self.buyer, "confirm")
        self.post(self.seller, "confirm")
        self.assertEqual(self.post(self.seller, "rate", {"stars": 5}).status_code, 403)

    def test_release_puts_item_back_on_market(self):
        connect(self.seller, self.buyer)
        self.post(self.seller, "reserve", {"buyer": self.buyer.pk})
        self.post(self.buyer, "confirm")
        self.post(self.seller, "release")
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, Listing.Status.ACTIVE)
        self.assertIsNone(self.listing.buyer)
        self.assertFalse(self.listing.buyer_confirmed)

    def test_pages_render_through_each_stage(self):
        connect(self.seller, self.buyer)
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
