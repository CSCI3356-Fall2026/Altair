from datetime import timedelta

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from messaging.models import Block, Connection, Conversation, ListingEvent, Message
from messaging.permissions import can_message
from users.models import Profile
from .categories import CATEGORY_GROUPS, CATEGORY_LABELS
from .forms import ListingForm, RatingForm
from .models import Inquiry, Listing, seller_rating_summary

User = get_user_model()

# Keeps the "message any seller" path from being used to spam lots of students
MAX_NEW_INQUIRIES_PER_DAY = 10


def profile_is_complete(user):
    profile, _ = Profile.objects.get_or_create(user=user)
    return profile.is_complete


def connections_of(user):
    """Students with an accepted connection to this user, the only people they can DM."""
    pairs = Connection.objects.filter(Q(requester=user) | Q(receiver=user), status="ACCEPTED")
    ids = {c.receiver_id if c.requester_id == user.pk else c.requester_id for c in pairs}
    return User.objects.filter(pk__in=ids, is_active=True).order_by("first_name", "last_name", "email")


def post_listing_card(listing, buyer, event, content):
    """Adds a marketplace card (e.g. "Reserved") to the seller's DM with the buyer, if they can message."""
    if buyer is None or not can_message(listing.seller, buyer):
        return
    inquiry = listing.inquiries.filter(buyer=buyer).first()
    if inquiry:
        conversation = inquiry.conversation
    else:
        conversation = Conversation.get_or_create_for_users(listing.seller, buyer)
    Message.objects.create(conversation=conversation, sender=listing.seller, listing=listing,
                           listing_event=event, content=content)
    conversation.save()  # bumps updated_at so the thread moves to the top of both inboxes


def notify_other_inquirers(listing, buyer, event, content):
    """Tells everyone else still asking about the item that it was reserved, or is available again."""
    others = (listing.inquiries.filter(is_closed=False).exclude(buyer=buyer)
              .select_related("buyer", "conversation"))
    for inquiry in others:
        if not can_message(listing.seller, inquiry.buyer):
            continue
        Message.objects.create(conversation=inquiry.conversation, sender=listing.seller, listing=listing,
                               listing_event=event, content=content)
        inquiry.conversation.save()


def reserve_choices(listing):
    """Who the seller can reserve for: their connections, plus anyone with an open inquiry on this item."""
    asked = listing.inquiries.filter(is_closed=False).values_list("buyer_id", flat=True)
    return (connections_of(listing.seller) | User.objects.filter(pk__in=asked, is_active=True)).distinct()


@login_required
def listing_list(request):
    if not profile_is_complete(request.user):
        return redirect("profile_edit")
    listings = Listing.objects.exclude(status=Listing.Status.SOLD).select_related("seller__profile")
    search = request.GET.get("q", "").strip()
    tag = request.GET.get("tag", "").strip()
    condition = request.GET.get("condition", "")
    category = request.GET.get("category", "")
    if category in CATEGORY_LABELS:
        listings = listings.filter(category=category)
    else:
        category = ""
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
        "category_groups": CATEGORY_GROUPS, "selected_category": category,
        "selected_category_label": CATEGORY_LABELS.get(category, ""),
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
    if is_seller:
        if listing.status == Listing.Status.ACTIVE:
            context["buyer_choices"] = reserve_choices(listing)
        if listing.status != Listing.Status.SOLD:
            context["interested"] = listing.inquiries.filter(is_closed=False).select_related("buyer")
    else:
        context["inquiry"] = listing.inquiries.filter(buyer=request.user).first()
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
    buyer = reserve_choices(listing).filter(pk=buyer_id).first()
    if buyer is None:
        messages.error(request, "Pick someone who asked about the item, or one of your connections.")
        return redirect("marketplace:detail", pk=pk)
    listing.reserve_for(buyer)
    post_listing_card(listing, buyer, ListingEvent.RESERVED,
                      f"Reserved {listing.title} for {buyer.get_full_name() or buyer.email}")
    notify_other_inquirers(listing, buyer, ListingEvent.RESERVED_OTHER,
                           f"{listing.title} was reserved for someone else")
    messages.success(request, f"Reserved for {buyer.get_full_name() or buyer.email}.")
    return redirect("marketplace:detail", pk=pk)


@login_required
@require_POST
@transaction.atomic
def listing_release(request, pk):
    listing = seller_listing(request, pk)
    if listing.status == Listing.Status.RESERVED:
        buyer = listing.buyer
        listing.release()
        post_listing_card(listing, buyer, ListingEvent.RELEASED,
                          f"Cancelled the reservation for {listing.title}")
        notify_other_inquirers(listing, buyer, ListingEvent.AVAILABLE, f"{listing.title} is available again")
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
@require_POST
def listing_message(request, pk):
    """Opens the buyer's regular DM with the seller and adds an "Asking about [item]" card to it.

    Works without a connection: the inquiry keeps the chat open until the item is off the market.
    """
    if not profile_is_complete(request.user):
        return redirect("profile_edit")
    with transaction.atomic():
        listing = get_object_or_404(Listing.objects.select_for_update().select_related("seller"), pk=pk)
        if listing.seller_id == request.user.pk or not listing.seller.is_active:
            return redirect("marketplace:detail", pk=pk)
        if Block.exists_between(request.user, listing.seller):
            messages.error(request, "You can't message this seller.")
            return redirect("marketplace:detail", pk=pk)

        inquiry = listing.inquiries.filter(buyer=request.user).first()
        if inquiry:
            if inquiry.is_closed:
                messages.error(request, "The seller closed this inquiry.")
                return redirect("marketplace:detail", pk=pk)
            if inquiry.is_live:
                return redirect("conversation_detail", conversation_id=inquiry.conversation_id)

        if listing.status != Listing.Status.ACTIVE:
            messages.error(request, "This item is no longer available.")
            return redirect("marketplace:detail", pk=pk)

        recent = Inquiry.objects.filter(buyer=request.user, created_at__gte=timezone.now() - timedelta(days=1))
        if recent.count() >= MAX_NEW_INQUIRIES_PER_DAY:
            messages.error(request, f"You can message up to {MAX_NEW_INQUIRIES_PER_DAY} new sellers a day. Try again tomorrow.")
            return redirect("marketplace:detail", pk=pk)

        # Same thread as any other DM between the two, so marketplace chats live alongside the rest
        conversation = Conversation.get_or_create_for_users(request.user, listing.seller, require_connection=False)
        inquiry = Inquiry.objects.create(listing=listing, buyer=request.user, conversation=conversation)
        Message.objects.create(conversation=conversation, sender=request.user, listing=listing,
                               listing_event=ListingEvent.INQUIRY, content=f"Asking about {listing.title}")
        conversation.save()  # bumps updated_at so the thread moves to the top of both inboxes
    return redirect("conversation_detail", conversation_id=inquiry.conversation_id)


@login_required
@require_POST
def close_inquiry(request, inquiry_id):
    """The seller stops a buyer's inquiry. Without a connection, that locks their chat."""
    inquiry = get_object_or_404(Inquiry.objects.select_related("listing", "buyer"), pk=inquiry_id)
    if inquiry.listing.seller_id != request.user.pk:
        raise PermissionDenied
    inquiry.is_closed = True
    inquiry.save()
    messages.success(request, f"Closed {inquiry.buyer.get_full_name() or inquiry.buyer.email}'s inquiry "
                              f"about {inquiry.listing.title}.")
    return redirect("marketplace:detail", pk=inquiry.listing_id)
