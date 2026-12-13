from django.urls import path
from portal.api.views.dashboard import MemberDashboardView
from portal.api.views.loans import MemberLoansView, MemberLoanDetailView
from portal.api.views.loan_apply import MemberLoanApplyView
from portal.api.views.loan_repayment import RequestLoanRepaymentView, LoanRepaymentStatusView
from portal.api.views.statements import MemberStatementView
from commissions.api.portal_views import MemberCommissionsView


urlpatterns = [
    path("dashboard/", MemberDashboardView.as_view()),
    path("loans/", MemberLoansView.as_view()),
    # Web portal only - refused for mobile-app tokens (Play listing has no applications).
    path("loans/apply/", MemberLoanApplyView.as_view()),
    # Mobile app: member repays their own loan via M-Pesa STK push.
    path("loans/<int:loan_id>/repay/request/", RequestLoanRepaymentView.as_view()),
    path("loans/repay/<uuid:id>/status/", LoanRepaymentStatusView.as_view()),
    path("loans/<str:ref>/", MemberLoanDetailView.as_view()),
    path("statements/", MemberStatementView.as_view()),
    path("commissions/", MemberCommissionsView.as_view()),
]
