from django.urls import path
from analytics.api.views.dashboard_overview import DashboardOverviewView
from analytics.api.views.dashboard_charts import DashboardChartsView
from analytics.api.views.dashboard_layout import DashboardLayoutView
from analytics.api.views.recent_transactions import RecentTransactionsView
from analytics.api.views.staff_transactions import StaffTransactionsView

urlpatterns = [
    path("overview/", DashboardOverviewView.as_view(), name="dashboard-overview"),
    path("charts/", DashboardChartsView.as_view(), name="dashboard-charts"),
    path("dashboard-layout/", DashboardLayoutView.as_view(), name="dashboard-layout"),
    path("recent-transactions/", RecentTransactionsView.as_view(), name="recent-transactions"),
    # Mobile app staff "Transactions" screen (filters + loan events).
    path("transactions/", StaffTransactionsView.as_view(), name="staff-transactions"),
]
