"""
The owners of the business: the share register, dividends, and how often each
owner is paid.

Register
    Shareholder        an owner (person or company), how often they want their
                       dividends paid (weekly / monthly / quarterly / annually),
                       where to pay them, and their optional login on
                       shareholders.<domain> (a TenantUser with role "investor").
    ShareTransaction   every movement of shares: issue, transfer in/out, buyback.
                       A holding is the sum of a shareholder's transactions up to
                       a date. Issues and buybacks move money (Dr cash / Cr 3030
                       Share Capital and back); a transfer is between owners and
                       doesn't touch the books.

Dividends
    DividendDeclaration   a pool of profit to share out, split by holdings on the
                          record date:   draft ──approve──▶ approved
                                         draft ──cancel──▶ cancelled
                          Approving posts Dr 3040 Dividends / Cr 2400 Dividends
                          Payable: from then each owner is owed their share.
    DividendAllocation    one owner's share of a declaration.
    DividendPayout        paying owners what they're owed, on a date, to every
                          owner whose payout date has come (their frequency):
                                         draft ──mark paid──▶ paid
                                         draft ──cancel──▶ cancelled
                          Paying posts Dr 2400 / Cr cash and moves each owner's
                          next payout date on by their frequency.
    DividendPayment       one owner's line on a payout.

    Owed = approved allocations − paid payments.
"""
import calendar
from datetime import date, timedelta
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import Q, Sum
from encrypted_model_fields.fields import EncryptedCharField

ZERO = Decimal("0.00")

# Angaba's share structure; all three can be changed in Share settings.
DEFAULT_TOTAL_SHARES = 100
DEFAULT_MIN_PURCHASE = 5
DEFAULT_SHARE_PRICE = Decimal("210000.00")


def _money(**kw):
    return models.DecimalField(max_digits=16, decimal_places=2, default=ZERO, **kw)


class Frequency(models.TextChoices):
    WEEKLY = "weekly", "Weekly"
    MONTHLY = "monthly", "Monthly"
    QUARTERLY = "quarterly", "Quarterly"
    ANNUALLY = "annually", "Annually"


def _add_months(d: date, months: int) -> date:
    m = d.month - 1 + months
    y, m = d.year + m // 12, m % 12 + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def next_after(d: date, frequency: str) -> date:
    if frequency == Frequency.WEEKLY:
        return d + timedelta(days=7)
    return _add_months(d, {"monthly": 1, "quarterly": 3, "annually": 12}.get(frequency, 12))


class PayMethod(models.TextChoices):
    BANK = "bank", "Bank transfer"
    MOBILE_MONEY = "mobile_money", "MTN Mobile Money"
    AIRTEL = "airtel", "Airtel Money"
    CASH = "cash", "Cash"


# The money account each method moves through (finance DEFAULT_ACCOUNTS).
METHOD_ACCOUNT = {"cash": "1010", "mobile_money": "1020", "airtel": "1022", "bank": "1030"}


class ShareSettings(models.Model):
    """Singleton (pk=1)."""
    par_value = models.DecimalField(max_digits=14, decimal_places=2, default=DEFAULT_SHARE_PRICE,
                                    help_text="Price of one share: the default when shares are issued.")
    authorised_shares = models.PositiveBigIntegerField(null=True, blank=True, default=DEFAULT_TOTAL_SHARES,
                                                       help_text="Total shares the company may issue (empty: no limit).")
    min_purchase = models.PositiveIntegerField(default=DEFAULT_MIN_PURCHASE,
                                               help_text="Fewest shares that can be bought in one issue (0: no minimum).")
    default_frequency = models.CharField(max_length=10, choices=Frequency.choices, default=Frequency.ANNUALLY)
    statement_note = models.CharField(max_length=255, blank=True, default="",
                                      help_text="Printed at the bottom of shareholder statements.")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = verbose_name_plural = "Share settings"

    @classmethod
    def get(cls):
        return cls.objects.get_or_create(pk=1)[0]


class Shareholder(models.Model):

    class Kind(models.TextChoices):
        INDIVIDUAL = "individual", "Individual"
        COMPANY = "company", "Company / institution"

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        EXITED = "exited", "No longer a shareholder"

    holder_no = models.CharField(max_length=20, unique=True)
    kind = models.CharField(max_length=12, choices=Kind.choices, default=Kind.INDIVIDUAL)
    name = models.CharField(max_length=200, help_text="Full name, or the company's registered name.")
    contact_person = models.CharField(max_length=150, blank=True, default="")
    phone = models.CharField(max_length=20, blank=True, default="")
    email = models.EmailField(blank=True, default="")
    id_number = models.CharField(max_length=40, blank=True, default="",
                                 help_text="National ID / passport, or company registration number.")
    tin = models.CharField(max_length=30, blank=True, default="")
    address = models.CharField(max_length=255, blank=True, default="")
    joined_on = models.DateField()
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.ACTIVE, db_index=True)

    payout_frequency = models.CharField(max_length=10, choices=Frequency.choices, default=Frequency.ANNUALLY)
    next_payout_date = models.DateField(help_text="When their next dividend payment is due.")
    payment_method = models.CharField(max_length=15, choices=PayMethod.choices, default=PayMethod.BANK)
    bank_name = models.CharField(max_length=120, blank=True, default="")
    bank_branch = models.CharField(max_length=120, blank=True, default="")
    bank_account_name = models.CharField(max_length=150, blank=True, default="")
    bank_account_no = EncryptedCharField(max_length=40, blank=True, default="")
    mobile_money_phone = models.CharField(max_length=20, blank=True, default="")

    user = models.OneToOneField("tenant_accounts.TenantUser", on_delete=models.SET_NULL, null=True, blank=True,
                                related_name="shareholder_profile")
    notes = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                                   blank=True, related_name="+")

    class Meta:
        ordering = ["name", "id"]

    def __str__(self):
        return f"{self.holder_no} {self.name}"

    @classmethod
    def next_number(cls) -> str:
        n = cls.objects.count() + 1
        while cls.objects.filter(holder_no=f"SH-{n:04d}").exists():
            n += 1
        return f"SH-{n:04d}"

    def shares_on(self, day: date | None = None) -> int:
        qs = self.transactions.all()
        if day:
            qs = qs.filter(date__lte=day)
        return int(qs.aggregate(s=Sum("shares"))["s"] or 0)

    def owed(self) -> Decimal:
        allocated = DividendAllocation.objects.filter(
            shareholder=self, declaration__status=DividendDeclaration.Status.APPROVED,
        ).aggregate(s=Sum("amount"))["s"] or ZERO
        paid = DividendPayment.objects.filter(
            shareholder=self, payout__status=DividendPayout.Status.PAID,
        ).aggregate(s=Sum("amount"))["s"] or ZERO
        return allocated - paid


class ShareTransaction(models.Model):
    """`shares` is signed: positive adds to the holding, negative takes from it."""

    class Kind(models.TextChoices):
        ISSUE = "issue", "Shares issued (bought from the company)"
        TRANSFER_IN = "transfer_in", "Transfer in"
        TRANSFER_OUT = "transfer_out", "Transfer out"
        BUYBACK = "buyback", "Bought back by the company"

    shareholder = models.ForeignKey(Shareholder, on_delete=models.PROTECT, related_name="transactions")
    date = models.DateField()
    kind = models.CharField(max_length=15, choices=Kind.choices)
    shares = models.BigIntegerField()
    price_per_share = models.DecimalField(max_digits=14, decimal_places=2, default=ZERO)
    amount = _money(help_text="Money paid for the shares (for a transfer, between the two owners).")
    method = models.CharField(max_length=15, choices=PayMethod.choices, blank=True, default="",
                              help_text="How the money moved (issues and buybacks).")
    counterparty = models.ForeignKey(Shareholder, on_delete=models.PROTECT, null=True, blank=True,
                                     related_name="+", help_text="The other owner in a transfer.")
    transfer_pair = models.OneToOneField("self", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    certificate_no = models.CharField(max_length=40, blank=True, default="")
    reference = models.CharField(max_length=100, blank=True, default="")
    note = models.CharField(max_length=255, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                                   blank=True, related_name="+")

    class Meta:
        ordering = ["-date", "-id"]

    def __str__(self):
        return f"{self.get_kind_display()} {self.shares} for {self.shareholder_id} on {self.date}"


def total_shares(day: date | None = None) -> int:
    qs = ShareTransaction.objects.all()
    if day:
        qs = qs.filter(date__lte=day)
    return int(qs.aggregate(s=Sum("shares"))["s"] or 0)


class DividendDeclaration(models.Model):

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        APPROVED = "approved", "Approved"
        CANCELLED = "cancelled", "Cancelled"

    title = models.CharField(max_length=150, help_text="e.g. Dividend for March 2026, 2026 final dividend")
    period_start = models.DateField(help_text="The profits this dividend is paid from: first day.")
    period_end = models.DateField()
    record_date = models.DateField(help_text="Holdings on this day decide each owner's share.")
    total_amount = _money(help_text="The whole amount to share out.")
    total_shares = models.BigIntegerField(default=0)
    per_share = models.DecimalField(max_digits=18, decimal_places=6, default=Decimal("0"))
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT, db_index=True)
    notes = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                                   blank=True, related_name="+")
    approved_at = models.DateTimeField(null=True, blank=True)
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                                    blank=True, related_name="+")
    cancelled_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-record_date", "-id"]

    def __str__(self):
        return f"{self.title} ({self.status})"


class DividendAllocation(models.Model):
    declaration = models.ForeignKey(DividendDeclaration, on_delete=models.CASCADE, related_name="allocations")
    shareholder = models.ForeignKey(Shareholder, on_delete=models.PROTECT, related_name="allocations")
    shares = models.BigIntegerField()
    percent = models.DecimalField(max_digits=9, decimal_places=4)
    amount = _money()

    class Meta:
        ordering = ["-shares", "id"]
        constraints = [models.UniqueConstraint(fields=["declaration", "shareholder"], name="one_allocation_per_owner")]


class DividendPayout(models.Model):

    class Status(models.TextChoices):
        DRAFT = "draft", "Being prepared"
        PAID = "paid", "Paid"
        CANCELLED = "cancelled", "Cancelled"

    pay_date = models.DateField()
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT, db_index=True)
    method = models.CharField(max_length=15, choices=PayMethod.choices, blank=True, default="",
                              help_text="The account the money was paid from.")
    reference = models.CharField(max_length=100, blank=True, default="")
    total_amount = _money()
    notes = models.CharField(max_length=255, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                                   blank=True, related_name="+")
    paid_at = models.DateTimeField(null=True, blank=True)
    paid_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                                blank=True, related_name="+")
    cancelled_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-pay_date", "-id"]

    def __str__(self):
        return f"Dividend payout {self.pay_date} ({self.status})"


class DividendPayment(models.Model):
    payout = models.ForeignKey(DividendPayout, on_delete=models.CASCADE, related_name="payments")
    shareholder = models.ForeignKey(Shareholder, on_delete=models.PROTECT, related_name="payments")
    amount = _money()
    frequency = models.CharField(max_length=10, choices=Frequency.choices)
    due_date = models.DateField(help_text="Their payout date when this was prepared.")
    # Snapshot of where it was sent.
    payment_method = models.CharField(max_length=15, blank=True, default="")
    pay_to = models.CharField(max_length=200, blank=True, default="")

    class Meta:
        ordering = ["shareholder__name", "id"]
        constraints = [models.UniqueConstraint(fields=["payout", "shareholder"], name="one_payment_per_owner")]
