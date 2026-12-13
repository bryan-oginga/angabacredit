from django.contrib import admin
from finance.models.general_ledger import GeneralLedger

@admin.register(GeneralLedger)
class GeneralLedgerAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'member',
        'transaction_date',
        'transaction_type',
        'entry_type',
        'amount',
        'balance_before',
        'balance_after',
        'mpesa_receipt',
        'is_reconciled',
    )
    list_filter = (
        'transaction_type',
        'entry_type',
        'is_reconciled',
        'transaction_date',
    )
    search_fields = (
        'member__full_name',
        'member__member_no',
        'mpesa_receipt',
        'reference',
        'description',
    )
    readonly_fields = (
        'balance_before',
        'balance_after',
        'created_at',
        'reconciled_at',
    )
    autocomplete_fields = (
        'member',
        'loan_application',
        'b2c_transaction',
        'c2b_transaction',
    )
    date_hierarchy = 'transaction_date'
    ordering = ('-transaction_date', '-id')

    fieldsets = (
        ('Transaction Info', {
            'fields': (
                'member',
                'transaction_type',
                'entry_type',
                'amount',
                'balance_before',
                'balance_after',
                'description',
                'reference',
                'transaction_date',
            )
        }),
        ('Source Links', {
            'fields': (
                'loan_application',
                'b2c_transaction',
                'c2b_transaction',
                'mpesa_receipt',
            )
        }),
        ('Reconciliation', {
            'fields': (
                'is_reconciled',
                'reconciled_at',
            )
        }),
        ('Audit', {
            'fields': (
                'created_at',
            )
        }),
    )

    def get_readonly_fields(self, request, obj=None):
        """Make some fields readonly after creation to prevent tampering with ledger history."""
        if obj:  # Editing existing entry
            return self.readonly_fields + (
                'member',
                'amount',
                'transaction_type',
                'entry_type',
                'transaction_date',
            )
        return self.readonly_fields
