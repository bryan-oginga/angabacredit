"""
What happens to a loan still unpaid after its maturity date.

Set on the loan product (LoanProduct.maturity_action), overridable per loan
(LoanApplication.maturity_action; "none" = nothing automatic). Runs daily, once
per loan, on the first day after maturity + the product's grace days:

  flag              loan.needs_review — staff decide (shows under Arrears / review)
  penalty           one penalty row: % of the unpaid balance, or a fixed amount
  rollover          LoanRolloverService.rollover() → a new Active loan for the balance
  rollover_penalty  the penalty first, then the rollover, so the new loan carries it
  write_off         write_off_service.write_off()

A rollover that would exceed the product's max_auto_rollovers in a row (chain
of rolled_over_from) is flagged for review instead, so a loan can't roll
forever. A loan past the product's stop_charges_after_days is flagged instead
of any action that adds to it (loans.services.charge_stop). Any failure flags
the loan and is logged; the run carries on.
"""
import logging
from decimal import Decimal, ROUND_HALF_UP

from django.db import transaction

from loans.models.loan_application import LoanApplication
from loans.models.loan_audit_log import LoanAuditLog
from loans.models.loan_product import LoanProduct

logger = logging.getLogger("loans.maturity")

A = LoanProduct.MaturityAction
OPEN = (LoanApplication.LoanStatus.ACTIVE, LoanApplication.LoanStatus.DISBURSED)
ACTIONS = {a.value for a in A if a.value}
LABELS = dict(A.choices)
CENT = Decimal("0.01")
SYSTEM = "system (at maturity)"
# Actions that add to what the client owes (stopped once the loan is past stop_charges_after_days).
GROWS = {A.PENALTY, A.ROLLOVER, A.ROLLOVER_PENALTY, A.CYCLE, A.CYCLE_CARRY}


def effective_action(loan) -> str:
    """The action for this loan: its own setting, else its client's, else the product's ("" = nothing)."""
    for own in ((loan.maturity_action or "").strip(),
                (getattr(loan.applicant, "maturity_action", "") or "").strip()):
        if own == "none":
            return ""
        if own in ACTIONS:
            return own
    product = loan.loan_product
    return (getattr(product, "maturity_action", "") or "") if product else ""


def maturity_date(loan):
    """The last installment's date (the loan's due_date when set)."""
    if loan.due_date:
        return loan.due_date
    from loans.models.repayment_schedule import LoanRepaymentSchedule
    last = (loan.repayment_schedule.filter(row_type=LoanRepaymentSchedule.RowType.INSTALLMENT)
            .order_by("-due_date").values_list("due_date", flat=True).first())
    return last or loan.repayment_schedule.order_by("-due_date").values_list("due_date", flat=True).first()


def grace_days(loan) -> int:
    """The loan's own grace days if set (0 allowed), else its product's."""
    own = getattr(loan, "maturity_grace_days", None)
    if own is not None:
        return int(own)
    return int(getattr(loan.loan_product, "maturity_grace_days", 0) or 0)


def action_date(loan):
    when = maturity_date(loan)
    if when is None:
        return None
    from datetime import timedelta

    from settings.utils import counts_due_date
    grace = grace_days(loan)
    # The day after the grace ends. Counting the due date as day 1, a 7-day grace from 26 Nov
    # ends on 2 Dec (action 3 Dec); otherwise it ends on 3 Dec (action 4 Dec).
    return when + timedelta(days=grace + (0 if counts_due_date() else 1))


def penalty_amount(loan) -> Decimal:
    product = loan.loan_product
    value = product.maturity_penalty_value
    if value is None or value <= 0:
        return Decimal("0.00")
    if product.maturity_penalty_basis == "fixed":
        return Decimal(value).quantize(CENT, rounding=ROUND_HALF_UP)
    loan.recalculate_outstanding_balance()
    return (Decimal(loan.outstanding_balance or 0) * Decimal(value) / 100).quantize(CENT, rounding=ROUND_HALF_UP)


def _rollovers_in_a_row(loan) -> int:
    count, current, seen = 0, loan, set()
    while current.rolled_over_from_id and current.pk not in seen:
        seen.add(current.pk)
        count += 1
        current = current.rolled_over_from
    return count


def _flag(loan, why):
    loan.needs_review = True
    loan.save(update_fields=["needs_review"])
    LoanAuditLog.record(loan=loan, event_type=LoanAuditLog.EventType.FLAGGED_FOR_REVIEW,
                        description=f"Flagged for review at maturity: {why}", performed_by=SYSTEM)


def _penalty(loan, today):
    from loans.services.manual_charge import charge
    amount = penalty_amount(loan)
    if amount <= 0:
        return None
    product = loan.loan_product
    basis = (f"{product.maturity_penalty_value:g}% of the unpaid balance"
             if product.maturity_penalty_basis != "fixed" else "fixed amount")
    return charge(loan, kind="penalty", amount=amount, reason=f"Unpaid at maturity ({basis})", date=today,
                  charged_by=SYSTEM, source="at maturity")


def apply(loan, today, action=None):
    """Run one loan's at-maturity action. Returns a short description of what happened."""
    from loans.services.rollover_service import LoanRolloverService
    from loans.services.write_off_service import write_off

    action = action or effective_action(loan)
    product = loan.loan_product
    label = LABELS.get(action, action)

    with transaction.atomic():
        loan = LoanApplication.objects.select_for_update().get(pk=loan.pk)
        if loan.maturity_actioned_on or loan.loan_status not in OPEN or loan.payment_complete:
            return "skipped"
        loan.maturity_actioned_on = today
        loan.save(update_fields=["maturity_actioned_on"])

        # Too late (product's "stop charges after N days"): it stays at what it owes; staff decide.
        from loans.services import charge_stop
        if action in GROWS and charge_stop.stopped(loan, today):
            _flag(loan, f"'{label}' is set, but {charge_stop.reason(loan)}.")
            return "flagged (charges stopped)"

        if action in (A.CYCLE, A.CYCLE_CARRY):
            from loans.services.cycle_service import roll
            return roll(loan, today, penalty=action == A.CYCLE)

        if action in (A.ROLLOVER, A.ROLLOVER_PENALTY):
            limit = product.max_auto_rollovers or 0
            if limit and _rollovers_in_a_row(loan) >= limit:
                _flag(loan, f"'{label}' is set, but it has already rolled over {limit} time(s) in a row.")
                return "flagged (rollover limit)"

        if action == A.FLAG:
            _flag(loan, "the product is set to flag unpaid loans for review.")
            return "flagged"

        if action in (A.PENALTY, A.ROLLOVER_PENALTY):
            row = _penalty(loan, today)
            if row is None and action == A.PENALTY and penalty_amount(loan) > 0:
                return "no penalty (in duplum cap reached)"
            if row is None and action == A.PENALTY:
                _flag(loan, "'Charge a penalty' is set but the product has no penalty amount.")
                return "flagged (no penalty set)"

        if action == A.PENALTY:
            return "penalty charged"

        if action in (A.ROLLOVER, A.ROLLOVER_PENALTY):
            new_loan = LoanRolloverService.rollover(
                loan, performed_by=SYSTEM, check_eligibility=False,
                notes=f"Automatic at maturity ({label.lower()}).",
            )
            return f"rolled over to {new_loan.application_ref}"

        if action == A.WRITE_OFF:
            write_off(loan, reason="Unpaid at maturity (product set to write off).", performed_by=SYSTEM, on=today)
            return "written off"

    return "nothing"


def run_for_tenant(today=None):
    """Every open loan past maturity + grace whose action hasn't run yet. Returns {result: count}."""
    from settings.utils import tenant_localdate

    today = today or tenant_localdate()
    results = {}
    loans = (LoanApplication.objects.select_related("loan_product", "applicant")
             .filter(loan_status__in=OPEN, payment_complete=False, maturity_actioned_on__isnull=True))
    for loan in loans.iterator():
        action = effective_action(loan)
        if not action:
            continue
        when = action_date(loan)
        if when is None or when > today:
            continue
        try:
            outcome = apply(loan, today, action)
        except Exception as e:
            logger.exception("[Maturity] %s failed for loan %s", action, loan.application_ref)
            outcome = "failed"
            try:
                with transaction.atomic():
                    fresh = LoanApplication.objects.select_for_update().get(pk=loan.pk)
                    fresh.maturity_actioned_on = today
                    fresh.save(update_fields=["maturity_actioned_on"])
                    _flag(fresh, f"'{LABELS.get(action, action)}' couldn't run: {e}")
            except Exception:
                logger.exception("[Maturity] couldn't flag loan %s", loan.application_ref)
        else:
            logger.info("[Maturity] %s: %s → %s", loan.application_ref, action, outcome)
        results[outcome] = results.get(outcome, 0) + 1

    # Daily penalties ("charge the penalty daily" products), after today's rollovers.
    from loans.services.cycle_service import daily_penalty
    daily = (LoanApplication.objects.select_related("loan_product", "applicant")
             .filter(loan_status__in=OPEN, loan_product__maturity_penalty_daily=True))
    for loan in daily.iterator():
        try:
            note = daily_penalty(loan, today)
        except Exception:
            logger.exception("[Maturity] daily penalty failed for loan %s", loan.application_ref)
            note = "daily penalty failed"
        if note:
            results[note] = results.get(note, 0) + 1
    return results
