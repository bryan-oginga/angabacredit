from decimal import Decimal, InvalidOperation

from django.db import connection
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from integrations.services.stk_status import PROMPT_EXPIRY_SECONDS, reconcile_pending, status_payload
from portal.api.views.mixins import MemberResolveMixin

import logging
logger = logging.getLogger("portal.loan_repayment")


class RequestLoanRepaymentView(MemberResolveMixin, APIView):
    """
    POST /api/v1/portal/loans/<loan_id>/repay/request/
    Body: {"amount": "500.00"}

    Mobile app — the member repays their OWN running loan: an M-Pesa STK
    push to their OWN registered phone only, to the institution's own
    paybill. Deliberately no "pay from another number": it let a member
    send prompts to other people's phones to cover their own loan.
    Same rails as the USSD repay flow (MpesaSTKService → STK callback →
    process_stk_repayment_task), just started synchronously so the app gets
    an id to poll. Repayment only — nothing here creates or applies for a
    loan.
    """

    permission_classes = [IsAuthenticated]
    throttle_scope = "loan_repayment_request"

    REPAYABLE_STATUSES = ("Disbursed", "Active")

    def post(self, request, loan_id):
        member, err = self.resolve_member(request)
        if err:
            return err

        from loans.models.loan_application import LoanApplication

        loan = LoanApplication.objects.filter(pk=loan_id, applicant=member).first()
        if loan is None:
            return Response({"error": "Loan not found."}, status=status.HTTP_404_NOT_FOUND)

        if loan.payment_complete or loan.loan_status not in self.REPAYABLE_STATUSES:
            return Response({"error": "This loan isn't open for repayment."}, status=status.HTTP_400_BAD_REQUEST)

        try:
            amount = Decimal(str(request.data.get("amount"))).quantize(Decimal("0.01"))
        except (InvalidOperation, TypeError, ValueError):
            return Response({"error": "A valid amount is required."}, status=status.HTTP_400_BAD_REQUEST)

        if amount < Decimal("1.00"):
            return Response({"error": "Amount must be at least 1."}, status=status.HTTP_400_BAD_REQUEST)

        outstanding = loan.outstanding_balance
        if amount > outstanding:
            return Response(
                {"error": f"Amount is more than your outstanding balance of {outstanding:,.2f}."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        phone = member.phone_number
        if not phone:
            return Response({"error": "No phone number on your account. Contact your institution."}, status=status.HTTP_400_BAD_REQUEST)

        from integrations.services.mpesa_stk_service import MpesaSTKService
        try:
            stk_tx = MpesaSTKService.initiate_stk_push(
                member_id=member.pk,
                loan_id=loan.pk,
                amount=amount,
                phone_number=phone,
                repayment_type="full" if amount == outstanding else "partial",
                schema_name=connection.schema_name,
            )
        except ValueError:
            # No M-Pesa configuration for this tenant.
            return Response(
                {"error": "M-Pesa payments aren't set up for your institution yet."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except Exception:
            logger.exception("[PortalRepay] STK initiation failed — member=%s loan=%s", member.pk, loan.pk)
            return Response(
                {"error": "We couldn't reach M-Pesa right now. Please try again shortly."},
                status=status.HTTP_502_BAD_GATEWAY,
            )

        if stk_tx.status == stk_tx.TransactionStatus.FAILED:
            return Response(status_payload(stk_tx) | {"error": "M-Pesa didn't accept the request. Please try again."},
                            status=status.HTTP_400_BAD_REQUEST)

        digits = "".join(ch for ch in str(phone) if ch.isdigit())
        return Response(
            {"id": str(stk_tx.pk), "status": "processing", "checkout_request_id": stk_tx.checkout_request_id,
             # "07•• ••• 996" — so the member knows which phone to check.
             "phone_hint": f"0{digits[-9]}•• ••• {digits[-3:]}" if len(digits) >= 9 else "",
             "expires_in": PROMPT_EXPIRY_SECONDS},
            status=status.HTTP_202_ACCEPTED,
        )


class LoanRepaymentStatusView(MemberResolveMixin, APIView):
    """
    GET /api/v1/portal/loans/repay/<uuid:id>/status/

    Polled by the app after "check your phone" until status leaves
    "processing". Normally settled by the real STK callback; if it's still
    processing after a short grace period, an STK query settles failures
    (cancelled, wrong PIN, low balance, expired) so the app isn't left
    spinning — see integrations.services.stk_status.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request, id):
        member, err = self.resolve_member(request)
        if err:
            return err

        from finance.models.mpesa_stk_transaction import MpesaSTKTransaction

        stk_tx = MpesaSTKTransaction.objects.filter(pk=id, member=member).first()
        if stk_tx is None:
            return Response({"error": "Repayment request not found."}, status=status.HTTP_404_NOT_FOUND)

        stk_tx = reconcile_pending(stk_tx, log_label="PortalRepayStatus")
        return Response(status_payload(stk_tx))
