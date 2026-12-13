from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower


class LoanSubStatus(models.Model):
    """
    A sub-status the lender adds under one of the fixed loan statuses: "Legal",
    "Fraud", "Collateral Sold" under Defaulted, "Restructured" under Closed…
    (Loandisk calls these loan sub-statuses).

    It only labels a loan: why it is in its status. The status itself still
    decides how the loan behaves (penalties, reminders, arrears, PAR, the
    ledger), and nothing in the loan engine reads the sub-status, so a lender
    that adds none sees no change at all.

    A loan's sub-status counts only while the loan is in the sub-status's group
    (see LoanApplication.effective_sub_status); when the loan changes status
    (a written-off loan paid off by recoveries closes) it is cleared.
    """

    class Group(models.TextChoices):
        ACTIVE      = "active",      "Open"
        WRITTEN_OFF = "written_off", "Defaulted (written off)"
        CLOSED      = "closed",      "Closed"

    class AutoApply(models.TextChoices):
        NONE            = "",                ""
        ROLLOVER        = "rollover",        "When the loan is rolled over"
        COLLATERAL_SALE = "collateral_sale", "When the loan's collateral is sold"

    # Colour keys the frontend maps to its palette.
    COLOURS = ["slate", "red", "orange", "amber", "green", "teal", "blue", "violet", "pink"]

    name        = models.CharField(max_length=40)
    group       = models.CharField(max_length=12, choices=Group.choices)
    colour      = models.CharField(max_length=10, default="slate")
    description = models.CharField(max_length=200, blank=True, default="")
    auto_apply  = models.CharField(max_length=20, choices=AutoApply.choices, blank=True, default="",
                                   help_text="Set on the loan automatically when this happens.")
    order       = models.PositiveIntegerField(default=0)
    is_active   = models.BooleanField(default=True)
    created_at  = models.DateTimeField(auto_now_add=True)
    updated_at  = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["group", "order", "id"]
        verbose_name = "Loan sub-status"
        verbose_name_plural = "Loan sub-statuses"
        constraints = [
            models.UniqueConstraint(Lower("name"), "group", name="loansubstatus_unique_name"),
            models.UniqueConstraint(fields=["group", "auto_apply"], condition=~Q(auto_apply=""),
                                    name="loansubstatus_one_auto_apply_per_group"),
        ]

    def __str__(self):
        return f"{self.get_group_display()} · {self.name}"

    @staticmethod
    def group_for(loan_status):
        """The sub-status group a loan status belongs to; None = no sub-statuses (pending, rejected…)."""
        return {"Active": "active", "Disbursed": "active",
                "Written_Off": "written_off", "Closed": "closed"}.get(loan_status)

    @classmethod
    def statuses_in(cls, group):
        return {"active": ["Active", "Disbursed"], "written_off": ["Written_Off"], "closed": ["Closed"]}[group]

    @classmethod
    def matching_q(cls, prefix=""):
        """Q for loans whose sub-status belongs to their current status (the others don't count)."""
        q = Q()
        for group in cls.Group.values:
            q |= Q(**{f"{prefix}sub_status__group": group, f"{prefix}loan_status__in": cls.statuses_in(group)})
        return q

    def as_dict(self):
        return {"id": self.pk, "name": self.name, "group": self.group, "colour": self.colour}
