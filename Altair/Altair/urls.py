"""
URL configuration for Altair project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.1/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import include, path

from django.conf import settings
from django.conf.urls.static import static

from landing import views as landing_views
from feed import views as feed_views

from users import dev_login, views as user_views

urlpatterns = [
    path("", landing_views.home, name="landing"),
    path("home/", feed_views.home, name="home"),
    path("profile/", user_views.profile_view, name="profile"),
    path("profile/edit/", user_views.profile_edit, name="profile_edit"),
    path(
        "profiles/<int:user_id>/",
        user_views.profile_view,
        name="student_profile",
    ),
    path("events/", include("events.urls")),
    path("clubs/", include("clubs.urls")),
    path("messages/", include("messaging.urls")),
    path("marketplace/", include("marketplace.urls")),
    path("notifications/", include("notifications.urls")),
    path("dev-login/", dev_login.dev_login, name="dev_login"),
    path("admin/", admin.site.urls),
    path("accounts/", include("allauth.urls")),
    path(
        "settings/",
        user_views.account_settings,
        name="account_settings",
    ),
    path(
        "settings/delete/",
        user_views.delete_account,
        name="delete_account",
    ),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
