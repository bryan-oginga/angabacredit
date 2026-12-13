from billing.models.subscription_payment import SubscriptionPayment
from django.contrib import admin

@admin.register(SubscriptionPayment)
class SubscriptionPaymentAdmin(admin.ModelAdmin):
    list_display = ('id', 'client', 'invoice', 'amount', 'status','transaction_id','payment_reference', 'paid_at')
    search_fields = ('client__name', 'invoice__invoice_number', 'transaction_id')
    list_filter = ('status', 'method')
    ordering = ('-paid_at',)
    
    