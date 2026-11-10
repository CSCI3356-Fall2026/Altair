"""Picks "Items you might like" for the home page.

Ranking, strongest signal first:
  1. Categories of items the student has asked sellers about before
  2. Categories related to the student's profile interests (see categories.CATEGORY_INTERESTS)
  3. Items sold by the student's connections
Ties go to the newest listing, so students with no history yet see what was just posted.
"""
from django.db.models import Q

from messaging.models import Connection

from .categories import categories_for_interests
from .models import Inquiry, Listing

# Only the newest listings are scored, which keeps the home page fast as the Marketplace grows
CANDIDATE_POOL = 200

ASKED_WEIGHT = 3
INTEREST_WEIGHT = 2
CONNECTION_WEIGHT = 1


def recommended_listings(user, limit=4):
    my_inquiries = Inquiry.objects.filter(buyer=user)
    asked_listing_ids = set(my_inquiries.values_list("listing_id", flat=True))
    asked_categories = set(my_inquiries.values_list("listing__category", flat=True))
    # Sellers who closed an inquiry from this student don't want to hear from them
    blocked_seller_ids = set(my_inquiries.filter(is_closed=True).values_list("listing__seller_id", flat=True))

    interest_categories = categories_for_interests(user.profile.interests.values_list("name", flat=True))

    connection_ids = set()
    for requester_id, receiver_id in Connection.objects.filter(
        Q(requester=user) | Q(receiver=user), status="ACCEPTED"
    ).values_list("requester_id", "receiver_id"):
        connection_ids.add(receiver_id if requester_id == user.pk else requester_id)

    candidates = (Listing.objects
                  .filter(status=Listing.Status.ACTIVE, seller__is_active=True)
                  .exclude(seller=user)
                  .exclude(pk__in=asked_listing_ids)
                  .exclude(seller_id__in=blocked_seller_ids)
                  .select_related("seller")
                  .order_by("-created_at", "-pk")[:CANDIDATE_POOL])

    def score(listing):
        return (
            ASKED_WEIGHT * (listing.category in asked_categories)
            + INTEREST_WEIGHT * (listing.category in interest_categories)
            + CONNECTION_WEIGHT * (listing.seller_id in connection_ids)
        )

    # sorted() is stable, so equal scores keep newest-first order
    return sorted(candidates, key=score, reverse=True)[:limit]
