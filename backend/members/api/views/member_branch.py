import logging

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status

from members.models.member import Member
from branch.models import Branch
from lendpoint.common.permissions.base import IsAuthenticated, HasTenantProfile, requires_feature

logger = logging.getLogger(__name__)


class AssignMemberBranchAPIView(APIView):
    """
    PATCH /members/<member_id>/branch/
    Body: { "branch_id": <int> }   (required — moving members between
                                     branches is an explicit, deliberate
                                     action, unlike the auto-default on
                                     creation, so there's no "clear it" path)

    business_admin only — moving a member across branches affects which
    branch_manager/loan_officer can see them, which is an org-wide call,
    not something a branch_manager should do unilaterally.

    Their open loans (applied for, running, written off and still collecting)
    move with them, so the new branch's staff see them and branch reports
    count them there. Closed and rejected loans stay with the branch that made them.
    """
    permission_classes = [IsAuthenticated, HasTenantProfile, requires_feature("multi_branch")]

    def patch(self, request, member_id):
        tenant_user = request.tenant_user
        if tenant_user.role != "business_admin":
            return Response(
                {"detail": "Only business admins can reassign a member's branch."},
                status=status.HTTP_403_FORBIDDEN,
            )

        try:
            member = Member.objects.select_related("tenant_user").get(pk=member_id)
        except Member.DoesNotExist:
            return Response({"detail": "Client not found."}, status=status.HTTP_404_NOT_FOUND)

        branch_id = request.data.get("branch_id")
        if not branch_id:
            return Response({"detail": "branch_id is required."}, status=status.HTTP_400_BAD_REQUEST)

        try:
            branch = Branch.objects.get(pk=branch_id)
        except Branch.DoesNotExist:
            return Response({"detail": "Branch not found."}, status=status.HTTP_400_BAD_REQUEST)

        loans = move_open_loans(member, branch)
        member.tenant_user.branch = branch
        member.tenant_user.save(update_fields=["branch"])

        logger.info(
            "[Branch] Member %s reassigned to %s (%s) by %s, with %s open loan(s)",
            member.membership_number, branch.name, branch.code, request.user.email, loans,
        )

        return Response({
            "success": True,
            "message": f"{member.full_name} moved to {branch.name}"
                       + (f", with {loans} open loan{'s' if loans != 1 else ''}." if loans else "."),
            "loans_moved": loans,
            "branch_id": branch.id,
            "branch_name": branch.name,
        })


def move_open_loans(member, branch) -> int:
    """Move the client's open loans to `branch`, each noted in its audit trail. Returns how many moved."""
    from django.db import transaction
    from loans.models.loan_application import LoanApplication
    from loans.models.loan_audit_log import LoanAuditLog

    S = LoanApplication.LoanStatus
    open_statuses = [*LoanApplication.ACTIVE_STATUSES, S.DISBURSEMENT_FAILED, S.WRITTEN_OFF]
    moved = 0
    with transaction.atomic():
        for loan in (LoanApplication.objects.select_for_update(of=("self",)).select_related("branch")
                     .filter(applicant=member, loan_status__in=open_statuses).exclude(branch=branch)):
            old = loan.branch.name if loan.branch_id else "no branch"
            loan.branch = branch
            loan.save(update_fields=["branch"])
            LoanAuditLog.record(loan=loan, event_type=LoanAuditLog.EventType.STATUS_CHANGED,
                                description=f"Moved from {old} to {branch.name} with the client.",
                                metadata={"branch_from": old, "branch_to": branch.name})
            moved += 1
    return moved
