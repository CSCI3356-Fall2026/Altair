"""Who can see a student's profile picture.

Students can limit their picture to their connections (Profile.picture_visibility). Everyone else sees
their initials instead, everywhere a picture appears: profiles, chats, member lists, notifications, and
so on. Templates use the `picture_url` filter in users/templatetags/profile_privacy.py; Python code
building avatar data calls visible_picture_url().
"""
from messaging.permissions import connected_user_ids


def _connected_ids(viewer):
    # A page can show dozens of avatars, so look the viewer's connections up once per request
    # (the viewer is request.user, one object for the whole request).
    cached = getattr(viewer, "_picture_connected_ids", None)
    if cached is None:
        cached = connected_user_ids(viewer)
        viewer._picture_connected_ids = cached
    return cached


def can_see_picture(viewer, person):
    profile = getattr(person, "profile", None)
    if profile is None or not profile.profile_picture:
        return False
    if profile.picture_visibility != profile.PictureVisibility.CONNECTIONS:
        return True
    if viewer is None or not viewer.is_authenticated:
        return False
    return viewer.pk == person.pk or person.pk in _connected_ids(viewer)


def visible_picture_url(viewer, person):
    """The picture's URL if this viewer may see it, else "" so the caller falls back to initials."""
    return person.profile.profile_picture.url if person and can_see_picture(viewer, person) else ""
