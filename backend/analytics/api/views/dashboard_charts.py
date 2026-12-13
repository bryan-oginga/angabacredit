# finance/api/views/dashboard.py
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from loans.api.views.collection_sheets import IsStaff
from analytics.services.dashbaord_charts import DashboardCharts
from analytics.api.serializers.dashboard_charts_serializer import DashboardChartsSerializer


class DashboardChartsView(APIView):
    # Staff only: these are organisation/branch totals, not a member's own data.
    permission_classes = [IsAuthenticated, IsStaff]

    def get(self, request):
        data = DashboardCharts.get_dashboard_charts(request)
        serializer = DashboardChartsSerializer(data)
        return Response(serializer.data)
