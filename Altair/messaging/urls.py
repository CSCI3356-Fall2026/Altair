from django.urls import path
from . import views

urlpatterns = [
    path("", views.inbox, name="inbox"),
    path("with/<int:user_id>/", views.message_connection, name="message_connection"),
    path("connect/<int:receiver_id>/", views.send_connection_request, name="send_connection_request"),
    path("request/<int:connection_id>/respond/", views.respond_connection_request, name="respond_connection_request"),
    path("request/<int:connection_id>/cancel/", views.cancel_connection_request, name="cancel_connection_request"),
    path("connection/<int:user_id>/remove/", views.remove_connection, name="remove_connection"),
    path("block/<int:user_id>/", views.block_user, name="block_user"),
    path("block/<int:user_id>/undo/", views.unblock_user, name="unblock_user"),
    path("conversation/<int:conversation_id>/", views.conversation_detail, name="conversation_detail"),
    path("conversation/<int:conversation_id>/poll/", views.conversation_poll, name="conversation_poll"),
    path("conversation/<int:conversation_id>/messages/<int:message_id>/react/", views.message_react, name="message_react"),
    path("conversation/<int:conversation_id>/reactions/", views.conversation_reactions, name="conversation_reactions"),
]
