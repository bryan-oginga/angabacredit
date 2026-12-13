import logging

from rest_framework import generics, status
from rest_framework.response import Response

from django.db.models import Case, IntegerField, Value, When

from branch.models import Branch
from branch.utils import MAIN_BRANCH_CODE, get_or_create_main_branch
from branch.api.serializers.branch_serializer import BranchSerializer
from lendpoint.common.permissions.base import IsAuthenticated, HasTenantProfile, requires_feature
from tenant_accounts.permissions.staff import IsBusinessAdmin

logger = logging.getLogger(__name__)

# Branch CRUD is business_admin only — branch_manager/loan_officer are
# scoped BY a branch, they don't manage the list of branches. Gated by
# 'multi_branch' since branches don't exist as a concept on plans without it.
_BRANCH_PERMISSIONS = [IsAuthenticated, HasTenantProfile, IsBusinessAdmin, requires_feature("multi_branch")]


class BranchListCreateView(generics.ListCreateAPIView):
    serializer_class = BranchSerializer
    permission_classes = _BRANCH_PERMISSIONS
    # Branches are a small, bounded list per tenant and are consumed in full
    # by the branch switcher dropdown and the settings table — neither reads
    # `next`, so the default PAGE_SIZE=20 silently truncated tenants with
    # more than 20 branches.
    pagination_class = None

    def get_queryset(self):
        # Every multi-branch organisation has a Main Branch — make sure it
        # exists (tenants from before it was provisioned up front), and list it first.
        get_or_create_main_branch()
        return Branch.objects.annotate(
            main_first=Case(When(code=MAIN_BRANCH_CODE, then=Value(0)), default=Value(1), output_field=IntegerField()),
        ).order_by("main_first", "name")

    def perform_create(self, serializer):
        branch = serializer.save()
        logger.info("[Branch] Created: %s (%s) by %s", branch.name, branch.code, self.request.user.email)
        try:
            from tenantaudit.utils import log_admin_action
            log_admin_action(
                user=self.request.user, action="create", request=self.request,
                content_object=branch,
                metadata={"branch_name": branch.name, "branch_code": branch.code},
            )
        except Exception as audit_exc:
            logger.warning("Audit log failed for branch creation %s: %s", branch.code, audit_exc)


class BranchDetailView(generics.RetrieveUpdateDestroyAPIView):
    queryset = Branch.objects.all()
    serializer_class = BranchSerializer
    permission_classes = _BRANCH_PERMISSIONS

    def perform_update(self, serializer):
        branch = serializer.save()
        logger.info("[Branch] Updated: %s (%s) by %s", branch.name, branch.code, self.request.user.email)

    def destroy(self, request, *args, **kwargs):
        branch = self.get_object()
        if branch.code == MAIN_BRANCH_CODE:
            return Response({"detail": "The Main Branch can't be deleted — you can rename it instead."},
                            status=status.HTTP_400_BAD_REQUEST)

        staff_count = branch.staff.count()
        loan_count = branch.loan_applications.count()
        member_count = branch.staff.filter(role="member").count()

        if staff_count or loan_count:
            return Response(
                {
                    "detail": (
                        f"Cannot delete '{branch.name}' — it still has {staff_count} "
                        f"staff/member(s) and {loan_count} loan application(s) assigned to it. "
                        "Reassign them to another branch first, or deactivate the branch instead."
                    ),
                    "staff_count": staff_count - member_count,
                    "member_count": member_count,
                    "loan_count": loan_count,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        logger.info("[Branch] Deleted: %s (%s) by %s", branch.name, branch.code, request.user.email)
        return super().destroy(request, *args, **kwargs)
