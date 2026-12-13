# loans/services/repayment_approval.py
"""
Maker-checker for hand-recorded repayments (see PendingRepayment).

A loan officer records a repayment → it is held as PENDING, the loan is not
touched. Someone with loans.verify_repayment approves it → it is posted
through record_manual_repayment exactly as if it had been recorded directly,
crediting the officer who recorded it, or rejects it with a reason.
"""
from django.db import transaction
from django.utils import timezone

from loans.models.loan_audit_log import LoanAuditLog
from loans.models.pending_repayment import PendingRepayment
from loans.services.manual_repayment_service import (
    REPAYABLE_STATUSES, RepaymentNotAllowed, record_manual_repayment, reference_in_use,
)
from settings.utils import tenant_currency_code as _cur


class ApprovalError(Exception):
    pass


def approval_required(tenant_user) -> bool:
    """True when this staff member's repayments must wait for a checker."""
    from settings.models.governance_settings import GovernanceSettings
    gov = GovernanceSettings.objects.only("require_repayment_approval").first()
    if not (gov and gov.require_repayment_approval):
        return False
    return not (tenant_user and tenant_user.has_module_perm("loans", "verify_repayment"))


def _label(tenant_user, fallback=""):
    user = getattr(tenant_user, "user", None)
    return getattr(user, "email", None) or fallback or str(tenant_user or "")


def submit_repayment(*, loan, amount, payment_date, payment_method, reference="", notes="",
                     tenant_user=None, label="") -> PendingRepayment:
    if loan.loan_status not in REPAYABLE_STATUSES:
        raise RepaymentNotAllowed(
            f"Cannot record repayment for a loan with status '{loan.loan_status}'. "
            f"Loan must be Disbursed or Active."
        )
    used = reference_in_use(reference, payment_method)   # a receipt pays once, org-wide
    if used:
        raise ApprovalError(used)

    label = label or _label(tenant_user)
    with transaction.atomic():
        pending = PendingRepayment.objects.create(
            loan=loan, amount=amount, payment_date=payment_date, payment_method=payment_method,
            reference=reference or "", notes=notes or "",
            submitted_by=tenant_user, submitted_by_label=label,
        )
        LoanAuditLog.record(
            loan=loan,
            event_type=LoanAuditLog.EventType.REPAYMENT_SUBMITTED,
            description=(
                f"Repayment of {_cur()} {amount} submitted for approval. "
                f"Method: {payment_method.upper()} | Reference: {reference or '—'} | Payment date: {payment_date}"
            ),
            amount=amount,
            performed_by=label,
            metadata={"pending_repayment_id": pending.pk, "reference": reference, "notes": notes},
        )
    return pending


def _locked_pending(pk):
    pending = PendingRepayment.objects.select_for_update(of=("self",)).select_related("loan").filter(pk=pk).first()
    if pending is None:
        raise ApprovalError("Repayment not found.")
    if pending.status != PendingRepayment.Status.PENDING:
        raise ApprovalError(f"This repayment was already {pending.get_status_display().lower()}.")
    return pending


def verify_repayment(pk, *, tenant_user=None, label="", note=""):
    """Post the held repayment. Returns (pending, loan)."""
    label = label or _label(tenant_user)
    with transaction.atomic():
        pending = _locked_pending(pk)
        if tenant_user is not None and pending.submitted_by_id == tenant_user.pk:
            raise ApprovalError("You can't approve a repayment you recorded. Another approver must check it.")

        # Recorded elsewhere since it was submitted (paybill, another entry)? Don't post it twice.
        used = reference_in_use(pending.reference, pending.payment_method, exclude_pending_id=pending.pk)
        if used:
            raise ApprovalError(used)

        loan = record_manual_repayment(
            loan=pending.loan,
            amount=pending.amount,
            payment_date=pending.payment_date,
            payment_method=pending.payment_method,
            reference=pending.reference,
            notes=pending.notes,
            performed_by=pending.submitted_by_label,
            audit_metadata={"pending_repayment_id": pending.pk, "approved_by": label,
                            "approval_note": note},
        )
        pending.status = PendingRepayment.Status.APPROVED
        pending.reviewed_by = tenant_user
        pending.reviewed_by_label = label
        pending.reviewed_at = timezone.now()
        pending.review_note = (note or "")[:500]
        pending.save(update_fields=["status", "reviewed_by", "reviewed_by_label", "reviewed_at", "review_note"])
    return pending, loan


def reject_repayment(pk, *, reason, tenant_user=None, label=""):
    reason = (reason or "").strip()
    if not reason:
        raise ApprovalError("Give a reason so the staff member knows what to fix.")
    label = label or _label(tenant_user)
    with transaction.atomic():
        pending = _locked_pending(pk)
        pending.status = PendingRepayment.Status.REJECTED
        pending.reviewed_by = tenant_user
        pending.reviewed_by_label = label
        pending.reviewed_at = timezone.now()
        pending.review_note = reason[:500]
        pending.save(update_fields=["status", "reviewed_by", "reviewed_by_label", "reviewed_at", "review_note"])
        LoanAuditLog.record(
            loan=pending.loan,
            event_type=LoanAuditLog.EventType.REPAYMENT_REJECTED,
            description=f"Repayment of {_cur()} {pending.amount} recorded by {pending.submitted_by_label or '—'} "
                        f"rejected. Reason: {reason}",
            amount=pending.amount,
            performed_by=label,
            metadata={"pending_repayment_id": pending.pk, "reference": pending.reference},
        )
    return pending
