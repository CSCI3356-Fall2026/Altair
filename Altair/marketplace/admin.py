from django.contrib import admin
from django.utils import timezone

from .models import Inquiry, Listing, Report, SellerRating


class ReportInline(admin.TabularInline):
    model = Report
    extra = 0
    can_delete = False
    fields = ["reporter", "reason", "details", "status", "created_at"]
    readonly_fields = fields

    def has_add_permission(self, request, obj=None):
        return False


def close_reports(reports, status, reviewer):
    return reports.filter(status=Report.Status.OPEN).update(
        status=status, reviewed_by=reviewer, reviewed_at=timezone.now())


@admin.register(Listing)
class ListingAdmin(admin.ModelAdmin):
    list_display = ["title", "price", "condition", "status", "hidden_for_review", "seller", "buyer", "created_at"]
    list_filter = ["hidden_for_review", "status", "condition"]
    search_fields = ["title", "description", "tags"]
    inlines = [ReportInline]
    actions = ["restore_listings", "hide_listings"]

    @admin.action(description="Restore to the Marketplace and dismiss open reports")
    def restore_listings(self, request, queryset):
        close_reports(Report.objects.filter(listing__in=queryset), Report.Status.DISMISSED, request.user)
        count = queryset.update(hidden_for_review=False)
        self.message_user(request, f"Restored {count} listing(s).")

    @admin.action(description="Hide from the Marketplace and mark open reports as actioned")
    def hide_listings(self, request, queryset):
        close_reports(Report.objects.filter(listing__in=queryset), Report.Status.ACTIONED, request.user)
        count = queryset.update(hidden_for_review=True)
        self.message_user(request, f"Hid {count} listing(s).")


@admin.register(Report)
class ReportAdmin(admin.ModelAdmin):
    list_display = ["created_at", "reason", "reported_user", "listing_title", "reporter", "status"]
    list_filter = ["status", "reason"]
    search_fields = ["listing_title", "details", "reported_user__email", "reporter__email"]
    readonly_fields = ["reporter", "reported_user", "listing", "listing_title", "reason", "details",
                       "created_at", "reviewed_by", "reviewed_at"]
    actions = ["dismiss", "mark_actioned"]

    @admin.action(description="Dismiss (no action needed)")
    def dismiss(self, request, queryset):
        self.message_user(request, f"Dismissed {close_reports(queryset, Report.Status.DISMISSED, request.user)} report(s).")

    @admin.action(description="Mark as action taken")
    def mark_actioned(self, request, queryset):
        self.message_user(request, f"Closed {close_reports(queryset, Report.Status.ACTIONED, request.user)} report(s).")

    def save_model(self, request, obj, form, change):
        if change and "status" in form.changed_data and obj.status != Report.Status.OPEN:
            obj.reviewed_by, obj.reviewed_at = request.user, timezone.now()
        super().save_model(request, obj, form, change)


@admin.register(SellerRating)
class SellerRatingAdmin(admin.ModelAdmin):
    list_display = ["listing", "seller", "rater", "stars", "created_at"]
    list_filter = ["stars"]


@admin.register(Inquiry)
class InquiryAdmin(admin.ModelAdmin):
    list_display = ["listing", "buyer", "is_closed", "created_at"]
    list_filter = ["is_closed"]
