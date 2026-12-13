from rest_framework import generics
from staff.models.staff import Staff
from staff.api.serializers.update_staff_serializer import StaffUpdateSerializer
from lendpoint.common.permissions.base import IsAuthenticated, HasTenantProfile
from tenant_accounts.permissions.staff import IsBusinessAdmin


class StaffUpdateView(generics.RetrieveUpdateAPIView):
    queryset = Staff.objects.all()
    serializer_class = StaffUpdateSerializer
    permission_classes = [IsAuthenticated, HasTenantProfile, IsBusinessAdmin]
    lookup_field = "id"
