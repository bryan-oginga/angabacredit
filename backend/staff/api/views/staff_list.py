from rest_framework import generics
from staff.models.staff import Staff
from staff.api.serializers.staff_list_serilaizer import StaffListSerializer
from lendpoint.common.permissions.base import IsAuthenticated, HasTenantProfile
from tenant_accounts.permissions.staff import IsBusinessAdmin
from lendpoint.common.scoping import active_branch_id, branch_q


class StaffListView(generics.ListAPIView):
    queryset = Staff.objects.all()
    serializer_class = StaffListSerializer
    permission_classes = [IsAuthenticated, HasTenantProfile, IsBusinessAdmin]

    def get_queryset(self):
        # Navbar branch switcher: only that branch's staff (Main also lists
        # staff with no branch, e.g. the business admins themselves).
        qs = Staff.objects.all()
        branch_id = active_branch_id(self.request)
        return qs.filter(branch_q("tenant_user__branch", branch_id)) if branch_id else qs

