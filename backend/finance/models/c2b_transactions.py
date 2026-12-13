import uuid
from decimal import Decimal, InvalidOperation
from django.db import models
from django.utils import timezone

from finance.models.payment_provider import provider_field

class MpesaC2BTransaction(models.Model):
    """Store M-Pesa C2B (incoming payment) transactions — repayments/paybills."""
    TRANSACTION_TYPES = [
        ('Pay Bill', 'Pay Bill'),
        ('Buy Goods', 'Buy Goods'),
        ('Organization To Organization Transfer', 'Organization To Organization Transfer'),
    ]

    STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('completed', 'Completed'),
        ('failed', 'Failed'),
        ('cancelled', 'Cancelled'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    trans_id = models.CharField(max_length=64, unique=True, null=True, blank=True)
    transaction_type = models.CharField(max_length=64, choices=TRANSACTION_TYPES)
    trans_amount = models.DecimalField(max_digits=14, decimal_places=2)
    trans_time = models.DateTimeField(null=True, blank=True)
    raw_trans_time = models.CharField(max_length=20, null=True, blank=True)
    business_short_code = models.CharField(max_length=20)
    bill_ref_number = models.CharField(max_length=50, null=True, blank=True)
    org_account_balance = models.DecimalField(max_digits=18, decimal_places=2, null=True, blank=True)

    msisdn = models.CharField(max_length=250)  # phone number (masked or raw depending on your flow)
    first_name = models.CharField(max_length=50, null=True, blank=True)
    middle_name = models.CharField(max_length=50, null=True, blank=True)
    last_name = models.CharField(max_length=50, null=True, blank=True)

    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending')
    is_validated = models.BooleanField(default=False)
    # Daraja paybill confirmation, or a Kopo Kopo till webhook (finance.models.payment_provider).
    provider = provider_field()

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)


    class Meta:
        db_table = 'loan_repayments'
        ordering = ['-created_at']
        verbose_name = 'Repayment (C2B)'
        verbose_name_plural = 'Repayments (C2B)'
        indexes = [
            models.Index(fields=['trans_id']),
            models.Index(fields=['msisdn']),
            models.Index(fields=['business_short_code']),
            models.Index(fields=['status']),
        ]

    def __str__(self):
        return f"M-Pesa {self.transaction_type} - {self.trans_amount} - {self.msisdn}"

    def mark_completed(self, result_meta: dict = None):
        """Mark the transaction complete. After calling this, your webhook handler should
        call MemberLedgerService.record_repayment to post the ledger entry (idempotently).
        """
        self.status = 'completed'
        # Optionally update org_account_balance safely
        if result_meta:
            bal = result_meta.get('OrgAccountBalance')
            try:
                if bal is not None:
                    self.org_account_balance = Decimal(bal)
            except (InvalidOperation, TypeError):
                pass
        self.is_validated = True
        self.save(update_fields=['status', 'org_account_balance', 'is_validated', 'updated_at'])

    def mark_failed(self, reason: str = None):
        self.status = 'failed'
        self.is_validated = False
        self.save(update_fields=['status', 'is_validated', 'updated_at'])

    def is_c2b_repayment(self) -> bool:
        """Helper - true if this C2B represents a repayment (you may map by business_short_code or bill_ref)."""
        # If you have a convention for bill_ref -> loan ref, resolve here, else handle mapping in webhook.
        return True
