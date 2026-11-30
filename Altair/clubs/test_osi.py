from django.core.exceptions import PermissionDenied, ValidationError
from django.test import TestCase
from django.urls import reverse

from .models import Club, ClubMembership
from .services import apply_for_osi_verification, review_osi_application
from .tests import student


class OSIVerificationTests(TestCase):
    def setUp(self):
        self.leader = student('leader')
        self.club = Club.objects.create(name='Test club')
        ClubMembership.objects.create(club=self.club, user=self.leader, role='admin')
        self.members = [student(f'member{i}') for i in range(9)]
        for user in self.members:
            ClubMembership.objects.create(club=self.club, user=user)
        self.reviewer = student('reviewer')
        self.reviewer.is_staff = self.reviewer.is_superuser = True
        self.reviewer.save()
        self.client.force_login(self.leader)
        self.url = reverse('clubs:apply_osi', args=[self.club.slug])
        self.manage_url = reverse('clubs:manage', args=[self.club.slug])

    def apply(self):
        return apply_for_osi_verification(self.club, self.leader, True)

    def test_submission_requires_assertion_and_does_not_verify(self):
        self.client.post(self.url, {})
        self.assertFalse(self.club.osi_applications.exists())
        self.client.post(self.url, {'asserted_osi_verified': 'on'})
        application = self.club.osi_applications.get()
        self.assertEqual(application.applicant, self.leader)
        self.assertTrue(application.asserted_osi_verified)
        self.assertEqual(application.member_count_at_submission, 10)
        self.club.refresh_from_db()
        self.assertFalse(self.club.osi_verified)
        self.assertContains(self.client.get(self.manage_url), 'awaiting administrator review')
        self.client.post(self.url, {'asserted_osi_verified': 'on'})
        self.assertEqual(self.club.osi_applications.count(), 1)

    def test_membership_threshold_enforced_on_server(self):
        self.club.memberships.filter(user=self.members[0]).delete()
        response = self.client.post(self.url, {'asserted_osi_verified': 'on'}, follow=True)
        self.assertContains(response, 'at least 10 members')
        self.assertFalse(self.club.osi_applications.exists())

    def test_only_leadership_can_apply_and_post_required(self):
        self.assertEqual(self.client.get(self.url).status_code, 405)
        for user in [self.members[0], self.reviewer]:
            self.client.force_login(user)
            self.assertEqual(self.client.post(self.url, {'asserted_osi_verified': 'on'}).status_code, 403)
        self.club.memberships.filter(user=self.members[0]).update(role='mod')
        self.client.force_login(self.members[0])
        self.client.post(self.url, {'asserted_osi_verified': 'on'})
        self.assertEqual(self.club.osi_applications.get().applicant, self.members[0])

    def test_approval_after_membership_drops_and_existing_verification(self):
        application = self.apply()
        self.club.memberships.exclude(user=self.leader).delete()
        self.assertTrue(review_osi_application(application, self.reviewer, True))
        self.club.refresh_from_db()
        application.refresh_from_db()
        self.assertTrue(self.club.osi_verified)
        self.assertEqual(application.reviewer, self.reviewer)
        self.assertIsNotNone(application.reviewed_at)
        self.assertContains(self.client.get(self.manage_url), '✓ OSI verified')
        with self.assertRaises(ValidationError):
            self.apply()
        self.assertFalse(review_osi_application(application, self.reviewer, False))

    def test_decline_allows_reapplication_and_requires_site_permissions(self):
        application = self.apply()
        with self.assertRaises(PermissionDenied):
            review_osi_application(application, self.leader, True)
        review_osi_application(application, self.reviewer, False)
        self.club.refresh_from_db()
        self.assertFalse(self.club.osi_verified)
        self.assertContains(self.client.get(self.manage_url), 'previous application was declined')
        self.assertNotEqual(self.apply().pk, application.pk)

    def test_admin_review_action(self):
        application = self.apply()
        self.client.force_login(self.reviewer)
        url = reverse('admin:clubs_osiverificationapplication_changelist')
        self.assertContains(self.client.get(url), self.club.name)
        self.client.post(url, {'action': 'approve', '_selected_action': [application.pk]})
        self.club.refresh_from_db()
        self.assertTrue(self.club.osi_verified)

    def test_detail_accept_button_updates_application_and_club(self):
        application = self.apply()
        self.client.force_login(self.reviewer)
        url = reverse('admin:clubs_osiverificationapplication_change', args=[application.pk])
        self.assertContains(self.client.get(url), 'Accept application')
        response = self.client.post(url, {'_accept': 'Accept application'}, follow=True)
        self.assertContains(response, 'Application accepted.')
        self.assertNotContains(response, 'name="_accept"')
        application.refresh_from_db()
        self.club.refresh_from_db()
        self.assertEqual(application.status, 'approved')
        self.assertEqual(application.reviewer, self.reviewer)
        self.assertTrue(self.club.osi_verified)
        self.client.post(url, {'_reject': 'Reject application'})
        application.refresh_from_db()
        self.assertEqual(application.status, 'approved')

    def test_detail_reject_button(self):
        application = self.apply()
        self.client.force_login(self.reviewer)
        url = reverse('admin:clubs_osiverificationapplication_change', args=[application.pk])
        self.assertContains(self.client.get(url), 'Reject application')
        self.client.post(url, {'_reject': 'Reject application'})
        application.refresh_from_db()
        self.club.refresh_from_db()
        self.assertEqual(application.status, 'declined')
        self.assertIsNotNone(application.reviewed_at)
        self.assertFalse(self.club.osi_verified)

    def test_detail_review_requires_club_permission(self):
        from django.contrib.auth.models import Permission
        application = self.apply()
        self.reviewer.is_superuser = False
        self.reviewer.save()
        self.reviewer.user_permissions.add(Permission.objects.get(codename='change_osiverificationapplication'))
        self.client.force_login(self.reviewer)
        url = reverse('admin:clubs_osiverificationapplication_change', args=[application.pk])
        self.assertNotContains(self.client.get(url), 'name="_accept"')
        self.assertEqual(self.client.post(url, {'_accept': 'Accept application'}).status_code, 403)
        application.refresh_from_db()
        self.assertEqual(application.status, 'pending')
