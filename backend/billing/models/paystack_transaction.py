from django.db import models


class PaystackTransaction(models.Model):
    INITIATED = 'INITIATED'
    PROCESSING = 'PROCESSING'
    COMPLETED = 'COMPLETED'
    FAILED = 'FAILED'

    STATUS_CHOICES = [
        (INITIATED, 'Initiated'),
        (PROCESSING, 'Processing'),
        (COMPLETED, 'Completed'),
        (FAILED, 'Failed'),
    ]

    client = models.ForeignKey(
        'clients.Client', on_delete=models.CASCADE, related_name='paystack_transactions'
    )
    invoice = models.ForeignKey(
        'invoicing.Invoice', on_delete=models.CASCADE, related_name='paystack_transactions'
    )
    email = models.EmailField()
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    currency = models.CharField(max_length=3, default='KES')

    reference = models.CharField(max_length=100, unique=True, db_index=True)
    authorization_url = models.URLField(blank=True, null=True)

    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=INITIATED)
    gateway_response = models.TextField(blank=True, null=True)
    paystack_receipt = models.CharField(max_length=100, blank=True, null=True)
    paid_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Paystack Transaction'
        verbose_name_plural = 'Paystack Transactions'

    def __str__(self):
        return f"Paystack {self.reference} - {self.status}"

    def mark_completed(self, gateway_response, paystack_receipt=None, paid_at=None):
        self.status = self.COMPLETED
        self.gateway_response = gateway_response
        self.paystack_receipt = paystack_receipt
        self.paid_at = paid_at
        self.save(update_fields=[
            'status', 'gateway_response', 'paystack_receipt', 'paid_at', 'updated_at',
        ])

    def mark_failed(self, gateway_response):
        self.status = self.FAILED
        self.gateway_response = gateway_response
        self.save(update_fields=['status', 'gateway_response', 'updated_at'])

    @property
    def is_successful(self):
        return self.status == self.COMPLETED

    @property
    def is_terminal(self):
        return self.status in (self.COMPLETED, self.FAILED)
