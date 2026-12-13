# loans/services/repayment_schedule_service.py
from datetime import date as _date
from decimal import Decimal
import logging

from django.db import transaction
from django.utils import timezone
from django_tenants.utils import schema_context

from loans.models.repayment_schedule import LoanRepaymentSchedule
from loans.models.loan_application import LoanApplication
from finance.models.c2b_transactions import MpesaC2BTransaction

logger = logging.getLogger("loans.repayment_schedule_service")


class LoanScheduleService:
    """
    Allocates repayments to loan installments in due-date order.
    Handles partial, full, late, and overpayments safely.

    Contract:
      - allocate_payment() updates installment rows ONLY (amount_paid, is_paid, paid_on)
      - It does NOT call recalculate_outstanding_balance() or update_completion_status()
      - Those are called by GeneralLedgerService.record_repayment() AFTER the ledger
        entry is committed, so the aggregate reflects the final state
    """

    @staticmethod
    @transaction.atomic
    def allocate_payment(
        loan: LoanApplication,
        amount: Decimal,
        payment_date: _date = None,
    ) -> Decimal:
        """
        Allocate `amount` across unpaid installments in due-date order.

        payment_date: recorded as paid_on on each settled installment row.
                      Defaults to today when not provided.  Pass the backdated
                      payment date for manual repayments.

        Returns the overpayment amount (> 0 if amount exceeds total outstanding).
        Caller is responsible for handling overpayments (e.g. crediting savings).

        Daily-interest loans: a payment that covers what's owed for the days so
        far first settles the loan on payment_date (settlement_service.auto_settle).
        """
        from loans.services.settlement_service import auto_settle
        if auto_settle(loan, amount, payment_date):
            loan.refresh_from_db()

        schedules = (
            LoanRepaymentSchedule.objects
            .select_for_update()
            .filter(loan=loan, is_paid=False)
            .order_by("due_date")
        )

        if not schedules.exists():
            logger.warning(
                "[Schedule] Loan %s has no unpaid installments — possible overpayment of KES %s",
                loan.application_ref, amount,
            )
            return amount  # entire amount is overpayment

        remaining = Decimal(str(amount))

        logger.info(
            "[Schedule] Allocating KES %s to loan %s",
            remaining, loan.application_ref,
        )

        for schedule in schedules:
            if remaining <= Decimal("0.00"):
                break
            consumed   = schedule.apply_payment(remaining, payment_date=payment_date)
            remaining -= consumed
            logger.info(
                "[Schedule] Installment %s | consumed=KES %s | remaining=KES %s",
                schedule.installment_number, consumed, remaining,
            )

        if remaining > Decimal("0.00"):
            logger.info(
                "[Schedule] Loan %s overpayment: KES %s",
                loan.application_ref, remaining,
            )

        return remaining  # caller decides what to do with overpayment

    @staticmethod
    def credit_overpayment(
        loan: LoanApplication,
        overpayment: Decimal,
        *,
        description: str,
        c2b_transaction=None,
        mpesa_receipt: str = None,
    ) -> None:
        """
        Credit an overpaid amount (the value returned by allocate_payment()) to
        the member's wallet. No-op if overpayment <= 0.

        Must be called by every automated repayment path (STK, C2B, manual) —
        otherwise the excess is recorded as cash received in the ledger but
        never applied anywhere the member can access it.

        Wallet-crediting failures are logged, not raised: the loan repayment
        itself already succeeded and must not be rolled back because the
        wallet side-effect failed.
        """
        if overpayment <= Decimal("0.00"):
            return

        try:
            from finance.services.wallet_service import WalletService
            from finance.models.member_wallet import MemberWalletAccount

            wallet_account = MemberWalletAccount.objects.filter(member=loan.applicant, account_type__isnull=True).first()

            if not wallet_account:
                logger.warning(
                    "[Schedule] No wallet account for member %s — "
                    "overpayment KES %s not credited",
                    loan.applicant, overpayment,
                )
                return

            WalletService.credit_wallet(
                account=wallet_account,
                amount=overpayment,
                description=description,
                c2b_transaction=c2b_transaction,
                mpesa_receipt=mpesa_receipt,
            )
            logger.info(
                "[Schedule] Overpayment KES %s credited to wallet for member %s",
                overpayment, loan.applicant,
            )
        except Exception:
            logger.exception(
                "[Schedule] Failed to credit overpayment for loan %s",
                loan.application_ref,
            )

    # ── Legacy method name — delegates to allocate_payment() ──────────────────
    # Kept so existing callers don't break while you migrate
    @staticmethod
    @transaction.atomic
    def update_loan_schedule(loan: LoanApplication, tx: MpesaC2BTransaction) -> None:
        """
        Legacy entry point. Prefer allocate_payment() for new code.

        Allocates tx.trans_amount to installments, handles overpayment to savings,
        and marks the transaction as completed.

        NOTE: Does NOT call recalculate_outstanding_balance() — that is the
        responsibility of GeneralLedgerService.record_repayment() which must be
        called after this method.
        """
        overpayment = LoanScheduleService.allocate_payment(
            loan=loan,
            amount=tx.trans_amount,
        )

        LoanScheduleService.credit_overpayment(
            loan=loan,
            overpayment=overpayment,
            description=f"Overpayment refund — loan {loan.application_ref}",
            c2b_transaction=tx,
            mpesa_receipt=f"{tx.trans_id}-overpay",  # distinct receipt suffix
        )

        # Mark transaction as fully processed
        tx.status       = "completed"
        tx.is_validated = True
        tx.save(update_fields=["status", "is_validated", "updated_at"])
