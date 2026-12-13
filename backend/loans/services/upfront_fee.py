"""
Processing fee paid BEFORE disbursement (LoanProduct.FeePlacement.UPFRONT).

Some lenders (Town Credit) charge "10%, minimum 500" that the client pays to
the paybill before the loan goes out, and pay out the full principal. The fee
is then never part of what the client repays (_calculate_loan_details skips
it), and the money that arrives before disbursement has to be tied to the loan
that's about to go out.

  record_payment()  a payment towards a waiting loan's fee → UpfrontFeePayment,
                    booked Dr cash / Cr 2010 (held for the client)
  match_c2b()       paybill payment from a client with no disbursed loan but a
                    waiting one on such a product → record_payment, automatically
  check_before_disbursement()  raises unless the fee is paid (or overridden)
  settle()          on disbursement: Dr 2010 / Cr Fee Income for the fee; anything
                    paid above it goes to the loan as a repayment

Held money stays on a loan that's rejected — visible on the loan for staff
to refund or move; nothing is lost.
"""
import logging
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from settings.utils import tenant_currency_code as _cur

logger = logging.getLogger("loans.upfront_fee")

ZERO = Decimal("0.00")
WAITING = ("Pending", "Approved", "Disbursement_Failed")


def _q(v) -> Decimal:
    return Decimal(str(v or 0)).quantize(Decimal("0.01"))


def applies(loan) -> bool:
    product = getattr(loan, "loan_product", None)
    return bool(product and product.charges_upfront("processing_fee"))


def fee_due(loan) -> Decimal:
    if loan.processing_fee is not None:
        return _q(loan.processing_fee)
    return _q(loan._get_processing_fee(_q(loan.principal_amount)))


def received(loan) -> Decimal:
    return _q(loan.upfront_fee_payments.aggregate(s=Sum("amount"))["s"])


def status(loan):
    """What the loan page shows: due, received, outstanding, the payments."""
    if not applies(loan):
        return None
    due, got = fee_due(loan), received(loan)
    return {
        "due": str(due), "received": str(got), "outstanding": str(max(due - got, ZERO)),
        "paid": got >= due,
        "payments": [
            {"id": p.id, "amount": str(p.amount), "receipt": p.receipt, "method": p.method,
             "received_at": p.received_at.isoformat(), "source": p.source,
             "settled": p.settled_at is not None}
            for p in loan.upfront_fee_payments.all()
        ],
    }


def _post(source_id, date, memo, lines, reference=""):
    from finance.services import accounting_service as acc
    if acc.is_enabled():
        acc._guarded("upfront_fee", source_id, lambda: acc.post(
            date=date, memo=memo, lines=lines, source_type="upfront_fee", source_id=source_id,
            reference=reference, branch_id=acc._branch_id(None, None)))


def record_payment(loan, amount, *, receipt="", method="MPESA", received_at=None, source="manual",
                   c2b=None, suspense_item=None, recorded_by=""):
    """A payment towards `loan`'s processing fee, received before disbursement."""
    from finance.services import accounting_service as acc
    from loans.models import UpfrontFeePayment

    amount = _q(amount)
    if amount <= 0:
        raise ValidationError("The amount must be more than zero.")
    if not applies(loan):
        raise ValidationError(f"{loan.loan_product.name} doesn't take the processing fee before disbursement.")
    if loan.loan_status not in WAITING:
        raise ValidationError("This loan is already disbursed — record the money as a repayment instead.")
    if receipt and UpfrontFeePayment.objects.filter(receipt=receipt).exists():
        raise ValidationError(f"Receipt {receipt} is already recorded as a processing fee.")

    with transaction.atomic():
        p = UpfrontFeePayment.objects.create(
            loan=loan, amount=amount, receipt=receipt[:64], method=(method or "MPESA").upper()[:10],
            received_at=received_at or timezone.now(), source=source, c2b_transaction=c2b,
            suspense_item=suspense_item, recorded_by=recorded_by[:150],
        )
        if suspense_item is not None:
            # Already booked into Suspense when it arrived — move it from there.
            cash = acc.SUSPENSE
            from finance.models.reconciliation import SuspenseItem
            SuspenseItem.objects.filter(pk=suspense_item.pk).update(
                status=SuspenseItem.Status.ALLOCATED,
                allocated_member=loan.applicant, allocated_loan=loan, resolved_at=timezone.now(),
                resolution_note=f"Processing fee paid before disbursement — loan {loan.application_ref}",
            )
        elif c2b is not None and getattr(c2b, "provider", "") == "kopokopo":
            cash = acc.kopokopo_account_code() if acc.is_enabled() else acc.MPESA
        else:
            cash = {"MPESA": acc.MPESA, "BANK": acc.BANK, "CASH": acc.CASH}.get(p.method, acc.MPESA)
        _post(f"in-{p.pk}", timezone.localdate(p.received_at),
              f"Processing fee paid before disbursement — {loan.application_ref} (held)",
              [{"account": cash, "debit": amount, "loan": loan, "member": loan.applicant},
               {"account": acc.WALLET, "credit": amount, "loan": loan, "member": loan.applicant,
                "memo": "Held until the loan is disbursed"}],
              reference=receipt)
    logger.info("[UpfrontFee] %s: %s recorded (%s, %s)", loan.application_ref, amount, source, receipt)
    return p


def waiting_loan_for(member):
    """The client's oldest loan waiting for disbursement whose upfront fee isn't fully paid."""
    from loans.models.loan_application import LoanApplication
    for loan in (LoanApplication.objects.filter(applicant=member, loan_status__in=WAITING)
                 .select_related("loan_product").order_by("application_date", "id")):
        if applies(loan) and received(loan) < fee_due(loan):
            return loan
    return None


def match_c2b(c2b_tx) -> bool:
    """
    A paybill payment that matched no disbursed loan: if the client has a loan
    waiting on its processing fee, record it there. True → recorded.
    """
    from loans.services.repayment_allocation import member_for_payment
    member, _how = member_for_payment(c2b_tx.bill_ref_number, c2b_tx.msisdn)
    if member is None:
        return False
    loan = waiting_loan_for(member)
    if loan is None:
        return False
    record_payment(loan, c2b_tx.trans_amount, receipt=c2b_tx.trans_id, method="MPESA",
                   received_at=getattr(c2b_tx, "trans_time", None) or timezone.now(),
                   source="paybill", c2b=c2b_tx, recorded_by="Paybill")
    return True


def check_before_disbursement(loan, allow_unpaid=False):
    """Raise unless the fee is paid in full — or the officer chose to disburse without it."""
    if not applies(loan) or allow_unpaid:
        return
    due, got = fee_due(loan), received(loan)
    if got < due:
        raise ValidationError(
            f"Processing fee not paid: {_cur()} {got:,.2f} of {due:,.2f} received. Record the payment on the loan, "
            "or confirm disbursing without it."
        )


def settle(loan):
    """
    Called once the loan is disbursed: the fee becomes Fee Income, and anything
    paid above it goes to the loan as a repayment. Safe to call twice.
    """
    from finance.services import accounting_service as acc
    if not applies(loan):
        return
    pending = list(loan.upfront_fee_payments.filter(settled_at__isnull=True))
    if not pending:
        return
    total = sum((p.amount for p in pending), ZERO)
    already = _q(loan.upfront_fee_payments.filter(settled_at__isnull=False).aggregate(s=Sum("amount"))["s"])
    fee_part = min(total, max(fee_due(loan) - already, ZERO))
    excess = total - fee_part
    now = timezone.now()
    with transaction.atomic():
        loan.upfront_fee_payments.filter(pk__in=[p.pk for p in pending]).update(settled_at=now)
        if fee_part > 0:
            _post(f"fee-{loan.pk}-{pending[-1].pk}", timezone.localdate(now),
                  f"Processing fee — {loan.application_ref} (paid before disbursement)",
                  [{"account": acc.WALLET, "debit": fee_part, "loan": loan, "member": loan.applicant},
                   {"account": acc.FEE, "credit": fee_part, "loan": loan, "member": loan.applicant,
                    "memo": "Processing fee"}])
    if excess > 0:
        loan_id, refs = loan.pk, ", ".join(p.receipt for p in pending if p.receipt)
        transaction.on_commit(lambda: _apply_excess(loan_id, excess, refs))
    logger.info("[UpfrontFee] %s settled: fee %s, excess %s", loan.application_ref, fee_part, excess)


def _apply_excess(loan_id, excess, refs):
    """Paid more than the fee → that much towards the loan, from the money held (origin wallet_apply)."""
    from finance.services.reconciliation_service import _apply_to_loan
    from loans.models.loan_application import LoanApplication
    try:
        with transaction.atomic():
            loan = LoanApplication.objects.get(pk=loan_id)
            _apply_to_loan(loan, excess, payment_date=None, ledger_origin="wallet_apply",
                           description="Paid above the processing fee before disbursement",
                           reference=(refs or "UPFRONT-FEE")[:100])
    except Exception:
        logger.exception("[UpfrontFee] Could not apply %s paid above the fee to loan %s", excess, loan_id)
