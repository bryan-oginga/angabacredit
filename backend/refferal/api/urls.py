from django.urls import path

from refferal.api.views import ReferralStatsView, ReferralWithdrawView

urlpatterns = [
    path("stats/", ReferralStatsView.as_view(), name="referral-stats"),
    path("withdraw/", ReferralWithdrawView.as_view(), name="referral-withdraw"),
]
