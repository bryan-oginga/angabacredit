from django.urls import path

from commissions.api.views import (
    CommissionCancelView, CommissionListView, CommissionOverviewView, MyCommissionsView,
    PayoutListCreateView, PayoutVoidView, StaffOptionsView,
)

urlpatterns = [
    path("", CommissionListView.as_view(), name="commission-list"),
    path("overview/", CommissionOverviewView.as_view(), name="commission-overview"),
    path("mine/", MyCommissionsView.as_view(), name="commission-mine"),
    path("staff-options/", StaffOptionsView.as_view(), name="commission-staff-options"),
    path("<int:pk>/cancel/", CommissionCancelView.as_view(), name="commission-cancel"),
    path("payouts/", PayoutListCreateView.as_view(), name="commission-payouts"),
    path("payouts/<int:pk>/void/", PayoutVoidView.as_view(), name="commission-payout-void"),
]
