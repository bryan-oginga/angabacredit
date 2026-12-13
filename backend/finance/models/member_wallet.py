from decimal import Decimal

from django.db import models
from django.utils import timezone


class MemberAccountType(models.Model):
    """
    A kind of account an organisation keeps for its clients besides their
    loans — e.g. "Repossession" (code REPO). Set up by a business admin.

    Clients pay into one through the paybill with the account number
    <ID number>#<code>, e.g. 30111222#REPO. The money is held in the
    client's account of that type until staff move it (Reconciliation).
    In the books each type has its own liability account (2101–2199),
    created the first time it's needed.
    """
    name = models.CharField(max_length=80)
    code = models.CharField(max_length=10, unique=True, help_text="Typed after '#' on the paybill, e.g. REPO")
    description = models.CharField(max_length=255, blank=True, default="")
    is_active = models.BooleanField(default=True, help_text="Inactive: paybill no longer routes to it; balances stay")
    ledger_account_code = models.CharField(max_length=10, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return f"{self.name} ({self.code})"


class MemberWalletAccount(models.Model):
    """
    Money held for a member, outside their loans. The only writer is
    WalletService (finance/services/wallet_service.py).

    account_type empty → the member's "Client balance": loan overpayments
    land here (loans/services/repayment_schedule_service.py::credit_overpayment()).
    account_type set → one of the organisation's own account types (e.g.
    Repossession), paid into via the paybill as <ID>#<code>. One account per
    member per type — see finance/services/member_accounts.py.
    """
    account_type = models.ForeignKey(
        MemberAccountType, on_delete=models.PROTECT, null=True, blank=True, related_name="accounts",
    )

    member = models.ForeignKey(
        "members.Member",
        on_delete=models.CASCADE,
        related_name="wallet_accounts",
    )
    account_number = models.CharField(max_length=20, unique=True)
    balance = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    total_credits = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    total_debits = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["member", "account_type"], condition=models.Q(account_type__isnull=False),
                name="one_member_account_per_type",
            ),
        ]

    @property
    def label(self):
        return self.account_type.name if self.account_type_id else "Client balance"

    def __str__(self):
        return f"{self.member.full_name} {self.label} ({self.account_number})"


class WalletLedgerEntry(models.Model):
    account = models.ForeignKey(
        MemberWalletAccount, on_delete=models.CASCADE, related_name="ledger_entries"
    )
    transaction_type = models.CharField(max_length=50)  # e.g. 'CREDIT', 'DEBIT'
    amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    balance_before = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    balance_after = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    description = models.TextField(blank=True)
    transaction_date = models.DateTimeField(default=timezone.now)
    mpesa_receipt = models.CharField(max_length=50, null=True, blank=True)
    c2b_transaction = models.ForeignKey(
        "finance.MpesaC2BTransaction", on_delete=models.SET_NULL, null=True, blank=True
    )
    reference = models.CharField(max_length=100, null=True, blank=True)

    def __str__(self):
        return f"{self.transaction_type} {self.amount} - {self.account.account_number}"
