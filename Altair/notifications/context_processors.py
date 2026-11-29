def notifications_badge(request):
    """Number of unread notifications, shown on the sidebar's Notifications link."""
    user = getattr(request, "user", None)
    if not user or not user.is_authenticated:
        return {}
    return {"notifications_badge": user.notifications.filter(is_read=False).count()}
