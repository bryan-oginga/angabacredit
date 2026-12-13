from django.contrib import admin
from system_configs.models.mpesa_access_token import MpesaAccessToken
from system_configs.models.register_urls import  MpesaURLRegistration

# @admin.register(MpesaTransaction)
# class MpesaTransactionAdmin(admin.ModelAdmin):
#     list_display = ['trans_id', 'transaction_type', 'trans_amount', 'msisdn', 'status', 'created_at']
#     list_filter = ['transaction_type', 'status', 'business_short_code', 'created_at']
#     search_fields = ['trans_id', 'msisdn', 'bill_ref_number', 'third_party_trans_id']
#     readonly_fields = ['id', 'created_at', 'updated_at']
#     ordering = ['-created_at']
    
#     fieldsets = (
#         ('Transaction Details', {
#             'fields': ('trans_id', 'transaction_type', 'trans_amount', 'trans_time', 'status')
#         }),
#         ('Business Information', {
#             'fields': ('business_short_code', 'bill_ref_number', 'invoice_number', 'org_account_balance')
#         }),
#         ('client Information', {
#             'fields': ('msisdn', 'first_name', 'middle_name', 'last_name')
#         }),
#         ('Validation', {
#             'fields': ('is_validated', 'validation_response', 'third_party_trans_id')
#         }),
#         ('Timestamps', {
#             'fields': ('created_at', 'updated_at'),
#             'classes': ('collapse',)
#         })
#     )

@admin.register(MpesaURLRegistration)
class MpesaURLRegistrationAdmin(admin.ModelAdmin):
    list_display = ['short_code', 'response_type', 'is_registered', 'registered_at']
    list_filter = ['response_type', 'is_registered', 'created_at']
    search_fields = ['short_code', 'confirmation_url', 'validation_url']
    readonly_fields = ['id', 'originator_conversation_id', 'response_code', 'response_description', 'created_at', 'updated_at']

@admin.register(MpesaAccessToken)
class MpesaAccessTokenAdmin(admin.ModelAdmin):
    list_display = ['created_at', 'expires_at']
    readonly_fields = ['token', 'created_at']
    ordering = ['-created_at']
    
    def has_add_permission(self, request):
        return False  # Prevent manual token creation.
        # stdout.write(
        #         self.style.ERROR(f'❌ Connection failed: {str(e)}')
        #     )

    