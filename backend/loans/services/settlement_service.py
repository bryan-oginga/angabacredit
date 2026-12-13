"""
Early settlement: what a client owes to close their loan on a given date, and
applying it to the schedule (Loandisk's "Early Settlement").

  quote(loan, settle_on, interest_mode, fee_mode)  → the figures, saves nothing
  apply(loan, …)                                    → rewrites the schedule, returns a LoanSettlement
  cancel(settlement)                                → puts the original schedule back

What the client pays:
  - every unpaid installment already due on or before the settlement date, in full;
  - all the principal still to come;
  - interest and fees still to come, by mode:
      prorata  the current period's share up to the settlement date (by days)
      next     up to the next installment date (the current period in full)
      last     only what was due up to the last installment date (nothing more)
      all      everything remaining (no rebate)
  - penalties already charged.

Applying it: installments due after the settlement date are closed at what was
already paid on them, and one "settlement" row, due on the settlement date,
carries what's left to pay. The client then pays the quoted amount the normal
way (M-Pesa, cash, bank) and the loan closes. Interest and fees not charged
are recorded on the settlement and in the loan's audit log.

Daily-interest products (LoanProduct.daily_interest, lump-sum loans): prorata
interest is counted by the day from the release date, at least
min_interest_days, against everything already paid on the row — so a part
payment made earlier is credited properly, and interest paid beyond what the
days so far earn is moved to principal. auto_settle() runs on every payment:
one that covers the amount owed for the days so far settles the loan then and
there, without staff applying anything.
"""
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Max
from django.utils import timezone

ZERO = Decimal("0.00")
CENT = Decimal("0.01")
MODES = ("prorata", "next", "last", "all")
OPEN = ("Active", "Disbursed")


def _q(v):
    return Decimal(str(v or 0)).quantize(CENT, rounding=ROUND_HALF_UP)


def _rows(loan):
    from finance.services.accounting_service import ensure_components
    ensure_components(loan)      # every row's principal / interest / fee split (stored once)
    return list(loan.repayment_schedule.order_by("due_date", "installment_number"))


def _unpaid(row):
    """What's still owed on a row, paying penalty → fee → interest → principal."""
    p, i, f, pen = _q(row.principal_due), _q(row.interest_due), _q(row.fee_due), _q(row.penalty_amount)
    left = _q(row.amount_paid)
    paid_pen = min(left, pen); left -= paid_pen
    paid_f = min(left, f); left -= paid_f
    paid_i = min(left, i); left -= paid_i
    paid_p = min(left, p)
    return {"principal": p - paid_p, "interest": i - paid_i, "fee": f - paid_f, "penalty": pen - paid_pen}


def _share(amount, mode, days_in, days_total):
    if mode in ("all", "next"):
        return amount
    if mode == "last":
        return ZERO
    if days_total <= 0:
        return amount
    return _q(amount * Decimal(min(days_in, days_total)) / Decimal(days_total))


def _release_day_offset():
    """1 when the organisation counts the release day as day 1 (Settings → governance), else 0."""
    from settings.models.governance_settings import GovernanceSettings
    gov = GovernanceSettings.objects.only("count_release_day").first()
    return 1 if gov and gov.count_release_day else 0


def _daily_interest_line(product, row, u, start, settle_on):
    """
    (interest owed, interest waived, principal owed, moved to principal) on a
    daily-interest row settled before its due date.
    """
    full = _q(row.interest_due)
    interest_paid = full - u["interest"]
    # The schedule charged `full` for (due − start) days, so that's the day rate
    # (17% a month → 17% / 30 a day, whatever the term).
    schedule_days = (row.due_date - start).days
    kept = (settle_on - start).days + _release_day_offset()
    days = max(kept, int(product.min_interest_days or 0))
    earned = min(_q(full * Decimal(days) / Decimal(schedule_days)), full) if schedule_days > 0 else full
    owed = max(earned - interest_paid, ZERO)
    moved = max(interest_paid - earned, ZERO)          # paid ahead: counts as principal
    principal = max(u["principal"] - moved, ZERO)
    return owed, full - earned, principal, moved, days


def quote(loan, settle_on: date, interest_mode=None, fee_mode=None):
    product = loan.loan_product
    interest_mode = interest_mode or getattr(product, "settlement_interest_mode", "prorata") or "prorata"
    fee_mode = fee_mode or getattr(product, "settlement_fee_mode", "all") or "all"
    if interest_mode not in MODES or fee_mode not in MODES:
        raise ValidationError(f"Mode must be one of: {', '.join(MODES)}.")
    if loan.loan_status not in OPEN:
        raise ValidationError(f"Only open loans can be settled (this one is {loan.get_loan_status_display()}).")
    # The release day in the organisation's time zone: disbursement_date is local
    # midnight, so its UTC .date() is the day before (quotes counted one day too many).
    from settings.utils import tenant_localdate
    start = tenant_localdate(loan.disbursement_date) if loan.disbursement_date else None
    if start and settle_on < start:
        raise ValidationError("The settlement date is before the loan was released.")

    rows = [r for r in _rows(loan) if not r.is_paid]
    due = {"principal": ZERO, "interest": ZERO, "fee": ZERO, "penalty": ZERO}
    waived = {"interest": ZERO, "fee": ZERO}
    lines = []
    all_rows = list(loan.repayment_schedule.order_by("due_date", "installment_number"))
    current_found = False
    for row in rows:
        u = _unpaid(row)
        if row.due_date <= settle_on:
            for k in due:
                due[k] += u[k]
            lines.append({"row": row.installment_number, "due_date": row.due_date.isoformat(), "kind": "overdue",
                          **{k: str(v) for k, v in u.items()}})
            continue
        daily = (interest_mode == "prorata" and getattr(product, "daily_interest", False)
                 and not current_found and row.row_type == "installment" and start)
        if daily:
            current_found = True
            i_share, i_waived, principal, moved, days = _daily_interest_line(product, row, u, start, settle_on)
            f_share = _share(u["fee"], fee_mode, (settle_on - start).days, (row.due_date - start).days)
            due["principal"] += principal
            due["penalty"] += u["penalty"]
            due["interest"] += i_share
            due["fee"] += f_share
            waived["interest"] += i_waived
            waived["fee"] += u["fee"] - f_share
            lines.append({"row": row.installment_number, "due_date": row.due_date.isoformat(), "kind": "current",
                          "principal": str(principal), "interest": str(i_share), "fee": str(f_share),
                          "penalty": str(u["penalty"]), "interest_waived": str(i_waived),
                          "fee_waived": str(u["fee"] - f_share), "interest_days": days,
                          "moved_to_principal": str(moved)})
            continue
        # Future row: all the principal; interest / fee by mode — only the
        # current period (the first future installment) earns a share.
        due["principal"] += u["principal"]
        due["penalty"] += u["penalty"]
        if not current_found and row.row_type == "installment":
            current_found = True
            prev = [r.due_date for r in all_rows if r.due_date < row.due_date and r.row_type == "installment"]
            period_start = max(prev) if prev else (start or row.due_date)
            days_total = (row.due_date - period_start).days
            days_in = (settle_on - period_start).days
            i_share = _share(u["interest"], interest_mode, days_in, days_total)
            f_share = _share(u["fee"], fee_mode, days_in, days_total)
            kind = "current"
        else:
            i_share = u["interest"] if interest_mode == "all" else ZERO
            f_share = u["fee"] if fee_mode == "all" else ZERO
            kind = "future"
        due["interest"] += i_share
        due["fee"] += f_share
        waived["interest"] += u["interest"] - i_share
        waived["fee"] += u["fee"] - f_share
        lines.append({"row": row.installment_number, "due_date": row.due_date.isoformat(), "kind": kind,
                      "principal": str(u["principal"]), "interest": str(i_share), "fee": str(f_share),
                      "penalty": str(u["penalty"]), "interest_waived": str(u["interest"] - i_share),
                      "fee_waived": str(u["fee"] - f_share)})
    total = sum(due.values(), ZERO)
    return {
        "loan": loan.application_ref, "settle_on": settle_on.isoformat(),
        "interest_mode": interest_mode, "fee_mode": fee_mode,
        "principal": str(due["principal"]), "interest": str(due["interest"]), "fees": str(due["fee"]),
        "penalties": str(due["penalty"]), "total": str(total),
        "interest_waived": str(waived["interest"]), "fees_waived": str(waived["fee"]),
        "outstanding_now": str(_q(loan.outstanding_balance)), "lines": lines,
    }


def _snapshot(row):
    return {f: (str(getattr(row, f)) if getattr(row, f) is not None else None) for f in (
        "id", "installment_number", "due_date", "amount_due", "penalty_amount", "amount_paid", "paid_on", "is_paid",
        "principal_due", "interest_due", "fee_due", "row_type", "description")}


def apply(loan, settle_on: date, interest_mode=None, fee_mode=None, performed_by=""):
    from loans.models import LoanApplication, LoanAuditLog, LoanRepaymentSchedule, LoanSettlement

    with transaction.atomic():
        loan = LoanApplication.objects.select_for_update().get(pk=loan.pk)
        if loan.settlements.filter(status=LoanSettlement.Status.APPLIED).exists():
            raise ValidationError("This loan already has a settlement awaiting payment — cancel it first.")
        q = quote(loan, settle_on, interest_mode, fee_mode)
        future = [r for r in loan.repayment_schedule.select_for_update().order_by("due_date", "installment_number")
                  if not r.is_paid and r.due_date > settle_on]
        snapshot = [_snapshot(r) for r in future]

        settle = {"principal": ZERO, "interest": ZERO, "fee": ZERO, "penalty": ZERO}
        by_row = {l["row"]: l for l in q["lines"] if l["kind"] in ("current", "future")}
        for r in future:
            line = by_row[r.installment_number]
            for k in ("principal", "interest", "fee", "penalty"):
                settle[k] += Decimal(line[k])
            # Close the row at what was already paid on it.
            paid = _q(r.amount_paid)
            if paid > 0:
                u = _unpaid(r)
                r.principal_due = _q(r.principal_due) - u["principal"]
                r.interest_due = _q(r.interest_due) - u["interest"]
                r.fee_due = _q(r.fee_due) - u["fee"]
                r.penalty_amount = _q(r.penalty_amount) - u["penalty"]
                # Daily interest: interest paid beyond what the days earned is principal.
                moved = Decimal(line.get("moved_to_principal", "0"))
                r.interest_due -= moved
                r.principal_due += moved
                r.amount_due = r.principal_due + r.interest_due + r.fee_due
                r.is_paid, r.paid_on = True, r.paid_on or settle_on
                r.save(update_fields=["principal_due", "interest_due", "fee_due", "penalty_amount", "amount_due",
                                      "is_paid", "paid_on"])
            else:
                r.delete()

        number = (loan.repayment_schedule.aggregate(n=Max("installment_number"))["n"] or 0) + 1
        amount_due = settle["principal"] + settle["interest"] + settle["fee"]
        if amount_due + settle["penalty"] > 0:
            LoanRepaymentSchedule.objects.create(
                loan=loan, installment_number=number, due_date=settle_on, amount_due=amount_due,
                penalty_amount=settle["penalty"], principal_due=settle["principal"], interest_due=settle["interest"],
                fee_due=settle["fee"], row_type=LoanRepaymentSchedule.RowType.SETTLEMENT,
                description=f"Early settlement ({q['interest_mode']} interest, {q['fee_mode']} fees)",
            )

        waived_interest, waived_fees = Decimal(q["interest_waived"]), Decimal(q["fees_waived"])
        loan.loan_yield = _q(loan.loan_yield) - waived_interest
        loan.total_repayment = _q(loan.total_repayment) - waived_interest - waived_fees
        loan.due_date = settle_on
        loan.save(update_fields=["loan_yield", "total_repayment", "due_date"])
        loan.recalculate_outstanding_balance()

        settlement = LoanSettlement.objects.create(
            loan=loan, settle_on=settle_on, interest_mode=q["interest_mode"], fee_mode=q["fee_mode"],
            amount=Decimal(q["total"]), quote=q, replaced_rows=snapshot, created_by=performed_by or "",
        )
        LoanAuditLog.record(
            loan=loan, event_type=LoanAuditLog.EventType.STATUS_CHANGED,
            description=(f"Early settlement applied for {settle_on}: client to pay {Decimal(q['total']):,.2f}. "
                         f"Interest waived {waived_interest:,.2f}, fees waived {waived_fees:,.2f}."),
            amount=Decimal(q["total"]), performed_by=performed_by,
            metadata={"settlement": settlement.pk, "interest_waived": q["interest_waived"],
                      "fees_waived": q["fees_waived"]},
        )
    return settlement


def cancel(settlement, performed_by=""):
    """Undo an unpaid settlement: remove the settlement row, bring back the replaced installments."""
    from loans.models import LoanAuditLog, LoanRepaymentSchedule, LoanSettlement

    if settlement.status != LoanSettlement.Status.APPLIED:
        raise ValidationError("Only a settlement awaiting payment can be cancelled.")
    with transaction.atomic():
        loan = settlement.loan
        row = loan.repayment_schedule.filter(row_type="settlement", due_date=settlement.settle_on).order_by("-id").first()
        if row is not None and _q(row.amount_paid) > 0:
            raise ValidationError("The client has started paying the settlement — it can't be cancelled.")
        if row is not None:
            row.delete()
        for snap in settlement.replaced_rows:
            values = {k: v for k, v in snap.items() if k != "id"}
            for k in ("amount_due", "penalty_amount", "amount_paid", "principal_due", "interest_due", "fee_due"):
                values[k] = Decimal(values[k]) if values[k] is not None else None
            values["is_paid"] = snap["is_paid"] == "True"
            values["due_date"] = date.fromisoformat(snap["due_date"])
            values["paid_on"] = date.fromisoformat(snap["paid_on"]) if snap["paid_on"] else None
            LoanRepaymentSchedule.objects.update_or_create(id=snap["id"], loan=loan, defaults=values)
        waived = Decimal(settlement.quote["interest_waived"]) + Decimal(settlement.quote["fees_waived"])
        loan.loan_yield = _q(loan.loan_yield) + Decimal(settlement.quote["interest_waived"])
        loan.total_repayment = _q(loan.total_repayment) + waived
        loan.due_date = max(date.fromisoformat(s["due_date"]) for s in settlement.replaced_rows) \
            if settlement.replaced_rows else loan.due_date
        loan.save(update_fields=["loan_yield", "total_repayment", "due_date"])
        loan.recalculate_outstanding_balance()
        settlement.status, settlement.cancelled_at = LoanSettlement.Status.CANCELLED, timezone.now()
        settlement.save(update_fields=["status", "cancelled_at"])
        LoanAuditLog.record(loan=loan, event_type=LoanAuditLog.EventType.STATUS_CHANGED,
                            description=f"Early settlement for {settlement.settle_on} cancelled; original schedule restored.",
                            performed_by=performed_by, metadata={"settlement": settlement.pk})
    return settlement


def auto_settle(loan, amount, payment_date=None):
    """
    Daily-interest loans: if `amount` covers what the client owes for the days
    so far, settle the loan on `payment_date` before the payment is allocated,
    so it closes at that amount. Does nothing for other loans, for a part
    payment, on or after the due date (the full interest is owed then), or
    when a settlement is already waiting to be paid. Returns the settlement or None.
    """
    from loans.models import LoanSettlement
    from settings.utils import tenant_localdate

    if not getattr(loan.loan_product, "daily_interest", False) or loan.loan_status not in OPEN:
        return None
    on = payment_date or tenant_localdate()
    due = loan.repayment_schedule.filter(is_paid=False).aggregate(last=Max("due_date"))["last"]
    if due is None or due <= on:
        return None
    if loan.settlements.filter(status=LoanSettlement.Status.APPLIED).exists():
        return None
    try:
        total = Decimal(quote(loan, on, "prorata")["total"])
    except ValidationError:
        return None
    if Decimal(str(amount)) < total:
        return None
    return apply(loan, on, "prorata", performed_by="Automatic: repaid early (daily interest)")


def mark_paid_if_closed(loan):
    """Called after a repayment: a closed loan's applied settlement is paid."""
    from loans.models import LoanSettlement
    if loan.loan_status == "Closed":
        LoanSettlement.objects.filter(loan=loan, status=LoanSettlement.Status.APPLIED).update(
            status=LoanSettlement.Status.PAID)
        from loans.services.collateral_buyback import on_loan_closed
        on_loan_closed(loan)
