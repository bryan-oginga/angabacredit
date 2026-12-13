from django.contrib import admin
from members.models.member import Member
from django import forms
from tenant_accounts.models.tenant_user import TenantUser

@admin.register(Member)
class MemberAdmin(admin.ModelAdmin):
    list_display = (
        "membership_number",
        "first_name",
        "last_name",
        "phone_number",
        "is_activated",
        "account_balance",
        "loan_limit",
        "credit_score",
        "created_at",
    )
    list_filter = ("is_activated", "created_at")
    search_fields = (
        "membership_number",
        "tenant_user__first_name",
        "tenant_user__last_name",
        "tenant_user__phone_number",
    )
    readonly_fields = ("membership_number", "account_balance", "created_at", "updated_at")

    fieldsets = (
        ("Linked Account", {
            "fields": ("tenant_user",),
        }),
        ("Membership Info", {
            "fields": ("membership_number", "is_activated"),
        }),
        ("Financials", {
            "fields": ("account_balance", "loan_limit", "credit_score"),
        }),
        ("Documents", {
            "fields": ("identification_document", "financial_statement"),
        }),
        ("Timestamps", {
            "fields": ("created_at", "updated_at"),
        }),
    )
