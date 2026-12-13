from django.urls import path
from dashboard.api.views.dashboard_summary import DashboardSummaryView,DisbursedLoansView,OverdueLoansView

urlpatterns = [
    path("summary/", DashboardSummaryView.as_view(), name="dashboard-summary"),
    path("loans/disbursed/", DisbursedLoansView.as_view(), name="disbursed-loans"),
    path("loans/overdue/", OverdueLoansView.as_view(), name="overdue-loans"),
]
