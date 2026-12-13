# loans/api/views/loan_rollover.py
import logging

from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status

from loans.models.loan_application import LoanApplication
from loans.services.rollover_service import LoanRolloverService
from lendpoint.common.permissions.base import IsAuthenticated, HasTenantProfile
from tenant_accounts.permissions.base import can

logger = logging.getLogger("loans.views.rollover")


class RolloverLoanAPIView(APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, can("loans", "rollover")]

    def post(self, request):
        """
        POST /api/loans/loan-applications/rollover/

        Body:
          {
            "loan_id": <int>,
            "notes": "<optional string>",
            "interest_rate": <optional decimal override>
          }

        Closes the original loan, restructures its outstanding balance as a new
        ACTIVE loan with a fresh repayment schedule, and returns the new loan.
        """
        loan_id = request.data.get("loan_id")
        notes = request.data.get("notes", "")
        interest_rate = request.data.get("interest_rate")

        if not loan_id:
            return Response({"message": "loan_id is required"}, status=status.HTTP_400_BAD_REQUEST)

        try:
            loan = LoanApplication.objects.get(id=loan_id)
        except LoanApplication.DoesNotExist:
            return Response({"message": "Loan not found"}, status=status.HTTP_404_NOT_FOUND)
        from lendpoint.common.scoping import loan_in_scope
        if not loan_in_scope(request, self, loan):
            return Response({"message": "Loan not found"}, status=status.HTTP_404_NOT_FOUND)

        from loans.services.action_approval import Kind, hold_if_required
        held = hold_if_required(request, Kind.ROLLOVER, loan=loan, amount=loan.outstanding_balance,
                                summary=f"{loan.application_ref}: roll over the outstanding balance into a new loan."
                                        f"{' Notes: ' + notes if notes else ''}")
        if held is not None:
            return held

        performed_by = request.user.email if request.user.is_authenticated else None

        try:
            new_loan = LoanRolloverService.rollover(
                original_loan=loan,
                performed_by=performed_by,
                notes=notes,
                override_interest_rate=interest_rate,
            )
        except DjangoValidationError as e:
            msg = e.messages[0] if hasattr(e, "messages") else str(e)
            return Response({"message": msg}, status=status.HTTP_400_BAD_REQUEST)
        except Exception:
            logger.exception("Rollover failed for loan %s", loan_id)
            return Response(
                {"message": "Rollover failed. Please try again."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        # Audit
        try:
            from tenantaudit.utils import log_loan_action
            log_loan_action(
                user=request.user, action="rollover", loan=new_loan, request=request,
                metadata={
                    "original_loan_id": loan_id,
                    "new_loan_ref": new_loan.application_ref,
                    "performed_by_role": getattr(request.tenant_user, "role", "unknown"),
                },
            )
        except Exception as exc:
            logger.exception("Audit log failed for rollover: %s", exc)

        from loans.api.serializers.loan_detail_serializer import LoanApplicationDetailSerializer
        serializer = LoanApplicationDetailSerializer(new_loan)
        return Response(
            {
                "success": True,
                "message": (
                    f"Loan rolled over successfully. "
                    f"New loan {new_loan.application_ref} is now active."
                ),
                "data": serializer.data,
            },
            status=status.HTTP_201_CREATED,
        )
