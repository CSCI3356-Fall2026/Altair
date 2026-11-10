from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from messaging.models import Connection
from users.models import Profile
from .forms import ListingForm, RatingForm
from .models import Listing, seller_rating_summary

User = get_user_model()


def profile_is_complete(user):
    profile, _ = Profile.objects.get_or_create(user=user)
    return profile.is_complete


def connections_of(user):
    """Students with an accepted connection to this user, the only people they can DM."""
    pairs = Connection.objects.filter(Q(requester=user) | Q(receiver=user), status="ACCEPTED")
    ids = {c.receiver_id if c.requester_id == user.pk else c.requester_id for c in pairs}
    return User.objects.filter(pk__in=ids, is_active=True).order_by("first_name", "last_name", "email")


def connection_status(user, other):
    conn = Connection.objects.filter(
        Q(requester=user, receiver=other) | Q(requester=other, receiver=user)
    ).first()
    return conn.status if conn else None


@login_required
def listing_list(request):
    if not profile_is_complete(request.user):
        return redirect("profile_edit")
    listings = Listing.objects.exclude(status=Listing.Status.SOLD).select_related("seller__profile")
    search = request.GET.get("q", "").strip()
    tag = request.GET.get("tag", "").strip()
    condition = request.GET.get("condition", "")
    if search:
        listings = listings.filter(
            Q(title__icontains=search) | Q(description__icontains=search) | Q(tags__icontains=search))
    if tag:
        # Match whole tags only, so "Art" doesn't match "Party"
        listings = [listing for listing in listings.filter(tags__icontains=tag)
                    if tag.casefold() in (t.casefold() for t in listing.tag_list)]
    if condition:
        listings = [listing for listing in listings if listing.condition == condition]
    return render(request, "marketplace/listing_list.html", {
        "listings": listings, "search": search, "selected_tag": tag, "selected_condition": condition,
        "conditions": Listing.Condition.choices, "tab": "listings",
    })


@login_required
def my_listings(request):
    if not profile_is_complete(request.user):
        return redirect("profile_edit")
    avg, count = seller_rating_summary(request.user)
    return render(request, "marketplace/my_listings.html", {
        "selling": request.user.listings.select_related("buyer"),
        "buying": request.user.purchases.select_related("seller").prefetch_related("rating"),
        "rating_avg": avg, "rating_count": count, "tab": "mine",
    })


@login_required
def listing_create(request):
    if not profile_is_complete(request.user):
        return redirect("profile_edit")
    form = ListingForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        listing = form.save(commit=False)
        listing.seller = request.user
        listing.save()
        request.session["clear_draft"] = "listing-new"
        messages.success(request, "Your item is live on the Marketplace.")
        return redirect("marketplace:detail", pk=listing.pk)
    return render(request, "marketplace/listing_form.html", {"form": form, "tab": "post"})


@login_required
def listing_detail(request, pk):
    if not profile_is_complete(request.user):
        return redirect("profile_edit")
    listing = get_object_or_404(Listing.objects.select_related("seller__profile", "buyer"), pk=pk)
    is_seller = listing.seller_id == request.user.pk
    is_buyer = listing.buyer_id is not None and listing.buyer_id == request.user.pk
    avg, count = seller_rating_summary(listing.seller)
    rating = getattr(listing, "rating", None) if listing.status == Listing.Status.SOLD else None
    context = {
        "listing": listing, "is_seller": is_seller, "is_buyer": is_buyer,
        "rating_avg": avg, "rating_count": count, "rating": rating,
        "clear_draft": request.session.pop("clear_draft", None),
    }
    if is_seller and listing.status == Listing.Status.ACTIVE:
        context["buyer_choices"] = connections_of(request.user)
    if not is_seller:
        context["connection"] = connection_status(request.user, listing.seller)
    if is_buyer and listing.status == Listing.Status.SOLD and rating is None:
        context["rating_form"] = RatingForm()
    return render(request, "marketplace/listing_detail.html", context)


def seller_listing(request, pk):
    listing = get_object_or_404(Listing.objects.select_for_update(), pk=pk)
    if listing.seller_id != request.user.pk:
        raise PermissionDenied
    return listing


@login_required
def listing_edit(request, pk):
    if not profile_is_complete(request.user):
        return redirect("profile_edit")
    listing = get_object_or_404(Listing, pk=pk)
    if listing.seller_id != request.user.pk:
        raise PermissionDenied
    if listing.status == Listing.Status.SOLD:
        messages.error(request, "Sold listings can't be edited.")
        return redirect("marketplace:detail", pk=pk)
    form = ListingForm(request.POST or None, request.FILES or None, instance=listing)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Listing updated.")
        return redirect("marketplace:detail", pk=pk)
    return render(request, "marketplace/listing_form.html",
                  {"form": form, "editing": True, "listing": listing, "tab": "mine"})


@login_required
@require_POST
@transaction.atomic
def listing_delete(request, pk):
    listing = seller_listing(request, pk)
    if listing.status == Listing.Status.SOLD:
        messages.error(request, "Sold listings stay on record for you and the buyer.")
        return redirect("marketplace:detail", pk=pk)
    listing.delete()
    messages.success(request, "Listing removed.")
    return redirect("marketplace:mine")


@login_required
@require_POST
@transaction.atomic
def listing_reserve(request, pk):
    listing = seller_listing(request, pk)
    if listing.status != Listing.Status.ACTIVE:
        messages.error(request, "This item is already reserved or sold.")
        return redirect("marketplace:detail", pk=pk)
    try:
        buyer_id = int(request.POST.get("buyer", ""))
    except ValueError:
        buyer_id = None
    buyer = connections_of(request.user).filter(pk=buyer_id).first()
    if buyer is None:
        messages.error(request, "Pick one of your connections as the buyer.")
        return redirect("marketplace:detail", pk=pk)
    listing.reserve_for(buyer)
    messages.success(request, f"Reserved for {buyer.get_full_name() or buyer.email}.")
    return redirect("marketplace:detail", pk=pk)


@login_required
@require_POST
@transaction.atomic
def listing_release(request, pk):
    listing = seller_listing(request, pk)
    if listing.status == Listing.Status.RESERVED:
        listing.release()
        messages.success(request, "The item is back on the Marketplace.")
    return redirect("marketplace:detail", pk=pk)


@login_required
@require_POST
@transaction.atomic
def listing_confirm(request, pk):
    listing = get_object_or_404(Listing.objects.select_for_update(), pk=pk)
    if request.user.pk not in (listing.seller_id, listing.buyer_id):
        raise PermissionDenied
    if listing.confirm(request.user):
        messages.success(request, "Exchange complete. Both of you confirmed the handoff.")
    return redirect("marketplace:detail", pk=pk)


@login_required
@require_POST
@transaction.atomic
def listing_rate(request, pk):
    listing = get_object_or_404(Listing.objects.select_for_update(), pk=pk)
    if listing.buyer_id != request.user.pk or listing.status != Listing.Status.SOLD:
        raise PermissionDenied
    if hasattr(listing, "rating"):
        messages.error(request, "You already rated this seller.")
        return redirect("marketplace:detail", pk=pk)
    form = RatingForm(request.POST)
    if form.is_valid():
        rating = form.save(commit=False)
        rating.listing = listing
        rating.seller_id = listing.seller_id
        rating.rater = request.user
        rating.save()
        messages.success(request, "Thanks for rating the seller.")
    else:
        messages.error(request, "Pick a star rating.")
    return redirect("marketplace:detail", pk=pk)


@login_required
def listing_message(request, pk):
    """Opens the regular DM with the seller, or the connection request page if not connected yet."""
    listing = get_object_or_404(Listing, pk=pk)
    if listing.seller_id == request.user.pk:
        return redirect("marketplace:detail", pk=pk)
    if Connection.are_connected(request.user, listing.seller):
        return redirect("message_connection", user_id=listing.seller_id)
    return redirect("send_connection_request", receiver_id=listing.seller_id)
