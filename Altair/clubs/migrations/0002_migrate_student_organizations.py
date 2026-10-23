from django.db import migrations
from django.utils.text import slugify


def forwards(apps, schema_editor):
    alias = schema_editor.connection.alias
    Organization = apps.get_model("users", "StudentOrganization")
    Club = apps.get_model("clubs", "Club")
    Membership = apps.get_model("clubs", "ClubMembership")
    for organization in Organization.objects.using(alias).all():
        club, _ = Club.objects.using(alias).get_or_create(
            name=organization.name,
            defaults={"slug": f"{slugify(organization.name)[:140] or 'club'}-{organization.pk}",
                      "join_policy": "approval"},
        )
        Membership.objects.using(alias).bulk_create([
            Membership(club_id=club.pk, user_id=profile.user_id, role="member")
            for profile in organization.profiles.using(alias).all()
        ], ignore_conflicts=True)


def backwards(apps, schema_editor):
    alias = schema_editor.connection.alias
    Organization = apps.get_model("users", "StudentOrganization")
    Profile = apps.get_model("users", "Profile")
    Club = apps.get_model("clubs", "Club")
    for club in Club.objects.using(alias).all():
        organization, _ = Organization.objects.using(alias).get_or_create(name=club.name)
        user_ids = club.memberships.using(alias).values_list("user_id", flat=True)
        for profile in Profile.objects.using(alias).filter(user_id__in=user_ids):
            profile.student_organizations.add(organization)


class Migration(migrations.Migration):
    dependencies = [("clubs", "0001_initial")]
    operations = [migrations.RunPython(forwards, backwards)]
