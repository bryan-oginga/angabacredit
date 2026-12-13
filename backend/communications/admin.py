from django.contrib import admin

from communications.models import MessageTemplate, PlatformNotificationLog


@admin.register(MessageTemplate)
class MessageTemplateAdmin(admin.ModelAdmin):
    list_display = ("name", "event_key", "is_automated", "is_active", "updated_at")
    list_filter = ("is_automated", "is_active")
    search_fields = ("name", "event_key")


@admin.register(PlatformNotificationLog)
class PlatformNotificationLogAdmin(admin.ModelAdmin):
    list_display = ("event", "client", "channel", "status", "created_at")
    list_filter = ("status", "channel", "event")
    search_fields = ("event", "recipient_email", "recipient_phone")
