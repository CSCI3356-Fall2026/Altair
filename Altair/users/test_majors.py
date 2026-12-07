from django.test import TestCase

from .forms import ProfileForm
from .majors import MAJORS, MAJORS_BY_SCHOOL, official_major
from .models import User


class MajorListTests(TestCase):
    def test_lookup_ignores_case_and_extra_spaces(self):
        self.assertEqual(official_major("  computer   science "), "Computer Science")
        self.assertEqual(official_major("undeclared"), "Undeclared")

    def test_unknown_major_is_not_found(self):
        self.assertIsNone(official_major("Comp Sci"))

    def test_each_major_is_listed_once(self):
        all_majors = [major for majors in MAJORS_BY_SCHOOL.values() for major in majors]
        self.assertEqual(len(all_majors), len(MAJORS))


class ProfileMajorTests(TestCase):
    def setUp(self):
        self.profile = User.objects.create_user(username="student", email="student@bc.edu").profile

    def form(self, major_1, major_2=""):
        year = ProfileForm(instance=self.profile).fields["class_year"].choices[1][0]
        return ProfileForm({"class_year": year, "major_1": major_1, "major_2": major_2}, instance=self.profile)

    def test_saves_bc_spelling(self):
        form = self.form("finance", "economics")

        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["major_1"], "Finance")
        self.assertEqual(form.cleaned_data["major_2"], "Economics")

    def test_rejects_major_not_on_the_list(self):
        form = self.form("Comp Sci")

        self.assertFalse(form.is_valid())
        self.assertIn("major_1", form.errors)

    def test_undeclared_only_allowed_as_first_major(self):
        self.assertTrue(self.form("Undeclared").is_valid())
        self.assertIn("major_2", self.form("Finance", "Undeclared").errors)

    def test_second_major_is_optional(self):
        form = self.form("Nursing")

        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["major_2"], "")

    def test_same_major_twice_is_rejected(self):
        self.assertIn("major_2", self.form("Finance", "finance").errors)

    def test_boxes_suggest_bc_majors(self):
        html = str(ProfileForm(instance=self.profile)["major_1"])

        self.assertIn('list="major_1-options"', html)
        self.assertIn('<datalist id="major_1-options">', html)
        self.assertIn('value="Computer Science"', html)
        self.assertIn('value="Undeclared"', html)
        self.assertNotIn('value="Undeclared"', str(ProfileForm(instance=self.profile)["major_2"]))
