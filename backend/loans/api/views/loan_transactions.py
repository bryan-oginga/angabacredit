# loans/api/views/loan_transactions.py
"""
Unified transaction history endpoint for loan statements.

Merges three sources into a single chronological list:
  1. GeneralLedger  — disbursements, repayments (M-Pesa & manual)
  2. LoanRollover   — rollover events
  3. LoanAuditLog   — penalty entries
"""
import logging
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated

from finance.models.general_ledger import GeneralLedger
from loans.models.loan_application import LoanApplication
from loans.models.loan_rollover import LoanRollover
from loans.models.loan_audit_log import LoanAuditLog
from tenant_accounts.permissions.base import can

logger = logging.getLogger("loans.transactions")

# ── Display labels ─────────────────────────────────────────────────────────────

_DISPLAY_TYPE = {
    GeneralLedger.TransactionType.DISBURSEMENT:     "Disbursement",
    GeneralLedger.TransactionType.REPAYMENT:        "Repayment",
    GeneralLedger.TransactionType.MANUAL_REPAYMENT: "Repayment",
    GeneralLedger.TransactionType.FEE:              "Fee",
    GeneralLedger.TransactionType.ADJUSTMENT:       "Adjustment",
    GeneralLedger.TransactionType.REVERSAL:         "Reversal",
    GeneralLedger.TransactionType.WALLET_CREDIT:    "Wallet Credit",
    GeneralLedger.TransactionType.WALLET_DEBIT:     "Wallet Debit",
}

_DISPLAY_METHOD = {
    "mpesa_b2c_callback": "Mobile money",
    "mpesa_c2b_callback": "Mobile money",
    "mpesa_stk_callback": "Mobile money",
    "kopokopo_c2b":       "Kopo Kopo",
    "kopokopo_stk":       "Kopo Kopo",
    "kopokopo_b2c":       "Kopo Kopo",
    "manual_repayment":   "Manual",
    "manual":             "Manual",
    "system":             "System",
    "reconciliation":     "System",
    "admin":              "Admin",
}


def _method(entry):
    """Staff-entered payments name their method in the description ("… via MPESA")."""
    from finance.services.accounting_service import manual_method
    if entry.ledger_origin in ("manual", "manual_repayment"):
        named = {"MPESA": "MTN Mobile Money", "AIRTEL": "Airtel Money", "BANK": "Bank", "CASH": "Cash"}.get(manual_method(entry))
        if named:
            return named
    return _DISPLAY_METHOD.get(entry.ledger_origin or "", "—")


# ── Repayment split ────────────────────────────────────────────────────────────
# Each repayment is booked as a journal entry (source "repayment", keyed to the
# ledger row) whose credit lines say where the money went. Read the split from
# there so the statement always agrees with the books.

_SPLIT_BUCKET = {
    "1210": "principal",    # loans receivable
    "5900": "principal",    # principal recovered on a written-off loan
    "4010": "interest",
    "4020": "fees",
    "2040": "fees",         # charges collected for others
    "4040": "penalty",
    "2010": "overpayment",  # held in the member's wallet
}


def _repayment_splits(ledger_ids):
    """{ledger_id: {principal, interest, fees, penalty, overpayment}} for posted repayments."""
    from decimal import Decimal
    from finance.models.accounting import JournalLine

    if not ledger_ids:
        return {}
    lines = (
        JournalLine.objects
        .filter(
            entry__source_type="repayment",
            entry__source_id__in=[str(i) for i in ledger_ids],
            entry__is_reversed=False,
            entry__reversal_of__isnull=True,
            credit__gt=0,
        )
        .values_list("entry__source_id", "account__code", "credit")
    )
    splits = {}
    for source_id, code, credit in lines:
        bucket = _SPLIT_BUCKET.get(code)
        if bucket is None:
            continue
        split = splits.setdefault(int(source_id), {k: Decimal("0.00") for k in set(_SPLIT_BUCKET.values())})
        split[bucket] += credit
    return {lid: {k: str(v) for k, v in s.items()} for lid, s in splits.items()}


_REPAYMENT_TYPES = (
    GeneralLedger.TransactionType.REPAYMENT,
    GeneralLedger.TransactionType.MANUAL_REPAYMENT,
)


def _ledger_events(ledger_qs):
    entries = list(ledger_qs)
    splits = _repayment_splits([e.id for e in entries if e.transaction_type in _REPAYMENT_TYPES])
    events = []
    for entry in entries:
        event = _ledger_to_event(entry)
        if entry.transaction_type in _REPAYMENT_TYPES:
            event["breakdown"] = splits.get(entry.id)  # None: not booked (accounting off or posting failed)
        events.append(event)
    return events


# ── Serialisers ────────────────────────────────────────────────────────────────

def _ledger_to_event(entry):
    loan = entry.loan_application
    tx_type = _DISPLAY_TYPE.get(entry.transaction_type, entry.transaction_type.replace("_", " ").title())
    return {
        "id":           f"ledger-{entry.id}",
        "date":         entry.transaction_date.isoformat(),
        "type":         tx_type,
        "loan_ref":     loan.application_ref if loan else "—",
        "loan_product": (loan.loan_product.name if loan and loan.loan_product else "—"),
        "amount":       str(entry.amount),
        "method":       _method(entry),
        "reference":    entry.payment_reference or "—",
        "notes":        entry.description or None,
    }


def _rollover_to_event(rollover):
    orig = rollover.original_loan
    new  = rollover.new_loan
    return {
        "id":           f"rollover-{rollover.id}",
        "date":         rollover.rollover_date.isoformat(),
        "type":         "Rollover",
        "loan_ref":     orig.application_ref if orig else "—",
        "loan_product": (orig.loan_product.name if orig and orig.loan_product else "—"),
        "amount":       str(rollover.rolled_over_balance),
        "method":       "—",
        "reference":    f"→ {new.application_ref}" if new else "—",
        "notes":        rollover.notes or None,
    }


def _penalty_to_event(log_entry):
    loan = log_entry.loan
    return {
        "id":           f"penalty-{log_entry.id}",
        "date":         log_entry.created_at.isoformat(),
        "type":         "Penalty",
        "loan_ref":     loan.application_ref if loan else "—",
        "loan_product": (loan.loan_product.name if loan and loan.loan_product else "—"),
        "amount":       str(log_entry.amount or "0.00"),
        "method":       "—",
        "reference":    "—",
        "notes":        log_entry.description or None,
    }


# ── View ──────────────────────────────────────────────────────────────────────

class LoanTransactionListView(APIView):
    """
    GET /api/v1/loans/transactions/?loan=<id>
    GET /api/v1/loans/transactions/?member=<id>

    Returns a unified, date-sorted list of all financial events for
    a specific loan or all loans belonging to a member.
    """
    permission_classes = [IsAuthenticated, can("loans", "view")]

    def get(self, request):
        loan_id   = request.query_params.get("loan")
        member_id = request.query_params.get("member")

        if not loan_id and not member_id:
            return Response(
                {"detail": "Provide ?loan=<id> or ?member=<id>"},
                status=400,
            )

        # Branch / officer / account-manager scope — same rule as opening the
        # loan or the client, so an id from another branch reveals nothing.
        from rest_framework.exceptions import NotFound
        from lendpoint.common.scoping import loan_in_scope, member_in_scope
        from members.models import Member
        if loan_id:
            loan = LoanApplication.objects.select_related("applicant").filter(pk=loan_id).first() \
                if str(loan_id).isdigit() else None
            if loan is None or not loan_in_scope(request, self, loan):
                raise NotFound("Loan not found.")
        else:
            member = Member.objects.filter(pk=member_id).first() if str(member_id).isdigit() else None
            if member is None or not member_in_scope(request.user.tenant_profile, member):
                raise NotFound("Client not found.")

        events = []

        if loan_id:
            # ── GeneralLedger entries for this loan ───────────────────
            ledger_qs = (
                GeneralLedger.objects
                .filter(loan_application_id=loan_id)
                .select_related(
                    "loan_application",
                    "loan_application__loan_product",
                )
                .order_by("transaction_date", "id")
            )
            events.extend(_ledger_events(ledger_qs))

            # ── Rollover events — this loan was the source ─────────────
            for ro in LoanRollover.objects.filter(
                original_loan_id=loan_id
            ).select_related("original_loan__loan_product", "new_loan"):
                events.append(_rollover_to_event(ro))

            # ── Rollover events — this loan was created by a rollover ──
            for ro in LoanRollover.objects.filter(
                new_loan_id=loan_id
            ).select_related("original_loan", "new_loan__loan_product"):
                events.append({
                    "id":           f"rollover-in-{ro.id}",
                    "date":         ro.rollover_date.isoformat(),
                    "type":         "Rollover",
                    "loan_ref":     ro.new_loan.application_ref if ro.new_loan else "—",
                    "loan_product": (ro.new_loan.loan_product.name if ro.new_loan and ro.new_loan.loan_product else "—"),
                    "amount":       str(ro.rolled_over_balance),
                    "method":       "—",
                    "reference":    f"Rolled from {ro.original_loan.application_ref}" if ro.original_loan else "—",
                    "notes":        ro.notes or "Loan created from rollover",
                })

            # ── Penalty audit log entries for this loan ────────────────
            for log in LoanAuditLog.objects.filter(
                loan_id=loan_id,
                event_type=LoanAuditLog.EventType.PENALTY_APPLIED,
            ).select_related("loan__loan_product"):
                events.append(_penalty_to_event(log))

        else:
            # ── All loan-linked ledger entries for this member ─────────
            ledger_qs = (
                GeneralLedger.objects
                .filter(
                    member_id=member_id,
                    loan_application__isnull=False,
                )
                .select_related(
                    "loan_application",
                    "loan_application__loan_product",
                )
                .order_by("transaction_date", "id")
            )
            events.extend(_ledger_events(ledger_qs))

            # ── All rollovers for this member's loans ──────────────────
            for ro in LoanRollover.objects.filter(
                original_loan__applicant_id=member_id
            ).select_related("original_loan__loan_product", "new_loan"):
                events.append(_rollover_to_event(ro))

            # ── All penalty audit entries for this member's loans ──────
            for log in LoanAuditLog.objects.filter(
                loan__applicant_id=member_id,
                event_type=LoanAuditLog.EventType.PENALTY_APPLIED,
            ).select_related("loan__loan_product"):
                events.append(_penalty_to_event(log))

        # Sort by date ascending
        events.sort(key=lambda e: e["date"])

        return Response(events)
