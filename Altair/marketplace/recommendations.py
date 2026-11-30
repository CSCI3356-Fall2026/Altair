"""Homepage marketplace discovery, ranked primarily by saved profile interests.

Priority:
1. Number of interests matching the listing's tags or category
2. Explicit listing-tag matches (more specific than broad category matches)
3. Categories previously inquired about
4. Sellers in the student's accepted connections
5. Newest listings (stable tie-breaker)

A lack of matching listings falls back to other available listings, rather than
leaving the homepage empty. Filtering out own, already-inquired and blocked
listings still takes precedence over ranking.
"""
from django.db.models import Q

from messaging.models import Connection

from .categories import CATEGORY_INTERESTS
from .models import Inquiry, Listing

# Limit processing while keeping the newest listings available as fallback.
CANDIDATE_POOL = 200


def _normalized_csv_tags(value):
    """Listing.tags is stored as a comma-separated string, not a tag M2M."""
    return {part.strip().casefold() for part in (value or "").split(",")
            if part.strip()}


def recommended_listings(user, limit=4):
    my_inquiries = Inquiry.objects.filter(buyer=user)
    asked_listing_ids = set(my_inquiries.values_list("listing_id", flat=True))
    asked_categories = set(my_inquiries.values_list("listing__category", flat=True))
    # A closed inquiry blocks recommending any of that seller's listings.
    blocked_seller_ids = set(my_inquiries.filter(is_closed=True)
                             .values_list("listing__seller_id", flat=True))

    selected_interests = {
        name.strip().casefold()
        for name in user.profile.interests.values_list("name", flat=True)
        if name.strip()
    }
    # Interest category mappings already exist for every marketplace category.
    category_interests = {
        category: {name.casefold() for name in names}
        for category, names in CATEGORY_INTERESTS.items()
    }

    connection_ids = set()
    for requester_id, receiver_id in Connection.objects.filter(
        Q(requester=user) | Q(receiver=user), status="ACCEPTED"
    ).values_list("requester_id", "receiver_id"):
        connection_ids.add(receiver_id if requester_id == user.pk else requester_id)

    candidates = (Listing.objects
                  .filter(status=Listing.Status.ACTIVE, seller__is_active=True, hidden_for_review=False)
                  .exclude(seller=user)
                  .exclude(pk__in=asked_listing_ids)
                  .exclude(seller_id__in=blocked_seller_ids)
                  .select_related("seller")
                  .order_by("-created_at", "-pk")[:CANDIDATE_POOL])

    def score(listing):
        direct_matches = selected_interests & _normalized_csv_tags(listing.tags)
        category_matches = selected_interests & category_interests.get(listing.category, set())
        all_matches = direct_matches | category_matches
        return (
            len(all_matches),                       # interest relevance ALWAYS first
            len(direct_matches),                    # direct tags are more precise
            listing.category in asked_categories,  # previous browsing activity
            listing.seller_id in connection_ids,   # social connection
        )

    # Sorted is stable: the candidate query is newest-first for equal scores.
    return sorted(candidates, key=score, reverse=True)[:limit]
