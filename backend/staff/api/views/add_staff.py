from rest_framework import generics, permissions
from staff.models.staff import Staff
from staff.api.serializers.add_staff_serializer import StaffAddSerializer
from lendpoint.common.permissions.base import IsAuthenticated, HasTenantProfile
from tenant_accounts.permissions.staff import IsBusinessAdmin


class StaffAddView(generics.CreateAPIView):
    queryset = Staff.objects.all()
    serializer_class = StaffAddSerializer
    permission_classes = [IsAuthenticated, HasTenantProfile, IsBusinessAdmin]


