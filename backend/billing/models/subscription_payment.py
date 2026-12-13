from django.db import models

class SubscriptionPayment(models.Model):
    client = models.ForeignKey('clients.Client', on_delete=models.CASCADE)
    invoice = models.ForeignKey('invoicing.Invoice', on_delete=models.CASCADE, related_name='payments')
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    transaction_id = models.CharField(max_length=100, unique=True)
    method = models.CharField(max_length=50)  # e.g., 'M-Pesa', 'Credit Card'
    status = models.CharField(max_length=20, default='Pending')  # e.g., 'Pending', 'Completed', 'Failed'
    paid_at = models.DateTimeField(null=True, blank=True)
    payment_reference = models.CharField(max_length=100, null=True, blank=True)

    def __str__(self):
        return f"Payment {self.transaction_id} for {self.client} - {self.amount}"
    
    class Meta:
        verbose_name = 'Payment'
        verbose_name_plural = 'Payments'
   