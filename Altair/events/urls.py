from django.urls import path

from . import views

urlpatterns = [
    path("", views.event_list, name="event_list"),
    path("new/", views.event_create, name="event_create"),
    path("<int:pk>/", views.event_detail, name="event_detail"),
    path("<int:pk>/edit/", views.event_edit, name="event_edit"),
    path("<int:pk>/rsvp/", views.event_rsvp, name="event_rsvp"),
    path("<int:pk>/cancel/", views.event_cancel_rsvp, name="event_cancel_rsvp"),
    path("<int:pk>/delete/", views.event_delete, name="event_delete"),
]
