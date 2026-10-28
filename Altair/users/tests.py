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
        self.assertContains(response, 'class="manage-clubs-button"')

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
