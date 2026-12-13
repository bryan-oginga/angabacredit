from django.urls import path
from reports.api.views.application_report_view import (LoanApplicationReportView)
from reports.api.views.loan_application_export_excel import LoanApplicationExcelExportView
from reports.api.views.disbursement_report_view import (LoanDisbursementReportView)
from reports.api.views.repayment_report_view import (LoanRepaymentReportView)
from reports.api.views.accounting_reports import (
    ChartOfAccountsReportView, ProfitAndLossReportView, ProfitAndLossSummaryView,
)



urlpatterns = [
    path("loan-applications/",LoanApplicationReportView.as_view()),
    path("loan-applications/export/excel/", LoanApplicationExcelExportView.as_view()),
    path("loan-disbursements/", LoanDisbursementReportView.as_view()),
    path("loan-repayments/", LoanRepaymentReportView.as_view()),
    path("chart-of-accounts/", ChartOfAccountsReportView.as_view()),
    path("profit-and-loss/", ProfitAndLossReportView.as_view()),
    path("profit-and-loss/summary/", ProfitAndLossSummaryView.as_view()),

]
