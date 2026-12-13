"""
Client-facing names for ledger transactions, used wherever the member
portal (web and mobile) shows a transaction. The ledger's own `description`
is written for staff ("Manual loan disbursement: LN26001 via CASH") — a
client only needs to know what happened, not how staff recorded it.
"""
from finance.models.general_ledger import GeneralLedger

T = GeneralLedger.TransactionType

# Short, plain labels (the loan ref sits beside each line already).
CLIENT_LABELS = {
    T.DISBURSEMENT:     "Disbursement",
    T.REPAYMENT:        "Repayment",
    T.MANUAL_REPAYMENT: "Repayment",
    T.FEE:              "Fee",
    T.REFUND:           "Refund",
    T.ADJUSTMENT:       "Balance adjustment",
    T.REVERSAL:         "Reversal",
    T.WALLET_CREDIT:    "Account credit",
    T.WALLET_DEBIT:     "Account debit",
}


def client_label(entry):
    return CLIENT_LABELS.get(entry.transaction_type) or entry.get_transaction_type_display()


# Loan events a client should see in Activity that never touch the ledger.
# Approved / rejected are deliberately absent: they're the institution's
# application workflow, which the app has no part in (Play policy — see the
# mobile README). STATUS_CHANGED is staff housekeeping.
def client_event_lines(member, range_param=None, date_from=None, date_to=None, today=None):
    from datetime import timedelta
    from loans.models.loan_audit_log import LoanAuditLog

    E = LoanAuditLog.EventType
    qs = (
        LoanAuditLog.objects
        .filter(loan__applicant=member,
                event_type__in=[E.ROLLED_OVER, E.PENALTY_APPLIED, E.EARLY_REPAYMENT_DISCOUNT])
        .select_related("loan")
    )
    if today is not None:
        if range_param == "30d":
            qs = qs.filter(created_at__date__gte=today - timedelta(days=30))
        elif range_param == "3m":
            qs = qs.filter(created_at__date__gte=today - timedelta(days=90))
        elif range_param == "6m":
            qs = qs.filter(created_at__date__gte=today - timedelta(days=180))
        elif range_param == "year":
            qs = qs.filter(created_at__year=today.year)
        elif range_param == "custom":
            if date_from:
                qs = qs.filter(created_at__date__gte=date_from)
            if date_to:
                qs = qs.filter(created_at__date__lte=date_to)

    lines = []
    for log in qs:
        meta = log.metadata or {}
        if log.event_type == E.ROLLED_OVER:
            # A rollover writes two entries (old loan + new loan); show it once.
            if not meta.get("new_loan_ref"):
                continue
            label = f"Rolled over to {meta['new_loan_ref']}"
        elif log.event_type == E.PENALTY_APPLIED:
            label = "Late fee"
        else:
            label = "Early repayment discount"
        lines.append({
            "id": f"event-{log.pk}",
            "date": log.created_at.isoformat(),
            "label": label,
            "type": "event",
            "event": log.event_type,
            "category": "loan",
            "amount": str(log.amount) if log.amount is not None else None,
            "balance": None,
            "ref": log.loan.application_ref,
        })
    return lines
