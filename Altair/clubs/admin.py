from django.contrib import admin
from django import forms
from django.contrib.auth import get_user_model
from django.db import transaction
from django.core.exceptions import PermissionDenied
from django.http import HttpResponseRedirect
from django.urls import reverse

from .models import Club, ClubAnnouncement, ClubJoinRequest, ClubMembership, ClubMessage, OSIVerificationApplication
from .services import review_osi_application


class ClubAdminForm(forms.ModelForm):
    initial_admin = forms.ModelChoiceField(
        queryset=get_user_model().objects.filter(is_active=True, email__iendswith="@bc.edu"),
        required=False, help_text="Assign an initial admin to a club with no administrators."
    )

    class Meta:
        model = Club
        fields = "__all__"


@admin.register(Club)
class ClubAdmin(admin.ModelAdmin):
    form = ClubAdminForm
    list_display = ["name", "category", "join_policy", "osi_verified"]
    list_filter = ["osi_verified", "category", "join_policy"]
    search_fields = ["name", "description"]
    readonly_fields = ["slug", "creator", "created_at"]
    filter_horizontal = ["tags"]

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        initial_admin = form.cleaned_data.get("initial_admin")
        if initial_admin:
            with transaction.atomic():
                club = Club.objects.select_for_update().get(pk=form.instance.pk)
                if not club.memberships.filter(role="admin").exists():
                    ClubMembership.objects.update_or_create(
                        club=club, user=initial_admin, defaults={"role": "admin"})


# Membership changes go through the protected application workflow. Site admins
# may assign the first admin of a migrated club, which intentionally has none.
@admin.register(ClubMembership)
class MembershipAdmin(admin.ModelAdmin):
    list_display = ["club", "user", "role", "title"]
    list_filter = ["role", "club"]
    readonly_fields = ["club", "user", "role", "title", "joined_at"]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(ClubJoinRequest)
class JoinRequestAdmin(admin.ModelAdmin):
    list_display = ["club", "applicant", "status", "requested_at"]
    readonly_fields = ["club", "applicant", "status", "requested_at", "reviewed_at", "reviewer"]

    def has_add_permission(self, request):
        return False


admin.site.register(ClubAnnouncement)


@admin.register(ClubMessage)
class ClubMessageAdmin(admin.ModelAdmin):
    list_display = ["id", "club", "sender", "message_preview", "created_at", "is_pinned"]
    list_filter = ["club", "is_pinned", "created_at"]
    search_fields = ["content", "club__name", "sender__username", "sender__first_name", "sender__last_name"]
    list_select_related = ["club", "sender"]
    ordering = ["-created_at", "-pk"]
    readonly_fields = ["club", "sender", "content", "created_at", "is_pinned", "pinned_at"]

    @admin.display(description="Message")
    def message_preview(self, obj):
        return obj.content if len(obj.content) <= 100 else obj.content[:97] + "…"

    def has_add_permission(self, request):
        return False


@admin.register(OSIVerificationApplication)
class OSIVerificationApplicationAdmin(admin.ModelAdmin):
    change_form_template = "admin/clubs/osi_application_change_form.html"

    def render_change_form(self, request, context, add=False, change=False, form_url="", obj=None):
        context["can_review_application"] = bool(
            obj and obj.status == "pending" and self.has_review_permission(request)
        )
        return super().render_change_form(request, context, add, change, form_url, obj)

    def response_change(self, request, obj):
        if "_accept" in request.POST or "_reject" in request.POST:
            if not self.has_review_permission(request):
                raise PermissionDenied
            approve = "_accept" in request.POST
            if review_osi_application(obj, request.user, approve):
                self.log_change(request, obj, "Accepted OSI application" if approve else "Rejected OSI application")
                self.message_user(request, "Application accepted. The club is now OSI verified." if approve
                                  else "Application rejected.")
            else:
                self.message_user(request, "This application has already been reviewed.")
            return HttpResponseRedirect(reverse(
                "admin:clubs_osiverificationapplication_change", args=[obj.pk], current_app=self.admin_site.name
            ))
        return super().response_change(request, obj)

    list_display = ["club", "applicant", "status", "member_count_at_submission", "submitted_at", "reviewer", "reviewed_at"]
    list_filter = ["status"]
    search_fields = ["club__name", "applicant__email"]
    list_select_related = ["club", "applicant", "reviewer"]
    readonly_fields = ["club", "applicant", "asserted_osi_verified", "member_count_at_submission",
                       "status", "submitted_at", "reviewer", "reviewed_at"]
    actions = ["approve", "decline"]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def has_review_permission(self, request):
        return request.user.has_perm("clubs.change_osiverificationapplication") and request.user.has_perm("clubs.change_club")

    @admin.action(description="Approve selected applications (after external OSI check)", permissions=["review"])
    def approve(self, request, queryset):
        count = sum(review_osi_application(application, request.user, True) for application in queryset)
        self.message_user(request, f"Approved {count} pending application(s).")

    @admin.action(description="Decline selected applications", permissions=["review"])
    def decline(self, request, queryset):
        count = sum(review_osi_application(application, request.user, False) for application in queryset)
        self.message_user(request, f"Declined {count} pending application(s).")
