# loans/models/loan_rollover.py
from decimal import Decimal
from django.db import models


class LoanRollover(models.Model):
    original_loan = models.ForeignKey(
        "loans.LoanApplication",
        on_delete=models.PROTECT,
        related_name="rollover_sources",
    )
    new_loan = models.ForeignKey(
        "loans.LoanApplication",
        on_delete=models.PROTECT,
        related_name="rollover_result",
    )
    rolled_over_balance = models.DecimalField(max_digits=14, decimal_places=2)
    rollover_date = models.DateTimeField(auto_now_add=True)
    notes = models.TextField(blank=True)
    created_by = models.CharField(max_length=150, null=True, blank=True)

    class Meta:
        app_label = "loans"
        verbose_name = "Loan Rollover"
        verbose_name_plural = "Loan Rollovers"
        ordering = ["-rollover_date"]

    def __str__(self):
        return (
            f"{self.original_loan.application_ref} → {self.new_loan.application_ref}"
        )
