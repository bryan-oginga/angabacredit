from django.contrib import admin

from banking.models import BankConnection, BankPayout, BankTransaction


@admin.register(BankConnection)
class BankConnectionAdmin(admin.ModelAdmin):
    list_display = ("provider", "label", "account_number", "collections_enabled", "payouts_enabled", "is_active")
    exclude = ("credentials_json", "webhook_password")


@admin.register(BankTransaction)
class BankTransactionAdmin(admin.ModelAdmin):
    list_display = ("bank_reference", "connection", "amount", "account_reference", "status", "loan", "received_at")
    list_filter = ("status",)
    search_fields = ("bank_reference", "account_reference", "payer_phone")


@admin.register(BankPayout)
class BankPayoutAdmin(admin.ModelAdmin):
    list_display = ("reference", "connection", "loan", "amount", "channel", "status", "created_at")
    list_filter = ("status", "channel")
