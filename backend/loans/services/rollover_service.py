# loans/services/rollover_service.py
import logging
from datetime import timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from loans.models.loan_application import LoanApplication
from loans.models.loan_audit_log import LoanAuditLog
from loans.models.loan_rollover import LoanRollover
from settings.utils import tenant_localdate
from settings.utils import tenant_currency_code as _cur

logger = logging.getLogger("loans.rollover_service")

_ROLLOVER_ELIGIBLE_STATUSES = {
    LoanApplication.LoanStatus.ACTIVE,
    LoanApplication.LoanStatus.DISBURSED,  # kept for backward compat with older records
}


class LoanRolloverService:

    @staticmethod
    @transaction.atomic
    def rollover(
        original_loan: LoanApplication,
        performed_by: str | None = None,
        notes: str = "",
        override_interest_rate=None,
        override_legal_fee=None,
        override_duration_days: int | None = None,
        check_eligibility: bool = True,
        check_charge_stop: bool = True,
    ) -> LoanApplication:
        """
        Roll over outstanding balance of original_loan into a new ACTIVE loan.

        Args:
            original_loan:          The loan being rolled over.
            performed_by:           Username / identifier of the staff member.
            notes:                  Free-text reason for the rollover.
            override_interest_rate: Custom rate (%). Falls back to product rate.
            override_legal_fee:     Custom legal fee amount (flat, not percentage). Falls back to product calc.
            override_duration_days: Custom loan period in days. Falls back to product
                                    schedule (last installment date).
        """
        from loans.services.approval_service import LoanApprovalService

        if original_loan.loan_status not in _ROLLOVER_ELIGIBLE_STATUSES:
            raise ValidationError(
                f"Only Active loans can be rolled over. "
                f"Loan {original_loan.application_ref} is currently '{original_loan.loan_status}'."
            )

        member = original_loan.applicant
        # The product's at-maturity rollover is the lender's standing decision
        # for every loan on it, so it skips the per-client flag.
        if check_eligibility:
            from settings.models.financial_settings import FinancialSettings
            financial = FinancialSettings.objects.first()
            if financial is not None and not financial.rollover_enabled:
                raise ValidationError("Loan rollover is turned off for this organization (Settings → Financial).")
        if check_eligibility and not member.rollover_eligible:
            raise ValidationError("This member is not eligible for rollover.")
        # Past the product's "stop charges after N days late": the loan stays at what it owes.
        from loans.services import charge_stop
        if check_charge_stop and charge_stop.stopped(original_loan):
            raise ValidationError(
                f"Loan {original_loan.application_ref} can't be rolled over: {charge_stop.reason(original_loan)}."
            )

        # Step 1 — lock all unpaid schedule rows before reading balances.
        # This blocks the daily penalty task from committing a penalty between
        # recalculate_outstanding_balance() and the CLOSED save below. Without this
        # lock, a concurrent penalty transaction could apply a penalty AFTER we
        # capture outstanding_balance but BEFORE we close the loan, causing the new
        # loan's principal to be understated by the penalty amount.
        # We lock only the schedule rows (not the loan row) to avoid a deadlock with
        # the penalty service, which also locks schedule rows via select_for_update.
        list(
            original_loan.repayment_schedule
            .select_for_update()
            .filter(is_paid=False)
        )

        # Step 2 — refresh outstanding balance from schedule rows (includes penalty_amount)
        original_loan.recalculate_outstanding_balance()
        outstanding_balance = original_loan.outstanding_balance

        if outstanding_balance <= Decimal("0.00"):
            raise ValidationError(
                f"Loan {original_loan.application_ref} has no outstanding balance — "
                "nothing to roll over."
            )

        loan_product = original_loan.loan_product

        # Step 3 — close original loan and mark all unpaid installments as waived.
        # is_overdue is cleared explicitly — a CLOSED loan must not remain flagged
        # as overdue, and the mark_overdue task only sets True, never clears.
        # outstanding_balance is zeroed immediately so the closed loan shows 0.
        original_loan.loan_status        = LoanApplication.LoanStatus.CLOSED
        original_loan.payment_complete   = True
        original_loan.is_overdue         = False
        original_loan.outstanding_balance = Decimal("0.00")
        original_loan.save(update_fields=["loan_status", "payment_complete", "is_overdue", "outstanding_balance"])

        from loans.services.topup_service import refinanced_rows, retire_rows
        future_rows = refinanced_rows(original_loan, tenant_localdate())
        original_loan.repayment_schedule.filter(is_paid=False).update(
            is_paid=True,
            paid_on=tenant_localdate(),
        )

        # Step 4 — build the new loan (ACTIVE immediately — no approval/disburse flow)
        effective_rate = (
            Decimal(str(override_interest_rate))
            if override_interest_rate is not None
            else loan_product.interest_rate
        )

        new_loan = LoanApplication(
            applicant=original_loan.applicant,
            loan_product=loan_product,
            principal_amount=outstanding_balance,
            interest_rate=effective_rate,
            loan_status=LoanApplication.LoanStatus.ACTIVE,
            approval_date=timezone.now(),
            disbursement_date=timezone.now(),
            rolled_over_from=original_loan,
            # Same officer and branch: the restructured debt stays in their book (and their targets).
            assigned_officer=original_loan.assigned_officer,
            branch=original_loan.branch,
        )
        # The product's rollover charge (e.g. 27% of the balance) replaces its interest and fees:
        # the new loan owes the balance plus that charge and nothing else. A staff-given rate wins.
        charge_pct = loan_product.rollover_charge_percent if override_interest_rate is None else None
        if charge_pct is not None:
            from members.services.registration_fee import SOURCE as REGISTRATION
            from loans.services.product_charges import SOURCE as PRODUCT
            new_loan.processing_fee = Decimal("0.00")
            new_loan.extra_fees = (
                [{"name": c["name"], "source": PRODUCT, "override": True, "value": "0"}
                 for c in (loan_product.charges or []) if c.get("name")]
                + [{"source": REGISTRATION, "skip": True}]
            )
            new_loan.interest_rate = Decimal(charge_pct).quantize(Decimal("0.01"))
        # skip_conflict_check bypasses "member has active loan" clean() guard and
        # the loan-limit check — original is already CLOSED in this transaction
        # and this is restructured debt, not a new advance.
        new_loan.save(skip_conflict_check=True)

        # Step 5 — calculate fees and totals using the model's own method …
        new_loan._calculate_loan_details()
        if charge_pct is not None:
            LoanRolloverService._price_rollover_charge(new_loan, outstanding_balance, Decimal(charge_pct))
            effective_rate = new_loan.interest_rate

        # … then apply the legal-fee override AFTER the calculation so it wins
        if override_legal_fee is not None:
            new_loan.legal_fee = Decimal(str(override_legal_fee)).quantize(Decimal("0.01"))
        elif loan_product.withholds("legal_fee"):
            # _calculate_loan_details() computed legal_fee assuming it is
            # withheld from the disbursement. A rollover has no real disbursement to
            # withhold it from, and — unlike processing_fee just below — it is NOT
            # added back into total_repayment/outstanding_balance either. Left
            # uncorrected, legal_fee sits on the loan unused for the balance yet
            # still gets summed into reports (loan_reports.py profit = loan_yield
            # + legal_fee + processing_fee), overstating margin by an amount the
            # member was never actually charged. Zero it so balance and reporting
            # agree — mirrors FULL, which already folds legal_fee into
            # total_repayment/outstanding_balance and so keeps it non-zero.
            new_loan.legal_fee = Decimal("0.00")

        # A rollover has no real disbursement to withhold the processing fee
        # from, so it must be charged explicitly as part of the new balance —
        # UNLESS the product doesn't withhold it, in which case
        # _calculate_loan_details() above already folded processing_fee into
        # total_repayment/outstanding_balance (see loan_application.py). Adding
        # it again here would double-charge the member.
        proc_fee = new_loan.processing_fee if new_loan.processing_fee is not None else Decimal("0.00")
        if loan_product.withholds("processing_fee"):
            new_loan.total_repayment    += proc_fee
            new_loan.outstanding_balance += proc_fee

        # Same for interest on a deduct-interest-upfront product: nothing was
        # paid out to take it from, so the new loan's schedule charges it.
        if new_loan.interest_withheld:
            new_loan.total_repayment    += new_loan.interest_withheld
            new_loan.outstanding_balance += new_loan.interest_withheld
            new_loan.interest_withheld   = Decimal("0.00")

        new_loan.save(update_fields=[
            "interest_withheld",
            "loan_yield",
            "processing_fee",
            "legal_fee",
            "total_repayment",
            "outstanding_balance",
        ])

        # Step 6 — generate repayment schedule
        LoanApprovalService.create_repayment_schedule(new_loan)

        # due_date = disbursement_date + effective duration (custom override or product default)
        # tenant's local day, not disbursement_date.date() (UTC day) — see settings.utils.tenant_localdate.
        # An explicit override is always a fixed day-count; only the product default
        # goes through calculate_due_date() (which may apply calendar-month math).
        base_date = tenant_localdate(new_loan.disbursement_date)
        if override_duration_days is not None:
            new_loan.due_date = base_date + timedelta(days=override_duration_days)
        else:
            new_loan.due_date = new_loan.loan_product.calculate_due_date(base_date)
        new_loan.save(update_fields=["due_date"])

        # Step 7 — create the LoanRollover audit record
        LoanRollover.objects.create(
            original_loan=original_loan,
            new_loan=new_loan,
            rolled_over_balance=outstanding_balance,
            notes=notes,
            created_by=performed_by,
        )

        # Double-entry books — no-op unless this tenant has accounting enabled.
        from finance.services import accounting_service
        accounting_service.hook_rollover(original_loan, new_loan)
        # Instalments not yet due moved to the new loan — not "due and unpaid" in later reports.
        retire_rows(future_rows)

        # The lender's "Restructured"-style sub-status on the closed loan, if they have one.
        from loans.services.sub_status import auto_apply
        auto_apply(original_loan, "rollover", performed_by=performed_by)

        # Step 8 — write audit logs on both loans
        override_notes = []
        if override_interest_rate is not None:
            override_notes.append(f"custom rate {effective_rate}%")
        if override_legal_fee is not None:
            override_notes.append(f"custom legal fee {new_loan.legal_fee}")
        if override_duration_days is not None:
            override_notes.append(f"custom duration {override_duration_days} days")
        override_str = f" [{', '.join(override_notes)}]" if override_notes else ""

        LoanAuditLog.record(
            loan=original_loan,
            event_type=LoanAuditLog.EventType.ROLLED_OVER,
            description=(
                f"Loan rolled over. Outstanding balance {_cur()} {outstanding_balance} "
                f"transferred to {new_loan.application_ref}.{override_str}"
                + (f" Notes: {notes}" if notes else "")
            ),
            amount=outstanding_balance,
            performed_by=performed_by,
            metadata={
                "new_loan_ref": new_loan.application_ref,
                "notes": notes,
                "override_interest_rate": str(override_interest_rate) if override_interest_rate else None,
                "override_legal_fee": str(override_legal_fee) if override_legal_fee else None,
                "override_duration_days": override_duration_days,
            },
        )

        LoanAuditLog.record(
            loan=new_loan,
            event_type=LoanAuditLog.EventType.ROLLED_OVER,
            description=(
                f"Created from rollover of {original_loan.application_ref}. "
                f"Principal: {_cur()} {outstanding_balance}, "
                f"Rate: {new_loan.interest_rate}%, "
                f"Due: {new_loan.due_date}.{override_str}"
                + (f" Notes: {notes}" if notes else "")
            ),
            amount=outstanding_balance,
            performed_by=performed_by,
            metadata={
                "original_loan_ref": original_loan.application_ref,
                "notes": notes,
                "override_interest_rate": str(override_interest_rate) if override_interest_rate else None,
                "override_legal_fee": str(override_legal_fee) if override_legal_fee else None,
                "override_duration_days": override_duration_days,
            },
        )

        logger.info(
            "[ROLLOVER] %s → %s | outstanding: KES %s | rate: %s%% | legal_fee: KES %s | due: %s",
            original_loan.application_ref,
            new_loan.application_ref,
            outstanding_balance,
            new_loan.interest_rate,
            new_loan.legal_fee,
            new_loan.due_date,
        )

        # Step 9 — notify member (failure must NOT break the rollover)
        try:
            LoanRolloverService._notify_member(
                original_loan=original_loan,
                new_loan=new_loan,
                outstanding_balance=outstanding_balance,
            )
        except Exception:
            logger.exception(
                "[ROLLOVER] Notification failed for rollover %s → %s — rollover still committed.",
                original_loan.application_ref,
                new_loan.application_ref,
            )

        return new_loan

    @staticmethod
    def _price_rollover_charge(new_loan, balance, pct):
        """
        The product's rollover charge: interest = pct% of the balance rolled over, for the whole new
        loan, and no fees. On a product whose rate is per month/week/day the rate is scaled so the
        loan's total interest still comes to that charge.
        """
        target = (Decimal(balance) * pct / 100).quantize(Decimal("0.01"))
        got = Decimal(new_loan.loan_yield or 0)
        if got > 0 and got != target:
            new_loan.interest_rate = (Decimal(new_loan.interest_rate) * target / got).quantize(Decimal("0.01"))
            new_loan._calculate_loan_details()
        # A legal fee added to the repayment (not withheld) would sit on top of the charge.
        legal = Decimal(new_loan.legal_fee or 0)
        if legal > 0 and not new_loan.loan_product.withholds("legal_fee"):
            new_loan.total_repayment -= legal
            new_loan.outstanding_balance -= legal
        new_loan.legal_fee = Decimal("0.00")
        new_loan.save(update_fields=["interest_rate", "extra_fees"])

    @staticmethod
    def _notify_member(original_loan, new_loan, outstanding_balance):
        from notifications.services.dispatcher import NotificationDispatcher

        member     = original_loan.applicant
        tenant_user = getattr(member, "tenant_user", None)
        if not tenant_user:
            return

        email = getattr(tenant_user, "email", None)
        phone = getattr(tenant_user, "phone_number", None)
        if not email and not phone:
            return

        recipient = {
            "email": email,
            "phone_number": phone,
            "name": getattr(tenant_user, "first_name", None) or "Client",
        }
        context = {
            "member_name":            recipient["name"],
            "old_loan_ref":           original_loan.application_ref,
            "new_loan_ref":           new_loan.application_ref,
            "new_principal":          str(outstanding_balance),
            "new_interest_rate":      str(new_loan.interest_rate),
            "new_due_date":           new_loan.due_date.strftime("%B %d, %Y") if new_loan.due_date else "N/A",
            "new_outstanding_balance": str(new_loan.outstanding_balance),
        }

        NotificationDispatcher().trigger(
            event="loan_rollover_created",
            recipient=recipient,
            context=context,
        )
