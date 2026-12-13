# finance/api/views/dashboard.py
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from loans.api.views.collection_sheets import IsStaff
from analytics.services.dashboard_overview import DashboardOverview
from analytics.api.serializers.dashboard_overview_serializer import DashboardOverviewSerializer


class DashboardOverviewView(APIView):
    # Staff only: these are organisation/branch totals, not a member's own data.
    permission_classes = [IsAuthenticated, IsStaff]

    def get(self, request):
        data = DashboardOverview.get_overview(request)
        serializer = DashboardOverviewSerializer(data)
        return Response(serializer.data)
