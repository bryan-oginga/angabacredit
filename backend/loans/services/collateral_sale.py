"""
Selling a defaulted client's collateral.

  repossess(item)  custody → "Repossessed (held for sale)"
  sell(item, …)    records the sale; the item is listed as Sold. The net
                   proceeds (price − costs) are applied to the loan as a
                   repayment, up to its balance:
                     - anything beyond the balance is a surplus owed to the client
                       (recorded on the item and in the loan's history, not posted);
                     - a shortfall stays on the loan, or is written off when asked.

The repayment goes through record_manual_repayment (schedule, ledger, books,
receipt), so it shows in collections like any other payment, with method
"collateral_sale".
"""
from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.db import transaction

from loans.models import LoanAuditLog, LoanCollateral
from loans.models.loan_application import LoanApplication

ZERO = Decimal("0.00")
CENT = Decimal("0.01")
OPEN = (LoanApplication.LoanStatus.ACTIVE, LoanApplication.LoanStatus.DISBURSED,
        LoanApplication.LoanStatus.WRITTEN_OFF)


def _money(v, label, required=False):
    if v in (None, ""):
        if required:
            raise ValidationError(f"Enter the {label}.")
        return None
    try:
        v = Decimal(str(v)).quantize(CENT)
    except (InvalidOperation, TypeError, ValueError):
        raise ValidationError(f"Enter a valid {label}.")
    if v < 0:
        raise ValidationError(f"The {label} can't be negative.")
    return v


# A sale (or a buy-back after a waiver) below this share of the item's market
# value needs a reason and an admin: it's where a lender quietly loses money.
FAIR_SHARE = Decimal("0.85")


def fair_floor(market_value):
    return (Decimal(market_value) * FAIR_SHARE).quantize(CENT) if market_value else None


def _set_market_value(item, market_value, source, on):
    value = _money(market_value, "market value")
    if value is not None:
        if value <= 0:
            raise ValidationError("The market value must be more than zero.")
        item.market_value, item.market_value_on = value, on
        item.market_value_source = (source or "").strip()[:200]


def product_uses_collateral(product) -> bool:
    return bool(product and (product.collateral_type or product.collateral_required))


def in_default(loan, today=None) -> bool:
    """Written off, or an installment past its due date still unpaid."""
    from settings.utils import tenant_localdate
    if loan.loan_status == LoanApplication.LoanStatus.WRITTEN_OFF:
        return True
    if loan.loan_status not in (LoanApplication.LoanStatus.ACTIVE, LoanApplication.LoanStatus.DISBURSED):
        return False
    return loan.repayment_schedule.filter(is_paid=False, due_date__lt=today or tenant_localdate()).exists()


def can_act_on(item) -> str:
    """'' if repossession / sale / buy-back may start for this item, else why not."""
    loan = item.loan
    if not product_uses_collateral(loan.loan_product):
        return "This loan's product isn't secured on collateral."
    if item.custody == LoanCollateral.Custody.REPOSSESSED:
        return ""          # already in the process: sale or buy-back can go on
    if not in_default(loan):
        return "The client isn't in default on this loan."
    return ""


def repossess(item, *, on, market_value=None, market_value_source="", performed_by=""):
    with transaction.atomic():
        item = LoanCollateral.objects.select_for_update().select_related("loan__loan_product").get(pk=item.pk)
        if item.custody in (LoanCollateral.Custody.SOLD, LoanCollateral.Custody.RELEASED):
            raise ValidationError(f"{item.name} is already {item.get_custody_display().lower()}.")
        why = can_act_on(item)
        if why:
            raise ValidationError(why)
        if market_value in (None, "") and item.market_value is None:
            raise ValidationError("Enter what the item would sell for today (its market value).")
        _set_market_value(item, market_value, market_value_source, on)
        item.custody, item.custody_since = LoanCollateral.Custody.REPOSSESSED, on
        item.save(update_fields=["custody", "custody_since", "market_value", "market_value_on",
                                 "market_value_source", "updated_at"])
        LoanAuditLog.record(loan=item.loan, event_type=LoanAuditLog.EventType.STATUS_CHANGED,
                            description=(f"Collateral repossessed and held for sale: {item.name}. "
                                         f"Market value {item.market_value:,.2f}"
                                         + (f" ({item.market_value_source})" if item.market_value_source else "") + "."),
                            performed_by=performed_by, metadata={"collateral": item.pk})
    return item


def sell(item, *, sold_on, sale_price, sale_costs=None, buyer_name="", buyer_phone="", reference="",
         apply_to_loan=True, write_off_shortfall=False, market_value=None, market_value_source="",
         below_market_reason="", is_admin=False, performed_by=""):
    from loans.services.manual_repayment_service import record_manual_repayment
    from loans.services.write_off_service import write_off

    price = _money(sale_price, "sale price", required=True)
    costs = _money(sale_costs, "sale costs") or ZERO
    if price <= 0:
        raise ValidationError("The sale price must be more than zero.")
    if costs > price:
        raise ValidationError("The sale costs can't be more than the price.")
    net = price - costs

    with transaction.atomic():
        item = LoanCollateral.objects.select_for_update().select_related("loan__loan_product").get(pk=item.pk)
        why = can_act_on(item)
        if why:
            raise ValidationError(why)
        if item.custody == LoanCollateral.Custody.SOLD:
            raise ValidationError(f"{item.name} is already recorded as sold.")
        if item.custody == LoanCollateral.Custody.RELEASED:
            raise ValidationError(f"{item.name} was released to the client.")
        if item.buybacks.filter(status__in=item.buybacks.model.OPEN).exists():
            raise ValidationError("The client has a buy-back in progress for this item. Cancel it first.")
        loan = LoanApplication.objects.select_for_update().get(pk=item.loan_id)

        # Price check against what the item is worth.
        _set_market_value(item, market_value, market_value_source, sold_on)
        if item.market_value is None:
            raise ValidationError("Enter the item's market value so the sale price can be checked.")
        floor = fair_floor(item.market_value)
        below_reason = (below_market_reason or "").strip()
        if price < floor:
            if not below_reason:
                raise ValidationError(
                    f"{price:,.2f} is below {int(FAIR_SHARE * 100)}% of the market value ({item.market_value:,.2f}). "
                    "Give the reason for selling this low.")
            if not is_admin:
                raise ValidationError("A sale this far below market value has to be recorded by an admin.")
        item.sale_below_market_reason = below_reason if price < floor else ""

        applied = ZERO
        if apply_to_loan and loan.loan_status in OPEN and not loan.payment_complete:
            loan.recalculate_outstanding_balance()
            applied = min(net, Decimal(loan.outstanding_balance or 0).quantize(CENT))
        surplus = net - applied if apply_to_loan else ZERO

        item.custody = LoanCollateral.Custody.SOLD
        item.custody_since = sold_on
        item.sold_on, item.sale_price, item.sale_costs = sold_on, price, costs or None
        item.buyer_name, item.buyer_phone = (buyer_name or "").strip()[:150], (buyer_phone or "").strip()[:30]
        item.sale_reference = (reference or "").strip()[:100]
        item.sale_applied, item.sale_surplus = applied, surplus
        item.save()

        if applied > 0:
            record_manual_repayment(
                loan=loan, amount=applied, payment_date=sold_on, payment_method="collateral_sale",
                reference=item.sale_reference or f"SALE-{item.pk}",
                notes=f"Sale of {item.name}", performed_by=performed_by,
                audit_metadata={"collateral": item.pk},
            )
        loan.refresh_from_db()

        lines = [f"Collateral sold: {item.name} for {price:,.2f}"
                 + (f" less costs {costs:,.2f}" if costs else "")
                 + (f" to {item.buyer_name}" if item.buyer_name else "") + "."]
        if applied:
            lines.append(f"{applied:,.2f} applied to the loan.")
        if surplus > 0:
            lines.append(f"Surplus of {surplus:,.2f} is owed to the client.")
        LoanAuditLog.record(loan=loan, event_type=LoanAuditLog.EventType.STATUS_CHANGED, description=" ".join(lines),
                            amount=price, performed_by=performed_by,
                            metadata={"collateral": item.pk, "applied": str(applied), "surplus": str(surplus)})

        if write_off_shortfall and loan.loan_status in (LoanApplication.LoanStatus.ACTIVE,
                                                        LoanApplication.LoanStatus.DISBURSED):
            loan.recalculate_outstanding_balance()
            shortfall = Decimal(loan.outstanding_balance or 0).quantize(CENT)
            if shortfall > 0:
                write_off(loan, reason=f"Shortfall after selling {item.name}", performed_by=performed_by, on=sold_on)
                item.sale_shortfall_written_off = shortfall
                item.save(update_fields=["sale_shortfall_written_off", "updated_at"])

        # The lender's "Collateral Sold" sub-status for the loan's status now, if they have one.
        from loans.services.sub_status import auto_apply
        auto_apply(loan, "collateral_sale", performed_by=performed_by, on=sold_on)
    item.refresh_from_db()
    return item
