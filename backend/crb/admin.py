from django.contrib import admin

from crb.models import CRBConnection, CreditCheck


@admin.register(CRBConnection)
class CRBConnectionAdmin(admin.ModelAdmin):
    list_display = ("provider", "label", "is_active", "is_default", "updated_at")
    exclude = ("credentials_json",)


@admin.register(CreditCheck)
class CreditCheckAdmin(admin.ModelAdmin):
    list_display = ("created_at", "provider", "identity_number", "status", "score", "listing", "source")
    list_filter = ("provider", "status", "source")
    search_fields = ("identity_number", "bureau_reference")
    readonly_fields = [f.name for f in CreditCheck._meta.fields]
