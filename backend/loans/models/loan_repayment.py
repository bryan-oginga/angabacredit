# loans/models/loan_repayment.py

from decimal import Decimal, ROUND_HALF_UP

from django.db import models
from django.utils import timezone

from members.models import Member
from .loan_application import LoanApplication


class LoanRepayment(models.Model):

    class RepaymentType(models.TextChoices):
        FULL    = "full",    "Full"
        PARTIAL = "partial", "Partial"

    class RepaymentMethod(models.TextChoices):
        MPESA  = "mpesa",  "M-Pesa"
        USSD   = "ussd",   "USSD"
        CASH   = "cash",   "Cash"
        BANK   = "bank",   "Bank Transfer"

    loan   = models.ForeignKey(
        LoanApplication,
        on_delete=models.CASCADE,
        related_name="repayments",
    )
    member = models.ForeignKey(
        Member,
        on_delete=models.PROTECT,
        related_name="loan_repayments",
    )

    amount          = models.DecimalField(max_digits=14, decimal_places=2)
    repayment_type  = models.CharField(
        max_length=10,
        choices=RepaymentType.choices,
        default=RepaymentType.PARTIAL,
    )
    repayment_method = models.CharField(
        max_length=20,
        choices=RepaymentMethod.choices,
        default=RepaymentMethod.USSD,
    )

    reference        = models.CharField(max_length=50, null=True, blank=True)
    repayment_date   = models.DateTimeField(default=timezone.now)
    created_at       = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name        = "Loan Repayment"
        verbose_name_plural = "Loan Repayments"
        ordering            = ["-repayment_date"]
        indexes = [
            models.Index(fields=["loan", "repayment_date"]),
            models.Index(fields=["member", "repayment_date"]),
        ]

    def __str__(self) -> str:
        return (
            f"{self.loan.application_ref} — "
            f"{self.repayment_type} KES {self.amount} "
            f"on {self.repayment_date:%Y-%m-%d}"
        )

    @staticmethod
    def _d(value) -> Decimal:
        if value is None:
            return Decimal("0.00")
        return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    @property
    def formatted_amount(self) -> str:
        return f"KES {self.amount:,.2f}"