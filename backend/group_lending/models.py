"""
Group lending: the lender lends to members of a group. Each member has their
own loan, the rest of the group guarantees it, and members keep security
savings with the lender — a loan can be up to N× what they've saved.

Savings here are loan security (cash collateral), not a deposit product:
they are refunded only when the member has no open loan, and can be
applied to a member's loan when it falls behind.
"""
from decimal import Decimal

from django.db import models
from django.db.models import Q
from django.utils import timezone


class LendingGroup(models.Model):
    class Frequency(models.TextChoices):
        WEEKLY      = "weekly", "Weekly"
        FORTNIGHTLY = "fortnightly", "Every two weeks"
        MONTHLY     = "monthly", "Monthly"

    class Status(models.TextChoices):
        ACTIVE   = "active", "Active"
        INACTIVE = "inactive", "Inactive"

    name                = models.CharField(max_length=150, unique=True)
    registration_number = models.CharField(max_length=60, blank=True, default="")
    meeting_day         = models.CharField(max_length=12, blank=True, default="")   # e.g. "Tuesday"
    meeting_frequency   = models.CharField(max_length=12, choices=Frequency.choices, default=Frequency.WEEKLY)
    meeting_place       = models.CharField(max_length=200, blank=True, default="")
    loan_officer        = models.ForeignKey("tenant_accounts.TenantUser", on_delete=models.SET_NULL, null=True,
                                            blank=True, related_name="lending_groups")
    branch              = models.ForeignKey("branch.Branch", on_delete=models.SET_NULL, null=True, blank=True,
                                            related_name="lending_groups")
    status              = models.CharField(max_length=10, choices=Status.choices, default=Status.ACTIVE)
    notes               = models.TextField(blank=True, default="")
    created_by          = models.CharField(max_length=150, blank=True, default="")
    created_at          = models.DateTimeField(auto_now_add=True)
    updated_at          = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class GroupMembership(models.Model):
    class Role(models.TextChoices):
        MEMBER      = "member", "Member"
        CHAIRPERSON = "chairperson", "Chairperson"
        SECRETARY   = "secretary", "Secretary"
        TREASURER   = "treasurer", "Treasurer"

    group     = models.ForeignKey(LendingGroup, on_delete=models.CASCADE, related_name="memberships")
    member    = models.ForeignKey("members.Member", on_delete=models.PROTECT, related_name="group_memberships")
    role      = models.CharField(max_length=12, choices=Role.choices, default=Role.MEMBER)
    joined_on = models.DateField(default=timezone.localdate)
    left_on   = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["group", "member__tenant_user__first_name"]
        constraints = [
            # A client belongs to one group at a time.
            models.UniqueConstraint(fields=["member"], condition=Q(is_active=True),
                                    name="one_active_group_per_member"),
        ]

    def __str__(self):
        return f"{self.member} in {self.group}"


class GroupSavingsTransaction(models.Model):
    class Kind(models.TextChoices):
        DEPOSIT    = "deposit", "Deposit"
        WITHDRAWAL = "withdrawal", "Refund"
        APPLIED    = "applied", "Applied to loan"

    class Method(models.TextChoices):
        CASH  = "cash", "Cash"
        MPESA = "mpesa", "M-Pesa"
        BANK  = "bank", "Bank"

    member      = models.ForeignKey("members.Member", on_delete=models.PROTECT, related_name="group_savings")
    group       = models.ForeignKey(LendingGroup, on_delete=models.PROTECT, null=True, blank=True,
                                    related_name="savings_transactions")
    kind        = models.CharField(max_length=10, choices=Kind.choices)
    amount      = models.DecimalField(max_digits=14, decimal_places=2)   # always positive
    method      = models.CharField(max_length=6, choices=Method.choices, blank=True, default="")
    reference   = models.CharField(max_length=100, blank=True, default="")
    loan        = models.ForeignKey("loans.LoanApplication", on_delete=models.PROTECT, null=True, blank=True,
                                    related_name="group_savings_applied")
    date        = models.DateField(default=timezone.localdate)
    notes       = models.CharField(max_length=255, blank=True, default="")
    recorded_by = models.CharField(max_length=150, blank=True, default="")
    created_at  = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date", "-id"]
        indexes = [models.Index(fields=["member", "date"])]

    @property
    def signed_amount(self) -> Decimal:
        return self.amount if self.kind == self.Kind.DEPOSIT else -self.amount


class GroupLoan(models.Model):
    """Which group a loan was taken through (the loan itself stays an ordinary LoanApplication)."""
    loan       = models.OneToOneField("loans.LoanApplication", on_delete=models.CASCADE, related_name="group_link")
    group      = models.ForeignKey(LendingGroup, on_delete=models.PROTECT, related_name="group_loans")
    created_at = models.DateTimeField(auto_now_add=True)


class GroupLendingSettings(models.Model):
    """Singleton (pk=1): the organisation's group lending rules."""
    # The organisation's own switch (Organization Settings). The plan decides
    # whether group lending is available; this decides whether they use it.
    enabled = models.BooleanField(default=False)
    savings_multiplier = models.DecimalField(
        max_digits=5, decimal_places=2, default=Decimal("3"),
        help_text="A loan can be up to this many times the member's savings. 0 = no savings rule.",
    )
    min_group_size = models.PositiveIntegerField(default=5)
    block_when_group_in_arrears = models.BooleanField(
        default=True, help_text="No new loans for anyone in a group while a member is behind.",
    )
    group_guarantees = models.BooleanField(
        default=True, help_text="Every other active member is added as a guarantor on a member's loan.",
    )
    updated_at = models.DateTimeField(auto_now=True)

    @classmethod
    def get(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj
