import json
from pathlib import Path

from django.test import SimpleTestCase

from .views import CLUB_CATEGORY_INTERESTS, EVENT_CATEGORY_INTERESTS


class InterestMappingTests(SimpleTestCase):
    def test_every_mapped_interest_exists(self):
        fixture = Path(__file__).resolve().parent.parent / "users" / "fixtures" / "interest_tags.json"
        names = {row["fields"]["name"] for row in json.loads(fixture.read_text())}
        for mapping in (EVENT_CATEGORY_INTERESTS, CLUB_CATEGORY_INTERESTS):
            for category, interests in mapping.items():
                self.assertEqual(set(interests) - names, set(), category)

    def test_fixture_names_are_unique(self):
        fixture = Path(__file__).resolve().parent.parent / "users" / "fixtures" / "interest_tags.json"
        rows = json.loads(fixture.read_text())
        names = [row["fields"]["name"].casefold() for row in rows]
        self.assertEqual(len(names), len(set(names)))
        self.assertEqual(len({row["pk"] for row in rows}), len(rows))
