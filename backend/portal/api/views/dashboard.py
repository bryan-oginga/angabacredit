from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from portal.api.serializers.dashboard_serializer import DashboardSerializer
from portal.services.dashboard_service import MemberDashboardService
from members.models.member import Member


class MemberDashboardView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        try:
            # ✅ OneToOne reverse accessor — no filter needed
            tenant_user = request.user.tenant_profile
        except Exception:
            return Response({"detail": "Tenant profile not found."}, status=404)

        if tenant_user.role != "member":
            return Response({"detail": "Access restricted to members."}, status=403)

        try:
            member = tenant_user.member_profile
        except Member.DoesNotExist:
            return Response({"detail": "Client profile not found."}, status=404)

        service  = MemberDashboardService(member)
        snapshot = service.snapshot()
        return Response(DashboardSerializer(snapshot).data)