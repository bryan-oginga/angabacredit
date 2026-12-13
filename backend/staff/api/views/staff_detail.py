# staff/api/views/staff_detail.py
from rest_framework import generics
from staff.models.staff import Staff
from staff.api.serializers.update_staff_serializer import StaffUpdateSerializer
from lendpoint.common.permissions.base import IsAuthenticated, HasTenantProfile
from tenant_accounts.permissions.staff import IsBusinessAdmin


class StafffDetailView(generics.RetrieveAPIView):
    queryset = Staff.objects.all()
    serializer_class = StaffUpdateSerializer
    permission_classes = [IsAuthenticated, HasTenantProfile, IsBusinessAdmin]
    # The URL is staff/<int:id>/ — without this DRF looked for "pk" and the
    # detail endpoint (used by the detail page AND the edit form) errored.
    lookup_field = "id"
    lookup_field = "id"