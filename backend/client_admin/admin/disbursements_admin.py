from django.contrib import admin
from finance.models.b2c_transactions import MpesaB2CTransaction


    
@admin.register(MpesaB2CTransaction)
class MpesaB2CTransactionAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "loan_application",
        "amount",
        "phone_number",
        "status",
        "transaction_id",
        "transaction_receipt",
        "created_at",
        "updated_at",
    )
    list_filter = (
        "status",
        "is_registered_customer",
        "created_at",
    )
    search_fields = (
        "phone_number",
        "transaction_id",
        "transaction_receipt",
        "originator_conversation_id",
        "conversation_id",
    )
    readonly_fields = (
        "originator_conversation_id",
        "conversation_id",
        "transaction_id",
        "transaction_receipt",
        "recipient_name",
        "transaction_completed_at",
        "charges_paid_balance",
        "utility_balance",
        "working_balance",
        "is_registered_customer",
        "response_code",
        "response_description",
        "error_message",
        "created_at",
        "updated_at",
    )
    ordering = ("-created_at",)
    date_hierarchy = "created_at"