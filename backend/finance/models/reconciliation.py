"""
Reconciliation — sorting out money that didn't land where it should.

SuspenseItem        a receipt nobody's been credited for yet: an M-Pesa or
                    bank payment we couldn't match to a borrower, or a
                    repayment staff reversed off the wrong loan. Staff assign
                    it to a loan or a member's balance, or refund it.
ReconciliationAction every money move made from the Reconciliation screen —
                    who asked, who approved, what happened. With approval
                    switched on (ReconciliationSettings) a request waits for
                    a second business admin before anything moves.

The moves themselves live in finance.services.reconciliation_service.
"""
from decimal import Decimal

from django.db import models


class SuspenseItem(models.Model):
    class Source(models.TextChoices):
        MPESA = "mpesa", "Unmatched M-Pesa payment"
        REVERSAL = "reversal", "Reversed repayment"
        BANK = "bank", "Unmatched bank payment"

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        PENDING = "pending", "Awaiting approval"
        ALLOCATED = "allocated", "Allocated"
        REFUNDED = "refunded", "Refunded"
        CAPITAL = "capital", "Owner's capital"

    source = models.CharField(max_length=20, choices=Source.choices)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.OPEN, db_index=True)
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    received_at = models.DateTimeField(help_text="When the money originally came in")

    # What the payer left behind — used to work out who it belongs to.
    receipt = models.CharField(max_length=64, blank=True, help_text="M-Pesa receipt / payment reference")
    payer_phone = models.CharField(max_length=250, blank=True)
    payer_name = models.CharField(max_length=150, blank=True)
    account_reference = models.CharField(max_length=64, blank=True, help_text="What the payer typed as the account number")

    c2b_transaction = models.OneToOneField(
        "finance.MpesaC2BTransaction", on_delete=models.PROTECT, null=True, blank=True, related_name="suspense_item",
    )
    bank_transaction = models.OneToOneField(
        "banking.BankTransaction", on_delete=models.PROTECT, null=True, blank=True, related_name="suspense_item",
    )
    # For a reversal: the repayment taken off the wrong loan, and whose it was.
    reversed_entry = models.OneToOneField(
        "finance.GeneralLedger", on_delete=models.PROTECT, null=True, blank=True, related_name="suspense_item",
    )
    original_member = models.ForeignKey(
        "members.Member", on_delete=models.PROTECT, null=True, blank=True, related_name="+",
    )

    # Where it went.
    allocated_member = models.ForeignKey(
        "members.Member", on_delete=models.PROTECT, null=True, blank=True, related_name="+",
    )
    allocated_loan = models.ForeignKey(
        "loans.LoanApplication", on_delete=models.PROTECT, null=True, blank=True, related_name="+",
    )
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolution_note = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-received_at", "-id"]

    def __str__(self):
        return f"{self.get_source_display()} KES {self.amount} ({self.status})"


class ReconciliationAction(models.Model):
    class Kind(models.TextChoices):
        ALLOCATE_TO_LOAN = "allocate_to_loan", "Assign payment to a loan"
        ALLOCATE_TO_WALLET = "allocate_to_wallet", "Assign payment to a member's balance"
        REFUND_SUSPENSE = "refund_suspense", "Refund unmatched payment"
        WALLET_TO_LOAN = "wallet_to_loan", "Apply member balance to a loan"
        WALLET_TO_WALLET = "wallet_to_wallet", "Transfer member balance"
        WALLET_REFUND = "wallet_refund", "Refund member balance"
        REVERSE_REPAYMENT = "reverse_repayment", "Reverse a repayment"
        MOVE_REPAYMENT = "move_repayment", "Move a repayment to another loan"
        REPAYMENT_TO_ACCOUNT = "repayment_to_account", "Move a repayment to an account"
        SUSPENSE_TO_CAPITAL = "suspense_to_capital", "Record unmatched payment as owner's capital"

    class Status(models.TextChoices):
        PENDING = "pending", "Awaiting approval"
        DONE = "done", "Done"
        REJECTED = "rejected", "Rejected"
        FAILED = "failed", "Failed"

    kind = models.CharField(max_length=30, choices=Kind.choices)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING, db_index=True)
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    reason = models.TextField(help_text="Why — required, kept for audit")

    # Inputs (whichever the kind needs).
    suspense_item = models.ForeignKey(SuspenseItem, on_delete=models.PROTECT, null=True, blank=True, related_name="actions")
    ledger_entry = models.ForeignKey(
        "finance.GeneralLedger", on_delete=models.PROTECT, null=True, blank=True, related_name="reconciliation_actions",
    )
    from_member = models.ForeignKey("members.Member", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    to_member = models.ForeignKey("members.Member", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    to_loan = models.ForeignKey("loans.LoanApplication", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    refund_method = models.CharField(max_length=10, blank=True, help_text="MPESA / BANK / CASH")
    # Which of the member's accounts (empty = their Client balance).
    from_account_type = models.ForeignKey("finance.MemberAccountType", on_delete=models.PROTECT,
                                          null=True, blank=True, related_name="+")
    to_account_type = models.ForeignKey("finance.MemberAccountType", on_delete=models.PROTECT,
                                        null=True, blank=True, related_name="+")

    requested_by = models.ForeignKey("tenant_accounts.TenantUser", on_delete=models.SET_NULL, null=True, related_name="+")
    requested_at = models.DateTimeField(auto_now_add=True)
    decided_by = models.ForeignKey("tenant_accounts.TenantUser", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    decided_at = models.DateTimeField(null=True, blank=True)
    decision_note = models.TextField(blank=True)
    result = models.TextField(blank=True, help_text="What was done, or why it failed")

    class Meta:
        ordering = ["-requested_at", "-id"]

    def __str__(self):
        return f"{self.get_kind_display()} KES {self.amount} ({self.status})"


class ReconciliationSettings(models.Model):
    """Singleton (pk=1). Maker-checker: a second business admin approves moves."""
    require_approval = models.BooleanField(default=False)
    approval_threshold = models.DecimalField(
        max_digits=14, decimal_places=2, default=Decimal("0.00"),
        help_text="Only moves of at least this amount need approval (0 = all of them)",
    )
    updated_at = models.DateTimeField(auto_now=True)

    @classmethod
    def get(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    def needs_approval(self, amount) -> bool:
        return self.require_approval and Decimal(amount) >= self.approval_threshold
