"""
Restructure a running loan: same loan, same number, new repayment plan for what's still owed.

For a borrower who can't keep up with the current plan. Nothing new is paid out (that's a top-up)
and the loan isn't closed into a new one (that's a rollover). What changes:

  - every unpaid instalment is retired at what was already paid on it;
  - the unpaid principal, plus the interest and fees the lender keeps (interest_mode), plus any
    extra interest for the new term (extra_rate % of the unpaid principal), is spread over
    `installments` equal instalments, every `frequency`, from `first_due_date`;
  - unpaid penalties are kept, spread over the new instalments with the rest, or waived.

The new instalments are equal: penalties, interest and principal all spread evenly over the plan.

Zero-rated (freeze_charges) is how lenders park a bad loan: the client owes what they owe today
(arrears, fees and penalties included, unless waived) spread over a period, e.g. 90 days, and the
loan never grows again: no penalties, no interest, no rollover or extension. charge_stop.stopped()
answers True for it, which every charge path asks (through in_duplum.room or directly).

    interest_mode "keep"     all unpaid interest and fees stay owed (re-spread only)
                  "arrears"  only those of instalments already past due; the rest is dropped
                  "waive"    none: the borrower owes the principal (+ extra interest) only

Interest, fees and penalties are booked when paid (accounting_service.post_repayment), so
dropping them needs no journal; the paid portions stay on the retired rows, so what earlier
repayments posted still matches the schedule. The loan stops any automatic at-maturity action
(rollover, monthly cycle): the agreed plan replaces it.
"""
import calendar
from datetime import date, timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Max

from finance.services import accounting_math as am
from loans.models.loan_application import LoanApplication
from loans.models.loan_audit_log import LoanAuditLog
from loans.models.repayment_schedule import LoanRepaymentSchedule

ZERO = Decimal("0.00")
KEEP, ARREARS, WAIVE = "keep", "arrears", "waive"
INTEREST_MODES = (KEEP, ARREARS, WAIVE)
FREQUENCIES = {"daily": 1, "weekly": 7, "biweekly": 14, "monthly": None}
MAX_INSTALLMENTS = 365   # a daily plan can run most of a year


def _q(v) -> Decimal:
    return am.q(v)


def _dates(first: date, n: int, frequency: str):
    step = FREQUENCIES[frequency]
    if step is not None:
        return [first + timedelta(days=step * i) for i in range(n)]
    # Monthly, counted from the first date each time: 31 Jan → 28 Feb → 31 Mar (not 28 Mar).
    out = []
    for i in range(n):
        y, m = divmod(first.month - 1 + i, 12)
        y, m = first.year + y, m + 1
        out.append(date(y, m, min(first.day, calendar.monthrange(y, m)[1])))
    return out


def _owed(loan, today):
    """Unpaid principal / interest / fees / penalties, split into past due and not yet due."""
    from finance.services.accounting_service import ensure_components
    from loans.services.cycle_service import _unpaid

    ensure_components(loan)
    rows = list(loan.repayment_schedule.filter(is_paid=False).order_by("due_date", "installment_number"))
    owed = {"principal": ZERO, "interest_due": ZERO, "interest_future": ZERO, "penalty": ZERO}
    for row in rows:
        u = _unpaid(row)
        owed["principal"] += u["principal"]
        owed["penalty"] += u["penalty"]
        key = "interest_due" if row.due_date < today else "interest_future"
        owed[key] += u["interest"] + u["fees"]   # fees travel with interest: both are charges
    return rows, {k: _q(v) for k, v in owed.items()}


def _validate(loan, installments, frequency, first_due_date, interest_mode, extra_rate, today, freeze):
    if loan.loan_status not in (LoanApplication.LoanStatus.ACTIVE, LoanApplication.LoanStatus.DISBURSED):
        raise ValidationError("Only a running loan can be restructured.")
    if frequency not in FREQUENCIES:
        raise ValidationError("Choose daily, weekly, every 2 weeks or monthly.")
    if interest_mode not in INTEREST_MODES:
        raise ValidationError("Choose what happens to the interest still owed.")
    if not 1 <= installments <= MAX_INSTALLMENTS:
        raise ValidationError(f"Give between 1 and {MAX_INSTALLMENTS} instalments.")
    if extra_rate < 0:
        raise ValidationError("The extra interest can't be negative.")
    if first_due_date <= today:
        raise ValidationError("The first new instalment must be due after today.")
    if extra_rate > 0 and freeze:
        raise ValidationError("A zero-rated loan takes no extra interest.")
    if extra_rate > 0:
        from loans.services import charge_stop
        if charge_stop.stopped(loan):
            raise ValidationError(f"No extra interest on this loan: {charge_stop.reason(loan)}.")


def _plan(loan, *, installments, frequency, first_due_date, interest_mode, waive_penalties, extra_rate, today,
          freeze_charges=False):
    installments, extra_rate = int(installments), Decimal(str(extra_rate or 0))
    if isinstance(first_due_date, str):
        first_due_date = date.fromisoformat(first_due_date)
    _validate(loan, installments, frequency, first_due_date, interest_mode, extra_rate, today, freeze_charges)
    rows, owed = _owed(loan, today)
    if not rows:
        raise ValidationError("This loan has nothing left to pay.")

    principal = owed["principal"]
    kept = {KEEP: owed["interest_due"] + owed["interest_future"], ARREARS: owed["interest_due"], WAIVE: ZERO}[interest_mode]
    extra = _q(principal * extra_rate / 100)
    total = principal + kept + extra
    if total <= 0:
        raise ValidationError("Nothing would be left to pay: keep some interest or penalties, or close the loan.")
    penalty = ZERO if waive_penalties else owed["penalty"]
    waived = {"interest": owed["interest_due"] + owed["interest_future"] - kept,
              "penalty": owed["penalty"] - penalty}

    def even(amount):
        each = _q(amount / installments)
        return [each] * (installments - 1) + [amount - each * (installments - 1)]

    # Equal instalments of everything owed; each carries its share of the penalties, the rest is
    # principal and interest (kept interest and fees are all booked as interest; fees stay at 0).
    grand = even(total + penalty)
    penalties = even(penalty)
    amounts = [g - pen for g, pen in zip(grand, penalties)]
    if any(a < 0 for a in amounts):   # rounding on a near-zero remainder
        amounts, penalties = even(total), even(penalty)
    dates = _dates(first_due_date, installments, frequency)
    split = am.split_installments(principal, kept + extra, amounts)
    return {
        "rows": rows, "owed": owed, "principal": principal, "kept_interest": kept, "extra_interest": extra,
        "penalty": penalty, "waived": waived, "total": total + penalty,
        "schedule": [{"due_date": d, "amount": a, "penalty": pen, **s}
                     for d, a, pen, s in zip(dates, amounts, penalties, split)],
        "installments": installments, "frequency": frequency, "interest_mode": interest_mode,
        "extra_rate": extra_rate, "freeze": bool(freeze_charges),
    }


def preview(loan, **kw):
    from settings.utils import tenant_localdate
    p = _plan(loan, today=tenant_localdate(), **kw)
    return {
        "balance_now": str(_q(sum((p["owed"][k] for k in p["owed"]), ZERO))),
        "principal": str(p["principal"]), "kept_interest": str(p["kept_interest"]),
        "extra_interest": str(p["extra_interest"]), "penalty": str(p["penalty"]),
        "waived_interest": str(p["waived"]["interest"]), "waived_penalty": str(p["waived"]["penalty"]),
        "total": str(p["total"]),
        "zero_rated": p["freeze"],
        "schedule": [{"due_date": str(r["due_date"]), "amount": str(r["amount"] + r["penalty"])}
                     for r in p["schedule"]],
    }


def restructure(loan, *, reason="", performed_by="", **kw):
    from settings.utils import tenant_currency_code as _cur, tenant_localdate

    today = tenant_localdate()
    with transaction.atomic():
        loan = LoanApplication.objects.select_for_update().get(pk=loan.pk)
        # Lock the open rows too: the penalty task locks them before charging.
        list(loan.repayment_schedule.select_for_update().filter(is_paid=False))
        p = _plan(loan, today=today, **kw)
        before = loan.outstanding_balance

        # 1. Retire the unpaid rows at what was paid on them, split the way repayments were posted.
        for row in p["rows"]:
            dues = am.normalized_dues(row.amount_due, row.penalty_amount,
                                      {"principal": row.principal_due, "interest": row.interest_due,
                                       "fee": row.fee_due})
            paid = am.waterfall(row.amount_paid, dues)
            row.principal_due, row.interest_due, row.fee_due = paid["principal"], paid["interest"], paid["fee"]
            row.penalty_amount = paid["penalty"]
            row.amount_due = paid["principal"] + paid["interest"] + paid["fee"]
            row.is_paid = True
            row.paid_on = row.paid_on or today
            row.description = (row.description + " · " if row.description else "") + "Restructured"
        LoanRepaymentSchedule.objects.bulk_update(
            p["rows"], ["principal_due", "interest_due", "fee_due", "penalty_amount", "amount_due",
                        "is_paid", "paid_on", "description"])

        # 2. The new plan.
        n = (loan.repayment_schedule.aggregate(m=Max("installment_number"))["m"] or 0) + 1
        new_rows = []
        for i, r in enumerate(p["schedule"]):
            new_rows.append(LoanRepaymentSchedule(
                loan=loan, installment_number=n + i, due_date=r["due_date"], amount_due=r["amount"],
                penalty_amount=r["penalty"],
                principal_due=r["principal"], interest_due=r["interest"], fee_due=r["fee"],
                description=f"Restructured {i + 1}/{p['installments']}"))
        LoanRepaymentSchedule.objects.bulk_create(new_rows)

        # 3. The loan.
        all_rows = loan.repayment_schedule.all()
        loan.due_date = p["schedule"][-1]["due_date"]
        loan.total_repayment = _q(sum((r.amount_due for r in all_rows), ZERO))
        loan.loan_yield = _q(sum((r.interest_due or ZERO for r in all_rows), ZERO))
        loan.loan_penalty = max(_q(loan.loan_penalty) - p["waived"]["penalty"], ZERO)
        loan.is_overdue = False
        loan.maturity_action = "none"
        loan.maturity_actioned_on = None
        loan.restructured_on = today
        if p["freeze"]:
            loan.charges_frozen = True
            loan.penalty_waived = True   # the daily penalty run and product penalty rules skip it
        loan.save(update_fields=["due_date", "total_repayment", "loan_yield", "loan_penalty", "is_overdue",
                                 "maturity_action", "maturity_actioned_on", "restructured_on",
                                 "charges_frozen", "penalty_waived"])
        loan.recalculate_outstanding_balance()
        loan.refresh_from_db()

        c = _cur()
        freq = {"daily": "daily", "weekly": "weekly", "biweekly": "every 2 weeks", "monthly": "monthly"}[p["frequency"]]
        waived = [f"{c} {v:,.2f} {k}" for k, v in (("interest and fees", p["waived"]["interest"]),
                                                    ("penalties", p["waived"]["penalty"])) if v > 0]
        LoanAuditLog.record(
            loan=loan, event_type=LoanAuditLog.EventType.RESTRUCTURED, performed_by=performed_by,
            amount=p["total"],
            description=(("Zero-rated and restructured" if p["freeze"] else "Restructured")
                         + f": {p['installments']} {freq} instalment(s) of about "
                         f"{c} {p['schedule'][0]['amount']:,.2f} from {p['schedule'][0]['due_date']:%d/%m/%Y}"
                         f" to {loan.due_date:%d/%m/%Y}. Outstanding {c} {before:,.2f} → {c} "
                         f"{loan.outstanding_balance:,.2f}"
                         + (f"; extra interest {c} {p['extra_interest']:,.2f}" if p["extra_interest"] else "")
                         + (f"; waived {' and '.join(waived)}" if waived else "")
                         + (f". Reason: {reason}" if reason else ".")),
            metadata={"restructure": {
                "installments": p["installments"], "frequency": p["frequency"],
                "interest_mode": p["interest_mode"], "extra_rate": str(p["extra_rate"]),
                "waived_interest": str(p["waived"]["interest"]), "waived_penalty": str(p["waived"]["penalty"]),
                "outstanding_before": str(before), "reason": reason, "zero_rated": p["freeze"],
            }},
        )
    return loan
