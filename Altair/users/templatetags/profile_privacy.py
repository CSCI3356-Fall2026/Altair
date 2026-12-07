from django import template

from users.privacy import visible_picture_url

register = template.Library()


@register.filter
def picture_url(person, viewer):
    """{{ person|picture_url:request.user }}: their picture's URL, or "" when it's hidden from this viewer."""
    return visible_picture_url(viewer, person)
