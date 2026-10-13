from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import InterestTag, User

admin.site.register(User, UserAdmin)

@admin.register(InterestTag)
class InterestTagAdmin(admin.ModelAdmin):
    list_display = ["name"]
    search_fields = ["name"]