"""
ussd/tasks/process_stk_repayment.py

Celery task: triggered by the STK Push callback view
(integrations/views/stk_callback.py) once M-Pesa confirms the payment.

Responsibilities:
  1. Locate the MpesaSTKTransaction by checkout_request_id
  2. Parse M-Pesa callback — mark COMPLETED or FAILED
  3. On success:
       a. Allocate payment to loan installment rows (LoanScheduleService)
       b. Record GeneralLedger entry (GeneralLedgerService.record_repayment)
          which also recalculates outstanding balance & closes the loan if
          fully paid
  4. On failure: mark the STK transaction FAILED — no ledger entry written

Idempotency:
  - GeneralLedgerService.record_repayment() enforces uniqueness on
    (mpesa_receipt, transaction_type) via DB constraint, so safe to re-run.
  - Task should be idempotent: running it twice for the same receipt is safe.
  - mark_completed() + allocate_payment() + record_repayment() run inside ONE
    atomic block so a failure partway (e.g. the ledger write) rolls back the
    schedule allocation too — the STK row can never end up COMPLETED with the
    payment "applied" to installments but no matching ledger entry. The
    pre-flight duplicate-callback guard below also checks for an actual
    ledger entry (not just status == COMPLETED) before skipping, so a retry
    after a prior partial failure resumes correctly instead of silently
    no-op'ing forever.

Retry policy:
  - Up to 5 retries with exponential back-off for transient DB/network errors
  - ValueError (duplicate receipt, etc.) is not retried
"""

from __future__ import annotations

import logging

from celery import shared_task
from django_tenants.utils import schema_context

logger = logging.getLogger("ussd.tasks.process_stk_repayment")


def _callback_receipt(callback_data: dict):
    """The real MpesaReceiptNumber in a callback, or None (missing, or our provisional "QRY-…")."""
    from integrations.services.stk_status import PROVISIONAL_RECEIPT_PREFIX

    items = (callback_data.get("CallbackMetadata") or {}).get("Item") or []
    real = next((i.get("Value") for i in items if i.get("Name") == "MpesaReceiptNumber"), None)
    if not real or str(real).startswith(PROVISIONAL_RECEIPT_PREFIX):
        return None
    return str(real)


def _swap_in_real_receipt(stk_tx, callback_data: dict) -> None:
    """The payment was credited from an STK query with a provisional
    "QRY-…" receipt (integrations.services.stk_status) and now the real
    callback has arrived: record the real M-Pesa receipt on the STK row and
    its ledger entries instead of crediting it a second time."""
    from integrations.services.stk_c2b_link import adopt_receipt

    adopt_receipt(stk_tx, _callback_receipt(callback_data))


@shared_task(
    bind=True,
    name="ussd.tasks.process_stk_repayment",
    max_retries=5,
    default_retry_delay=15,
    acks_late=True,
)
def process_stk_repayment_task(
    self,
    *,
    checkout_request_id: str,
    callback_data: dict,      # Raw Body.stkCallback dict from M-Pesa
    schema_name: str,
) -> dict:
    """
    Process a completed STK Push callback.

    Args:
        checkout_request_id: Matches MpesaSTKTransaction.checkout_request_id
        callback_data:       Body.stkCallback from M-Pesa webhook JSON
        schema_name:         Tenant schema name

    Returns:
        {"status": "recorded",  "entry_id": int}
        {"status": "failed",    "reason": str}
        {"status": "skipped",   "reason": str}
    """
    result_code = callback_data.get("ResultCode")
    logger.info(
        "[ProcessSTK] Starting | checkout=%s | ResultCode=%s | schema=%s",
        checkout_request_id, result_code, schema_name,
    )

    try:
        with schema_context(schema_name):
            from django.db import transaction as db_transaction
            from finance.models.mpesa_stk_transaction import MpesaSTKTransaction
            from finance.models.general_ledger import GeneralLedger
            from loans.services.repayment_schedule_service import LoanScheduleService
            from finance.services.general_ledger_service import GeneralLedgerService

            # ── Locate our STK transaction ─────────────────────────────────
            stk_tx = (
                MpesaSTKTransaction.objects
                .select_related("loan_application", "member")
                .filter(checkout_request_id=checkout_request_id)
                .first()
            )

            if not stk_tx:
                logger.error(
                    "[ProcessSTK] No STK transaction found for checkout=%s",
                    checkout_request_id,
                )
                return {
                    "status": "failed",
                    "reason": f"Unknown checkout_request_id={checkout_request_id}",
                }

            # ── Guard: definitively-terminal negative states ────────────────
            if stk_tx.status in (
                stk_tx.TransactionStatus.FAILED,
                stk_tx.TransactionStatus.TIMEOUT,
                stk_tx.TransactionStatus.CANCELLED,
            ):
                logger.warning(
                    "[ProcessSTK] STK tx %s already in terminal state %s — skipping",
                    stk_tx.pk, stk_tx.status,
                )
                return {
                    "status": "skipped",
                    "reason": f"Already in state {stk_tx.status}",
                }

            # ── Guard: settled by its paybill (C2B) payment ─────────────────
            # The C2B confirmation either credited the loan or is waiting on
            # Reconciliation → Unmatched payments; either way this push must
            # never credit it (integrations.services.stk_c2b_link).
            # A real receipt that isn't the paired one, and isn't credited
            # anywhere, is a different payment (the C2B payment was paired
            # with this push by loan/amount/time) — let that one through.
            from integrations.services.stk_c2b_link import PAID_BY_C2B, PAID_BY_C2B_UNMATCHED
            from finance.models.general_ledger import GeneralLedger as _GL
            incoming = _callback_receipt(callback_data)
            other_payment = bool(
                incoming and incoming != stk_tx.mpesa_receipt
                and not _GL.objects.filter(mpesa_receipt=incoming).exists()
            )
            if (stk_tx.status == stk_tx.TransactionStatus.COMPLETED
                    and stk_tx.result_description in (PAID_BY_C2B, PAID_BY_C2B_UNMATCHED)
                    and not other_payment):
                logger.info("[ProcessSTK] STK tx %s settled by paybill payment %s — skipping",
                            stk_tx.pk, stk_tx.mpesa_receipt)
                return {"status": "skipped", "reason": "Settled by paybill payment"}
            if other_payment and stk_tx.result_description in (PAID_BY_C2B, PAID_BY_C2B_UNMATCHED):
                logger.warning("[ProcessSTK] STK tx %s was paired with paybill payment %s but M-Pesa says "
                               "its own receipt is %s — crediting it as its own payment",
                               stk_tx.pk, stk_tx.mpesa_receipt, incoming)
                MpesaSTKTransaction.objects.filter(pk=stk_tx.pk).update(
                    status=MpesaSTKTransaction.TransactionStatus.PROCESSING,
                    mpesa_receipt=None, result_description="",
                )
                stk_tx.refresh_from_db()

            # ── Guard: fully-processed duplicate callback ───────────────────
            # status == COMPLETED alone isn't proof the ledger entry was
            # posted (a row can be COMPLETED with no ledger entry if a prior
            # attempt died between mark_completed() and record_repayment()
            # before this atomicity fix). Only skip once a matching ledger
            # entry actually exists; otherwise fall through and resume.
            if stk_tx.status == stk_tx.TransactionStatus.COMPLETED and stk_tx.mpesa_receipt:
                already_posted = GeneralLedger.objects.filter(
                    mpesa_receipt=stk_tx.mpesa_receipt,
                    transaction_type=GeneralLedger.TransactionType.REPAYMENT,
                ).exists()
                if already_posted:
                    _swap_in_real_receipt(stk_tx, callback_data)
                    logger.warning(
                        "[ProcessSTK] STK tx %s already posted to ledger — skipping",
                        stk_tx.pk,
                    )
                    return {"status": "skipped", "reason": "Already recorded"}
                logger.warning(
                    "[ProcessSTK] STK tx %s is COMPLETED but has no ledger entry — resuming",
                    stk_tx.pk,
                )

            # ── Payment failed / cancelled by user ─────────────────────────
            if result_code != 0:
                stk_tx.mark_failed(
                    result_code        = result_code,
                    result_description = callback_data.get("ResultDesc", "Payment failed"),
                )
                logger.warning(
                    "[ProcessSTK] Payment failed | stk_tx=%s | code=%s | desc=%s",
                    stk_tx.pk, result_code, callback_data.get("ResultDesc"),
                )
                return {
                    "status": "failed",
                    "reason": callback_data.get("ResultDesc", "Payment failed"),
                }

            # ── Payment succeeded — mark_completed + allocate + ledger write
            # all happen inside ONE atomic block so a failure partway rolls
            # back the whole thing instead of leaving a split state ─────────
            with db_transaction.atomic():
                # Re-fetch with a row lock to serialize concurrent duplicate
                # callback deliveries for the same checkout_request_id.
                stk_tx = MpesaSTKTransaction.objects.select_for_update().get(pk=stk_tx.pk)

                if stk_tx.status == stk_tx.TransactionStatus.COMPLETED and stk_tx.mpesa_receipt:
                    if GeneralLedger.objects.filter(
                        mpesa_receipt=stk_tx.mpesa_receipt,
                        transaction_type=GeneralLedger.TransactionType.REPAYMENT,
                    ).exists():
                        logger.warning(
                            "[ProcessSTK] STK tx %s posted by a concurrent worker — skipping",
                            stk_tx.pk,
                        )
                        return {"status": "skipped", "reason": "Already recorded (race)"}

                # ── Paid through the paybill already? ───────────────────────
                # An STK push to a paybill also sends the paybill's C2B
                # confirmation, which may have credited the loan first
                # (integrations.services.stk_c2b_link). Never credit twice.
                from integrations.services import stk_c2b_link as link

                real_receipt = _callback_receipt(callback_data)
                if real_receipt and not link.claim_receipt(stk_tx, real_receipt):
                    # Same payment as another push that already credited it.
                    MpesaSTKTransaction.objects.filter(pk=stk_tx.pk).update(
                        status=MpesaSTKTransaction.TransactionStatus.COMPLETED, result_code=0,
                        result_description=f"Same payment as receipt {real_receipt} — credited already",
                    )
                    return {"status": "skipped", "reason": "Receipt already credited on another push"}

                stk_tx.mark_completed(callback_data)

                if not stk_tx.mpesa_receipt:
                    logger.error(
                        "[ProcessSTK] Completed callback missing MpesaReceiptNumber | stk_tx=%s",
                        stk_tx.pk,
                    )
                    return {
                        "status": "failed",
                        "reason": "M-Pesa callback missing MpesaReceiptNumber",
                    }

                if real_receipt:
                    if GeneralLedger.objects.filter(mpesa_receipt=real_receipt).exists():
                        logger.info("[ProcessSTK] STK tx %s: receipt %s already credited by the paybill "
                                    "confirmation — not crediting again", stk_tx.pk, real_receipt)
                        return {"status": "skipped", "reason": "Credited by paybill confirmation"}
                else:
                    paid = link.credited_c2b_for_stk(stk_tx)
                    if paid is not None:
                        link.adopt_receipt(stk_tx, paid.trans_id, c2b=paid)
                        logger.info("[ProcessSTK] STK tx %s: query-confirmed payment was already credited "
                                    "by paybill confirmation %s — not crediting again", stk_tx.pk, paid.trans_id)
                        return {"status": "skipped", "reason": "Credited by paybill confirmation"}

                loan   = stk_tx.loan_application
                member = stk_tx.member
                amount = stk_tx.amount

                logger.info(
                    "[ProcessSTK] Payment confirmed | stk_tx=%s | receipt=%s | "
                    "amount=KES %s | loan=%s",
                    stk_tx.pk, stk_tx.mpesa_receipt, amount, loan.application_ref,
                )

                # ── Step 1: Allocate to installment schedule ─────────────────
                overpayment = LoanScheduleService.allocate_payment(
                    loan=loan,
                    amount=amount,
                )
                logger.info(
                    "[ProcessSTK] Installments updated for loan %s", loan.application_ref
                )

                # ── Step 1b: Any overpayment goes to the member's other open
                # loans (spill-over, if on), then to savings — otherwise it's
                # recorded as cash received but never usable by the member.
                from loans.services.repayment_allocation import spill_over
                via_k2 = stk_tx.provider == "kopokopo"
                ledger_origin = "kopokopo_stk" if via_k2 else "mpesa_stk_callback"
                description = (
                    f"STK Push repayment [{stk_tx.repayment_type}] "
                    f"via {'Kopo Kopo' if via_k2 else 'USSD'} — receipt {stk_tx.mpesa_receipt}"
                )
                spilled, overpayment = spill_over(
                    loan, overpayment, description=description, ledger_origin=ledger_origin,
                    mpesa_receipt=stk_tx.mpesa_receipt, transaction_date=stk_tx.transaction_date,
                )
                LoanScheduleService.credit_overpayment(
                    loan=loan,
                    overpayment=overpayment,
                    description=f"Overpayment refund — loan {loan.application_ref}",
                    mpesa_receipt=f"{stk_tx.mpesa_receipt}-overpay",
                )

                # ── Step 2: Record ledger entry (also recalculates outstanding) ──
                # transaction_date=stk_tx.transaction_date — the actual M-Pesa
                # payment instant from the callback, not the default
                # timezone.now() (when this task happened to run). Falls back
                # to None (→ record_repayment() defaults to now()) only if
                # M-Pesa omitted/malformed the TransactionDate field.
                entry = GeneralLedgerService.record_repayment(
                    member=member,
                    loan=loan,
                    amount=amount - spilled,
                    mpesa_receipt=stk_tx.mpesa_receipt,
                    description=description,
                    ledger_origin=ledger_origin,
                    transaction_date=stk_tx.transaction_date,
                )
                logger.info(
                    "[ProcessSTK] Ledger entry recorded | entry=%s | "
                    "loan=%s | outstanding=KES %s | loan_status=%s",
                    entry.pk,
                    loan.application_ref,
                    loan.outstanding_balance,
                    loan.loan_status,
                )

            return {"status": "recorded", "entry_id": entry.pk}

    except ValueError as exc:
        # Duplicate receipt or invalid amount — do not retry
        logger.warning("[ProcessSTK] Non-retryable ValueError: %s", exc)
        return {"status": "skipped", "reason": str(exc)}

    except Exception as exc:
        logger.exception(
            "[ProcessSTK] Unexpected error (attempt %s/%s): %s",
            self.request.retries + 1, self.max_retries + 1, exc,
        )
        raise self.retry(exc=exc, countdown=15 * (2 ** self.request.retries))