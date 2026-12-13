from django.db import models

from .loan_application import LoanApplication


class LoanSettlement(models.Model):
    """
    An early settlement applied to a loan (loans.services.settlement_service):
    the quote it was based on, and the installments it replaced — kept so the
    settlement can be cancelled (the original schedule comes back) if the
    client doesn't pay.
    """

    class Mode(models.TextChoices):
        PRORATA = "prorata", "Pro-rata to the settlement date"
        LAST    = "last",    "Up to the last installment date"
        NEXT    = "next",    "Up to the next installment date"
        ALL     = "all",     "Everything remaining (no rebate)"

    class Status(models.TextChoices):
        APPLIED   = "applied",   "Applied — awaiting payment"
        PAID      = "paid",      "Paid"
        CANCELLED = "cancelled", "Cancelled"

    loan          = models.ForeignKey(LoanApplication, on_delete=models.CASCADE, related_name="settlements")
    settle_on     = models.DateField()
    interest_mode = models.CharField(max_length=10, choices=Mode.choices)
    fee_mode      = models.CharField(max_length=10, choices=Mode.choices)
    amount        = models.DecimalField(max_digits=14, decimal_places=2)
    quote         = models.JSONField(default=dict)        # the figures shown to the client
    replaced_rows = models.JSONField(default=list)        # schedule rows as they were, for cancelling
    status        = models.CharField(max_length=10, choices=Status.choices, default=Status.APPLIED)
    created_by    = models.CharField(max_length=150, blank=True, default="")
    created_at    = models.DateTimeField(auto_now_add=True)
    cancelled_at  = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Settlement {self.loan.application_ref} on {self.settle_on}: {self.amount}"
