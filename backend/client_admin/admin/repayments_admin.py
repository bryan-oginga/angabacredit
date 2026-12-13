from django.contrib import admin
from finance.models.c2b_transactions import MpesaC2BTransaction

@admin.register(MpesaC2BTransaction)
class MpesaC2BTransactionAdmin(admin.ModelAdmin):
    list_display = (
        'trans_id',
        'transaction_type',
        'trans_amount',
        'msisdn',
        'status',
        'business_short_code',
        'trans_time',
        'created_at',
    )
    list_filter = (
        'transaction_type',
        'status',
        'business_short_code',
        'created_at',
    )
    search_fields = (
        'trans_id',
        'msisdn',
        'bill_ref_number',
        'first_name',
        'last_name',
    )
    readonly_fields = (
        'id',
        # 'trans_id',
        # 'third_party_trans_id',
        # 'transaction_type',
        # 'trans_amount',
        # 'trans_time',
        # 'business_short_code',
        # 'bill_ref_number',
        # 'invoice_number',
        # 'org_account_balance',
        # 'msisdn',
        # 'first_name',
        # 'middle_name',
        # 'last_name',
        # 'status',
        # 'is_validated',
        # 'validation_response',
        'created_at',
        'updated_at',
    )
    ordering = ('-created_at',)
    date_hierarchy = 'created_at'
    
    def has_add_permission(self, request):
        # Prevent manual addition through admin — only system can create these
        return True

    def has_change_permission(self, request, obj=None):
        # Make the transactions read-only in admin
        return True

    def has_delete_permission(self, request, obj=None):
        # Prevent deletion from admin to maintain financial integrity
        return True
