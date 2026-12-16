"""
Commissions for bringing in new clients, and for loans cleared.

A client who refers a new client (Member.referred_by) and the staff member who
brought them in (Member.referred_by_staff) each earn the organization's flat
amount ONCE for that client, when the client is activated or when their first
loan is disbursed (GovernanceSettings.commission_trigger). A staff member who
meets the monthly client target also earns a one-off bonus for that month.
The staff member who owns a loan earns a loan-cleared commission, once per
loan, when it is fully repaid (GovernanceSettings.loan_cleared_commission_*),
and a % of the interest in every repayment on it, as each payment comes in
(GovernanceSettings.interest_commission_*).

Amounts are snapshots: changing the organization's amounts later never rewrites
what was already earned. Commissions are paid outside the system (M-Pesa, cash,
with salary) and the payment is recorded as a CommissionPayout, applied to the
earner's commissions oldest first.
"""
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone


class EarnerType(models.TextChoices):
    CLIENT = "client", "Client"
    STAFF = "staff", "Staff"


class Commission(models.Model):

    class Kind(models.TextChoices):
        REFERRAL = "referral", "New client"
        TARGET_BONUS = "target_bonus", "Monthly target bonus"
        LOAN_CLEARED = "loan_cleared", "Loan cleared"
        # With a referral target on, each new client is recorded as a REFERRAL
        # of 0 (it counts toward the target) and every full target earns one of these.
        REFERRAL_TARGET = "referral_target", "Referral target reached"
        # A % of the interest one repayment collected, earned as it comes in.
        INTEREST = "interest", "Interest collected"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        PARTIAL = "partial", "Partly paid"
        PAID = "paid", "Paid"
        REVERSED = "reversed", "Cancelled"

    earner_type = models.CharField(max_length=10, choices=EarnerType.choices, db_index=True)
    kind = models.CharField(max_length=20, choices=Kind.choices, default=Kind.REFERRAL)

    # Exactly one of these is the earner, matching earner_type.
    member = models.ForeignKey(
        "members.Member", on_delete=models.CASCADE, null=True, blank=True,
        related_name="commissions_earned",
    )
    staff = models.ForeignKey(
        "tenant_accounts.TenantUser", on_delete=models.CASCADE, null=True, blank=True,
        related_name="commissions_earned",
    )

    # The client this was earned for: the new client, or the borrower whose
    # loan was cleared (empty for a target bonus).
    referred_member = models.ForeignKey(
        "members.Member", on_delete=models.CASCADE, null=True, blank=True,
        related_name="commissions_generated",
    )
    # The loan whose disbursement earned it (first_loan trigger), or the loan
    # that was cleared.
    loan = models.ForeignKey(
        "loans.LoanApplication", on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
    )

    # Interest commissions: the repayment that earned it, and the interest
    # it collected (what the % was taken of).
    ledger_entry = models.ForeignKey(
        "finance.GeneralLedger", on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
    )
    base_amount = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)

    # First day of the (tenant-local) month it was earned in. Month-end pay
    # runs and the staff target count by this.
    period = models.DateField(db_index=True)

    amount = models.DecimalField(max_digits=12, decimal_places=2)
    paid_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING, db_index=True)
    note = models.CharField(max_length=255, blank=True, default="")

    # The most recent payout that touched it (for display). The full record of
    # what each payout covered is CommissionPayoutAllocation.
    payout = models.ForeignKey(
        "commissions.CommissionPayout", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="commissions",
    )

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    reversed_at = models.DateTimeField(null=True, blank=True)
    reversed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
    )

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            # A new client earns each side (referring client, staff) at most once,
            # however often activation or disbursement is retried. A cancelled
            # commission keeps the slot, so cancelling is final.
            models.UniqueConstraint(
                fields=["earner_type", "referred_member"],
                condition=Q(kind="referral"),
                name="commission_once_per_client",
            ),
            # A loan earns its cleared commission once, even if a reversed
            # repayment reopens it and it closes again.
            models.UniqueConstraint(
                fields=["loan"],
                condition=Q(kind="loan_cleared"),
                name="commission_once_per_cleared_loan",
            ),
            # One interest commission per repayment.
            models.UniqueConstraint(
                fields=["ledger_entry"],
                condition=Q(kind="interest"),
                name="commission_once_per_repayment",
            ),
            models.UniqueConstraint(
                fields=["staff", "period"],
                condition=Q(kind="target_bonus"),
                name="commission_one_bonus_per_month",
            ),
        ]
        indexes = [
            models.Index(fields=["earner_type", "status"], name="commission_type_status_idx"),
        ]

    @property
    def earner(self):
        return self.member if self.earner_type == EarnerType.CLIENT else self.staff

    @property
    def outstanding(self) -> Decimal:
        if self.status == self.Status.REVERSED:
            return Decimal("0.00")
        return self.amount - self.paid_amount

    def __str__(self):
        return f"{self.get_kind_display()} {self.amount} to {self.earner_type} ({self.status})"


class CommissionPayout(models.Model):
    """One payment to one earner, covering some of their commissions."""

    class Method(models.TextChoices):
        MPESA = "mpesa", "M-Pesa"
        CASH = "cash", "Cash"
        BANK = "bank", "Bank transfer"
        PAYROLL = "payroll", "With salary"
        OTHER = "other", "Other"

    earner_type = models.CharField(max_length=10, choices=EarnerType.choices, db_index=True)
    member = models.ForeignKey(
        "members.Member", on_delete=models.CASCADE, null=True, blank=True, related_name="commission_payouts",
    )
    staff = models.ForeignKey(
        "tenant_accounts.TenantUser", on_delete=models.CASCADE, null=True, blank=True,
        related_name="commission_payouts",
    )
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    method = models.CharField(max_length=10, choices=Method.choices, default=Method.MPESA)
    reference = models.CharField(max_length=100, blank=True, default="", help_text="M-Pesa code, bank ref, etc.")
    note = models.TextField(blank=True, default="")
    paid_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
    )
    paid_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-paid_at", "-id"]

    @property
    def earner(self):
        return self.member if self.earner_type == EarnerType.CLIENT else self.staff

    def __str__(self):
        return f"Payout {self.amount} to {self.earner_type} on {self.paid_at:%Y-%m-%d}"


class CommissionPayoutAllocation(models.Model):
    """How much of one payout went to one commission, so a payout can be voided cleanly."""

    payout = models.ForeignKey(CommissionPayout, on_delete=models.CASCADE, related_name="allocations")
    commission = models.ForeignKey(Commission, on_delete=models.CASCADE, related_name="allocations")
    amount = models.DecimalField(max_digits=12, decimal_places=2)

    class Meta:
        ordering = ["id"]
