# loans/services/approval_service.py
from datetime import timedelta, date as _date
from decimal import Decimal, ROUND_HALF_UP
import logging

from django.db import connection, transaction
from django.core.exceptions import ValidationError
from django.utils import timezone

from loans.models.loan_application import LoanApplication
from loans.models.loan_audit_log import LoanAuditLog
from loans.services import collateral_cap
from settings.utils import tenant_currency_code as _cur

logger = logging.getLogger("loans.approval_service")


def _approval_datetime(value):
    """When it was approved: now, or noon (tenant time) on an earlier day given as YYYY-MM-DD."""
    if not value:
        return timezone.now()
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from settings.utils import get_tenant_timezone_name, tenant_localdate
    try:
        day = value if isinstance(value, _date) else _date.fromisoformat(str(value))
    except ValueError:
        raise ValidationError("Use YYYY-MM-DD for the approval date.")
    today = tenant_localdate()
    if day > today:
        raise ValidationError("The approval date can't be in the future.")
    if day == today:
        return timezone.now()
    return datetime(day.year, day.month, day.day, 12, tzinfo=ZoneInfo(get_tenant_timezone_name()))


class LoanApprovalService:

    @staticmethod
    def validate_pending(loan: LoanApplication) -> None:
        """Raise ValidationError if the loan is not in PENDING status."""
        if loan.loan_status != LoanApplication.LoanStatus.PENDING:
            raise ValidationError(
                f"Cannot approve loan with status '{loan.loan_status}'. "
                f"Only PENDING loans can be approved."
            )

    @staticmethod
    def approve(loan: LoanApplication, approved_by=None, approval_date=None) -> LoanApplication:
        """
        Approve a loan and compute financials. Does NOT generate a repayment
        schedule or set due_date -- both are deferred until disbursement, when
        the actual disbursement_date is known.

        approved_by: the acting TenantUser, recorded on the loan so
        LoanDisbursementService.disburse() can enforce maker-checker (the
        same staff member must not be able to both approve and disburse).

        Order of operations (all inside one atomic block):
          1. Validate loan is PENDING
          2. Set approval_date
          3. Call _calculate_loan_details() to derive yield, fee, totals
          4. Save computed fields
        """
        with transaction.atomic():

            # 1. Guard
            LoanApprovalService.validate_pending(loan)
            collateral_cap.check(loan)

            # 2. Set approval_date
            loan.approval_date = _approval_datetime(approval_date)
            loan.approved_by = approved_by

            # 3. Calculate all derived money fields
            loan.loan_status = LoanApplication.LoanStatus.APPROVED
            loan._calculate_loan_details()

            # 4. Persist
            loan.save(update_fields=[
                "loan_status",
                "approval_date",
                "approved_by",
                "interest_rate",
                "loan_yield",
                "processing_fee",
                "legal_fee",
                "extra_fees",
                "total_repayment",
                "net_disbursement",
                "interest_withheld",
                "outstanding_balance",
            ])

            # Approved again after being returned for correction: say what changed.
            from loans.services import loan_correction
            changes = loan_correction.changes_since_return(loan)

            LoanAuditLog.record(
                loan=loan,
                event_type=LoanAuditLog.EventType.APPROVED,
                description=(
                    f"Loan approved. Principal: {_cur()} {loan.principal_amount} | "
                    f"Yield: {_cur()} {loan.loan_yield} | Processing fee: {_cur()} {loan.processing_fee} | "
                    f"Legal fee: {_cur()} {loan.legal_fee} | Total repayment: {_cur()} {loan.total_repayment} | "
                    f"Disbursement: {loan.loan_product.disbursement_type} ({_cur()} {loan.disbursement_amount})"
                    + (f" | Corrected: {loan_correction.describe(changes)}" if changes is not None else "")
                ),
                amount=loan.total_repayment,
            )

            # Tell the guarantors once the approval is committed (gated per
            # tenant by the loan_guarantor_notice notification setting). Re-approved
            # with nothing changed: they already know.
            if changes is None or changes:
                from loans.tasks.guarantor_notification import send_guarantor_notice_task
                schema, loan_id = connection.schema_name, loan.id
                transaction.on_commit(lambda: send_guarantor_notice_task.delay(schema, loan_id))

            logger.info(
                "[APPROVED] Loan %s approved for %s | "
                "total repayment: KES %s | type: %s",
                loan.application_ref,
                loan.applicant,
                loan.total_repayment,
                getattr(loan.loan_product, "loan_type", "installment"),
            )

        return loan

    @staticmethod
    def create_repayment_schedule(loan: LoanApplication, start_date: _date = None) -> None:
        """
        Generate installment rows for a disbursed loan.

        MUST be called at disbursement time with start_date=disbursement_date.date().
        Installment due dates are computed solely from the disbursement date, never
        from application_date or approval_date.

        Rows come from loans.services.loan_terms.loan_schedule (the terms engine):
          - original-rules bullet:      one row on calculate_due_date(), amount = total_repayment.
          - original-rules installment: every installment_frequency days, last row
                                        absorbs rounding remainder (and fees).
          - flexible-terms products:    the product's cycle, rate period and method.

        start_date: disbursement date to use as base. Falls back to
                    loan.disbursement_date.date() when not provided (e.g. rollover loans
                    that already have disbursement_date set before calling this).

        Callers must delete existing rows before calling when regenerating.
        """
        from loans.models.repayment_schedule import LoanRepaymentSchedule
        from loans.models.loan_product import LoanProduct

        _ALLOWED_STATUSES = (
            LoanApplication.LoanStatus.APPROVED,
            LoanApplication.LoanStatus.ACTIVE,
            LoanApplication.LoanStatus.DISBURSED,
        )
        if loan.loan_status not in _ALLOWED_STATUSES:
            raise ValidationError(
                "Repayment schedule can only be created for approved, active, or disbursed loans."
            )

        if loan.repayment_schedule.exists():
            logger.warning(
                "[SCHEDULE] Loan %s already has a repayment schedule. Skipping.",
                loan.application_ref,
            )
            return

        # Resolve base date: explicit start_date wins, then disbursement_date, then approval_date
        if start_date:
            base_date = start_date
        elif loan.disbursement_date:
            base_date = loan.disbursement_date.date()
        elif loan.approval_date:
            base_date = loan.approval_date.date()
        else:
            raise ValidationError(
                "Cannot create repayment schedule: no start_date, disbursement_date, or "
                "approval_date is available."
            )

        total = Decimal(str(loan.total_repayment)).quantize(
                    Decimal("0.01"), rounding=ROUND_HALF_UP
                )

        # One engine for every product: products on the original rules get
        # exactly the schedules they always did (bullet: one row on the due
        # date; installments every installment_frequency days, flat or reducing
        # per the org setting, last row absorbing rounding and any fees).
        from loans.services.loan_terms import loan_schedule
        rows = loan_schedule(loan, base_date, total=total)

        # Store each installment's principal/interest/fee split for the books —
        # only where double-entry accounting is on (elsewhere the columns stay
        # blank, exactly as before).
        from finance.services import accounting_service
        store_split = accounting_service.is_enabled() and all(
            r.principal >= 0 and r.interest >= 0 and r.fee >= 0 for r in rows
        )
        schedules = [
            LoanRepaymentSchedule(
                loan=loan,
                installment_number=r.number,
                due_date=r.due_date,
                amount_due=r.amount,
                row_type=getattr(r, "row_type", LoanRepaymentSchedule.RowType.INSTALLMENT),
                description="Fee" if getattr(r, "row_type", "") == "fee" else "",
                **({"principal_due": r.principal, "interest_due": r.interest, "fee_due": r.fee} if store_split else {}),
            )
            for r in rows
        ]
        LoanRepaymentSchedule.objects.bulk_create(schedules)

        logger.info(
            "[SCHEDULE CREATED] %s installments for Loan %s | "
            "total: KES %s | first installment: KES %s",
            len(schedules),
            loan.application_ref,
            total,
            schedules[0].amount_due if schedules else None,
        )
