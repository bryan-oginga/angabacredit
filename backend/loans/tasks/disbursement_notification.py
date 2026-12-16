from django.conf import settings
from celery import shared_task
import logging
from django_tenants.utils import schema_context
from notifications.services.dispatcher import NotificationDispatcher
from notifications.services.sms_signature import get_brand_signature

logger = logging.getLogger("loans.disbursement_sms")


def _fmt_money(value) -> str:
    """Match the tenant's existing message convention: comma-grouped, 1 decimal place."""
    return f"{float(value or 0):,.1f}"


def _fmt_fee(value) -> str:
    """Flat fee amounts render without a decimal when whole, e.g. 'Ksh500' not 'Ksh500.0'."""
    value = float(value or 0)
    if value == int(value):
        return f"{int(value):,}"
    return f"{value:,.2f}"


def _fmt_due_date(due_date) -> str:
    """e.g. 3 Aug 2026 — day without zero-padding, platform-independent."""
    if not due_date:
        return "—"
    return f"{due_date.day} {due_date.strftime('%b %Y')}"


def _fmt_day_date(d) -> str:
    """e.g. Mon 15 Dec 2026 — weekday included so the client knows the day to pay."""
    return f"{d.strftime('%a')} {d.day} {d.strftime('%b %Y')}"


def _first_installment(loan) -> dict:
    """
    first_due_date / first_installment for the SMS when the loan is paid in
    more than one installment — the client needs the next date to pay, not
    the date the whole loan matures. Empty for single-installment loans, so
    the template keeps its "Repayment ... Due Date" wording.
    """
    from loans.models.repayment_schedule import LoanRepaymentSchedule

    rows = list(
        loan.repayment_schedule.filter(row_type=LoanRepaymentSchedule.RowType.INSTALLMENT)
        .order_by("due_date", "installment_number")[:2]
    )
    if len(rows) < 2:
        return {}
    first = rows[0]
    return {
        "first_due_date": _fmt_day_date(first.due_date),
        "first_installment": _fmt_money(first.amount_due),
    }


def _organization_contact():
    """
    (organization_name, enquiries_email) for the current tenant schema.
    Falls back to platform defaults when OrganizationProfile isn't configured yet.
    """
    from settings.models.organization_profile import OrganizationProfile

    profile = OrganizationProfile.objects.filter(id=1).first()
    if not profile:
        return settings.PLATFORM_NAME, None

    organization_name = profile.trading_name or profile.organization_name or settings.PLATFORM_NAME
    enquiries_email = profile.support_email or profile.primary_email
    return organization_name, enquiries_email


@shared_task(bind=True, autoretry_for=(Exception,), retry_kwargs={"max_retries": 3, "countdown": 60})
def send_disbursement_sms_task(self, tenant_schema: str, loan_id: int, success: bool, error_message: str = None):
    """
    Sends the single member-facing disbursement notification (SMS + email) once
    a loan's B2C payout succeeds. This is the only approve/disburse message the
    member receives — there is no separate "approved" notification.
    """

    if not success:
        logger.info("Disbursement failed for loan %s — suppressing notification", loan_id)
        return

    with schema_context(tenant_schema):
        from loans.models.loan_application import LoanApplication

        try:
            loan = LoanApplication.objects.select_related(
                "applicant", "applicant__tenant_user", "loan_product", "topup_of"
            ).get(id=loan_id)
        except LoanApplication.DoesNotExist:
            logger.error("Loan %s not found in schema %s", loan_id, tenant_schema)
            return

        applicant = loan.applicant
        if not applicant.email and not applicant.phone_number:
            logger.warning("Loan %s applicant has no email/phone — skipping disbursement notification", loan_id)
            return

        organization_name, enquiries_email = _organization_contact()
        is_net = loan.loan_product.disbursement_type == loan.loan_product.DisbursementType.NET

        class DisbursementRecipient:
            def __init__(self, email, phone_number, name):
                self.email = email
                self.phone_number = phone_number
                self.name = name

        recipient = DisbursementRecipient(
            email=applicant.email,
            phone_number=applicant.phone_number,
            name=applicant.full_name,
        )

        context = {
            "member_name":       applicant.full_name,
            # Short form for the SMS — keeps the message inside a single GSM
            # segment (160 chars) so it doesn't get split into a less reliable
            # multi-part message. Email keeps the full formal name.
            "member_first_name": applicant.first_name or applicant.full_name,
            "loan_ref":          loan.application_ref,
            "loan_product_name": loan.loan_product.name,
            "organization_name": organization_name,
            "is_net":            is_net,
            "principal_amount":  _fmt_money(loan.principal_amount),
            "legal_fee_rate":    f"{loan.loan_product.legal_fee_rate:g}",
            "processing_fee":    _fmt_fee(loan.processing_fee),
            "disbursed_amount":  _fmt_money(loan.disbursement_amount),
            "term":              loan.term_label,
            "due_date":          _fmt_due_date(loan.due_date),
            "total_repayment":   _fmt_money(loan.total_repayment),
            "enquiries_email":   enquiries_email or "",
            "brand_signature":   get_brand_signature(),
            # kept for backwards compatibility with any custom template overrides
            "amount":            loan.principal_amount,
            "total_repayment_raw": loan.total_repayment,
            **_first_installment(loan),
        }

        event = "loan_disbursement"
        if loan.topup_of_id:
            from loans.services.topup_service import payoff_for
            event = "loan_topup"
            context["old_loan_ref"] = loan.topup_of.application_ref
            context["topup_payoff"] = _fmt_money(payoff_for(loan))

        NotificationDispatcher().trigger(recipient=recipient, context=context, event=event)

        logger.info("Disbursement notification sent | loan=%s | success=%s", loan.id, success)
