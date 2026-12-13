from indexing.models import PublicMemberIndex
from django.contrib import admin

@admin.register(PublicMemberIndex)
class PublicMemberIndexAdmin(admin.ModelAdmin):
    list_display = ('phone_number', 'user_role',  'client', 'created_at', 'updated_at')
    list_filter = ('client', 'created_at')
    ordering = ('-created_at',)
    search_fields = ('phone_number',  'client__name')
    readonly_fields = ('created_at', 'updated_at')
    fieldsets = (
        (None, {
            'fields': ('phone_number', 'schema_name', 'client')
        }),
        ('Timestamps', {
            'fields': ('created_at', 'updated_at')
        }),
        )
    