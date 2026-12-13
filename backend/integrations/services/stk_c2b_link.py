"""
integrations/services/stk_c2b_link.py

One STK repayment, up to three messages — only one may credit the loan.

An STK push to a paybill can reach us as:
  - the STK callback (real receipt, e.g. UK52M1F1QL),
  - our STK-query fallback when that callback is lost (provisional receipt
    "QRY-<CheckoutRequestID>", integrations.services.stk_status), and
  - the paybill's C2B confirmation for the same payment (real receipt as
    TransID, BillRefNumber = the push's AccountReference = the loan ref).

The ledger refuses a receipt twice, but "QRY-…" and the real receipt differ,
so without pairing a lost callback + C2B confirmation credits the loan twice.

Pairing: an STK push and a C2B payment are the same payment when they carry
the same receipt, or — before the real receipt is known — the same loan ref
and amount within a few minutes of each other. A push "holds" a receipt by
storing it in mpesa_receipt (unique), so one C2B payment pairs with at most
one push.

  stk_for_c2b(c2b)          C2B side: the push this payment belongs to (locked)
  credited_c2b_for_stk(stk) STK side: a C2B payment already credited for it
  adopt_receipt(stk, real)  give a push the real receipt, ledger entries too
  claim_receipt(stk, real)  the STK callback names the receipt's push
  mark_paid_by_c2b(stk, c2b) the C2B payment credited the push's loan
  settle_before_unmatched(c2b) before a C2B payment goes to Unmatched payments
"""
from __future__ import annotations

import logging
from datetime import timedelta

from django.db.models import Case, Exists, IntegerField, OuterRef, Q, Value, When

from integrations.services.stk_status import PROVISIONAL_RECEIPT_PREFIX  # "QRY-"

logger = logging.getLogger("integrations.stk_c2b_link")

# result_description of a push marked paid by its C2B confirmation (no credit
# of its own — the C2B payment credited the loan).
PAID_BY_C2B = "Paid — confirmed by paybill (C2B)"
# …and of one whose C2B payment couldn't be credited and waits on
# Reconciliation → Unmatched payments (staff assign it; the push never credits).
PAID_BY_C2B_UNMATCHED = "Paid — on Reconciliation → Unmatched payments"
# The C2B payment is made after the push is sent (member reads the prompt,
# types the PIN); allow for slow members and clock skew either side.
PUSH_BEFORE_PAYMENT = timedelta(minutes=30)
PUSH_AFTER_PAYMENT = timedelta(minutes=5)


def _clean(text):
    return "".join((text or "").split())


def _payer_nine(phone):
    """The 9 subscriber digits of a real phone number, or None (blank, or a hashed MSISDN)."""
    digits = "".join(c for c in (phone or "") if c.isdigit())
    if len(digits) < 9 or len(digits) > 12:
        return None
    return digits[-9:]


def _no_real_receipt():
    return (Q(mpesa_receipt__isnull=True) | Q(mpesa_receipt="")
            | Q(mpesa_receipt__startswith=PROVISIONAL_RECEIPT_PREFIX))


def stk_for_c2b(c2b):
    """
    The loan STK push this C2B payment is the paybill echo of, locked
    (select_for_update), or None. Call inside transaction.atomic().

    Preference: the push already holding this receipt; then a push credited
    from the STK query (waiting for its real receipt); then the latest push
    still waiting for an answer.
    """
    from finance.models.mpesa_stk_transaction import MpesaSTKTransaction as STK

    locked = STK.objects.select_for_update(of=("self",))
    if c2b.trans_id:
        held = locked.filter(mpesa_receipt=c2b.trans_id).first()
        if held:
            return held

    ref = _clean(c2b.bill_ref_number)
    if not c2b.trans_time:
        return None
    if ref:
        same_payer = Q(loan_application__application_ref__iexact=ref)
    else:
        # A till payment (Kopo Kopo's STK echo) names no loan — pair by the
        # number that paid instead.
        nine = _payer_nine(c2b.msisdn)
        if not nine:
            return None
        same_payer = Q(phone_number__endswith=nine)
    S = STK.TransactionStatus
    return (
        locked.filter(
            same_payer,
            amount=c2b.trans_amount,
            created_at__gte=c2b.trans_time - PUSH_BEFORE_PAYMENT,
            created_at__lte=c2b.trans_time + PUSH_AFTER_PAYMENT,
            status__in=(S.INITIATED, S.PROCESSING, S.COMPLETED),
        )
        .filter(_no_real_receipt())
        .annotate(rank=Case(When(status=S.COMPLETED, then=Value(0)), default=Value(1),
                            output_field=IntegerField()))
        .order_by("rank", "-created_at")
        .first()
    )


def credited_c2b_for_stk(stk):
    """
    A C2B payment for this push that the paybill callback already credited to
    the loan and that no other push holds, or None.
    """
    from finance.models.c2b_transactions import MpesaC2BTransaction
    from finance.models.general_ledger import GeneralLedger
    from finance.models.mpesa_stk_transaction import MpesaSTKTransaction as STK

    ref = stk.loan_application.application_ref
    held = STK.objects.exclude(pk=stk.pk).filter(mpesa_receipt__isnull=False).values("mpesa_receipt")
    credited = GeneralLedger.objects.filter(mpesa_receipt=OuterRef("trans_id"))
    same_payer = Q(bill_ref_number__iexact=ref)
    nine = _payer_nine(stk.phone_number)
    if nine:
        # …or a till payment (no account reference) from the number the push went to.
        same_payer |= (Q(bill_ref_number__isnull=True) | Q(bill_ref_number="")) & Q(msisdn__endswith=nine)
    return (
        MpesaC2BTransaction.objects
        .filter(
            same_payer,
            trans_amount=stk.amount,
            trans_time__gte=stk.created_at - PUSH_AFTER_PAYMENT,
            trans_time__lte=stk.created_at + PUSH_BEFORE_PAYMENT,
        )
        .exclude(trans_id__in=held)
        .filter(Exists(credited))
        .order_by("trans_time")
        .first()
    )


def adopt_receipt(stk, real, *, c2b=None):
    """
    Give `stk` the real M-Pesa receipt. Ledger entries posted under its
    provisional "QRY-…" receipt (the repayment, spill-over parts "-2", "-3"…,
    and "-overpay") move to the real one, so the books show one receipt.
    """
    from finance.models.general_ledger import GeneralLedger

    STK = type(stk)
    real = str(real or "")
    if not real or real.startswith(PROVISIONAL_RECEIPT_PREFIX):
        return
    current = stk.mpesa_receipt or ""
    if current and not current.startswith(PROVISIONAL_RECEIPT_PREFIX):
        return                                  # already has a real receipt
    if STK.objects.filter(mpesa_receipt=real).exclude(pk=stk.pk).exists():
        logger.warning("[STK↔C2B] receipt %s already held by another push — STK tx %s keeps %s",
                       real, stk.pk, current or "—")
        return
    if current.startswith(PROVISIONAL_RECEIPT_PREFIX):
        for entry in GeneralLedger.objects.filter(mpesa_receipt__startswith=current):
            entry.mpesa_receipt = real + entry.mpesa_receipt[len(current):]
            fields = ["mpesa_receipt"]
            if c2b is not None and entry.c2b_transaction_id is None:
                entry.c2b_transaction = c2b
                fields.append("c2b_transaction")
            entry.save(update_fields=fields)
    STK.objects.filter(pk=stk.pk).update(mpesa_receipt=real)
    stk.mpesa_receipt = real
    logger.info("[STK↔C2B] STK tx %s: receipt %s → %s", stk.pk, current or "—", real)


def claim_receipt(stk, real):
    """
    The STK callback says `real` is `stk`'s receipt. If another push holds it,
    that push was paired with the C2B payment by loan/amount/time before the
    receipt was known:

      - paired and marked paid by the C2B payment (no credit of its own)
        → it lets go and goes back to waiting; the STK sweep asks M-Pesa
          about it again. Returns True: `stk` can take the receipt.
      - it credited the loan itself (STK query) and then took this receipt
        → this is the same payment, already credited. Returns False.
    """
    STK = type(stk)
    for other in STK.objects.select_for_update(of=("self",)).filter(mpesa_receipt=real).exclude(pk=stk.pk):
        if other.result_description != PAID_BY_C2B:
            logger.warning("[STK↔C2B] receipt %s is STK tx %s's, credited already — STK tx %s not credited again",
                           real, other.pk, stk.pk)
            return False
        STK.objects.filter(pk=other.pk).update(
            mpesa_receipt=None, status=STK.TransactionStatus.PROCESSING,
            result_code=None, result_description="", transaction_date=None,
        )
        logger.warning("[STK↔C2B] STK tx %s let go of receipt %s (it belongs to %s)", other.pk, real, stk.pk)
    return True


def mark_paid_by_c2b(stk, c2b):
    """The C2B payment credited this push's loan: the push is done, with its receipt."""
    STK = type(stk)
    STK.objects.filter(pk=stk.pk).update(
        status=STK.TransactionStatus.COMPLETED, result_code=0,
        result_description=PAID_BY_C2B,
        mpesa_receipt=c2b.trans_id, transaction_date=c2b.trans_time,
    )
    stk.refresh_from_db()


def settle_before_unmatched(c2b):
    """
    Call inside transaction.atomic() before a C2B payment goes on
    Reconciliation → Unmatched payments.

    True  → it is the echo of an STK push that already credited the loan:
            the push takes the real receipt; don't list the payment.
    False → list it. A push still waiting for this payment is marked paid,
            so its late callback or the STK query fallback can't credit the
            loan as well — the money is in one place, Unmatched payments.
    """
    stk = stk_for_c2b(c2b)
    if stk is None:
        return False
    STK = type(stk)
    if stk.status == STK.TransactionStatus.COMPLETED:
        adopt_receipt(stk, c2b.trans_id, c2b=c2b)
        return True
    STK.objects.filter(pk=stk.pk).update(
        status=STK.TransactionStatus.COMPLETED, result_code=0,
        result_description=PAID_BY_C2B_UNMATCHED,
        mpesa_receipt=c2b.trans_id, transaction_date=c2b.trans_time,
    )
    logger.warning("[STK↔C2B] STK tx %s paid by %s, which is on Unmatched payments — the push won't credit",
                   stk.pk, c2b.trans_id)
    return False
