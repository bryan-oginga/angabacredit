"""
Double-entry books: chart of accounts, journal entries and their lines.

GeneralLedger stays what it is — the per-member cash log behind statements.
These tables are the organisation's books, posted by
finance.services.accounting_service. Nothing is posted for a tenant until
LedgerSettings.enabled is on: new tenants get it at provisioning, existing
tenants only via `manage.py enable_accounting --schema <name>` (which seeds
the accounts and replays their history first).
"""
from decimal import Decimal

from django.db import models
from django.db.models import Q


class LedgerSettings(models.Model):
    """Singleton (pk=1). No row = accounting off (existing tenants until opted in)."""

    class Basis(models.TextChoices):
        CASH = "cash", "Cash basis — interest/fees/penalties are income when collected"

    enabled = models.BooleanField(default=False)
    enabled_on = models.DateField(null=True, blank=True)
    basis = models.CharField(max_length=10, choices=Basis.choices, default=Basis.CASH)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Ledger Settings"
        verbose_name_plural = "Ledger Settings"


class Account(models.Model):
    class Type(models.TextChoices):
        ASSET = "asset", "Asset"
        LIABILITY = "liability", "Liability"
        EQUITY = "equity", "Equity"
        INCOME = "income", "Income"
        EXPENSE = "expense", "Expense"

    code = models.CharField(max_length=10, unique=True)
    name = models.CharField(max_length=120)
    type = models.CharField(max_length=10, choices=Type.choices)
    parent = models.ForeignKey("self", on_delete=models.PROTECT, null=True, blank=True, related_name="children")
    description = models.CharField(max_length=255, blank=True, default="")
    # System accounts are posted to automatically and can't be edited or removed.
    is_system = models.BooleanField(default=False)
    # Money accounts (cash, M-Pesa, bank) — the cash-flow statement is built from these.
    is_cash = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    # The expense account an expense category posts to (created on first use).
    expense_category = models.OneToOneField(
        "expenses.ExpenseCategory", on_delete=models.SET_NULL, null=True, blank=True, related_name="account",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["code"]

    def __str__(self):
        return f"{self.code} {self.name}"

    @property
    def is_debit_normal(self) -> bool:
        return self.type in (self.Type.ASSET, self.Type.EXPENSE)


class JournalEntry(models.Model):
    """
    A balanced set of lines. Never edited or deleted once posted — a mistake
    is corrected by a reversing entry (reversal_of), and the original is
    flagged is_reversed so the same source may be posted again.
    """
    date = models.DateField(db_index=True)
    memo = models.CharField(max_length=255)
    reference = models.CharField(max_length=100, blank=True, default="")
    # What produced this entry, e.g. ("disbursement", <GeneralLedger id>),
    # ("expense", <Expense id>), ("manual", <uuid>). One active entry per source.
    source_type = models.CharField(max_length=30, db_index=True)
    source_id = models.CharField(max_length=64)
    branch = models.ForeignKey("branch.Branch", on_delete=models.SET_NULL, null=True, blank=True,
                               related_name="journal_entries")
    created_by = models.ForeignKey("tenant_accounts.TenantUser", on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name="journal_entries")
    reversal_of = models.ForeignKey("self", on_delete=models.PROTECT, null=True, blank=True, related_name="reversals")
    is_reversed = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["date", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["source_type", "source_id"],
                condition=Q(is_reversed=False, reversal_of__isnull=True),
                name="uniq_active_journal_source",
            ),
        ]
        indexes = [models.Index(fields=["source_type", "source_id"], name="finance_jou_source__idx")]

    def __str__(self):
        return f"JE{self.pk} {self.date} {self.memo}"


class JournalLine(models.Model):
    entry = models.ForeignKey(JournalEntry, on_delete=models.CASCADE, related_name="lines")
    account = models.ForeignKey(Account, on_delete=models.PROTECT, related_name="lines")
    debit = models.DecimalField(max_digits=16, decimal_places=2, default=Decimal("0.00"))
    credit = models.DecimalField(max_digits=16, decimal_places=2, default=Decimal("0.00"))
    memo = models.CharField(max_length=255, blank=True, default="")
    branch = models.ForeignKey("branch.Branch", on_delete=models.SET_NULL, null=True, blank=True,
                               related_name="journal_lines")
    loan = models.ForeignKey("loans.LoanApplication", on_delete=models.SET_NULL, null=True, blank=True,
                             related_name="journal_lines")
    member = models.ForeignKey("members.Member", on_delete=models.SET_NULL, null=True, blank=True,
                               related_name="journal_lines")

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(debit__gte=0, credit__gte=0) & (Q(debit=0) | Q(credit=0)),
                name="journal_line_one_sided_non_negative",
            ),
        ]
        indexes = [models.Index(fields=["account", "loan"], name="finance_jou_account_idx")]


class PostingFailure(models.Model):
    """
    An automatic posting that raised. The money movement itself still
    succeeded (postings run in a savepoint) — `manage.py accounting_retry`
    posts these once the cause is fixed.
    """
    source_type = models.CharField(max_length=30)
    source_id = models.CharField(max_length=64)
    error = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
