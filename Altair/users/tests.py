from django.test import TestCase
from django.urls import reverse

from clubs.models import Club, ClubMembership
from .models import User


class ProfileClubVisibilityTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="student")
        self.viewer = User.objects.create_user(username="viewer")
        for user in (self.user, self.viewer):
            user.profile.class_year = 2028
            user.profile.major_1 = "Computer Science"
            user.profile.save()
        self.visible = ClubMembership.objects.create(
            user=self.user, club=Club.objects.create(name="Visible Society"),
            role="admin", title="President",
        )
        self.hidden = ClubMembership.objects.create(
            user=self.user, club=Club.objects.create(name="Hidden Society"),
            show_on_profile=False,
        )
        self.other = ClubMembership.objects.create(
            user=self.viewer, club=Club.objects.create(name="Other Society"),
        )
        self.client.force_login(self.user)

    def save_choices(self, choices, **extra):
        return self.client.post(reverse("profile_edit"), {
            "class_year": 2028, "major_1": "Computer Science",
            "profile_clubs": choices, **extra,
        })

    def test_editor_only_offers_own_memberships_and_restores_selection(self):
        response = self.client.get(reverse("profile_edit"))
        field = response.context["form"].fields["profile_clubs"]
        self.assertEqual(set(field.queryset), {self.visible, self.hidden})
        self.assertEqual(response.context["form"].initial["profile_clubs"], [self.visible.pk])
        self.assertContains(response, "Visible Society · President")
        self.assertContains(response, 'manage-clubs-button')

    def test_saving_selection_preserves_memberships_roles_and_other_users(self):
        self.assertRedirects(self.save_choices([self.hidden.pk]), reverse("profile"))
        self.visible.refresh_from_db()
        self.hidden.refresh_from_db()
        self.other.refresh_from_db()
        self.assertFalse(self.visible.show_on_profile)
        self.assertTrue(self.hidden.show_on_profile)
        self.assertTrue(self.other.show_on_profile)
        self.assertEqual(self.visible.role, "admin")
        self.assertEqual(self.visible.title, "President")
        self.assertEqual(self.user.club_memberships.count(), 2)
        self.assertEqual(self.client.get(reverse("profile_edit")).context["form"].initial["profile_clubs"], [self.hidden.pk])

    def test_hidden_memberships_are_absent_for_owner_and_other_viewers(self):
        for viewer in (self.user, self.viewer):
            self.client.force_login(viewer)
            response = self.client.get(reverse("student_profile", args=[self.user.pk]))
            self.assertContains(response, "Visible Society")
            self.assertNotContains(response, "Hidden Society")

    def test_can_hide_every_club(self):
        self.assertEqual(self.save_choices([]).status_code, 302)
        self.assertFalse(self.user.club_memberships.filter(show_on_profile=True).exists())

    def test_cannot_select_someone_elses_membership(self):
        response = self.save_choices([self.other.pk])
        self.assertIn("profile_clubs", response.context["form"].errors)
        self.visible.refresh_from_db()
        self.assertTrue(self.visible.show_on_profile)

    def test_invalid_profile_does_not_change_visibility(self):
        response = self.save_choices([], major_1="")
        self.assertIn("major_1", response.context["form"].errors)
        self.visible.refresh_from_db()
        self.assertTrue(self.visible.show_on_profile)

    def test_onboarding_can_choose_existing_memberships(self):
        self.user.profile.major_1 = ""
        self.user.profile.save()
        response = self.client.get(reverse("profile_edit"))
        self.assertTrue(response.context["is_onboarding"])
        self.assertContains(response, 'name="profile_clubs"')
        self.assertRedirects(self.save_choices([self.hidden.pk]), reverse("home"))


class ProfileConnectionActionsTests(TestCase):
    def setUp(self):
        from messaging.models import Connection
        self.Connection = Connection
        self.viewer = User.objects.create_user(username='viewer')
        self.target = User.objects.create_user(username='target')
        for user in (self.viewer, self.target):
            user.profile.class_year = 2028
            user.profile.major_1 = 'Computer Science'
            user.profile.save()
        self.client.force_login(self.viewer)
        self.profile_url = reverse('student_profile', args=[self.target.pk])

    def test_owner_and_unconnected_actions(self):
        self.assertContains(self.client.get(reverse('profile')), 'Edit Profile')
        response = self.client.get(self.profile_url)
        self.assertContains(response, 'Connect Now')
        self.assertNotContains(response, 'Edit Profile')
        self.assertNotContains(response, 'profile-connected')
        response = self.client.post(reverse('send_connection_request', args=[self.target.pk]), {'from_profile': '1'})
        self.assertRedirects(response, self.profile_url)
        self.assertEqual(self.Connection.objects.get().status, 'PENDING')
        self.assertContains(self.client.get(self.profile_url), 'Request Sent')
        self.client.force_login(self.target)
        self.assertContains(self.client.get(reverse('student_profile', args=[self.viewer.pk])), 'Respond to Request')

    def test_connected_profile_links_to_same_conversation(self):
        from messaging.models import Conversation
        self.Connection.objects.create(requester=self.target, receiver=self.viewer, status='ACCEPTED')
        response = self.client.get(self.profile_url)
        url = reverse('message_connection', args=[self.target.pk])
        self.assertContains(response, url)
        self.assertContains(response, 'profile-connected')
        self.assertNotContains(response, 'Connect Now')
        for _ in range(2):
            response = self.client.get(url)
            conversation = Conversation.objects.get()
            self.assertRedirects(response, reverse('conversation_detail', args=[conversation.pk]))
            self.assertEqual(set(conversation.participants.all()), {self.viewer, self.target})

    def test_message_action_rechecks_connection(self):
        url = reverse('message_connection', args=[self.target.pk])
        self.assertEqual(self.client.get(url).status_code, 403)
        connection = self.Connection.objects.create(requester=self.viewer, receiver=self.target, status='ACCEPTED')
        connection.delete()
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.get(url).status_code, 302)


class ProfilePrivacyTests(TestCase):
    def setUp(self):
        from .models import InterestTag
        self.owner = User.objects.create_user(username='privateowner', first_name='Private', last_name='Student')
        self.viewer = User.objects.create_user(username='visitor')
        for user in (self.owner, self.viewer):
            user.profile.class_year = 2028
            user.profile.major_1 = 'Mathematics'
            user.profile.save()
        profile = self.owner.profile
        profile.visibility = 'connections'
        profile.bio = 'Hidden biography example'
        profile.profile_picture = 'profile_pictures/private-photo.jpg'
        profile.profile_banner = 'profile_banners/private-banner.jpg'
        profile.save()
        profile.interests.add(InterestTag.objects.create(name='Secret hobby'))
        ClubMembership.objects.create(user=self.owner, club=Club.objects.create(name='Hidden club'))
        self.url = reverse('student_profile', args=[self.owner.pk])
        self.client.force_login(self.viewer)

    def test_private_profile_redacts_content_for_nonconnections_and_pending_requests(self):
        from messaging.models import Connection
        for pending in (False, True):
            if pending:
                Connection.objects.create(requester=self.viewer, receiver=self.owner)
            page = self.client.get(self.url)
            self.assertEqual(page.status_code, 200)
            for visible in ('Private Student', '2028', 'Mathematics', 'This account is only viewable to connections.'):
                self.assertContains(page, visible)
            for hidden in ('Hidden biography example', 'private-photo.jpg', 'private-banner.jpg', 'Secret hobby', 'Hidden club'):
                self.assertNotContains(page, hidden)
            self.assertContains(page, 'Request Sent' if pending else 'Connect Now')
            self.assertEqual(page.context['profile_clubs'], [])

    def test_owner_and_connections_see_full_profile_and_removal_revokes_access(self):
        from messaging.models import Connection
        self.client.force_login(self.owner)
        self.assertContains(self.client.get(self.url), 'Hidden biography example')
        self.client.force_login(self.viewer)
        for requester, receiver in ((self.owner, self.viewer), (self.viewer, self.owner)):
            connection = Connection.objects.create(requester=requester, receiver=receiver, status='ACCEPTED')
            page = self.client.get(self.url)
            self.assertContains(page, 'Hidden biography example')
            self.assertContains(page, 'private-photo.jpg')
            self.assertContains(page, 'Hidden club')
            connection.delete()
            self.assertNotContains(self.client.get(self.url), 'Hidden biography example')

    def test_settings_persist_validate_and_only_update_current_user(self):
        self.client.force_login(self.owner)
        settings = reverse('account_settings')
        self.assertContains(self.client.get(settings), 'Only connections can view profile')
        response = self.client.post(settings, {'visibility': 'all', 'picture_visibility': 'connections',
                                               'user': self.viewer.pk})
        self.assertRedirects(response, settings)
        self.owner.profile.refresh_from_db()
        self.assertEqual(self.owner.profile.visibility, 'all')
        self.assertEqual(self.owner.profile.picture_visibility, 'connections')
        self.assertEqual(self.client.post(settings, {'visibility': 'invalid', 'picture_visibility': 'all'}).status_code, 400)
        self.owner.profile.refresh_from_db()
        self.assertEqual(self.owner.profile.visibility, 'all')
        self.client.force_login(self.viewer)
        self.assertContains(self.client.get(self.url), 'Hidden biography example')
        self.assertEqual(self.viewer.profile.visibility, 'all')

    def test_privacy_post_requires_csrf_and_login(self):
        from django.test import Client
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.owner)
        self.assertEqual(client.post(reverse('account_settings'), {'visibility': 'all'}).status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 302)
        self.assertEqual(self.client.post(reverse('account_settings'), {'visibility': 'all'}).status_code, 302)


from django.core.management import call_command
from django.test import override_settings
from django.urls import reverse


@override_settings(DEBUG=True, DEV_LOGIN_ENABLED=True)
class DevLoginTests(TestCase):
    def setUp(self):
        from .models import User

        self.fake = User.objects.create_user("fake", email="fake@example.com", first_name="Fake")
        self.real = User.objects.create_user("real", email="real@bc.edu")

    def test_landing_lists_only_fake_students(self):
        response = self.client.get(reverse("landing"))
        self.assertContains(response, "Developer login")
        self.assertEqual(response.context["dev_login_users"], [self.fake])

    def test_signs_in_as_fake_student(self):
        response = self.client.post(reverse("dev_login"), {"user_id": self.fake.pk})
        self.assertRedirects(response, reverse("home"), fetch_redirect_response=False)
        self.assertEqual(int(self.client.session["_auth_user_id"]), self.fake.pk)

    def test_cannot_sign_in_as_real_account(self):
        response = self.client.post(reverse("dev_login"), {"user_id": self.real.pk})
        self.assertEqual(response.status_code, 404)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_get_is_not_allowed(self):
        self.assertEqual(self.client.get(reverse("dev_login")).status_code, 405)

    @override_settings(DEBUG=False)
    def test_off_when_debug_is_off(self):
        response = self.client.post(reverse("dev_login"), {"user_id": self.fake.pk})
        self.assertEqual(response.status_code, 404)
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertNotContains(self.client.get(reverse("landing")), "Developer login")


@override_settings(DEBUG=True)
class SeedDemoTests(TestCase):
    def test_seeds_and_resets_without_touching_real_accounts(self):
        from io import StringIO

        from clubs.models import Club
        from .models import User

        real = User.objects.create_user("real", email="real@bc.edu")
        Club.objects.create(name="Real Club", creator=real)
        call_command("seed_demo", stdout=StringIO(), stderr=StringIO())
        fakes = User.objects.filter(email__endswith="@example.com")
        self.assertGreater(fakes.count(), 10)
        self.assertTrue(all(u.profile.is_complete for u in fakes))
        self.assertFalse(any(u.has_usable_password() for u in fakes))

        call_command("seed_demo", "--reset", stdout=StringIO(), stderr=StringIO())
        self.assertTrue(User.objects.filter(pk=real.pk).exists())
        self.assertTrue(Club.objects.filter(name="Real Club").exists())
        self.assertEqual(Club.objects.exclude(name="Real Club").count(), 8)

        # Every seeded student can load the home page
        for user in User.objects.filter(email__endswith="@example.com")[:5]:
            self.client.force_login(user)
            self.assertEqual(self.client.get(reverse("home")).status_code, 200)

    @override_settings(DEBUG=False)
    def test_refuses_when_debug_is_off(self):
        from django.core.management.base import CommandError

        with self.assertRaises(CommandError):
            call_command("seed_demo")


class InterestCatalogTests(TestCase):
    def test_loader_preserves_existing_ids_and_selections_and_is_repeatable(self):
        from io import StringIO
        from django.core.management import call_command
        from .models import InterestTag

        custom = InterestTag.objects.create(pk=1, name="Custom interest")
        existing = InterestTag.objects.create(pk=5000, name="Computer Science")
        user = User.objects.create_user(username="catalog-test")
        user.profile.interests.add(custom, existing)
        for _ in range(2):
            call_command("load_interest_tags", stdout=StringIO())
        self.assertEqual(InterestTag.objects.get(name="Computer Science").pk, 5000)
        self.assertEqual(set(user.profile.interests.values_list("pk", flat=True)), {1, 5000})
        self.assertTrue(InterestTag.objects.filter(name="Mathematics").exists())
        self.assertEqual(User.objects.count(), 1)
