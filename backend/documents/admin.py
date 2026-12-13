from django.contrib import admin
from documents.models import OrgDocument


@admin.register(OrgDocument)
class OrgDocumentAdmin(admin.ModelAdmin):
    list_display = ("title", "category", "uploaded_by", "created_at")
    list_filter = ("category",)
    search_fields = ("title", "description")
