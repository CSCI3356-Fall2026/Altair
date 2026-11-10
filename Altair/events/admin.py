from django.contrib import admin

from .models import RSVP, Event, SignupSlot


@admin.register(Event)
class EventAdmin(admin.ModelAdmin):
    list_display = ["title", "category", "start_time", "location", "host", "capacity"]
    list_filter = ["category"]
    search_fields = ["title", "location"]


@admin.register(RSVP)
class RSVPAdmin(admin.ModelAdmin):
    list_display = ["event", "user", "status", "created_at"]
    list_filter = ["status"]


@admin.register(SignupSlot)
class SignupSlotAdmin(admin.ModelAdmin):
    list_display = ["item", "event", "claimed_by"]
