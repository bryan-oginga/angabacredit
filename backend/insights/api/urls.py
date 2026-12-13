from django.urls import path
from insights.api.views.financial_insight import FinancialInsightView
from insights.api.views.identity_insight import IdentityInsightView
from insights.api.views.assign_score import AssignScoreView
from insights.api.views.assign_loan_limit import AssignLoanLimitView
from insights.api.views.financial_report import FinancialReportView
from insights.api.views.financial_poll import FinancialInsightPollView

urlpatterns = [
    path("financial/",                                     FinancialInsightView.as_view(),     name="insight-financial"),
    path("identity/",                                      IdentityInsightView.as_view(),      name="insight-identity"),
    path("financial/poll/<str:task_id>/",                  FinancialInsightPollView.as_view(), name="insight-financial-poll"),
    path("financial/<int:analysis_id>/assign/",            AssignScoreView.as_view(),          name="insight-financial-assign"),
    path("financial/<int:analysis_id>/assign-loan-limit/", AssignLoanLimitView.as_view(),      name="insight-financial-assign-loan-limit"),
    path("financial/<int:analysis_id>/report/",            FinancialReportView.as_view(),      name="insight-financial-report"),
]