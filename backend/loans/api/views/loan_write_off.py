import logging

from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from lendpoint.common.permissions.base import IsAuthenticated, HasTenantProfile
from loans.api.permissions.loan_permissions import CanViewLoan
from loans.models.loan_application import LoanApplication
from loans.services.action_approval import Kind, hold_if_required
from loans.services.write_off_service import write_off
from tenant_accounts.permissions.base import can

logger = logging.getLogger("loans.write_off")


class WriteOffLoanAPIView(APIView):
    """
    POST /loan-applications/<pk>/write-off/   {"reason": "..."}

    Business admins only — it removes the balance from the portfolio and
    (with the books on) books it as a bad debt. No borrower notification.
    """
    permission_classes = [IsAuthenticated, HasTenantProfile, can("loans", "write_off"), CanViewLoan]

    def post(self, request, pk):
        loan = get_object_or_404(LoanApplication, pk=pk)
        self.check_object_permissions(request, loan)
        performed_by = getattr(request.user, "email", None) or str(request.user)
        if not (request.data.get("reason") or "").strip():
            return Response({"detail": "A reason is required to write off a loan."}, status=status.HTTP_400_BAD_REQUEST)
        # Optional Defaulted sub-status ("Mark as Defaulted → Legal"), checked before it is held for approval.
        from loans.services import sub_status as subs
        try:
            sub = subs.resolve(request.data.get("sub_status"))
            subs.check_fits(loan, sub, status=LoanApplication.LoanStatus.WRITTEN_OFF)
        except ValidationError as exc:
            return Response({"detail": " ".join(exc.messages)}, status=status.HTTP_400_BAD_REQUEST)
        held = hold_if_required(request, Kind.WRITE_OFF, loan=loan, amount=loan.outstanding_balance,
                                summary=f"{loan.application_ref}: write off {loan.outstanding_balance:,.2f}"
                                        + (f" as {sub.name}" if sub else "")
                                        + f". Reason: {request.data.get('reason')}")
        if held:
            return held
        try:
            loan = write_off(loan, reason=request.data.get("reason") or "", performed_by=performed_by, sub_status=sub)
        except ValidationError as exc:
            return Response({"detail": " ".join(exc.messages)}, status=status.HTTP_400_BAD_REQUEST)

        logger.info("[WRITE-OFF] Loan %s written off by %s (%s)", loan.application_ref, performed_by,
                    loan.written_off_amount)
        try:
            from tenantaudit.utils import log_loan_action
            log_loan_action(user=request.user, action="write_off", loan=loan, request=request,
                            metadata={"loan_ref": loan.application_ref, "amount": str(loan.written_off_amount),
                                      "reason": request.data.get("reason")})
        except Exception as exc:
            logger.warning("Audit log failed for write-off %s: %s", loan.application_ref, exc)

        return Response({
            "loan_status": loan.loan_status,
            "written_off_on": loan.written_off_on,
            "written_off_amount": str(loan.written_off_amount),
            "sub_status": loan.effective_sub_status.as_dict() if loan.effective_sub_status else None,
        })
