"""Marketplace cleanup that other apps trigger, such as deleting an account."""
from django.urls import reverse

from messaging.models import ListingEvent
from notifications.models import Notification
from notifications.services import notify

from .models import Listing
from .views import notify_other_inquirers


def release_reservations_for(buyer):
    """Puts items reserved for a departing student back on the market.

    The seller gets a notification, and everyone else who asked about the item hears it's available
    again, the same as when a seller cancels a reservation themselves.
    """
    name = buyer.get_full_name() or buyer.username
    for listing in Listing.objects.select_for_update().filter(buyer=buyer, status=Listing.Status.RESERVED):
        listing.release()
        notify(listing.seller, Notification.RESERVATION_CANCELLED,
               f"{name} left Altair, so {listing.title} is available again",
               url=reverse("marketplace:detail", args=[listing.pk]))
        notify_other_inquirers(listing, buyer, ListingEvent.AVAILABLE, f"{listing.title} is available again")
