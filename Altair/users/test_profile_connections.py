from django.test import TestCase
from django.urls import reverse
from messaging.models import Block, Connection
from users.models import User


class ProfileConnectionsTests(TestCase):
    def student(self, name):
        user = User.objects.create_user(username=name, first_name=name, email=f'{name}@example.com')
        user.profile.class_year = 2028
        user.profile.major_1 = 'Mathematics'
        user.profile.save()
        return user

    def setUp(self):
        self.viewer = self.student('Viewer')
        self.target = self.student('Target')
        self.mutuals = [self.student(f'Friend{i}') for i in range(5)]
        for user in self.mutuals:
            Connection.objects.create(requester=self.viewer, receiver=user, status='ACCEPTED')
            Connection.objects.create(requester=user, receiver=self.target, status='ACCEPTED')
        self.client.force_login(self.viewer)
        self.url = reverse('student_profile', args=[self.target.pk])

    def test_count_preview_expansion_and_avatars(self):
        self.mutuals[0].profile.profile_picture = 'profile_pictures/friend.jpg'
        self.mutuals[0].profile.save()
        Connection.objects.create(requester=self.viewer, receiver=self.target, status='PENDING')
        response = self.client.get(self.url)
        self.assertEqual(response.context['connection_count'], 5)
        self.assertEqual(len(response.context['mutual_connections']), 5)
        self.assertContains(response, 'See all 5 mutual connections')
        self.assertContains(response, 'profile_pictures/friend.jpg')
        html = response.content.decode()
        preview, expanded = html.split('<details class="mutual-expand">')
        self.assertEqual(preview.count('class="mutual-link"'), 3)
        self.assertEqual(expanded.count('class="mutual-link"'), 2)
        self.assertLess(html.index('class="profile-card connections-card"'), html.index('id="organizations-heading"'))

    def test_own_profile_only_shows_count(self):
        for url in [reverse('profile'), reverse('student_profile', args=[self.viewer.pk])]:
            response = self.client.get(url)
            self.assertEqual(response.context['connection_count'], 5)
            self.assertNotContains(response, 'mutual-connections')

    def test_zero_mutuals_and_no_expansion_for_three(self):
        Connection.objects.filter(requester=self.viewer).delete()
        response = self.client.get(self.url)
        self.assertContains(response, 'No mutual connections yet.')
        for user in self.mutuals[:3]:
            Connection.objects.create(requester=user, receiver=self.viewer, status='ACCEPTED')
        response = self.client.get(self.url)
        self.assertEqual(len(response.context['mutual_connections']), 3)
        self.assertNotContains(response, '<details')

    def test_private_profile_does_not_expose_connections(self):
        self.target.profile.visibility = 'connections'
        self.target.profile.save()
        response = self.client.get(self.url)
        self.assertNotContains(response, 'class="profile-card connections-card"')
        self.assertEqual(response.context['mutual_connections'], [])

    def test_blocked_and_inactive_mutuals_are_not_listed(self):
        Block.objects.create(blocker=self.mutuals[0], blocked=self.viewer)
        self.mutuals[1].is_active = False
        self.mutuals[1].save()
        response = self.client.get(self.url)
        self.assertEqual(list(response.context['mutual_connections']), self.mutuals[2:])

    def test_mutuals_use_find_and_connect_ranking(self):
        from messaging.suggestions import rank_students
        from users.models import InterestTag
        tags = [InterestTag.objects.create(name=name) for name in ['Chess', 'Hiking']]
        self.viewer.profile.interests.add(*tags)
        self.mutuals[4].profile.interests.add(*tags)
        self.mutuals[3].profile.interests.add(tags[0])
        response = self.client.get(self.url)
        ranked = response.context['mutual_connections']
        self.assertEqual([user.pk for user in ranked],
                         [user.pk for user in rank_students(self.viewer, self.mutuals)])
        self.assertEqual(ranked[:2], [self.mutuals[4], self.mutuals[3]])
        preview = response.content.decode().split('<details class="mutual-expand">')[0]
        self.assertIn('Friend4', preview)
        self.assertIn('Friend3', preview)


class ProfileBlockTests(TestCase):
    """Issue #14: you can block a student from their profile without being connected."""

    def student(self, name, visibility=None):
        user = User.objects.create_user(username=name, first_name=name, email=f'{name}@example.com')
        user.profile.class_year = 2028
        user.profile.major_1 = 'Mathematics'
        if visibility:
            user.profile.visibility = visibility
        user.profile.save()
        return user

    def setUp(self):
        self.viewer = self.student('Viewer')
        self.client.force_login(self.viewer)

    def block_link(self, user):
        profile_url = reverse('student_profile', args=[user.pk])
        return f"{reverse('block_user', args=[user.pk])}?next={profile_url}"

    def test_block_from_a_stranger_profile(self):
        stranger = self.student('Stranger')
        profile_url = reverse('student_profile', args=[stranger.pk])
        self.assertContains(self.client.get(profile_url), f'href="{self.block_link(stranger)}"')

        # The confirmation page sends Cancel back to their profile
        confirm = self.client.get(reverse('block_user', args=[stranger.pk]), {'next': profile_url})
        self.assertContains(confirm, f'href="{profile_url}" class="btn-outline">Cancel')

        response = self.client.post(reverse('block_user', args=[stranger.pk]))
        self.assertRedirects(response, reverse('inbox'))
        self.assertTrue(Block.objects.filter(blocker=self.viewer, blocked=stranger).exists())
        self.assertEqual(self.client.get(profile_url).status_code, 404)

    def test_block_shows_on_connections_only_and_pending_profiles(self):
        private = self.student('Private', visibility='connections')
        pending = self.student('Pending')
        Connection.objects.create(requester=self.viewer, receiver=pending, status='PENDING')
        for user in (private, pending):
            self.assertContains(self.client.get(reverse('student_profile', args=[user.pk])),
                                f'href="{self.block_link(user)}"')

    def test_no_block_button_on_your_own_profile(self):
        response = self.client.get(reverse('student_profile', args=[self.viewer.pk]))
        self.assertNotContains(response, 'block-button')

    def test_cancel_ignores_links_to_other_sites(self):
        other = self.student('Other')
        confirm = self.client.get(reverse('block_user', args=[other.pk]), {'next': 'https://evil.example.com/'})
        self.assertContains(confirm, f'href="{reverse("inbox")}" class="btn-outline">Cancel')
