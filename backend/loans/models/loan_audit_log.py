# loans/models/loan_audit_log.py
from __future__ import annotations

from decimal import Decimal

from django.db import models
from django.utils import timezone


class LoanAuditLog(models.Model):

    class EventType(models.TextChoices):
        APPROVED                  = "approved",                   "Approved"
        REJECTED                  = "rejected",                   "Rejected"
        DISBURSED                 = "disbursed",                  "Disbursed"
        ROLLED_OVER               = "rolled_over",                "Rolled Over"
        TOPPED_UP                 = "topped_up",                  "Topped Up"
        EARLY_REPAYMENT_DISCOUNT  = "early_repayment_discount",   "Early Repayment Discount"
        PENALTY_APPLIED           = "penalty_applied",            "Penalty Applied"
        PENALTY_WAIVED            = "penalty_waived",             "Penalty Waived"
        FEE_CHARGED               = "fee_charged",                "Fee Charged"
        REPAYMENT                 = "repayment",                  "Repayment"
        REPAYMENT_SUBMITTED       = "repayment_submitted",        "Repayment Submitted For Approval"
        REPAYMENT_REJECTED        = "repayment_rejected",         "Repayment Rejected"
        ACTION_SUBMITTED          = "action_submitted",           "Submitted For Approval"
        ACTION_APPROVED           = "action_approved",            "Approved By Checker"
        ACTION_REJECTED           = "action_rejected",            "Rejected By Checker"
        STATUS_CHANGED            = "status_changed",             "Status Changed"
        FLAGGED_FOR_REVIEW        = "flagged_for_review",         "Flagged For Review"
        STK_PUSH_SENT             = "stk_push_sent",              "M-Pesa Prompt Sent"
        CRB_CHECK                 = "crb_check",                  "Credit Bureau Check"
        RESTRUCTURED              = "restructured",               "Restructured"
        GUARANTOR_RECOVERY        = "guarantor_recovery",         "Paid By Guarantor"

    loan = models.ForeignKey(
        "loans.LoanApplication",
        on_delete=models.CASCADE,
        related_name="audit_logs",
    )

    event_type    = models.CharField(max_length=50, choices=EventType.choices, db_index=True)
    description   = models.TextField()
    amount        = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    performed_by  = models.CharField(max_length=150, null=True, blank=True)
    metadata      = models.JSONField(default=dict, blank=True)
    created_at    = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        app_label           = "loans"
        verbose_name        = "Loan Audit Log"
        verbose_name_plural = "Loan Audit Logs"
        ordering            = ["-created_at"]
        indexes = [
            models.Index(fields=["loan", "event_type"]),
        ]

    def __str__(self) -> str:
        return f"{self.loan.application_ref} — {self.event_type} @ {self.created_at:%Y-%m-%d %H:%M}"

    @classmethod
    def record(
        cls,
        loan,
        event_type: str,
        description: str,
        amount: Decimal | None = None,
        performed_by: str | None = None,
        metadata: dict | None = None,
    ) -> "LoanAuditLog":
        return cls.objects.create(
            loan=loan,
            event_type=event_type,
            description=description,
            amount=amount,
            performed_by=performed_by,
            metadata=metadata or {},
        )
