from django.db import models


class BillingSTKTransaction(models.Model):
    INITIATED = 'INITIATED'
    PROCESSING = 'PROCESSING'
    COMPLETED = 'COMPLETED'
    FAILED = 'FAILED'
    TIMEOUT = 'TIMEOUT'

    STATUS_CHOICES = [
        (INITIATED, 'Initiated'),
        (PROCESSING, 'Processing'),
        (COMPLETED, 'Completed'),
        (FAILED, 'Failed'),
        (TIMEOUT, 'Timeout'),
    ]

    client = models.ForeignKey(
        'clients.Client', on_delete=models.CASCADE, related_name='billing_stk_transactions'
    )
    invoice = models.ForeignKey(
        'invoicing.Invoice', on_delete=models.CASCADE, related_name='stk_transactions'
    )
    phone_number = models.CharField(max_length=20)
    amount = models.DecimalField(max_digits=10, decimal_places=2)

    merchant_request_id = models.CharField(max_length=100, blank=True, null=True, db_index=True)
    checkout_request_id = models.CharField(max_length=100, unique=True, db_index=True)

    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=INITIATED)
    response_code = models.CharField(max_length=10, blank=True, null=True)
    response_description = models.TextField(blank=True, null=True)
    customer_message = models.TextField(blank=True, null=True)

    result_code = models.CharField(max_length=10, blank=True, null=True)
    result_description = models.TextField(blank=True, null=True)
    mpesa_receipt = models.CharField(max_length=50, unique=True, null=True, blank=True, db_index=True)
    transaction_date = models.DateTimeField(null=True, blank=True)
    error_message = models.TextField(blank=True, null=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Billing STK Transaction'
        verbose_name_plural = 'Billing STK Transactions'

    def __str__(self):
        return f"BillingSTK {self.checkout_request_id} - {self.status}"

    def mark_processing(self, merchant_request_id, checkout_request_id,
                        response_code=None, response_description=None, customer_message=None):
        self.merchant_request_id = merchant_request_id
        self.checkout_request_id = checkout_request_id
        self.status = self.PROCESSING
        self.response_code = response_code
        self.response_description = response_description
        self.customer_message = customer_message
        self.save(update_fields=[
            'merchant_request_id', 'checkout_request_id', 'status',
            'response_code', 'response_description', 'customer_message', 'updated_at',
        ])

    def mark_completed(self, result_code, result_description, mpesa_receipt, transaction_date=None):
        self.status = self.COMPLETED
        self.result_code = str(result_code)
        self.result_description = result_description
        self.mpesa_receipt = mpesa_receipt
        self.transaction_date = transaction_date
        self.save(update_fields=[
            'status', 'result_code', 'result_description',
            'mpesa_receipt', 'transaction_date', 'updated_at',
        ])

    def mark_failed(self, result_code, result_description):
        self.status = self.FAILED
        self.result_code = str(result_code)
        self.result_description = result_description
        self.save(update_fields=['status', 'result_code', 'result_description', 'updated_at'])

    def mark_timeout(self):
        self.status = self.TIMEOUT
        self.save(update_fields=['status', 'updated_at'])

    @property
    def is_successful(self):
        return self.status == self.COMPLETED and self.result_code == '0'

    @property
    def is_terminal(self):
        return self.status in (self.COMPLETED, self.FAILED, self.TIMEOUT)
