# finance/api/views/dashboard.py
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from loans.api.views.collection_sheets import IsStaff
from analytics.services.recent_transactions import DashboardRecentTransactions
from analytics.api.serializers.recent_transactions_serializer import RecentTransactionSerializer


class RecentTransactionsView(APIView):
    # Staff only: these are organisation/branch totals, not a member's own data.
    permission_classes = [IsAuthenticated, IsStaff]

    def get(self, request):
        data = DashboardRecentTransactions.get_recent_transactions(request)
        serializer = RecentTransactionSerializer(data["recent_transactions"], many=True)
        return Response(serializer.data)
