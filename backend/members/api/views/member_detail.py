from rest_framework import generics, status
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from members.models.member import Member
from members.api.serializers.member_detail_serializer import MemberDetailSerializer
from loans.models.loan_application import LoanApplication
from loans.api.permissions.loan_permissions import CanViewLoan
import logging
from loans.models.repayment_schedule import LoanRepaymentSchedule
from members.api.serializers.loan_schedule_serializer import LoanRepaymentScheduleSerializer
from lendpoint.common.scoping import BranchScopedQuerysetMixin
from tenant_accounts.permissions.base import can




logger = logging.getLogger(__name__)


class MemberDetailView(BranchScopedQuerysetMixin, generics.RetrieveAPIView):
    serializer_class = MemberDetailSerializer
    # Staff only (can() denies the member role): scope_to_branch() doesn't
    # restrict members, so otherwise any member could read any client's record.
    permission_classes = [IsAuthenticated, can("members", "view")]
    lookup_field = 'id'
    lookup_url_kwarg = 'member_id'

    branch_lookup = "tenant_user__branch"
    officer_lookup = None
    members_scoped = True
    agent_lookup = "registered_by"

    def get_queryset(self):
        qs = Member.objects.all().order_by('id')
        return self.scope_to_branch(qs)


class LoanScheduleView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, member_id, loan_id):
        loan = LoanApplication.objects.filter(
            id=loan_id,
            applicant_id=member_id
        ).prefetch_related("repayment_schedule").first()

        if not loan:
            return Response({"detail": "Loan not found"}, status=404)

        if not CanViewLoan().has_object_permission(request, self, loan):
            return Response({"detail": "Not authorized to view this loan."}, status=403)

        schedules = LoanRepaymentSchedule.objects.filter(
            loan=loan
        ).select_related("loan")

        serializer = LoanRepaymentScheduleSerializer(
            schedules, many=True
        )

        return Response(
            {
                # Top-level loan info — this is what loanInfo reads
                "loan_id": loan.id,
                "application_ref": loan.application_ref,
                "principal_amount": loan.principal_amount,
                "interest_rate": loan.interest_rate,
                "loan_status": loan.loan_status,
                "outstanding_balance": loan.outstanding_balance,
                "member_id": member_id,
                "application_date": loan.application_date.date().isoformat() if loan.application_date else None,
                "due_date": loan.due_date.isoformat() if loan.due_date else None,
                "disbursement_date": loan.disbursement_date.date().isoformat() if loan.disbursement_date else None,

                # Schedule list
                "repayment_schedule": serializer.data,
            },
            status=200
        )

