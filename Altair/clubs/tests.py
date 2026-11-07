from datetime import timedelta

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from events.models import Event
from users.models import InterestTag, User
from .models import Club, ClubAnnouncement, ClubJoinRequest, ClubMembership
from . import services


def student(name):
    user = User.objects.create_user(username=name, email=f"{name}@bc.edu")
    user.profile.class_year, user.profile.major_1 = 2028, "Computer Science"
    user.profile.save()
    return user


class ClubsTests(TestCase):
    def setUp(self):
        self.admin, self.mod, self.member, self.outsider = [student(name) for name in ("admin", "mod", "member", "outsider")]
        self.club = Club.objects.create(name="Eagle Climbing", description="Weekend trips", creator=self.admin)
        self.admin_membership = ClubMembership.objects.create(club=self.club, user=self.admin, role="admin")
        self.mod_membership = ClubMembership.objects.create(club=self.club, user=self.mod, role="mod", title="Trip Coordinator")
        self.member_membership = ClubMembership.objects.create(club=self.club, user=self.member)
        self.announcement = ClubAnnouncement.objects.create(club=self.club, author=self.admin, title="Members announcement", body="Private announcement content")
        self.public = self.event("Public outing", "public")
        self.private = self.event("Private practice", "members")

    def event(self, title, visibility):
        return Event.objects.create(club=self.club, host=self.mod, title=title, visibility=visibility,
                                    description="Practice", location="Gym", start_time=timezone.now()+timedelta(days=2))

    def url(self, name, *args):
        return reverse(f"clubs:{name}", args=[self.club.slug, *args])

    def login(self, user=None):
        self.client.force_login(user or self.admin)

    def test_login_and_onboarding_required(self):
        self.assertEqual(self.client.get(reverse("clubs:hub")).status_code, 302)
        incomplete = User.objects.create_user(username="new", email="new@bc.edu")
        self.login(incomplete)
        self.assertRedirects(self.client.get(reverse("clubs:hub")), reverse("profile_edit"))

    def test_create_club_assigns_admin_but_cannot_self_verify(self):
        self.login(self.outsider)
        response = self.client.post(reverse("clubs:create"), {
            "name": "CS Society", "description": "Build together", "category": "academic",
            "join_policy": "open", "osi_verified": True,
        })
        club = Club.objects.get(name="CS Society")
        self.assertRedirects(response, club.get_absolute_url())
        self.assertEqual(club.memberships.get(user=self.outsider).role, "admin")
        self.assertFalse(club.osi_verified)

    def test_non_bc_account_cannot_create(self):
        self.outsider.email = "outsider@example.com"
        self.outsider.save()
        self.login(self.outsider)
        self.assertEqual(self.client.get(reverse("clubs:create")).status_code, 403)

    def test_open_join_is_idempotent_and_profile_updates(self):
        self.club.join_policy = "open"
        self.club.save()
        self.login(self.outsider)
        for _ in range(2):
            self.client.post(self.url("membership_action", "join"))
        self.assertEqual(self.club.memberships.filter(user=self.outsider).count(), 1)
        response = self.client.get(reverse("profile"))
        self.assertContains(response, self.club.get_absolute_url())
        self.client.post(self.url("membership_action", "leave"))
        self.assertNotContains(self.client.get(reverse("profile")), self.club.get_absolute_url())

    def test_approval_request_approve_and_reapply_after_decline(self):
        self.login(self.outsider)
        self.client.post(self.url("membership_action", "join"))
        application = self.club.join_requests.get(applicant=self.outsider)
        self.assertFalse(self.club.memberships.filter(user=self.outsider).exists())
        self.login(self.mod)
        self.client.post(self.url("review_request", application.pk), {"action": "decline"})
        self.login(self.outsider)
        self.client.post(self.url("membership_action", "join"))
        application.refresh_from_db()
        self.assertEqual(application.status, "pending")
        self.login(self.mod)
        self.client.post(self.url("review_request", application.pk), {"action": "approve"})
        self.assertEqual(self.club.memberships.get(user=self.outsider).role, "member")

    def test_pending_cancel_and_policy_change_do_not_silently_accept(self):
        services.join(self.club, self.outsider)
        self.club.join_policy = "open"
        self.club.save()
        services.join(self.club, self.outsider)
        self.assertFalse(self.club.memberships.filter(user=self.outsider).exists())
        self.login(self.outsider)
        self.client.post(self.url("membership_action", "cancel"))
        self.assertEqual(self.club.join_requests.get(applicant=self.outsider).status, "cancelled")
        self.client.post(self.url("membership_action", "join"))
        self.assertTrue(self.club.memberships.filter(user=self.outsider).exists())

    def test_member_and_nonmember_pages_render(self):
        for user in (self.outsider, self.member, self.mod, self.admin):
            self.login(user)
            for tab in ("about", "events", "members", "announcements"):
                with self.subTest(user=user.username, tab=tab):
                    response = self.client.get(self.url("detail"), {"tab": tab})
                    self.assertEqual(response.status_code, 200)
                    if user == self.outsider:
                        self.assertNotContains(response, "Private announcement content")
                        self.assertNotContains(response, "Private practice")
                    if user == self.member and tab == "announcements":
                        self.assertContains(response, "Private announcement content")
        self.login(self.member)
        self.assertContains(self.client.get(self.url("detail")), self.url("detail") + "?tab=chat")
        self.assertNotContains(self.client.get(self.url("detail")), "Manage club")

    def test_member_cannot_manage_via_direct_endpoints(self):
        application = ClubJoinRequest.objects.create(club=self.club, applicant=self.outsider)
        for user in (self.member, self.outsider):
            self.login(user)
            for url, data in (
                (self.url("manage"), {"name": "Hacked"}),
                (self.url("member_action", self.mod_membership.pk), {"action": "remove"}),
                (self.url("review_request", application.pk), {"action": "approve"}),
                (self.url("announcement_create"), {"title": "Hacked", "body": "x"}),
                (self.url("announcement_delete", self.announcement.pk), {}),
                (self.url("delete"), {"confirmation": self.club.name}),
            ):
                with self.subTest(user=user.username, url=url):
                    self.assertEqual(self.client.post(url, data).status_code, 403)

    def test_mod_can_remove_lower_rank_only(self):
        services.manage_member(self.club, self.mod, self.member_membership.pk, "remove")
        for target in (self.mod_membership, self.admin_membership):
            with self.assertRaises(PermissionDenied):
                services.manage_member(self.club, self.mod, target.pk, "remove")
        self.assertFalse(self.club.memberships.filter(user=self.member).exists())

    def test_only_admin_assigns_role_and_title(self):
        with self.assertRaises(PermissionDenied):
            services.manage_member(self.club, self.mod, self.member_membership.pk, "update", "mod", "VP")
        self.login()
        self.client.post(self.url("member_action", self.member_membership.pk), {
            "action": "update", "role": "mod", "title": "Vice President",
        })
        self.member_membership.refresh_from_db()
        self.assertEqual((self.member_membership.role, self.member_membership.title), ("mod", "Vice President"))
        self.assertContains(self.client.get(reverse("student_profile", args=[self.member.pk])), "Vice President")

    def test_last_admin_protected_on_leave_demotion_and_account_delete(self):
        with self.assertRaises(ValidationError):
            services.leave(self.club, self.admin)
        with self.assertRaises(ValidationError):
            services.manage_member(self.club, self.admin, self.admin_membership.pk, "update", "member")
        self.login()
        response = self.client.post(reverse("delete_account"), {"confirmation": "DELETE"})
        self.assertEqual(response.status_code, 400)
        self.assertContains(response, "last admin", status_code=400)
        self.assertTrue(User.objects.filter(pk=self.admin.pk).exists())

    def test_admin_transfer_allows_departure(self):
        services.manage_member(self.club, self.admin, self.mod_membership.pk, "update", "admin", "President")
        services.leave(self.club, self.admin)
        self.assertTrue(self.club.memberships.filter(role="admin").exists())

    def test_self_demotion_redirects_to_accessible_page(self):
        ClubMembership.objects.create(club=self.club, user=self.outsider, role="admin")
        self.login()
        response = self.client.post(self.url("member_action", self.admin_membership.pk), {"action": "update", "role": "member"})
        self.assertRedirects(response, self.club.get_absolute_url())

    def test_mod_can_manage_details_announcements_but_not_verify(self):
        self.login(self.mod)
        response = self.client.post(self.url("manage"), {
            "name": self.club.name, "description": "Updated", "category": "sports",
            "join_policy": "open", "osi_verified": "on",
        })
        self.assertEqual(response.status_code, 302)
        self.club.refresh_from_db()
        self.assertFalse(self.club.osi_verified)
        self.assertEqual(self.club.description, "Updated")
        self.client.post(self.url("announcement_create"), {"title": "Trip", "body": "Saturday"})
        announcement = self.club.announcements.get(title="Trip")
        self.client.post(self.url("announcement_edit", announcement.pk), {"title": "Trip changed", "body": "Sunday"})
        announcement.refresh_from_db()
        self.assertEqual(announcement.body, "Sunday")
        self.client.post(self.url("announcement_delete", announcement.pk))
        self.assertFalse(ClubAnnouncement.objects.filter(pk=announcement.pk).exists())
        self.assertEqual(self.client.get(self.url("delete")).status_code, 403)

    def test_cross_club_ids_cannot_be_managed(self):
        other = Club.objects.create(name="Other")
        other_member = ClubMembership.objects.create(club=other, user=self.outsider)
        self.login()
        self.assertEqual(self.client.post(self.url("member_action", other_member.pk), {"action": "remove"}).status_code, 404)
        self.assertTrue(ClubMembership.objects.filter(pk=other_member.pk).exists())

    def test_directory_filters_and_dashboard(self):
        tag = InterestTag.objects.create(name="Climbing")
        self.club.tags.add(tag)
        self.club.osi_verified = True
        self.club.category = "sports"
        self.club.save()
        Club.objects.create(name="Music Society")
        self.login(self.member)
        response = self.client.get(reverse("clubs:hub"), {"tab": "find", "q": "weekend", "category": "sports", "interest": "Climbing", "verified": "1"})
        self.assertContains(response, "Eagle Climbing")
        self.assertNotContains(response, "Music Society")
        response = self.client.get(reverse("clubs:hub"))
        self.assertContains(response, "Private practice")
        self.assertContains(response, "Public outing")

    def test_profile_edit_has_readonly_memberships(self):
        self.login(self.mod)
        response = self.client.get(reverse("profile_edit"))
        self.assertContains(response, "Trip Coordinator")
        self.assertNotContains(response, 'name="student_organizations"')
        self.assertNotContains(response, "Add student organizations")

    def test_delete_club_requires_exact_confirmation_and_cascades(self):
        self.login()
        response = self.client.post(self.url("delete"), {"confirmation": "wrong"})
        self.assertEqual(response.status_code, 400)
        self.assertTrue(Club.objects.filter(pk=self.club.pk).exists())
        self.client.post(self.url("delete"), {"confirmation": self.club.name})
        self.assertFalse(Club.objects.filter(pk=self.club.pk).exists())
        self.assertFalse(Event.objects.filter(pk=self.public.pk).exists())
        self.assertFalse(ClubMembership.objects.exists())

    def test_csrf_and_post_only_mutations(self):
        from django.test import Client
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.outsider)
        self.assertEqual(client.post(self.url("membership_action", "join")).status_code, 403)
        self.login(self.outsider)
        self.assertEqual(self.client.get(self.url("membership_action", "join")).status_code, 405)

    def test_empty_post_does_not_get_treated_as_unbound_form(self):
        self.login()
        response = self.client.post(reverse("clubs:create"), {})
        self.assertContains(response, "This field is required.")

    def test_site_admin_can_verify_and_assign_initial_admin_to_migrated_club(self):
        migrated = Club.objects.create(name="Migrated Society")
        ClubMembership.objects.create(club=migrated, user=self.member)
        self.admin.is_staff = self.admin.is_superuser = True
        self.admin.save()
        self.login()
        url = reverse("admin:clubs_club_change", args=[migrated.pk])
        self.assertEqual(self.client.get(url).status_code, 200)
        response = self.client.post(url, {
            "name": migrated.name, "category": "other", "join_policy": "approval",
            "osi_verified": "on", "initial_admin": self.member.pk, "_save": "Save",
        })
        self.assertEqual(response.status_code, 302)
        migrated.refresh_from_db()
        self.assertTrue(migrated.osi_verified)
        self.assertEqual(migrated.memberships.get(user=self.member).role, "admin")

    def test_removed_member_immediately_loses_private_access(self):
        services.manage_member(self.club, self.mod, self.member_membership.pk, "remove")
        self.login(self.member)
        self.assertEqual(self.client.get(reverse("event_detail", args=[self.private.pk])).status_code, 404)
        self.assertNotContains(self.client.get(self.url("detail"), {"tab": "announcements"}), "Private announcement content")


class EventAccessTests(TestCase):
    def setUp(self):
        self.admin, self.mod, self.member, self.outsider = [student(name) for name in ("admin", "mod", "member", "outsider")]
        self.club = Club.objects.create(name="Climbing")
        for user, role in ((self.admin, "admin"), (self.mod, "mod"), (self.member, "member")):
            ClubMembership.objects.create(club=self.club, user=user, role=role)
        self.private = Event.objects.create(club=self.club, host=self.mod, title="Secret practice", visibility="members",
            location="Gym", description="Members", start_time=timezone.now()+timedelta(days=2), capacity=1)
        self.public = Event.objects.create(club=self.club, host=self.mod, title="Public event", visibility="public",
            location="Gym", description="Public", start_time=timezone.now()+timedelta(days=2))

    def test_nonmember_cannot_discover_open_or_rsvp_to_private_event(self):
        self.client.force_login(self.outsider)
        self.assertNotContains(self.client.get(reverse("event_list")), "Secret practice")
        self.assertEqual(self.client.get(reverse("event_detail", args=[self.private.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("event_rsvp", args=[self.private.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse("event_cancel_rsvp", args=[self.private.pk])).status_code, 403)
        self.assertEqual(self.client.get(reverse("event_detail", args=[self.public.pk])).status_code, 200)
        self.client.post(reverse("event_rsvp", args=[self.public.pk]))
        self.assertTrue(self.public.rsvps.filter(user=self.outsider).exists())

    def test_leave_cancels_private_rsvp_and_promotes_waitlist(self):
        self.private.add_rsvp(self.member)
        self.private.add_rsvp(self.admin)
        services.leave(self.club, self.member)
        self.assertFalse(self.private.rsvps.filter(user=self.member).exists())
        self.assertEqual(self.private.rsvps.get(user=self.admin).status, "going")

    def test_form_cannot_forge_club_or_member_only_personal_event(self):
        self.client.force_login(self.member)
        data = {"title": "Forged", "category": "other", "start_time": (timezone.now()+timedelta(days=1)).strftime("%Y-%m-%dT%H:%M"),
                "location": "Gym", "description": "x", "club": self.club.pk, "visibility": "members"}
        self.client.post(reverse("event_create"), data)
        self.assertFalse(Event.objects.filter(title="Forged").exists())
        data["club"] = ""
        self.client.post(reverse("event_create"), data)
        self.assertFalse(Event.objects.filter(title="Forged").exists())

    def test_mod_creates_club_event_and_loses_access_after_demotion(self):
        self.client.force_login(self.mod)
        self.client.post(reverse("event_create"), {"title": "New club event", "category": "sports", "club": self.club.pk,
            "visibility": "members", "start_time": (timezone.now()+timedelta(days=1)).strftime("%Y-%m-%dT%H:%M"),
            "location": "Gym", "description": "x"})
        event = Event.objects.get(title="New club event")
        self.assertEqual(event.club, self.club)
        self.club.memberships.filter(user=self.mod).update(role="member")
        self.assertEqual(self.client.post(reverse("event_delete", args=[event.pk])).status_code, 403)
        self.assertEqual(self.client.get(reverse("event_edit", args=[event.pk])).status_code, 403)

    def test_admin_can_edit_other_mods_event_and_make_it_private(self):
        self.public.add_rsvp(self.outsider)
        self.client.force_login(self.admin)
        self.client.post(reverse("event_edit", args=[self.public.pk]), {
            "title": "Changed", "category": "sports", "visibility": "members",
            "start_time": (timezone.now()+timedelta(days=1)).strftime("%Y-%m-%dT%H:%M"),
            "location": "Gym", "description": "x"})
        self.public.refresh_from_db()
        self.assertEqual(self.public.title, "Changed")
        self.assertFalse(self.public.rsvps.filter(user=self.outsider).exists())

    def test_account_deletion_preserves_club_events_but_deletes_personal_events(self):
        personal = Event.objects.create(host=self.mod, title="Personal", location="Gym", description="x", start_time=timezone.now())
        self.client.force_login(self.mod)
        self.client.post(reverse("delete_account"), {"confirmation": "DELETE"})
        self.assertFalse(User.objects.filter(pk=self.mod.pk).exists())
        self.private.refresh_from_db()
        self.assertIsNone(self.private.host)
        self.assertFalse(Event.objects.filter(pk=personal.pk).exists())


class OrganizationMigrationTests(TransactionTestCase):
    def test_existing_organizations_become_memberships_and_reverse_cleanly(self):
        executor = MigrationExecutor(connection)
        latest = executor.loader.graph.leaf_nodes()
        old_targets = [("clubs", None), ("events", "0001_initial"), ("users", "0003_profile_profile_banner")]
        try:
            executor.migrate(old_targets)
            old = executor.loader.project_state([("users", "0003_profile_profile_banner")]).apps
            user = old.get_model("users", "User").objects.create(username="legacy", email="legacy@bc.edu")
            profile = old.get_model("users", "Profile").objects.create(user_id=user.pk, class_year=2028, major_1="CS")
            organization = old.get_model("users", "StudentOrganization").objects.create(name="Legacy Club")
            profile.student_organizations.add(organization)
            MigrationExecutor(connection).migrate(latest)
            club = Club.objects.get(name="Legacy Club")
            member = club.memberships.get(user_id=user.pk)
            self.assertEqual(member.role, "member")
            self.assertEqual(member.title, "")
            self.assertFalse(club.osi_verified)
            reverse_targets = [("users", "0003_profile_profile_banner"), ("clubs", "0001_initial"), ("events", "0001_initial")]
            executor = MigrationExecutor(connection)
            executor.migrate(reverse_targets)
            old = executor.loader.project_state([("users", "0003_profile_profile_banner")]).apps
            profile = old.get_model("users", "Profile").objects.get(user_id=user.pk)
            self.assertEqual(profile.student_organizations.get().name, "Legacy Club")
        finally:
            MigrationExecutor(connection).migrate(latest)
