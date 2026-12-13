from celery import shared_task
import logging
from django_tenants.utils import schema_context
from notifications.services.dispatcher import NotificationDispatcher
from notifications.services.sms_signature import get_brand_signature, get_contact_phone

logger = logging.getLogger("loans.repayment_notification")


@shared_task(bind=True, autoretry_for=(Exception,), retry_kwargs={"max_retries": 3, "countdown": 60})
def send_repayment_confirmation_task(self, tenant_schema: str, loan_id: int, amount_paid):
    """
    Sends the "payment received" notification after a partial repayment —
    amount, balance and next due date. Email and SMS follow the
    organization's switches (Notifications → Payment Received). Fired from
    GeneralLedgerService.record_repayment() for every repayment channel
    (M-Pesa C2B, USSD, manual) except the payment that clears the loan, which
    gets "loan_fully_repaid" instead.
    """
    with schema_context(tenant_schema):
        from loans.models.loan_application import LoanApplication

        try:
            loan = LoanApplication.objects.select_related(
                "applicant", "applicant__tenant_user"
            ).get(id=loan_id)
        except LoanApplication.DoesNotExist:
            logger.error("Loan %s not found in schema %s", loan_id, tenant_schema)
            return

        applicant = loan.applicant
        if not applicant.email and not applicant.phone_number:
            logger.warning(
                "Loan %s applicant has no email/phone — skipping repayment notification",
                loan_id,
            )
            return

        next_installment = (
            loan.repayment_schedule.filter(is_paid=False).order_by("due_date").first()
        )
        next_due_date = next_installment.due_date.strftime("%d-%b-%Y") if next_installment else "—"

        recipient = {
            "email":        applicant.email,
            "phone_number": applicant.phone_number,
            "name":         applicant.full_name,
        }
        context = {
            "member_name":        applicant.full_name,
            "loan_ref":           loan.application_ref,
            "amount_paid":        f"{float(amount_paid):,.2f}",
            "outstanding_balance": f"{float(loan.outstanding_balance):,.2f}",
            "next_due_date":      next_due_date,
            "contact_phone":      get_contact_phone(),
            "brand_signature":    get_brand_signature(),
        }

        NotificationDispatcher().trigger(
            event="loan_repayment_received", recipient=recipient, context=context,
        )

        logger.info("Repayment confirmation sent | loan=%s | amount=%s", loan.id, amount_paid)
