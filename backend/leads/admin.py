from django.contrib import admin

from leads.models import Lead, LeadEvent


class LeadEventInline(admin.TabularInline):
    model = LeadEvent
    extra = 0
    readonly_fields = ("kind", "body", "from_status", "to_status", "author", "created_at")


@admin.register(Lead)
class LeadAdmin(admin.ModelAdmin):
    list_display = ("organization_name", "contact_name", "email", "phone", "status", "source", "registered_at")
    list_filter = ("status", "source")
    search_fields = ("organization_name", "contact_name", "email", "phone")
    inlines = [LeadEventInline]
