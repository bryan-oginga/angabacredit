# loans/models/pending_repayment.py
"""
Maker-checker for repayments recorded by hand. When the organisation turns on
GovernanceSettings.require_repayment_approval, a repayment keyed in by staff
who lack loans.verify_repayment is held here. Nothing touches the schedule or
the ledger until it is approved (loans.services.repayment_approval).
"""
from django.db import models

from .loan_application import LoanApplication


class PendingRepayment(models.Model):

    class Status(models.TextChoices):
        PENDING  = "pending",  "Awaiting approval"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    loan = models.ForeignKey(LoanApplication, on_delete=models.CASCADE, related_name="pending_repayments")

    amount         = models.DecimalField(max_digits=14, decimal_places=2)
    payment_date   = models.DateField()
    payment_method = models.CharField(max_length=20)
    reference      = models.CharField(max_length=100, blank=True, default="")
    notes          = models.CharField(max_length=500, blank=True, default="")

    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING, db_index=True)

    submitted_by = models.ForeignKey("tenant_accounts.TenantUser", on_delete=models.SET_NULL, null=True,
                                     blank=True, related_name="repayments_submitted")
    submitted_by_label = models.CharField(max_length=255, blank=True, default="")  # email, kept if the user goes
    submitted_at = models.DateTimeField(auto_now_add=True)

    reviewed_by = models.ForeignKey("tenant_accounts.TenantUser", on_delete=models.SET_NULL, null=True,
                                    blank=True, related_name="repayments_reviewed")
    reviewed_by_label = models.CharField(max_length=255, blank=True, default="")
    reviewed_at = models.DateTimeField(null=True, blank=True)
    review_note = models.CharField(max_length=500, blank=True, default="")

    class Meta:
        ordering = ["-submitted_at"]
        indexes = [models.Index(fields=["loan", "status"])]

    def __str__(self):
        return f"{self.loan.application_ref} KES {self.amount} ({self.status})"
