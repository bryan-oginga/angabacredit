import logging

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from django.utils import timezone

from lendpoint.common.permissions.base import IsAuthenticated, HasTenantProfile
from loans.api.permissions.loan_permissions import CanViewLoan
from loans.models.loan_application import LoanApplication
from loans.models.repayment_schedule import LoanRepaymentSchedule
from notifications.services.dispatcher import NotificationDispatcher
from settings.utils import tenant_localdate
from tenant_accounts.permissions.loans import LoanChangePermission
from loans.services.payment_accounts import account_number_for

logger = logging.getLogger("members.resend_loan_reminder")


class ResendLoanReminderView(APIView):
    """
    Staff-initiated manual (re)send of the payment-reminder SMS/email for a
    single installment — for retrying a reminder that never went out (e.g.
    the tenant's own SMS gateway was down, or a beat misfire) without
    waiting for tomorrow's automated run.

    Unlike the automated RepaymentReminderService, this bypasses the
    "already sent" dedup — it's an explicit staff action, not a scheduled
    fire — and always reports the concrete failure reason back to the
    caller (SMS gateway error, missing phone number, etc.) so staff can see
    exactly why a reminder isn't reaching a member.
    """
    permission_classes = [IsAuthenticated, HasTenantProfile, LoanChangePermission, CanViewLoan]

    def post(self, request, member_id, loan_id, schedule_id):
        loan = LoanApplication.objects.filter(
            id=loan_id, applicant_id=member_id
        ).select_related("applicant", "applicant__tenant_user").first()
        if not loan:
            return Response({"detail": "Loan not found"}, status=status.HTTP_404_NOT_FOUND)

        self.check_object_permissions(request, loan)

        schedule = LoanRepaymentSchedule.objects.filter(id=schedule_id, loan=loan).first()
        if not schedule:
            return Response({"detail": "Installment not found"}, status=status.HTTP_404_NOT_FOUND)

        if schedule.is_paid:
            return Response(
                {"detail": "This installment is already paid — nothing to remind."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        member = loan.applicant
        tenant_user = getattr(member, "tenant_user", None)
        if not tenant_user:
            return Response(
                {"detail": "This member has no linked user profile — cannot resolve contact details."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        phone = getattr(tenant_user, "phone_number", None)
        if not phone and not tenant_user.email:
            return Response(
                {"detail": "No phone number or email on file for this member."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        today = tenant_localdate()
        if schedule.due_date < today:
            event = "loan_overdue"
        elif schedule.due_date == today:
            event = "loan_repayment_reminder_today"
        else:
            event = "loan_repayment_reminder"

        from django.db import connection
        from loans.services.repayment_reminder_service import payment_instruction

        is_till, pay_number = payment_instruction(connection.schema_name)

        context = {
            "member_name":        tenant_user.first_name or "Client",
            "loan_ref":           loan.application_ref,
            "installment":        schedule.installment_number,
            # Comma-grouped, 1 decimal place — matches the tenant's existing
            # message convention (see loans/tasks/disbursement_notification.py).
            "amount_due":         f"{float(schedule.total_due):,.1f}",
            "outstanding_balance": f"{float(schedule.balance_remaining):,.1f}",
            "due_date":           schedule.due_date.strftime("%B %d, %Y"),
            "is_till":            is_till,
            "till_number":        pay_number if is_till else "",
            "paybill_number":     pay_number if not is_till else "",
            "account_number":     account_number_for(member, schedule.loan),
        }

        recipient = {
            "email":        tenant_user.email,
            "phone_number": phone,
            "name":         tenant_user.first_name or "Client",
        }

        try:
            NotificationDispatcher().trigger(
                event=event,
                recipient=recipient,
                context=context,
                sent_by=request.user,
                log_metadata={"trigger": "manual_resend", "schedule_id": schedule.id},
            )
        except Exception as exc:
            logger.exception(
                "[ResendLoanReminder] Failed | loan=%s schedule=%s error=%s",
                loan.application_ref, schedule.id, exc,
            )
            return Response(
                {"detail": f"Send failed: {exc}"},
                status=status.HTTP_502_BAD_GATEWAY,
            )

        # Keep the automation's own dedup in sync so tonight's/tomorrow's
        # scheduled run doesn't immediately re-send the one we just sent.
        if event == "loan_repayment_reminder_today":
            schedule.reminder_today_sent_at = timezone.now()
            schedule.save(update_fields=["reminder_today_sent_at"])
        elif event == "loan_repayment_reminder":
            schedule.reminder_advance_sent_at = timezone.now()
            schedule.save(update_fields=["reminder_advance_sent_at"])

        logger.info(
            "[ResendLoanReminder] Sent | tenant=%s loan=%s schedule=%s event=%s by=%s",
            connection.schema_name,
            loan.application_ref, schedule.id, event, request.user,
        )

        return Response(
            {"detail": "Reminder sent.", "event": event},
            status=status.HTTP_200_OK,
        )
