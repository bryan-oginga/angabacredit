from django.db import models
from django.utils import timezone
from decimal import Decimal

# Import lazy to avoid circular import issues
from django.conf import settings


class GeneralLedger(models.Model):
    """
    Single ledger table. Ledger is the SOURCE OF TRUTH.
    - entry_type: DEBIT = money out of the platform (disbursement, fee)
                  CREDIT = money into the platform (repayment, refund)
    - balance_before / balance_after are recorded for audit — they are set by the service,
      NOT by model.save().
    """

    class TransactionType(models.TextChoices):
        DISBURSEMENT    = "DISBURSEMENT",    "Loan Disbursement"
        REPAYMENT       = "REPAYMENT",       "Loan Repayment"
        MANUAL_REPAYMENT = "MANUAL_REPAYMENT", "Manual Repayment"
        FEE             = "FEE",             "Fee/Charge"
        REFUND          = "REFUND",          "Refund"
        ADJUSTMENT      = "ADJUSTMENT",      "Balance Adjustment"
        REVERSAL        = "REVERSAL",        "Reversal"
        # Stored values are unchanged from the old SAVINGS/WITHDRAWAL names
        # (chama savings feature, since removed) — only the Python name and
        # label change here, so historical rows keep matching these members
        # with zero data migration.
        WALLET_CREDIT   = "SAVINGS",         "Wallet Credit"
        WALLET_DEBIT    = "WITHDRAWAL",      "Wallet Debit"



    class EntryType(models.TextChoices):
        DEBIT = "DEBIT", "Debit (Money out of platform)"
        CREDIT = "CREDIT", "Credit (Money into platform)"

    # Core fields
    # PROTECT, not CASCADE — this table is the ledger's source of truth;
    # deleting a Member must never silently wipe their financial history.
    member = models.ForeignKey(
        'members.Member',
        on_delete=models.PROTECT,
        related_name='ledger_entries',
        db_index=True
    )

    entry_type = models.CharField(max_length=10, choices=EntryType.choices)
    transaction_type = models.CharField(max_length=30, choices=TransactionType.choices)
    amount = models.DecimalField(max_digits=18, decimal_places=2, help_text="Always positive")

    # Running balance - MUST be populated by the service inside an atomic transaction.
    balance_before = models.DecimalField(max_digits=18, decimal_places=2)
    balance_after = models.DecimalField(max_digits=18, decimal_places=2)

    # Links to source transactions (optional)
    loan_application = models.ForeignKey(
        'loans.LoanApplication',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='ledger_entries'
    )
    b2c_transaction = models.ForeignKey(
        'finance.MpesaB2CTransaction',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='ledger_entries'
    )
    c2b_transaction = models.ForeignKey(
        'finance.MpesaC2BTransaction',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='ledger_entries'
    )

    mpesa_receipt = models.CharField(max_length=50, null=True, blank=True, db_index=True)
    description = models.TextField()
    reference = models.CharField(max_length=100, null=True, blank=True)

    transaction_date = models.DateTimeField(default=timezone.now, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    # Reconciliation meta
    is_reconciled = models.BooleanField(default=False)
    reconciled_at = models.DateTimeField(null=True, blank=True)
    reconciled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        help_text="Who performed reconciliation (optional)"
    )

    # Additional metadata / origin (helps audit)
    ledger_origin = models.CharField(
        max_length=50, null=True, blank=True,
        help_text="Origin of entry: system, mpesa_callback, admin, scheduled_task"
    )

    class Meta:
        ordering = ['-transaction_date', '-id']
        verbose_name = "Client Ledger"
        verbose_name_plural = "Client Ledger"
        indexes = [
            models.Index(fields=['member', '-transaction_date']),
            models.Index(fields=['member', 'transaction_type']),
            models.Index(fields=['mpesa_receipt']),
            models.Index(fields=['is_reconciled', 'transaction_date']),
        ]
        # prevent duplicate mpesa receipts per transaction type at DB level
        constraints = [
            models.UniqueConstraint(
                fields=['mpesa_receipt', 'transaction_type'],
                name='unique_mpesa_receipt_per_type',
                condition=models.Q(mpesa_receipt__isnull=False)
            )
        ]
        # reports.api.views.repayment_report_view / disbursement_report_view
        # check these exact codenames via has_perm() but neither was ever
        # declared as a real Permission anywhere — meaning both views were
        # permanently 403-ing for every role, business_admin included, since
        # Permission.objects.filter(codename__in=...) in
        # TenantUserManager._assign_permissions could never find them.
        permissions = [
            ("view_repayment_reports", "Can view loan repayment reports"),
            ("view_disbursement_reports", "Can view loan disbursement reports"),
        ]

    def __str__(self):
        return f"{self.member} - {self.transaction_type} {self.entry_type} KES {self.amount}"

    @property
    def payment_reference(self) -> str:
        """
        The M-Pesa / bank code staff look the payment up by. Disbursements recorded by hand used
        to store only the loan's number here, with the code on the loan (disbursement_reference).
        """
        if self.mpesa_receipt:
            return self.mpesa_receipt
        loan = self.loan_application
        if (loan is not None and self.transaction_type == self.TransactionType.DISBURSEMENT
                and self.ledger_origin == "manual" and self.reference in (None, "", loan.application_ref)):
            code = loan.disbursement_reference or ""
            if code and not code.startswith("manual-"):
                return code
        return self.reference or ""

    # IMPORTANT: do NOT override save() for balance calculation.
    # Balance calculations must be done in the service where we can hold locks.
