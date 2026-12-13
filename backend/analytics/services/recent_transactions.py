from decimal import Decimal
from datetime import timedelta
from django.utils.timezone import now
from finance.models.general_ledger import GeneralLedger
from analytics.services.dashboard_overview import _scoped
from lendpoint.common.scoping import GL_LOOKUPS


class DashboardRecentTransactions:
    
    @staticmethod
    def recent_transactions(request=None):
        recent_transactions = _scoped(GeneralLedger.objects.all(), request, **GL_LOOKUPS)[:10]
        return recent_transactions
 
    @staticmethod
    def get_recent_transactions(request=None):
        recent_transactions = DashboardRecentTransactions.recent_transactions(request)

        return {
            "recent_transactions": recent_transactions,
        }
