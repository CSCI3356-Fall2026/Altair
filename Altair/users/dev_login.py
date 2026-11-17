"""Sign in as a fake student without Google, for local testing only.

Fake students are users whose email ends in FAKE_EMAIL_DOMAIN (created by
`python manage.py seed_demo`). Real accounts can never be signed into this way,
and everything here is off unless settings.DEV_LOGIN_ENABLED (DEBUG) is true.
"""
from django.conf import settings
from django.contrib.auth import get_user_model, login
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_POST

FAKE_EMAIL_DOMAIN = "example.com"


def is_enabled():
    return settings.DEBUG and getattr(settings, "DEV_LOGIN_ENABLED", False)


def fake_users():
    return get_user_model().objects.filter(email__iendswith="@" + FAKE_EMAIL_DOMAIN, is_active=True)


def dev_login_users():
    """Fake students to list on the landing page, or nothing when dev login is off."""
    if not is_enabled():
        return []
    return list(fake_users().select_related("profile").order_by("first_name", "last_name", "username"))


@require_POST
def dev_login(request):
    if not is_enabled():
        raise Http404
    user = get_object_or_404(fake_users(), pk=request.POST.get("user_id"))
    login(request, user, backend="django.contrib.auth.backends.ModelBackend")
    return redirect("home")
