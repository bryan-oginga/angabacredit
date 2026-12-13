# loans/services/early_repayment_service.py
import logging
from decimal import Decimal, ROUND_HALF_UP

from django.core.exceptions import ValidationError
from django.db import transaction

from loans.models.loan_application import LoanApplication
from loans.models.loan_audit_log import LoanAuditLog
from settings.utils import tenant_localdate
from settings.utils import tenant_currency_code as _cur

logger = logging.getLogger("loans.early_repayment_service")

_ELIGIBLE_STATUSES = {
    LoanApplication.LoanStatus.ACTIVE,
    LoanApplication.LoanStatus.DISBURSED,
}


class EarlyRepaymentService:
    """
    Applies an early-repayment discount to a loan's outstanding balance.

    Eligibility:
      - Loan must be Active or Disbursed.
      - Loan product must have early_repayment_discount_rate > 0.
      - Today must be at least `early_repayment_min_days` days before the due_date.
    """

    @staticmethod
    def apply_discount(
        loan: LoanApplication,
        performed_by: str | None = None,
    ) -> Decimal:
        """
        Calculate and apply an early repayment discount.

        Returns the discount amount applied (Decimal).
        Raises ValidationError if the loan is not eligible.
        """
        if loan.loan_status not in _ELIGIBLE_STATUSES:
            raise ValidationError(
                f"Early repayment discount requires an Active or Disbursed loan. "
                f"Loan {loan.application_ref} is '{loan.loan_status}'."
            )

        product = loan.loan_product
        discount_rate = Decimal(str(getattr(product, "early_repayment_discount_rate", 0) or 0))
        min_days      = int(getattr(product, "early_repayment_min_days", 0) or 0)

        if discount_rate <= Decimal("0.00"):
            raise ValidationError(
                f"Loan product '{product.name}' does not offer an early repayment discount."
            )

        today    = tenant_localdate()
        due_date = loan.due_date

        if due_date and min_days > 0:
            days_until_due = (due_date - today).days
            if days_until_due < min_days:
                raise ValidationError(
                    f"Early repayment discount requires repayment at least {min_days} days "
                    f"before the due date. Due date is {due_date} ({days_until_due} days away)."
                )

        with transaction.atomic():
            # Lock unpaid schedule rows before reading balances — mirrors the
            # rollover service's locking so a concurrent payment/penalty can't
            # change balance_remaining between our read and write.
            schedules = list(
                loan.repayment_schedule
                .select_for_update()
                .filter(is_paid=False)
                .order_by("due_date")
            )

            loan.recalculate_outstanding_balance()
            outstanding = loan.outstanding_balance

            if outstanding <= Decimal("0.00"):
                raise ValidationError(
                    f"Loan {loan.application_ref} has no outstanding balance."
                )

            discount = (outstanding * discount_rate / Decimal("100")).quantize(Decimal("0.01"))

            # Write the discount into the schedule rows themselves (reduce
            # amount_due, pro-rated across unpaid installments) rather than
            # only the cached loan.outstanding_balance. outstanding_balance is
            # NOT authoritative — recalculate_outstanding_balance() overwrites
            # it from the schedule on every payment and on the nightly
            # recalculation cron (LoanRecalculationService.run_daily()), so a
            # discount that only touched the cache was silently erased by the
            # very next one of those. See loan_application.py:BALANCE_REMAINING_EXPR.
            remaining_discount = discount
            for idx, schedule in enumerate(schedules):
                if remaining_discount <= Decimal("0.00"):
                    break
                is_last = idx == len(schedules) - 1
                if is_last:
                    row_discount = min(remaining_discount, schedule.balance_remaining)
                else:
                    share = (schedule.balance_remaining / outstanding) if outstanding else Decimal("0.00")
                    row_discount = (discount * share).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                    row_discount = min(row_discount, schedule.balance_remaining, remaining_discount)
                if row_discount <= Decimal("0.00"):
                    continue
                schedule.amount_due = (schedule.amount_due - row_discount).quantize(Decimal("0.01"))
                schedule.save(update_fields=["amount_due"])
                remaining_discount -= row_discount

            # Refresh the cache from the schedule rows we just wrote — this is
            # now durable because it's derived, not overridden.
            loan.recalculate_outstanding_balance()
            new_balance = loan.outstanding_balance

            LoanAuditLog.record(
                loan=loan,
                event_type=LoanAuditLog.EventType.EARLY_REPAYMENT_DISCOUNT,
                description=(
                    f"Early repayment discount of {discount_rate}% applied. "
                    f"Discount amount: {_cur()} {discount}. "
                    f"Outstanding reduced from {_cur()} {outstanding} to {_cur()} {new_balance}."
                ),
                amount=discount,
                performed_by=performed_by,
                metadata={
                    "discount_rate": str(discount_rate),
                    "outstanding_before": str(outstanding),
                    "outstanding_after": str(new_balance),
                    "days_until_due": (due_date - today).days if due_date else None,
                },
            )

            logger.info(
                "[EARLY REPAYMENT DISCOUNT] Loan %s | discount rate: %s%% | "
                "discount: KES %s | new outstanding: KES %s",
                loan.application_ref,
                discount_rate,
                discount,
                new_balance,
            )

        return discount
