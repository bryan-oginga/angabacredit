"""
Return an approved loan to Pending so a mistake (a missing charge, the wrong
term or amount) can be fixed on the same application, then approved again.

Only before any payout is attempted: an Approved loan has no schedule and
nothing in the books yet. Disbursing and Disbursement_Failed loans are refused,
because a payout that looks failed can still go through at the old amount.
"""
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction

from loans.models.action_approval import ActionApproval
from loans.models.loan_application import LoanApplication
from loans.models.loan_audit_log import LoanAuditLog

S = LoanApplication.LoanStatus
ZERO = Decimal("0.00")
LABELS = {"principal": "Amount", "rate": "Interest rate", "product": "Product", "term": "Term",
          "charges": "Charges", "total": "Total repayment", "payout": "Payout", "guarantors": "Guarantors"}


def snapshot(loan) -> dict:
    """The approved terms, to compare with when it's approved again."""
    money = lambda v: f"{Decimal(str(v or 0)):.2f}"
    return {
        "principal": money(loan.principal_amount),
        "rate": money(loan.interest_rate),
        "product": loan.loan_product.name,
        "term": loan.term_label,
        "charges": ", ".join(f"{f.get('name') or 'Registration fee'} {money(f['amount'])}"
                             for f in loan.extra_fees or [] if f.get("amount") is not None) or "none",
        "total": money(loan.total_repayment),
        "payout": money(loan.disbursement_amount),
        "guarantors": ", ".join(sorted(f"{g.full_name or g.member or ''} {g.phone_number or ''}".strip()
                                       for g in loan.guarantors.select_related("member"))) or "none",
    }


def return_for_correction(loan, *, reason, performed_by="") -> LoanApplication:
    reason = (reason or "").strip()
    if not reason:
        raise ValidationError("Say what needs correcting.")
    with transaction.atomic():
        # Same lock as disburse(): only one of the two can win.
        loan = LoanApplication.objects.select_for_update().get(pk=loan.pk)
        if loan.loan_status != S.APPROVED:
            raise ValidationError(
                f"Only an approved loan that hasn't been paid out can be returned. This one is "
                f"{loan.get_loan_status_display()}.")
        if loan.disbursement_date or loan.mpesa_b2c_transactions.exists():
            raise ValidationError("A payout has already been attempted for this loan, so it can't be returned.")
        if loan.action_approvals.filter(kind=ActionApproval.Kind.MANUAL_DISBURSEMENT,
                                        status=ActionApproval.Status.PENDING).exists():
            raise ValidationError("A disbursement of this loan is waiting for approval. Reject it first.")

        before = snapshot(loan)
        # Approval stores the product's fee. Let it be worked out again (the amount may change)
        # unless staff set their own.
        if loan.processing_fee is not None and loan.processing_fee == loan._get_processing_fee(loan.principal_amount):
            loan.processing_fee = None
        loan.loan_status = S.PENDING
        loan.approval_date = loan.approved_by = None
        for field in ("loan_yield", "legal_fee", "total_repayment", "net_disbursement", "interest_withheld",
                      "outstanding_balance"):
            setattr(loan, field, ZERO)
        loan.save(update_fields=[
            "loan_status", "approval_date", "approved_by", "processing_fee", "loan_yield", "legal_fee",
            "total_repayment", "net_disbursement", "interest_withheld", "outstanding_balance"])
        LoanAuditLog.record(
            loan=loan, event_type=LoanAuditLog.EventType.STATUS_CHANGED,
            description=f"Returned for correction (Approved → Pending). Reason: {reason}",
            performed_by=performed_by, metadata={"correction": before, "reason": reason})
    return loan


def changes_since_return(loan):
    """
    None if this approval isn't a re-approval; otherwise {field: (before, after)}
    for what changed since the loan was last returned. Call before recording the approval.
    """
    last = loan.audit_logs.filter(
        event_type__in=[LoanAuditLog.EventType.APPROVED, LoanAuditLog.EventType.STATUS_CHANGED],
    ).order_by("-created_at", "-pk").first()
    before = (last.metadata or {}).get("correction") if last else None
    if not before:
        return None
    after = snapshot(loan)
    return {k: (before.get(k), after[k]) for k in LABELS if before.get(k) != after[k]}


def describe(changes) -> str:
    if not changes:
        return "Nothing changed."
    return " | ".join(f"{LABELS[k]}: {old} → {new}" for k, (old, new) in changes.items())
