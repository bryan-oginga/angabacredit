"""
ussd/tasks/record_loan_repayment.py

Celery task — processes a loan repayment in the correct tenant schema.

Supports:
  - full:    clears the entire outstanding balance, closes the loan
  - partial: applies a partial payment, recalculates outstanding balance
"""

import logging
from decimal import Decimal

from celery import shared_task
from django.db import transaction
from django_tenants.utils import schema_context

logger = logging.getLogger("ussd.tasks.record_loan_repayment")


@shared_task
def record_loanrepayment_task(
    member_id: int,
    loan_id: int,
    amount: str,
    repayment_type: str,
    schema_name: str = "public",
):
    """
    Safely records a loan repayment in the correct tenant schema.

    Args:
        member_id:      Member PK — used for select_for_update row lock.
        loan_id:        LoanApplication PK to repay against.
        amount:         Repayment amount as string (Decimal-safe).
        repayment_type: "full" or "partial".
        schema_name:    Tenant schema — passed from the USSD handler.
    """
    from members.models.member import Member
    from loans.models.loan_application import LoanApplication
    from loans.models.loan_repayment import LoanRepayment
    from ussd.utils.application_utils import update_member_loan_limit

    with schema_context(schema_name):
        with transaction.atomic():

            # ── Lock both rows to prevent concurrent repayment race ────
            member = (
                Member.objects
                .select_for_update()
                .get(id=member_id)
            )
            loan = (
                LoanApplication.objects
                .select_for_update()
                .get(id=loan_id, applicant=member)
            )

            # ── Guard: already fully repaid ────────────────────────────
            if loan.payment_complete:
                logger.warning(
                    "[RepayLoan] Loan %s already marked complete — skipping. "
                    "member=%s schema=%s",
                    loan_id, member_id, schema_name,
                )
                return None

            repayment_amount = Decimal(amount)

            # ── Guard: amount sanity (should never fire if handler is correct) ──
            if repayment_amount <= 0:
                raise ValueError(
                    f"[RepayLoan] Repayment amount must be > 0, got {repayment_amount}"
                )

            if repayment_amount > loan.outstanding_balance:
                logger.warning(
                    "[RepayLoan] Amount %s exceeds outstanding %s for loan %s — "
                    "clamping to outstanding balance.",
                    repayment_amount, loan.outstanding_balance, loan_id,
                )
                repayment_amount = loan.outstanding_balance

            # ── Record the repayment ───────────────────────────────────
            repayment = LoanRepayment.objects.create(
                loan=loan,
                member=member,
                amount=repayment_amount,
                repayment_type=repayment_type,
                repayment_method="ussd", 
            )

            # ── Update loan state ──────────────────────────────────────
            was_complete = loan.payment_complete
            if repayment_type == "full":
                # Full repayment: recalculate from schedule rows, then close
                loan.recalculate_outstanding_balance()
                loan.update_completion_status()
            else:
                # Partial: reduce outstanding balance, check if now complete
                loan.outstanding_balance -= repayment_amount
                loan.save(update_fields=["outstanding_balance"])
                loan.update_completion_status()

            newly_completed = loan.payment_complete and not was_complete

            # ── Restore member loan limit now that balance has changed ─
            update_member_loan_limit(member)
            member.refresh_from_db()

            logger.info(
                "[RepayLoan] %s repayment of KES %s applied — "
                "loan=%s member=%s new_outstanding=%s schema=%s",
                repayment_type.capitalize(),
                repayment_amount,
                loan_id,
                member_id,
                loan.outstanding_balance,
                schema_name,
            )

        if newly_completed:
            # Outside the atomic block — Celery worker must see committed rows.
            from loans.tasks.loan_completion_notification import send_loan_completion_notification_task
            send_loan_completion_notification_task.delay(
                tenant_schema=schema_name,
                loan_id=loan.pk,
            )

        return repayment.id