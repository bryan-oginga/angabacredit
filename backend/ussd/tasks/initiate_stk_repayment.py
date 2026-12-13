"""
ussd/tasks/initiate_stk_repayment.py

Celery task: triggered by repay_loan_handler immediately after the member's
USSD PIN is verified.

Responsibilities:
  1. Open the correct tenant schema
  2. Re-validate the loan is still active and amount is still valid
  3. Call MpesaSTKService.initiate_stk_push() — creates MpesaSTKTransaction row
     and sends the STK push to the member's phone
  4. Log outcome — actual payment recording happens later in
     process_stk_repayment_task (triggered by the M-Pesa callback)

Retry policy:
  - 3 automatic retries with exponential back-off on transient errors
  - If M-Pesa rejects the request (not a transient error), no retry
"""

from __future__ import annotations

import logging
from decimal import Decimal

from celery import shared_task
from django_tenants.utils import schema_context
from settings.utils import tenant_currency_code as _cur

logger = logging.getLogger("ussd.tasks.initiate_stk_repayment")


@shared_task(
    bind=True,
    name="ussd.tasks.initiate_stk_repayment",
    max_retries=3,
    default_retry_delay=10,
    acks_late=True,
)
def initiate_stk_repayment_task(
    self,
    *,
    member_id: int,
    loan_id: int,
    amount: str,             # Decimal serialised as str (Celery-safe)
    phone_number: str,
    repayment_type: str,     # "full" | "partial"
    schema_name: str,
) -> dict:
    """
    Initiate an STK Push for a loan repayment.

    All args are JSON-serialisable primitives (no model instances).

    Returns a dict describing the outcome:
        {"status": "initiated", "stk_tx_id": "<uuid>", "checkout_request_id": "..."}
        {"status": "failed",    "reason": "..."}
    """
    amount_decimal = Decimal(amount)

    logger.info(
        "[InitiateSTK] Starting | member=%s | loan=%s | amount=KES %s | "
        "type=%s | schema=%s",
        member_id, loan_id, amount_decimal, repayment_type, schema_name,
    )

    try:
        with schema_context(schema_name):
            from loans.models.loan_application import LoanApplication
            from integrations.services.mpesa_stk_service import MpesaSTKService

            # ── Re-validate loan before hitting M-Pesa ─────────────────────
            loan = (
                LoanApplication.objects
                .filter(pk=loan_id)
                .first()
            )

            if not loan:
                logger.error("[InitiateSTK] Loan %s not found — aborting", loan_id)
                return {"status": "failed", "reason": "Loan not found"}

            if loan.payment_complete:
                logger.warning(
                    "[InitiateSTK] Loan %s already fully repaid — aborting", loan_id
                )
                return {"status": "failed", "reason": "Loan already repaid"}

            if amount_decimal > loan.outstanding_balance:
                logger.warning(
                    "[InitiateSTK] Amount KES %s exceeds outstanding KES %s for loan %s",
                    amount_decimal, loan.outstanding_balance, loan_id,
                )
                return {
                    "status": "failed",
                    "reason": (
                        f"Amount {_cur()} {amount_decimal} exceeds outstanding "
                        f"{_cur()} {loan.outstanding_balance}"
                    ),
                }

            # ── Initiate STK push ──────────────────────────────────────────
            stk_tx = MpesaSTKService.initiate_stk_push(
                member_id=member_id,
                loan_id=loan_id,
                amount=amount_decimal,
                phone_number=phone_number,
                repayment_type=repayment_type,
                schema_name=schema_name,
            )

            if stk_tx.status == stk_tx.TransactionStatus.PROCESSING:
                logger.info(
                    "[InitiateSTK] STK push accepted | stk_tx=%s | checkout=%s",
                    stk_tx.pk, stk_tx.checkout_request_id,
                )
                return {
                    "status":              "initiated",
                    "stk_tx_id":           str(stk_tx.pk),
                    "checkout_request_id": stk_tx.checkout_request_id,
                }
            else:
                logger.error(
                    "[InitiateSTK] STK push rejected | stk_tx=%s | desc=%s",
                    stk_tx.pk, stk_tx.result_description,
                )
                return {
                    "status": "failed",
                    "reason": stk_tx.result_description or "M-Pesa rejected the request",
                }

    except ValueError as exc:
        # Config missing, bad amount, etc. — do not retry
        logger.error("[InitiateSTK] Non-retryable error: %s", exc)
        return {"status": "failed", "reason": str(exc)}

    except Exception as exc:
        logger.exception(
            "[InitiateSTK] Unexpected error (attempt %s/%s): %s",
            self.request.retries + 1, self.max_retries + 1, exc,
        )
        raise self.retry(exc=exc, countdown=10 * (2 ** self.request.retries))