from django.contrib import admin

from .models import Block, Connection, Conversation, Message


@admin.register(Connection)
class ConnectionAdmin(admin.ModelAdmin):
    list_display = ("requester", "receiver", "status", "created_at")
    list_filter = ("status",)
    search_fields = ("requester__username", "receiver__username", "request_note")


@admin.register(Block)
class BlockAdmin(admin.ModelAdmin):
    list_display = ("blocker", "blocked", "created_at")
    search_fields = ("blocker__username", "blocked__username")


class MessageInline(admin.TabularInline):
    model = Message
    extra = 0
    readonly_fields = ("sender", "content", "is_read", "timestamp")


@admin.register(Conversation)
class ConversationAdmin(admin.ModelAdmin):
    list_display = ("__str__", "updated_at")
    inlines = [MessageInline]


@admin.register(Message)
class MessageAdmin(admin.ModelAdmin):
    list_display = ("sender", "conversation", "timestamp", "is_read")
    list_filter = ("is_read",)
    search_fields = ("content", "sender__username")
