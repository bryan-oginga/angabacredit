from django.urls import path
from dashboard.views.dashboard import dashboard_view
from dashboard.views.members import members_list,inactive_members
from dashboard.views.loans import loan_application_list,loan_product_list,pending_loan_applications,overdue_loans
from dashboard.views.payments import AllTransactionsView, DisbursedTransactionsView, RepaymentTransactionsView
from dashboard.views.expense import ExpenseListView, AddExpenseView
from dashboard.views.reports import dashboard_report_view,loan_portfolio_view,revenue_report_view,expense_report_view



app_name = "dashboard"

urlpatterns = [
    path("", dashboard_view, name="dashboard"),
    path("members/", members_list, name="members_list"),
    path("members/inactive/", inactive_members, name="inactive_members"),
    path("loan-applications/",loan_application_list, name="loan_application_list"), 
    path("loan-products/",loan_product_list, name="loan_product_list"), 
    path("loan-applications/pending/", pending_loan_applications, name="pending_loan_applications"),
    path("loans/overdue/", overdue_loans, name="overdue_loans"),
    path("transactions/all/",AllTransactionsView.as_view(), name="all_transactions"),
    path("transactions/disbursed/", DisbursedTransactionsView.as_view(), name="disbursed_transactions"),
    path("transactions/repayments/", RepaymentTransactionsView.as_view(), name="repayment_transactions"),
    path("expenses/", ExpenseListView.as_view(), name="expense_list"),
    path("expenses/add/", AddExpenseView.as_view(), name="add_expense"),
    path("reports/", dashboard_report_view, name="dashboard_reports"),
    path("reports/loan-portfolio/", loan_portfolio_view, name="loan_portfolio_report"),
    path("reports/revenue/", revenue_report_view, name="revenue_report"),
    path("reports/expenses/", expense_report_view, name="expense_report"),
]
