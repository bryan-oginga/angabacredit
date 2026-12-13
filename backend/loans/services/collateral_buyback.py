"""
A client buying back a repossessed item.

  quote(item, on)                 what they'd pay today: the early-settlement figure for the
                                  loan (balance to date, product's settlement modes), before any waiver
  request(item, …)                creates a CollateralBuyBack. With no waiver, or asked for by an
                                  admin, it's approved straight away; otherwise it waits for an admin
  approve(buyback) / reject(…)    an admin's decision
  on_loan_closed(loan)            called when a loan closes: approved buy-backs are paid and the
                                  item goes back to the client

Approving applies the early settlement (one settlement row for the balance to
date) and the waiver on that row, taken from penalties, then fees, then
interest. The waiver never covers principal: to forgive principal, write
the loan off. Waived interest/fees/penalties were never booked as income
(they're booked when paid), so the books need no entry.
"""
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from loans.models import CollateralBuyBack, LoanAuditLog, LoanCollateral
from loans.services import settlement_service

ZERO = Decimal("0.00")
CENT = Decimal("0.01")
BUYABLE = (LoanCollateral.Custody.REPOSSESSED, LoanCollateral.Custody.HELD)


def _q(v):
    return Decimal(str(v or 0)).quantize(CENT, rounding=ROUND_HALF_UP)


def quote(item, on):
    from loans.services.collateral_sale import FAIR_SHARE, fair_floor
    q = settlement_service.quote(item.loan, on)
    waivable = _q(q["interest"]) + _q(q["fees"]) + _q(q["penalties"])
    return {**q, "waivable": str(waivable), "item": item.name,
            "market_value": str(item.market_value) if item.market_value is not None else None,
            "valuation": str(item.valuation) if item.valuation is not None else None,
            "fair_floor": str(fair_floor(item.market_value)) if item.market_value else None,
            "fair_share": str(FAIR_SHARE)}


def _waiver(q, waiver_type, value):
    waiver_type = (waiver_type or "none").strip()
    if waiver_type == "none":
        return "none", ZERO, ZERO
    try:
        value = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise ValidationError("Enter the waiver.")
    if value < 0:
        raise ValidationError("The waiver can't be negative.")
    total, waivable = _q(q["total"]), _q(q["waivable"])
    if waiver_type == "amount":
        amount = _q(value)
    elif waiver_type == "percent":
        if value > 100:
            raise ValidationError("A percentage waiver can't be over 100%.")
        amount = _q(total * value / 100)
    else:
        raise ValidationError("Choose no waiver, an amount or a percentage.")
    if amount > waivable:
        raise ValidationError(
            f"The waiver can cover interest, fees and penalties only ({waivable:,.2f} here). "
            "To forgive principal, write the loan off instead.")
    return waiver_type, value, amount


def request(item, *, on, waiver_type="none", waiver_value=0, reason="", requested_by="", is_admin=False):
    if item.custody not in BUYABLE:
        raise ValidationError(f"{item.name} is {item.get_custody_display().lower()}; it can't be bought back.")
    from loans.services.collateral_sale import can_act_on
    why = can_act_on(item)
    if why:
        raise ValidationError(why)
    if item.buybacks.filter(status__in=CollateralBuyBack.OPEN).exists():
        raise ValidationError("There's already a buy-back in progress for this item.")
    q = quote(item, on)
    waiver_type, value, amount = _waiver(q, waiver_type, waiver_value)
    if amount > 0 and not (reason or "").strip():
        raise ValidationError("Give a reason for the waiver; it's kept in the loan's history.")
    # A waiver that takes the price below what the item would sell for always goes to an admin.
    floor = Decimal(q["fair_floor"]) if q.get("fair_floor") else None
    below_market = bool(amount > 0 and floor is not None and _q(q["total"]) - amount < floor)
    bb = CollateralBuyBack.objects.create(
        collateral=item, loan=item.loan, quoted_on=on, balance=_q(q["total"]), waiver_type=waiver_type,
        waiver_value=value, waiver_amount=amount, amount_to_pay=_q(q["total"]) - amount,
        reason=(reason or "").strip(), quote=q, requested_by=requested_by or "",
    )
    LoanAuditLog.record(
        loan=item.loan, event_type=LoanAuditLog.EventType.STATUS_CHANGED,
        description=(f"Buy-back of {item.name} requested: balance {bb.balance:,.2f}"
                     + (f", waiver {amount:,.2f} ({reason.strip()})" if amount else "")
                     + f", client to pay {bb.amount_to_pay:,.2f}."),
        amount=bb.amount_to_pay, performed_by=requested_by, metadata={"buyback": bb.pk},
    )
    if amount == 0 or (is_admin and not below_market):
        approve(bb, decided_by=requested_by, note="Approved on request" if amount else "")
        bb.refresh_from_db()
    return bb


_WAIVE = (("penalty", "penalty_amount"), ("fee", "fee_due"), ("interest", "interest_due"))
_SNAP = ("penalty_amount", "fee_due", "interest_due", "amount_due", "is_paid", "paid_on", "description")


def _apply_waiver(rows, amount, today):
    """
    Take `amount` off the unpaid rows (overdue installments and the settlement
    row): all penalties first, then fees, then interest. Returns (split, snapshots)
    so a cancelled buy-back can put every row back exactly.
    """
    left, split, touched = amount, {}, {}
    for comp, field in _WAIVE:
        taken = ZERO
        for row in rows:
            if left <= 0:
                break
            take = min(left, settlement_service._unpaid(row)[comp])
            if take <= 0:
                continue
            touched.setdefault(row.pk, {f: str(getattr(row, f)) if getattr(row, f) is not None else None for f in _SNAP})
            setattr(row, field, _q(getattr(row, field)) - take)
            taken += take
            left -= take
        split[field] = str(taken)
    if left > 0:
        raise ValidationError("The waiver is more than the interest, fees and penalties left to pay.")
    for row in rows:
        if row.pk not in touched:
            continue
        row.amount_due = _q(row.principal_due) + _q(row.interest_due) + _q(row.fee_due)
        row.description = f"{row.description or ''} — buy-back waiver".strip(" —")[:255]
        if _q(row.amount_paid) >= row.amount_due + _q(row.penalty_amount):
            row.is_paid, row.paid_on = True, row.paid_on or today
        row.save(update_fields=["penalty_amount", "fee_due", "interest_due", "amount_due", "description",
                                "is_paid", "paid_on"])
    return split, touched


def _restore_rows(loan, snapshots):
    from datetime import date
    for pk, snap in (snapshots or {}).items():
        row = loan.repayment_schedule.filter(pk=int(pk)).first()
        if row is None:
            continue
        for f in ("penalty_amount", "fee_due", "interest_due", "amount_due"):
            setattr(row, f, Decimal(snap[f]) if snap[f] is not None else None)
        row.is_paid = snap["is_paid"] == "True"
        row.paid_on = date.fromisoformat(snap["paid_on"]) if snap["paid_on"] else None
        row.description = snap["description"] or ""
        row.save(update_fields=list(_SNAP))


def _adjust_totals(loan, split, sign):
    """Keep the loan's interest / repayment / penalty totals in step with a waiver (sign -1) or its undo (+1)."""
    pen, fee, interest = (Decimal(split.get(k, "0")) for k in ("penalty_amount", "fee_due", "interest_due"))
    loan.loan_yield = _q(loan.loan_yield) + sign * interest
    loan.total_repayment = _q(loan.total_repayment) + sign * (interest + fee)
    loan.loan_penalty = _q(loan.loan_penalty) + sign * pen
    loan.save(update_fields=["loan_yield", "total_repayment", "loan_penalty"])


def approve(bb, *, decided_by="", note=""):
    from loans.models.loan_application import LoanApplication

    with transaction.atomic():
        bb = CollateralBuyBack.objects.select_for_update().select_related("collateral", "loan").get(pk=bb.pk)
        if bb.status != CollateralBuyBack.Status.PENDING:
            raise ValidationError(f"This buy-back is already {bb.get_status_display().lower()}.")
        loan = LoanApplication.objects.select_for_update().get(pk=bb.loan_id)
        settlement = settlement_service.apply(loan, bb.quoted_on, performed_by=decided_by)
        if bb.waiver_amount > 0:
            rows = list(loan.repayment_schedule.select_for_update().filter(is_paid=False)
                        .order_by("due_date", "installment_number"))
            split, snapshots = _apply_waiver(rows, bb.waiver_amount, bb.quoted_on)
            loan.refresh_from_db()
            _adjust_totals(loan, split, -1)
            loan.recalculate_outstanding_balance()
            bb.quote = {**bb.quote, "waiver_split": split, "waiver_rows": {str(k): v for k, v in snapshots.items()}}
            settlement.amount = _q(settlement.amount) - bb.waiver_amount
            settlement.save(update_fields=["amount"])
        bb.status, bb.settlement = CollateralBuyBack.Status.APPROVED, settlement
        bb.decided_by, bb.decided_at, bb.decision_note = decided_by or "", timezone.now(), note or ""
        bb.save(update_fields=["status", "settlement", "decided_by", "decided_at", "decision_note", "quote"])
        LoanAuditLog.record(
            loan=loan, event_type=LoanAuditLog.EventType.STATUS_CHANGED,
            description=(f"Buy-back of {bb.collateral.name} approved: client to pay {bb.amount_to_pay:,.2f}"
                         + (f" after a waiver of {bb.waiver_amount:,.2f}" if bb.waiver_amount else "")
                         + ". The item is released when the loan is paid."),
            amount=bb.amount_to_pay, performed_by=decided_by, metadata={"buyback": bb.pk},
        )
    return bb


def reject(bb, *, decided_by="", note=""):
    with transaction.atomic():
        bb = CollateralBuyBack.objects.select_for_update().get(pk=bb.pk)
        if bb.status != CollateralBuyBack.Status.PENDING:
            raise ValidationError(f"This buy-back is already {bb.get_status_display().lower()}.")
        bb.status, bb.decided_by, bb.decided_at = CollateralBuyBack.Status.REJECTED, decided_by or "", timezone.now()
        bb.decision_note = note or ""
        bb.save(update_fields=["status", "decided_by", "decided_at", "decision_note"])
        LoanAuditLog.record(loan=bb.loan, event_type=LoanAuditLog.EventType.STATUS_CHANGED,
                            description=f"Buy-back of {bb.collateral.name} rejected" + (f": {note}" if note else "."),
                            performed_by=decided_by, metadata={"buyback": bb.pk})
    return bb


def cancel(bb, *, performed_by=""):
    """Withdraw a buy-back the client didn't pay: an approved one also restores the original schedule."""
    with transaction.atomic():
        bb = CollateralBuyBack.objects.select_for_update(of=("self",)).select_related("settlement", "collateral").get(pk=bb.pk)
        if bb.status not in CollateralBuyBack.OPEN:
            raise ValidationError(f"This buy-back is already {bb.get_status_display().lower()}.")
        if bb.status == CollateralBuyBack.Status.APPROVED and bb.settlement_id:
            row = (bb.loan.repayment_schedule.filter(row_type="settlement", due_date=bb.settlement.settle_on)
                   .order_by("-id").first())
            if row is not None and _q(row.amount_paid) > 0:
                raise ValidationError("The client has started paying — the buy-back can't be cancelled.")
            if bb.waiver_amount > 0:
                _restore_rows(bb.loan, bb.quote.get("waiver_rows"))
                _adjust_totals(bb.loan, bb.quote.get("waiver_split", {}), +1)
            settlement_service.cancel(bb.settlement, performed_by=performed_by)
        bb.status = CollateralBuyBack.Status.CANCELLED
        bb.decided_by, bb.decided_at = performed_by or bb.decided_by, timezone.now()
        bb.save(update_fields=["status", "decided_by", "decided_at"])
        LoanAuditLog.record(loan=bb.loan, event_type=LoanAuditLog.EventType.STATUS_CHANGED,
                            description=f"Buy-back of {bb.collateral.name} cancelled.",
                            performed_by=performed_by, metadata={"buyback": bb.pk})
    return bb


def on_loan_closed(loan):
    """The loan is paid: approved buy-backs are paid and their items go back to the client."""
    if loan.loan_status != "Closed":
        return
    from settings.utils import tenant_localdate
    today = tenant_localdate()
    for bb in CollateralBuyBack.objects.select_related("collateral").filter(
            loan=loan, status=CollateralBuyBack.Status.APPROVED):
        bb.status = CollateralBuyBack.Status.PAID
        bb.save(update_fields=["status"])
        item = bb.collateral
        item.custody, item.custody_since, item.released_on = LoanCollateral.Custody.RELEASED, today, today
        item.save(update_fields=["custody", "custody_since", "released_on", "updated_at"])
        LoanAuditLog.record(loan=loan, event_type=LoanAuditLog.EventType.STATUS_CHANGED,
                            description=f"Buy-back paid: {item.name} released to the client.",
                            performed_by="system", metadata={"buyback": bb.pk})
