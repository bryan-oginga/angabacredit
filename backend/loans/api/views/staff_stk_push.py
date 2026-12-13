"""
Staff-initiated M-Pesa STK push toward a loan.

    POST /api/v1/loans/loan-applications/<pk>/stk-push/
         {"amount": "1500.00", "phone": "0712345678"}   phone optional
    GET  /api/v1/loans/stk-push/<uuid>/status/

A loan officer on a call with a borrower sends the M-Pesa prompt to the
borrower's phone from the loan page; the borrower enters their PIN. Same
rails as the member app and USSD (MpesaSTKService → STK callback →
process_stk_repayment_task), so nothing is posted to the ledger until
M-Pesa confirms the payment.

Phone defaults to the borrower's registered number. Staff may send it to
another number (a relative or guarantor paying on the borrower's behalf):
the prompt still needs that phone owner's PIN, and the number used is
written to the loan audit trail.
"""
import logging
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from integrations.services.stk_status import PROMPT_EXPIRY_SECONDS, reconcile_pending, status_payload
from lendpoint.common.permissions.base import IsAuthenticated, HasTenantProfile
from loans.api.permissions.loan_permissions import CanViewLoan
from loans.models.loan_application import LoanApplication
from loans.services.stk_prompt import StkPromptError, phone_hint, send_stk_prompt
from tenant_accounts.permissions.base import can

logger = logging.getLogger("loans.staff_stk_push")


_phone_hint = phone_hint


class StaffSTKPushView(APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, can("loans", "repay"), CanViewLoan]
    throttle_scope = "staff_stk_push"

    def post(self, request, pk):
        loan = get_object_or_404(LoanApplication.objects.select_related("applicant__tenant_user"), pk=pk)
        self.check_object_permissions(request, loan)

        performed_by = getattr(request.user, "email", None) or str(request.user)
        try:
            stk_tx = send_stk_prompt(loan, amount=request.data.get("amount"),
                                     phone=request.data.get("phone"), performed_by=performed_by)
        except StkPromptError as exc:
            return Response(exc.payload | {"detail": exc.detail}, status=exc.status_code)
        phone = stk_tx._phone

        return Response(
            {"id": str(stk_tx.pk), "status": "processing", "phone_hint": _phone_hint(phone),
             "expires_in": PROMPT_EXPIRY_SECONDS},
            status=status.HTTP_202_ACCEPTED,
        )


class StaffSTKStatusView(APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, can("loans", "repay")]

    def get(self, request, id):
        from finance.models.mpesa_stk_transaction import MpesaSTKTransaction

        stk_tx = MpesaSTKTransaction.objects.select_related("loan_application").filter(pk=id).first()
        if stk_tx is None or stk_tx.loan_application is None:
            return Response({"detail": "Payment request not found."}, status=status.HTTP_404_NOT_FOUND)
        if not CanViewLoan().has_object_permission(request, self, stk_tx.loan_application):
            return Response({"detail": "Payment request not found."}, status=status.HTTP_404_NOT_FOUND)

        stk_tx = reconcile_pending(stk_tx, log_label="StaffSTKStatus")
        return Response(status_payload(stk_tx))
