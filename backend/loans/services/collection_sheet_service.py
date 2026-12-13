"""
Collection sheets — the field-collection worklists (Loandisk's "Collection
Sheets" menu): who to collect from, how much, and since when.

  daily          loans with an installment due on a given date (+ their arrears),
                 optionally also every loan in arrears — printed for collectors
  missed         open loans with at least one missed (unpaid, past-due) installment
  past_maturity  open loans whose final due date has passed with a balance left
  due_date       open loans whose final due date falls in a range (past or future) —
                 "who is due between 7 Dec and 7 Jan", for lenders who think in
                 loan due dates rather than installments (Elefex, monthly loans
                 repaid daily). Only the loan's own due date counts: a loan due
                 outside the range is never listed, part-paid or not.

Each builder takes an already-scoped LoanApplication queryset (branch/officer
scope is applied by the caller via lendpoint.common.scoping), so the views and
the reminder task share one definition of every amount.
"""
from collections import defaultdict
from decimal import Decimal

from django.db.models import Max, Min

from finance.models.general_ledger import GeneralLedger
from loans.models.loan_application import LoanApplication
from loans.models.repayment_schedule import LoanRepaymentSchedule

ZERO = Decimal("0.00")
OPEN_STATUSES = [LoanApplication.LoanStatus.ACTIVE, LoanApplication.LoanStatus.DISBURSED]
SHEETS = ("daily", "missed", "past_maturity", "due_date")


def open_loans():
    return LoanApplication.objects.filter(loan_status__in=OPEN_STATUSES)


def _last_payments(loan_ids):
    return dict(
        GeneralLedger.objects.filter(
            loan_application_id__in=loan_ids,
            transaction_type__in=[
                GeneralLedger.TransactionType.REPAYMENT,
                GeneralLedger.TransactionType.MANUAL_REPAYMENT,
            ],
            entry_type=GeneralLedger.EntryType.CREDIT,
        ).values("loan_application_id").annotate(last=Max("transaction_date"))
        .values_list("loan_application_id", "last")
    )


def _base_row(loan):
    member = loan.applicant
    officer = loan.assigned_officer
    return {
        "loan_id": loan.id,
        "application_ref": loan.application_ref,
        "member_name": member.full_name,
        "membership_number": member.membership_number,
        "phone": member.phone_number,
        "officer_name": f"{officer.first_name} {officer.last_name}".strip() if officer else "",
        "branch_name": loan.branch.name if loan.branch_id else "",
        "loan_product_name": loan.loan_product.name if loan.loan_product_id else "",
        "outstanding_balance": loan.outstanding_balance or ZERO,
        "maturity_date": loan.due_date,
    }


def _loans_by_id(loans_qs, ids):
    return {
        l.id: l for l in loans_qs.filter(id__in=ids).select_related(
            "applicant__tenant_user", "assigned_officer", "branch", "loan_product",
        )
    }


def daily_sheet(loans_qs, on_date, include_arrears=False):
    """
    Per loan: what falls due on `on_date` (scheduled, already paid, still due),
    the arrears from earlier missed installments, and the total to collect.
    """
    per_loan = defaultdict(lambda: {"scheduled": ZERO, "paid": ZERO, "arrears": ZERO})
    schedules = LoanRepaymentSchedule.objects.filter(loan__in=loans_qs, due_date__lte=on_date).only(
        "loan_id", "due_date", "amount_due", "penalty_amount", "amount_paid", "is_paid",
    )
    for s in schedules:
        if s.due_date == on_date:
            agg = per_loan[s.loan_id]
            agg["scheduled"] += s.total_due
            agg["paid"] += s.amount_paid or ZERO
        elif not s.is_paid:
            per_loan[s.loan_id]["arrears"] += s.balance_remaining

    wanted = [
        loan_id for loan_id, a in per_loan.items()
        if a["scheduled"] > 0 or (include_arrears and a["arrears"] > 0)
    ]
    loans = _loans_by_id(loans_qs, wanted)
    last = _last_payments(wanted)
    rows = []
    for loan_id in wanted:
        loan = loans.get(loan_id)
        if loan is None:
            continue
        a = per_loan[loan_id]
        due_today = max(a["scheduled"] - a["paid"], ZERO)
        rows.append({
            **_base_row(loan),
            "scheduled": a["scheduled"],
            "paid_today": a["paid"],
            "due_today": due_today,
            "arrears": a["arrears"],
            "to_collect": due_today + a["arrears"],
            "last_payment_date": last.get(loan_id),
        })
    rows.sort(key=lambda r: (r["officer_name"], r["member_name"]))
    return rows


def missed_sheet(loans_qs, today, date_from=None, date_to=None):
    """
    Unpaid installments that fell due in [date_from, date_to] (either end
    optional). With no range: everything due before today, as before. A range
    that includes today counts today's unpaid installments as missed too —
    "who didn't pay today".
    """
    per_loan = defaultdict(lambda: {"count": 0, "amount": ZERO, "oldest": None})
    rows_qs = LoanRepaymentSchedule.objects.filter(loan__in=loans_qs, is_paid=False)
    if date_from is None and date_to is None:
        rows_qs = rows_qs.filter(due_date__lt=today)
    else:
        if date_from:
            rows_qs = rows_qs.filter(due_date__gte=date_from)
        rows_qs = rows_qs.filter(due_date__lte=min(date_to or today, today))
    for s in rows_qs:
        agg = per_loan[s.loan_id]
        agg["count"] += 1
        agg["amount"] += s.balance_remaining
        agg["oldest"] = min(agg["oldest"] or s.due_date, s.due_date)

    next_due = dict(
        LoanRepaymentSchedule.objects.filter(loan_id__in=list(per_loan), is_paid=False, due_date__gte=today)
        .values("loan_id").annotate(d=Min("due_date")).values_list("loan_id", "d")
    )
    loans = _loans_by_id(loans_qs, list(per_loan))
    last = _last_payments(list(per_loan))
    rows = []
    for loan_id, a in per_loan.items():
        loan = loans.get(loan_id)
        if loan is None:
            continue
        rows.append({
            **_base_row(loan),
            "missed_count": a["count"],
            "missed_amount": a["amount"],
            "oldest_missed_date": a["oldest"],
            "days_late": max((today - a["oldest"]).days, 0),
            "next_due_date": next_due.get(loan_id),
            "last_payment_date": last.get(loan_id),
        })
    rows.sort(key=lambda r: -r["days_late"])
    return rows


def past_maturity_sheet(loans_qs, today, date_from=None, date_to=None):
    """Loans whose final due date is in [date_from, date_to] (default: before today) with a balance left."""
    qs = loans_qs.filter(outstanding_balance__gt=0)
    if date_from is None and date_to is None:
        qs = qs.filter(due_date__lt=today)
    else:
        if date_from:
            qs = qs.filter(due_date__gte=date_from)
        qs = qs.filter(due_date__lte=min(date_to or today, today))
    qs = qs.select_related(
        "applicant__tenant_user", "assigned_officer", "branch", "loan_product",
    )
    loans = list(qs)
    last = _last_payments([l.id for l in loans])
    rows = [
        {
            **_base_row(loan),
            "principal_amount": loan.principal_amount,
            "days_past_maturity": max((today - loan.due_date).days, 0),
            "loan_penalty": loan.loan_penalty or ZERO,
            "last_payment_date": last.get(loan.id),
        }
        for loan in loans
    ]
    rows.sort(key=lambda r: -r["days_past_maturity"])
    return rows


def due_date_sheet(loans_qs, today, date_from=None, date_to=None):
    """Open loans with a balance whose final due date is in [date_from, date_to] (either end optional)."""
    qs = loans_qs.filter(outstanding_balance__gt=0, due_date__isnull=False)
    if date_from:
        qs = qs.filter(due_date__gte=date_from)
    if date_to:
        qs = qs.filter(due_date__lte=date_to)
    loans = list(qs.select_related("applicant__tenant_user", "assigned_officer", "branch", "loan_product"))
    last = _last_payments([l.id for l in loans])
    rows = []
    for loan in loans:
        repayable = (loan.total_repayment or ZERO) + (loan.loan_penalty or ZERO)
        balance = loan.outstanding_balance or ZERO
        rows.append({
            **_base_row(loan),
            "principal_amount": loan.principal_amount,
            "total_repayable": repayable,
            "amount_paid": max(repayable - balance, ZERO),
            "days_to_due": (loan.due_date - today).days,   # negative: that many days late
            "last_payment_date": last.get(loan.id),
        })
    rows.sort(key=lambda r: (r["maturity_date"], r["member_name"]))
    return rows
