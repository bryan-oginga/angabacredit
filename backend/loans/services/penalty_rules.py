"""
Per-product penalty rules (loans.models.PenaltyRule).

Each charge becomes its own penalty row in the schedule, dated the day it
applies — the way Loandisk shows "System Generated Penalty 5% of 29,552.62"
— so it's visible, collected first (penalty → fee → interest → principal)
and never charged twice: every row carries a key (rule, installment,
occurrence) and the run skips keys already present. Running it late (or
again) fills in exactly the charges that were due, no more.

  late            per overdue installment: first charge on due date + grace + 1
                  while the installment is still unpaid that day, then every
                  day / week / month (frequency) up to max_times
  after_maturity  once the last installment's date + grace has passed with
                  anything still unpaid, on everything still unpaid

With backdate_grace, an installment (or a matured loan) still unpaid on that
first charge date is charged from the day after the due date / maturity, grace
days included. Paid within the grace, nothing is charged.

Rules of one kind never add up: on each charge date the rule in force is
the active one with the latest applies_from on or before that date.

Not charged:
  - loans that aren't Active / Disbursed, or have penalty_waived set;
  - dates on or before a migrated loan's import day (the old system already
    charged — or didn't — up to then);
  - beyond cap_percent of the loan's principal + interest + fees, or beyond
    cap_amount in total penalties on the loan (whichever is lower).
"""
import logging
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP

from dateutil.relativedelta import relativedelta
from django.db import transaction
from django.db.models import Max

from loans.models import LoanApplication, LoanAuditLog, LoanRepaymentSchedule, PenaltyRule

logger = logging.getLogger("loans.penalties")

ZERO = Decimal("0.00")
CENT = Decimal("0.01")
PRINCIPAL_ONLY = (PenaltyRule.Basis.INSTALLMENT_P, PenaltyRule.Basis.OVERDUE_P)
MAX_OCCURRENCES = 400          # safety stop for "every day, no limit" on very old arrears


def _q(v):
    return Decimal(str(v or 0)).quantize(CENT, rounding=ROUND_HALF_UP)


def _components(row):
    """(principal, interest, fee) of a row, falling back to amount_due when no split is stored."""
    if row.principal_due is None:
        return _q(row.amount_due), ZERO, ZERO
    return _q(row.principal_due), _q(row.interest_due), _q(row.fee_due)


def _unpaid(row):
    """What's still owed on a row per component, paying penalty → fee → interest → principal."""
    p, i, f = _components(row)
    left = max(_q(row.amount_paid) - _q(row.penalty_amount), ZERO)
    paid_f = min(left, f); left -= paid_f
    paid_i = min(left, i); left -= paid_i
    paid_p = min(left, p)
    return {"principal": p - paid_p, "interest": i - paid_i, "fee": f - paid_f}


def _unpaid_on(row, day):
    """True when the row was still unpaid at the end of `day`."""
    return not row.is_paid or (row.paid_on is not None and row.paid_on > day)


def _occurrences(rule, first, today):
    if first > today:
        return []
    if rule.frequency == PenaltyRule.Frequency.ONCE:
        return [first]
    step = {"daily": relativedelta(days=1), "weekly": relativedelta(weeks=1),
            "monthly": relativedelta(months=1)}[rule.frequency]
    limit = min(rule.max_times or MAX_OCCURRENCES, MAX_OCCURRENCES)
    out, d = [], first
    while d <= today and len(out) < limit:
        out.append(d)
        d = first + step * len(out)
    return out


def _charge_days(rule, due, today, unpaid_on):
    """Dates to charge for something due on `due`. unpaid_on(day): was it still unpaid that day?"""
    after_grace = due + timedelta(days=rule.grace_days + 1)
    if not rule.backdate_grace:
        return _occurrences(rule, after_grace, today)
    if after_grace > today or not unpaid_on(after_grace):
        return []       # still in grace, or paid within it
    return _occurrences(rule, due + timedelta(days=1), today)


def _rule_on(rules, day):
    """The rule of one kind in force on `day` (latest applies_from that has started)."""
    started = [r for r in rules if r.applies_from is None or r.applies_from <= day]
    return max(started, key=lambda r: (r.applies_from or day.min, r.pk)) if started else None


def _amount(rule, base):
    if rule.basis == PenaltyRule.Basis.FIXED:
        return _q(rule.amount)
    return _q(base * (rule.rate or ZERO) / 100)


def charges_due(loan, rules, today):
    """[(date, rule, key, amount, base, description)] not yet charged on `loan` as of `today`."""
    rows = list(loan.repayment_schedule.all().order_by("due_date", "installment_number"))
    installments = [r for r in rows if r.row_type == LoanRepaymentSchedule.RowType.INSTALLMENT]
    if not installments:
        return []
    charged = {r.penalty_key for r in rows if r.penalty_key}
    already = sum((_q(r.penalty_amount) for r in rows), ZERO)
    total_pif = sum((sum(_components(r), ZERO) for r in rows if r.row_type != "penalty"), ZERO)
    imported_on = loan.imported_on
    by_kind = defaultdict(list)
    for r in rules:
        by_kind[r.kind].append(r)

    out = []

    def add(day, rule, key, base):
        if key in charged or (imported_on and day <= imported_on):
            return
        amt = _amount(rule, base)
        if rule.cap_percent is not None:
            room = _q(total_pif * rule.cap_percent / 100) - already - sum((c[3] for c in out), ZERO)
            amt = min(amt, max(room, ZERO))
        if rule.cap_amount is not None:
            room = _q(rule.cap_amount) - already - sum((c[3] for c in out), ZERO)
            amt = min(amt, max(room, ZERO))
        if amt <= 0:
            return
        what = f"{amt:,.2f}" if rule.basis == PenaltyRule.Basis.FIXED else f"{rule.rate:g}% of {base:,.2f}"
        out.append((day, rule, key, amt, base, f"{rule.name}: {what}"))

    # Late installments
    for row in installments:
        first_rule = _rule_on(by_kind[PenaltyRule.Kind.LATE], row.due_date + timedelta(days=1))
        if first_rule is None:
            continue
        days = _charge_days(first_rule, row.due_date, today, lambda d, row=row: _unpaid_on(row, d))
        for n, day in enumerate(days, start=1):
            if not _unpaid_on(row, day):
                break
            rule = _rule_on(by_kind[PenaltyRule.Kind.LATE], day) or first_rule
            p, i, f = _components(row)
            u = _unpaid(row)
            base = {"installment_p": p, "overdue_p": u["principal"],
                    "installment_pi": p + i, "installment_total": p + i + f,
                    "overdue_pi": u["principal"] + u["interest"],
                    "overdue_total": u["principal"] + u["interest"] + u["fee"]}.get(rule.basis, p + i)
            add(day, rule, f"r{rule.pk}:i{row.pk}:{n}", base)

    # After maturity
    maturity = installments[-1].due_date
    rule0 = _rule_on(by_kind[PenaltyRule.Kind.AFTER_MATURITY], maturity + timedelta(days=1))
    if rule0 is not None:
        days = _charge_days(rule0, maturity, today, lambda d: any(_unpaid_on(r, d) for r in installments))
        for n, day in enumerate(days, start=1):
            unpaid_rows = [r for r in installments if _unpaid_on(r, day)]
            if not unpaid_rows:
                break
            rule = _rule_on(by_kind[PenaltyRule.Kind.AFTER_MATURITY], day) or rule0
            u = [_unpaid(r) for r in unpaid_rows]
            parts = ["principal"]
            if rule.basis not in PRINCIPAL_ONLY:
                parts.append("interest")
            if rule.basis in ("overdue_total", "installment_total"):
                parts.append("fee")
            base = sum((x[k] for x in u for k in parts), ZERO)
            add(day, rule, f"r{rule.pk}:m:{n}", base)

    return out


def apply_to_loan(loan, rules, today):
    """Charge what's due on one loan. Returns the new penalty rows."""
    with transaction.atomic():
        loan = LoanApplication.objects.select_for_update().get(pk=loan.pk)
        if loan.loan_status not in ("Approved", "Disbursed", "Active") or loan.penalty_waived:
            return []
        if any(r.basis in PRINCIPAL_ONLY for r in rules):
            # Rows with no stored split would count their whole amount as principal.
            from finance.services.accounting_service import ensure_components
            ensure_components(loan)
        due = charges_due(loan, rules, today)
        if not due:
            return []
        # In duplum: charge in date order until the cap's room runs out; the last one may be cut.
        from loans.services import in_duplum
        room = in_duplum.room(loan, today)
        if room is not None:
            kept = []
            for day, rule, key, amt, base, text in due:
                take = min(amt, room)
                if take <= 0:
                    break
                if take < amt:
                    text = f"{text} (cut to the in duplum cap)"
                kept.append((day, rule, key, _q(take), base, text))
                room -= take
            due = kept
            if not due:
                return []
        number = loan.repayment_schedule.aggregate(n=Max("installment_number"))["n"] or 0
        rows = []
        for day, rule, key, amt, base, text in due:
            number += 1
            rows.append(LoanRepaymentSchedule(
                loan=loan, installment_number=number, due_date=day, amount_due=ZERO, penalty_amount=amt,
                principal_due=ZERO, interest_due=ZERO, fee_due=ZERO,
                row_type=LoanRepaymentSchedule.RowType.PENALTY, description=text[:255],
                penalty_rule=rule, penalty_key=key,
            ))
        LoanRepaymentSchedule.objects.bulk_create(rows)
        for r, charge in zip(rows, due):
            r.charge_base = charge[4]
        total = sum((r.penalty_amount for r in rows), ZERO)
        loan.loan_penalty = _q(loan.loan_penalty) + total
        loan.save(update_fields=["loan_penalty"])
        loan.recalculate_outstanding_balance()
        for r in rows:
            LoanAuditLog.record(
                loan=loan, event_type=LoanAuditLog.EventType.PENALTY_APPLIED,
                description=f"{r.description} (dated {r.due_date}).", amount=r.penalty_amount,
                metadata={"penalty_rule": r.penalty_rule_id, "penalty_key": r.penalty_key,
                          "due_date": str(r.due_date)},
            )
    return rows


def apply_penalty_rules(today, *, strategy_for=None, notify=True):
    """
    Charge every Active loan whose product has active rules.
    strategy_for(loan) → "penalty" | other (per-member overdue strategy); None = always penalty.
    Returns the number of penalty rows created.
    """
    rules_by_product = defaultdict(list)
    for r in PenaltyRule.objects.filter(is_active=True):
        rules_by_product[r.product_id].append(r)
    if not rules_by_product:
        return 0
    loans = (LoanApplication.objects
             .filter(loan_product_id__in=list(rules_by_product), loan_status__in=["Approved", "Disbursed", "Active"],
                     penalty_waived=False)
             .select_related("applicant__tenant_user", "loan_product"))
    created = 0
    from loans.services.maturity_service import effective_action
    for loan in loans:
        if strategy_for is not None and strategy_for(loan) != "penalty":
            continue
        # Loans on the monthly rollover get their penalty from the rollover (once per period, only
        # when interest is unpaid after grace) — never the product's penalty rules as well.
        if effective_action(loan) in ("cycle", "cycle_carry"):
            continue
        try:
            rows = apply_to_loan(loan, rules_by_product[loan.loan_product_id], today)
        except Exception:
            logger.exception("[PenaltyRules] loan %s failed", loan.pk)
            continue
        created += len(rows)
        if rows and notify:
            _notify(loan, rows)
    return created


def _notify(loan, rows):
    from notifications.services.dispatcher import NotificationDispatcher
    loan.refresh_from_db(fields=["outstanding_balance"])
    tu = getattr(loan.applicant, "tenant_user", None)
    if not tu or not (tu.email or tu.phone_number):
        return
    last = rows[-1]
    first_overdue = loan.repayment_schedule.filter(row_type="installment", is_paid=False).order_by("due_date").first()
    days_overdue = (last.due_date - first_overdue.due_date).days if first_overdue else 0
    try:
        NotificationDispatcher().trigger(
            event="loan_penalty_applied",
            recipient={"email": tu.email, "phone_number": tu.phone_number, "name": tu.first_name or "Client"},
            context={
                "member_name": tu.first_name or "Client", "loan_ref": loan.application_ref,
                "installment": last.installment_number, "original_amount": float(getattr(last, "charge_base", 0)),
                "penalty_amount": float(sum((r.penalty_amount for r in rows), ZERO)),
                "balance": float(loan.outstanding_balance), "days_overdue": days_overdue,
                "due_date": last.due_date.strftime("%B %d, %Y"),
            },
        )
    except Exception:
        logger.exception("[PenaltyRules] notification failed for loan %s", loan.pk)
