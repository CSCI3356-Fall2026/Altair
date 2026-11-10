from django.contrib import admin

from .models import Inquiry, Listing, SellerRating


@admin.register(Listing)
class ListingAdmin(admin.ModelAdmin):
    list_display = ["title", "price", "condition", "status", "seller", "buyer", "created_at"]
    list_filter = ["status", "condition"]
    search_fields = ["title", "description", "tags"]


@admin.register(SellerRating)
class SellerRatingAdmin(admin.ModelAdmin):
    list_display = ["listing", "seller", "rater", "stars", "created_at"]
    list_filter = ["stars"]


@admin.register(Inquiry)
class InquiryAdmin(admin.ModelAdmin):
    list_display = ["listing", "buyer", "is_closed", "created_at"]
    list_filter = ["is_closed"]
