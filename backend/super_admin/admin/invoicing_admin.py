from django.contrib import admin
from invoicing.models import Invoice
import requests


@admin.register(Invoice)
class InvoiceAdmin(admin.ModelAdmin):
    list_display = ('client', 'subscription', 'invoice_number', 'amount_due', 'issue_date', 'due_date', 'is_paid', 'status')
    list_filter = ('client', 'subscription', 'is_paid', 'status')
    search_fields = ('invoice_number', 'client__organization_name')
    ordering = ('-issue_date',)
    date_hierarchy = 'issue_date'
    readonly_fields = ('invoice_number',)
    
    def has_add_permission(self, request):
        return False