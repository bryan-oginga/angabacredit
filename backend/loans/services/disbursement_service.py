# loans/services/disbursement_service.py
import logging
from datetime import date as _date, datetime as _datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.db import transaction, models
from django.core.exceptions import ValidationError
from django.utils import timezone
from django.db import connection

from loans.models.loan_application import LoanApplication
from settings.utils import tenant_localdate, get_tenant_timezone_name
from settings.utils import tenant_currency_code as _cur

logger = logging.getLogger("loans.disbursement_service")


def _parse_date(value) -> _date:
    """Coerce a date string, date, or datetime to a date object."""
    if value is None:
        # tenant's local calendar day — timezone.now().date() would give the
        # UTC day, which lands a day early for disbursements made in the
        # tenant's early-morning hours and skews due_date/schedule to match.
        return tenant_localdate()
    if isinstance(value, _datetime):
        return value.date()
    if isinstance(value, _date):
        return value
    # assume ISO string "YYYY-MM-DD"
    return _datetime.strptime(str(value), "%Y-%m-%d").date()


PAYMENT_METHODS = ("mpesa", "airtel", "bank", "cash")


def manual_description(loan, method="", account="") -> str:
    """
    Ledger description of a payout recorded by hand. "Manual disbursement via MPESA" is read back
    by accounting_service.manual_method (which account the money left) and the loan statement.
    """
    method = (method or "").strip().lower()
    text = f"Manual disbursement via {method.upper()}" if method in PAYMENT_METHODS else "Manual loan disbursement"
    text += f": {loan.application_ref}"
    if account:
        text += f" from account {account}"
    if loan.payee_type == "third_party":
        text += f" — paid to {loan.payee_label()}"
    return text


class LoanDisbursementService:
    """Service for securely disbursing approved loans."""

    @staticmethod
    def validate_approved(loan: LoanApplication) -> None:
        """Ensure the loan is approved and not already disbursed."""
        if loan.loan_status != LoanApplication.LoanStatus.APPROVED:
            raise ValidationError(
                f"Cannot disburse loan with status: {loan.loan_status}"
            )
        if loan.disbursement_reference:
            raise ValidationError(
                f"Loan {loan.application_ref} already queued/disbursed."
            )

    @staticmethod
    def get_current_schema() -> str:
        """Get the current schema name for multi-tenancy or debugging."""
        return getattr(connection, "schema_name", "default")

    @staticmethod
    def _has_second_eligible_approver(exclude_user_id) -> bool:
        """
        True if at least one OTHER active, non-member staff account exists
        besides `exclude_user_id` — i.e. the maker-checker split below is
        actually achievable by this tenant.

        Solo-operator tenants (exactly one staff account doing everything)
        are common on this platform — for them the rule is unsatisfiable by
        construction, not a policy this tenant is failing to follow. Without
        this check the maker-checker fix bricks disbursement entirely for
        those tenants (confirmed live on the "sycamore" tenant, whose only
        staff account is the business_admin trying to disburse their own
        approval — see conversation).
        """
        from tenant_accounts.models.tenant_user import TenantUser

        return (
            TenantUser.objects
            .exclude(role="member")
            .exclude(pk=exclude_user_id)
            .filter(is_active=True)
            .exists()
        )

    @staticmethod
    def _check_daily_cap(loan: LoanApplication) -> None:
        """
        Enforce the tenant's configured daily aggregate disbursement cap, if any.

        Locks the tenant's GovernanceSettings singleton row for the duration of
        the caller's transaction — this serializes concurrent disburse() calls
        within the same tenant schema so two simultaneous requests can't both
        pass the check before either commits.

        No-op (by design) when no cap is configured, so existing tenants are
        never silently blocked by this fix — the cap is opt-in.
        """
        from settings.models.governance_settings import GovernanceSettings

        governance = GovernanceSettings.objects.select_for_update().first()
        cap = getattr(governance, "daily_disbursement_cap", None)
        if not cap:
            return

        today = tenant_localdate()
        in_flight_or_disbursed_today = (
            LoanApplication.objects
            .filter(
                models.Q(loan_status=LoanApplication.LoanStatus.DISBURSING)
                | models.Q(
                    loan_status__in=[
                        LoanApplication.LoanStatus.ACTIVE,
                        LoanApplication.LoanStatus.DISBURSED,
                    ],
                    disbursement_date__date=today,
                )
            )
            .exclude(pk=loan.pk)
            .select_related("loan_product")
        )
        already_committed = sum(
            (l.disbursement_amount for l in in_flight_or_disbursed_today),
            Decimal("0.00"),
        )
        projected_total = already_committed + loan.disbursement_amount

        if projected_total > cap:
            raise ValidationError(
                f"Disbursing loan {loan.application_ref} ({_cur()} {loan.disbursement_amount}) "
                f"would push today's total disbursed to {_cur()} {projected_total}, exceeding "
                f"the configured daily disbursement cap of {_cur()} {cap} "
                f"(already committed today: {_cur()} {already_committed})."
            )

    @staticmethod
    def _check_available_funds(loan: LoanApplication) -> None:
        """
        Settings → Loan Rules → "Only lend available funds": refuse a payout
        larger than the cash, bank and M-Pesa balances in the books, less
        payouts still in flight (loans.services.available_funds).

        Runs after _check_daily_cap, inside the same transaction and under the
        GovernanceSettings row lock it takes, so two simultaneous disbursements
        can't both pass against the same money. No-op unless switched on, and
        skipped if Accounting is off (there are no balances to check).
        """
        from settings.models.governance_settings import GovernanceSettings
        from finance.services.accounting_service import is_enabled as accounting_on
        from loans.services.available_funds import available_funds

        governance = GovernanceSettings.objects.first()
        if not getattr(governance, "limit_disbursement_to_funds", False) or not accounting_on():
            return
        funds = available_funds(exclude_pk=loan.pk)
        amount = loan.disbursement_amount or Decimal("0.00")
        if amount > funds["available"]:
            pending = (f", after {_cur()} {funds['in_flight']:,.2f} already being paid out"
                       if funds["in_flight"] else "")
            raise ValidationError(
                f"Not enough funds to disburse {loan.application_ref}: it needs {_cur()} {amount:,.2f} but "
                f"only {_cur()} {max(funds['available'], Decimal('0')):,.2f} is available{pending}. "
                "Record capital under Accounting → Cash & Bank Accounts, or wait for repayments."
            )

    @staticmethod
    def disburse(
        loan: LoanApplication,
        enqueue: bool = True,
        disbursement_date=None,
        disbursed_by=None,
        payment_reference: str = "",
        bank_connection_id=None,
        bank_destination=None,
        via_kopokopo: bool = False,
        kopokopo_destination=None,
        allow_unpaid_fee: bool = False,
        payment_method: str = "",
        payment_account: str = "",
    ) -> LoanApplication:
        """
        Disburse an approved loan.

        Args:
            loan:              Loan object to disburse.
            enqueue:           True to queue via Celery (B2C); False for manual.
            disbursement_date: ISO date string or date object.  Manual path only —
                               ignored when enqueue=True.  Allows backdating: when
                               provided the repayment schedule is regenerated from
                               this date instead of the approval date.
            disbursed_by:      The acting TenantUser. Enforced maker-checker: must
                               not be the same TenantUser recorded as loan.approved_by —
                               a single staff member cannot both approve and disburse.
                               business_admin is exempt (see maker-checker block below) —
                               the owner/highest-privilege role is trusted to act solo.
            bank_connection_id: enqueue path only — send through this bank integration
                               (banking.BankConnection) instead of M-Pesa B2C.
            bank_destination:  {"channel": "mobile"|"bank", phone | bank_code + account_number, name}.
                               Bank-account payouts may go to a third-party payee (school, supplier).
            via_kopokopo:      enqueue path only — send through Kopo Kopo (Integrations →
                               Kopo Kopo) instead of Daraja B2C. A third-party loan goes to
                               the payee's paybill (+ account) or till.
            payment_method:    manual only — "mpesa", "bank" or "cash": how the money went out.
            payment_account:   manual only — the account or paybill it was sent from.
            kopokopo_destination: {"phone": …} to override the borrower's number.
        """
        current_schema = LoanDisbursementService.get_current_schema()
        logger.info(
            "Starting disbursement process for loan %s in schema %s",
            loan.application_ref, current_schema,
        )

        manually_disbursed = False
        maker_checker_bypassed = False

        with transaction.atomic():
            # Re-fetch under a row lock before validating — the caller's
            # `loan` object was read outside any lock, so without this a
            # second concurrent/retried disburse request for the same loan
            # could pass validate_approved() before the first one's status
            # update commits, queuing two real B2C payouts for one loan.
            loan = LoanApplication.objects.select_for_update().get(pk=loan.pk)
            LoanDisbursementService.validate_approved(loan)
            # Products whose processing fee is paid before disbursement.
            from loans.services import upfront_fee
            upfront_fee.check_before_disbursement(loan, allow_unpaid=allow_unpaid_fee)
            # A top-up must leave something to pay out after clearing the old loan.
            from loans.services import topup_service
            topup_service.check_before_disbursement(loan)

            # Maker-checker: block the same staff member from both approving
            # and disbursing this loan. Enforced here (not just left to org
            # policy) since this is the outbound-money path. Skipped for
            # solo-operator tenants where no second staff account exists to
            # satisfy it — see _has_second_eligible_approver. Also skipped
            # for business_admin: the tenant's owner/highest-privilege role,
            # exempted by product decision so an admin can approve+disburse
            # solo on every tenant regardless of staff headcount. Other
            # roles (branch_manager, etc.) are still bound by the split.
            if (
                disbursed_by is not None
                and disbursed_by.role != "business_admin"
                and loan.approved_by_id is not None
                and loan.approved_by_id == disbursed_by.id
            ):
                if LoanDisbursementService._has_second_eligible_approver(disbursed_by.id):
                    raise ValidationError(
                        "The same staff member who approved this loan cannot also "
                        "disburse it. A different authorized user must disburse."
                    )
                logger.warning(
                    "Maker-checker bypassed for loan %s: staff user %s both "
                    "approved and is disbursing, but no other active staff "
                    "account exists on this tenant to satisfy the split.",
                    loan.application_ref, disbursed_by.id,
                )
                maker_checker_bypassed = True

            LoanDisbursementService._check_daily_cap(loan)
            LoanDisbursementService._check_available_funds(loan)

            if enqueue and bank_connection_id:
                # Through a bank's API. clean_destination() refuses M-Pesa for
                # a third-party loan; a bank transfer to the payee is allowed.
                from banking.services.payouts import clean_destination, payout_connection, queue_payout

                conn = payout_connection(bank_connection_id)
                destination = clean_destination(loan, conn, bank_destination)
                loan.loan_status = LoanApplication.LoanStatus.DISBURSING
                loan.save(update_fields=["loan_status"])
                payout = queue_payout(loan, conn, destination, requested_by=disbursed_by)
                loan.disbursement_reference = payout.reference
                loan.save(update_fields=["disbursement_reference"])
                logger.info("Loan %s queued for bank payout %s via %s", loan.application_ref,
                            payout.reference, conn.display_name)
                if maker_checker_bypassed:
                    from loans.models.loan_audit_log import LoanAuditLog
                    LoanAuditLog.record(
                        loan=loan, event_type=LoanAuditLog.EventType.STATUS_CHANGED,
                        description=("Maker-checker exemption: same staff member approved and is disbursing "
                                     "— no other active staff account exists on this tenant."),
                    )
                return loan

            if enqueue and via_kopokopo:
                from integrations.models.kopokopo_config import TenantKopoKopoConfig
                from integrations.services.kopokopo_payments import payout_destination, queue_payout

                k2 = TenantKopoKopoConfig.active()
                if k2 is None or not k2.payouts_enabled:
                    raise ValidationError("Kopo Kopo payouts aren't switched on under Integrations → Kopo Kopo.")
                fields = payout_destination(loan, kopokopo_destination)
                loan.loan_status = LoanApplication.LoanStatus.DISBURSING
                loan.save(update_fields=["loan_status"])
                txn = queue_payout(loan, fields, requested_by=disbursed_by)
                loan.disbursement_reference = txn.originator_conversation_id[:50]
                loan.save(update_fields=["disbursement_reference"])
                logger.info("Loan %s queued for Kopo Kopo payout %s", loan.application_ref, txn.pk)
                if maker_checker_bypassed:
                    from loans.models.loan_audit_log import LoanAuditLog
                    LoanAuditLog.record(
                        loan=loan, event_type=LoanAuditLog.EventType.STATUS_CHANGED,
                        description=("Maker-checker exemption: same staff member approved and is disbursing "
                                     "— no other active staff account exists on this tenant."),
                    )
                return loan

            if enqueue and loan.payee_type == "third_party":
                raise ValidationError(
                    f"This loan is paid to {loan.payee_name or 'a third party'}, not the borrower. "
                    "Pay them, then record a manual disbursement with the payment reference, "
                    "send it to their bank account through a bank integration, "
                    "or to their paybill or till through Kopo Kopo."
                )

            if enqueue:
                # Auto-disburse via Celery — disbursement_date is always now().
                loan.loan_status = LoanApplication.LoanStatus.DISBURSING
                loan.save(update_fields=["loan_status"])
                logger.info("Loan %s marked as DISBURSING", loan.application_ref)

                from loans.tasks.disburse_loan import loan_disbursement_task
                from loans.services import disbursement_otp

                # Refuses unless a staff member just confirmed this payout with a code.
                disbursement_otp.consume_authorization(loan)
                disbursement_otp.issue_ticket(loan)

                try:
                    task = loan_disbursement_task.apply_async(
                        kwargs={"loan_id": loan.id, "tenant_schema": current_schema},
                        queue="critical",
                    )
                    loan.disbursement_reference = task.id
                    loan.save(update_fields=["disbursement_reference"])
                    logger.info("Queued disbursement task %s for loan %s", task.id, loan.application_ref)
                except Exception as e:
                    loan.loan_status = LoanApplication.LoanStatus.APPROVED
                    loan.disbursement_reference = None
                    loan.save(update_fields=["loan_status", "disbursement_reference"])
                    logger.error("Failed to queue disbursement task: %s", e)
                    raise

            else:
                # Manual disbursement — funds assumed to have left via cash/bank.
                from finance.services.general_ledger_service import GeneralLedgerService
                from loans.models.loan_audit_log import LoanAuditLog
                from loans.services.approval_service import LoanApprovalService

                # Resolve the effective disbursement date/datetime.
                # make_aware() is given the tenant's OWN timezone explicitly —
                # relying on the implicit default (django.utils.timezone.get_current_timezone())
                # is fragile: it's whatever timezone happens to be Django-active on this
                # thread (deactivated to the global default for public/webhook requests,
                # per-request-activated for normal tenant API calls), which only matches
                # the tenant's real timezone by coincidence. Pinning it here means a
                # midnight-local disbursement always stores the correct calendar day
                # regardless of what triggered this call.
                disburse_date = _parse_date(disbursement_date)
                if disburse_date > tenant_localdate():
                    raise ValidationError("The disbursement date can't be in the future.")
                disburse_dt   = timezone.make_aware(
                    _datetime(disburse_date.year, disburse_date.month, disburse_date.day),
                    timezone=ZoneInfo(get_tenant_timezone_name()),
                )

                loan.loan_status          = LoanApplication.LoanStatus.ACTIVE
                loan.disbursement_date    = disburse_dt
                loan.disbursement_reference = (payment_reference or "").strip()[:50] or f"manual-{disburse_dt.timestamp()}"
                loan.save(update_fields=["loan_status", "disbursement_date", "disbursement_reference"])
                logger.info(
                    "Loan %s manually disbursed | date=%s",
                    loan.application_ref, disburse_date,
                )

                # Regenerate the repayment schedule from the effective disburse date.
                loan.repayment_schedule.all().delete()
                LoanApprovalService.create_repayment_schedule(loan, start_date=disburse_date)

                # due_date = LoanProduct.calculate_due_date (the authoritative rule —
                # fixed day-count, or calendar-month for bullet loans on that policy)
                loan.due_date = loan.calculate_due_date(disburse_date)
                loan.save(update_fields=["due_date"])

                disbursement_amount = loan.disbursement_amount

                GeneralLedgerService.record_disbursement(
                    member=loan.applicant,
                    loan=loan,
                    amount=disbursement_amount,
                    mpesa_receipt=None,
                    description=manual_description(loan, payment_method, payment_account),
                    ledger_origin="manual",
                    transaction_date=disburse_dt,
                    reference=(payment_reference or "").strip()[:50] or None,
                )

                bypass_note = (
                    " | Maker-checker exemption: same staff member approved and "
                    "disbursed — no other active staff account exists on this "
                    "tenant."
                    if maker_checker_bypassed else ""
                )
                LoanAuditLog.record(
                    loan=loan,
                    event_type=LoanAuditLog.EventType.DISBURSED,
                    description=(
                        f"Loan manually disbursed. "
                        f"Amount: {_cur()} {disbursement_amount} | "
                        f"Date: {disburse_date} | "
                        f"Reference: {loan.disbursement_reference}"
                        f"{' | Method: ' + payment_method.upper() if payment_method else ''}"
                        f"{' | From account: ' + payment_account if payment_account else ''}"
                        f"{' | Paid to ' + loan.payee_label() if loan.payee_type == 'third_party' else ''}"
                        f"{bypass_note}"
                    ),
                    amount=disbursement_amount,
                )

                manually_disbursed = True

        if manually_disbursed:
            # Outside the atomic block — the Celery worker (possibly a separate
            # process) must see the committed loan/ledger rows when it runs.
            from loans.tasks.disbursement_notification import send_disbursement_sms_task
            send_disbursement_sms_task.delay(
                tenant_schema=current_schema,
                loan_id=loan.id,
                success=True,
            )

        logger.info("Disbursement process completed for loan %s", loan.application_ref)
        return loan
