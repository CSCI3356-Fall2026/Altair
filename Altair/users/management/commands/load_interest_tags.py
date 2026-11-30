"""Load the interest catalog without demo data or changes to existing tags."""
import json
from pathlib import Path

from django.core.management.base import BaseCommand
from django.db import transaction

from users.models import InterestTag


class Command(BaseCommand):
    help = "Add missing interest tags by name, preserving existing tags and selections."

    @transaction.atomic
    def handle(self, *args, **options):
        fixture = Path(__file__).resolve().parents[2] / "fixtures" / "interest_tags.json"
        records = json.loads(fixture.read_text())
        created = 0
        for record in records:
            _, added = InterestTag.objects.get_or_create(name=record["fields"]["name"])
            created += added
        self.stdout.write(self.style.SUCCESS(f"Added {created} interest tags."))
