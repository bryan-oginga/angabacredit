from django.db import models
from django.utils import timezone
from subscriptions.models.subscription_plans import SubscriptionPlan

class PaymentHistory(models.Model):
    client = models.ForeignKey('clients.Client', on_delete=models.CASCADE)
    invoice = models.ForeignKey('invoicing.Invoice', on_delete=models.CASCADE, related_name='payment_histories')
    plan = models.ForeignKey(SubscriptionPlan, on_delete=models.CASCADE, related_name='payment_histories')
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    transaction_id = models.CharField(max_length=100, unique=True)
    method = models.CharField(max_length=50)  
    status = models.CharField(max_length=20, default='Pending')
    paid_at = models.DateTimeField(default=timezone.now)

    def __str__(self):
        return f"Payment {self.transaction_id} for {self.client} - {self.amount}"

    class Meta:
        verbose_name = 'Payment History'
        verbose_name_plural = 'Payment Histories'
        ordering = ['-paid_at']