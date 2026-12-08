from django.contrib import admin

from .models import Notification


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ("recipient", "application_reference", "event_type", "is_read", "created_at")
    list_filter = ("event_type", "is_read")
    search_fields = ("recipient__username", "application_reference", "title")
    readonly_fields = ("id", "created_at")
