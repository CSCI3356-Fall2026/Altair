from datetime import timedelta

from django import template
from django.utils import timezone
from django.utils.dateformat import format as date_format

register = template.Library()


@register.filter
def initials(user):
    """Two-letter avatar text, e.g. "Colin McKay" -> "CM"."""
    letters = (user.first_name[:1] + user.last_name[:1]) or user.username[:2]
    return letters.upper()


@register.filter
def day_label(value):
    """Chat divider label: Today, Yesterday, or a short date."""
    day = timezone.localtime(value).date()
    today = timezone.localdate()
    if day == today:
        return "Today"
    if day == today - timedelta(days=1):
        return "Yesterday"
    return date_format(timezone.localtime(value), "l, M j")


@register.filter
def short_time(value):
    """Compact inbox timestamp: 5m, 2h, Yesterday, Mon, or Oct 3."""
    now = timezone.now()
    delta = now - value
    if delta < timedelta(minutes=1):
        return "now"
    if delta < timedelta(hours=1):
        return f"{delta.seconds // 60}m"
    local = timezone.localtime(value)
    if local.date() == timezone.localdate():
        return f"{delta.seconds // 3600}h"
    if local.date() == timezone.localdate() - timedelta(days=1):
        return "Yesterday"
    if delta < timedelta(days=7):
        return date_format(local, "D")
    return date_format(local, "M j")


@register.inclusion_tag("messaging/blocked_students.html", takes_context=True)
def blocked_students(context):
    """The "Blocked students" card on the Settings page, with an Unblock button for each."""
    from messaging.models import Block

    request = context["request"]
    blocks = Block.objects.filter(blocker=request.user).select_related("blocked__profile")
    return {"blocks": blocks, "csrf_token": context.get("csrf_token")}
