from django.urls import path
from . import views, chat_views

app_name = "clubs"
urlpatterns = [
    path("", views.hub, name="hub"),
    path("create/", views.create, name="create"),
    path("<slug:slug>/chat/", chat_views.chat, name="chat"),
    path("<slug:slug>/chat/poll/", chat_views.poll, name="chat_poll"),
    path("<slug:slug>/chat/messages/<int:pk>/pin/", chat_views.pin, name="chat_pin"),
    path("<slug:slug>/chat/messages/<int:pk>/react/", chat_views.react, name="chat_react"),
    path("<slug:slug>/chat/reactions/", chat_views.reactions, name="chat_reactions"),
    path("<slug:slug>/chat/read/", chat_views.mark_read, name="chat_read"),
    path("<slug:slug>/", views.detail, name="detail"),
    path("<slug:slug>/membership/<str:action>/", views.membership_action, name="membership_action"),
    path("<slug:slug>/manage/osi/apply/", views.apply_osi, name="apply_osi"),
    path("<slug:slug>/manage/", views.manage, name="manage"),
    path("<slug:slug>/requests/<int:pk>/", views.review_request, name="review_request"),
    path("<slug:slug>/members/<int:pk>/", views.member_action, name="member_action"),
    path("<slug:slug>/delete/", views.delete, name="delete"),
    path("<slug:slug>/announcements/new/", views.announcement_edit, name="announcement_create"),
    path("<slug:slug>/announcements/<int:pk>/edit/", views.announcement_edit, name="announcement_edit"),
    path("<slug:slug>/announcements/<int:pk>/delete/", views.announcement_delete, name="announcement_delete"),
]
