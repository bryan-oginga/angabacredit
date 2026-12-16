# loans/models/action_approval.py
"""
Maker-checker for sensitive staff actions other than repayments (those have
PendingRepayment). The organisation picks which actions need a second person
(GovernanceSettings.approval_required_actions); a staff member without
loans.verify_actions who does one of them leaves an ActionApproval, and
nothing happens until someone with that permission approves it. Approving
runs the same code the direct action runs (loans.services.action_approval).
"""
from django.db import models


class ActionApproval(models.Model):

    class Kind(models.TextChoices):
        WRITE_OFF           = "write_off",           "Write off a loan"
        WAIVE_PENALTY       = "waive_penalty",       "Waive penalties"
        CHARGE              = "charge",              "Add a penalty or fee by hand"
        MANUAL_DISBURSEMENT = "manual_disbursement", "Mark a loan as disbursed (cash/bank sent outside the system)"
        COLLATERAL_SALE     = "collateral_sale",     "Record a collateral sale"
        COLLATERAL_RELEASE  = "collateral_release",  "Release collateral to the client"
        LIMIT_CHANGE        = "limit_change",        "Change a client's loan limit or credit score"
        ROLLOVER            = "rollover",            "Roll a loan over into a new loan"

    class Status(models.TextChoices):
        PENDING  = "pending",  "Awaiting approval"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    kind    = models.CharField(max_length=30, choices=Kind.choices, db_index=True)
    status  = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING, db_index=True)
    loan    = models.ForeignKey("loans.LoanApplication", on_delete=models.CASCADE, null=True, blank=True,
                                related_name="action_approvals")
    member  = models.ForeignKey("members.Member", on_delete=models.CASCADE, null=True, blank=True,
                                related_name="action_approvals")
    object_id = models.PositiveIntegerField(null=True, blank=True)   # e.g. the collateral item
    payload   = models.JSONField(default=dict, blank=True)          # what the staff member submitted
    summary   = models.CharField(max_length=300, blank=True, default="")
    amount    = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)

    submitted_by = models.ForeignKey("tenant_accounts.TenantUser", on_delete=models.SET_NULL, null=True,
                                     blank=True, related_name="actions_submitted")
    submitted_by_label = models.CharField(max_length=255, blank=True, default="")
    submitted_at = models.DateTimeField(auto_now_add=True)

    reviewed_by = models.ForeignKey("tenant_accounts.TenantUser", on_delete=models.SET_NULL, null=True,
                                    blank=True, related_name="actions_reviewed")
    reviewed_by_label = models.CharField(max_length=255, blank=True, default="")
    reviewed_at = models.DateTimeField(null=True, blank=True)
    review_note = models.CharField(max_length=500, blank=True, default="")
    result      = models.JSONField(default=dict, blank=True)
    error       = models.CharField(max_length=500, blank=True, default="")

    class Meta:
        ordering = ["-submitted_at"]
        indexes = [models.Index(fields=["kind", "status"]), models.Index(fields=["loan", "status"])]

    def __str__(self):
        return f"{self.get_kind_display()} ({self.status})"
