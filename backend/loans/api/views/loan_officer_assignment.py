import logging

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.permissions import IsAuthenticated

from branch.models import Branch
from branch.utils import MAIN_BRANCH_CODE
from loans.models.loan_application import LoanApplication
from tenant_accounts.models.tenant_user import TenantUser
from lendpoint.common.permissions.base import requires_feature

logger = logging.getLogger(__name__)


class AssignLoanOfficerAPIView(APIView):
    """
    PATCH /loan-applications/<pk>/assign-officer/
    Body: { "officer_id": <int> }   (null/omitted clears the assignment)

    Gated by the 'officer_assignment' plan feature — currently enabled on
    every plan (Microfinance/Microfinance Plus/Enterprise).
    """
    permission_classes = [IsAuthenticated, requires_feature("officer_assignment")]

    def patch(self, request, pk):
        try:
            loan = LoanApplication.objects.get(pk=pk)
        except LoanApplication.DoesNotExist:
            return Response({"detail": "Loan application not found."}, status=status.HTTP_404_NOT_FOUND)

        tenant_user = getattr(request.user, "tenant_profile", None)
        if not tenant_user or tenant_user.role not in ("business_admin", "credit_admin", "branch_manager"):
            return Response(
                {"detail": "Only business admins and branch managers can assign loan officers."},
                status=status.HTTP_403_FORBIDDEN,
            )

        # A branch_manager can only assign within their own branch.
        if tenant_user.role == "branch_manager" and loan.branch_id != tenant_user.branch_id:
            return Response(
                {"detail": "You can only assign officers for loans in your own branch."},
                status=status.HTTP_403_FORBIDDEN,
            )

        officer_id = request.data.get("officer_id")

        if officer_id in (None, "", "null"):
            loan.assigned_officer = None
            loan.save(update_fields=["assigned_officer"])
            return Response({"success": True, "message": "Officer assignment cleared.", "officer_id": None})

        try:
            officer = TenantUser.objects.exclude(role="member").get(pk=officer_id, is_active=True)
        except (TenantUser.DoesNotExist, ValueError, TypeError):
            return Response({"detail": "No active staff member found with that ID."}, status=status.HTTP_400_BAD_REQUEST)

        # The Main Branch owns records with no branch (see scoping.branch_q),
        # so an officer or loan without one counts as Main here too.
        main_id = Branch.objects.filter(code=MAIN_BRANCH_CODE).values_list("pk", flat=True).first()
        loan_branch = loan.branch_id or main_id
        if loan_branch and (officer.branch_id or main_id) != loan_branch:
            return Response(
                {"detail": "That staff member is not in this loan's branch."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        loan.assigned_officer = officer
        loan.save(update_fields=["assigned_officer"])

        logger.info(
            "Loan %s assigned to officer %s by %s",
            loan.application_ref, officer.staff_id, request.user.email,
        )

        return Response({
            "success": True,
            "message": f"Loan {loan.application_ref} assigned to {officer.full_name}.",
            "officer_id": officer.id,
            "officer_name": officer.full_name,
        })
