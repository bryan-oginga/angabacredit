from django.urls import path
from loans.api.views.loan_products import AddLoanProductCreateView
from loans.api.views.loan_products import LoanProductListView, LoanProductDetailView, UpdateLoanProductView
from loans.api.views.loan_applications import AddLoanApplicationCreateView
from loans.api.views.loan_applications import LoanApplicationsListView
from loans.api.views.loan_application_detail import LoanApplicationDetailView
from loans.api.views.loan_approval import ApproveLoanAPIView
from loans.api.views.loan_disbursement import DisburseLoanAPIView
from loans.api.views.loan_rollover import RolloverLoanAPIView
from loans.api.views.loan_early_repayment import EarlyRepaymentDiscountAPIView
from loans.api.views.loan_update_delete import LoanApplicationUpdateDeleteView   # ← ADD THIS
from loans.api.views.loan_reports import (
    LoanBookReportView,
    CollectionsReportView,
    ArrearsReportView,
    LoanSummaryReportView,
)

app_name = 'loans'

urlpatterns = [
    # ── Products ───────────────────────────────────────────────────────────────
    path('loan-products/add/',              AddLoanProductCreateView.as_view(),  name='loan-product-create'),
    path('loan-products/',                  LoanProductListView.as_view(),        name='loan-product-list'),
    path('loan-products/<int:id>/',         LoanProductDetailView.as_view(),      name='loan-product-detail'),
    path('loan-products/<int:id>/update/',  UpdateLoanProductView.as_view(),      name='loan-product-update'),

    # ── Applications ───────────────────────────────────────────────────────────
    path('loan-applications/add/',          AddLoanApplicationCreateView.as_view(), name='loan-application-create'),
    path('loan-applications/',              LoanApplicationsListView.as_view(),     name='loan-application-list'),
    path('loan-applications/rollover/',     RolloverLoanAPIView.as_view(),          name='loan-application-rollover'),

    # ⚠️  IMPORTANT: specific paths (edit, approve, disburse) MUST come
    #     before the generic <int:id>/ catch-all, otherwise Django matches
    #     the catch-all first and the specific views never run.
    path('loan-applications/<int:pk>/edit/',     LoanApplicationUpdateDeleteView.as_view(),  name='loan-application-edit'),    # ← NEW
    path('loan-applications/<int:pk>/approve/',  ApproveLoanAPIView.as_view(),               name='loan-application-approve'),
    path('loan-applications/<int:pk>/disburse/', DisburseLoanAPIView.as_view(),              name='loan-application-disburse'),
    path('loan-applications/<int:pk>/early-repayment-discount/', EarlyRepaymentDiscountAPIView.as_view(), name='loan-application-early-repayment-discount'),

    # Generic detail — LAST so it doesn't swallow the paths above
    path('loan-applications/<int:id>/',     LoanApplicationDetailView.as_view(),    name='loan-application-detail'),

    # ── Reports ────────────────────────────────────────────────────────────────
    path('reports/loan-book/',   LoanBookReportView.as_view(),    name='report-loan-book'),
    path('reports/collections/', CollectionsReportView.as_view(), name='report-collections'),
    path('reports/arrears/',     ArrearsReportView.as_view(),     name='report-arrears'),
    path('reports/summary/',     LoanSummaryReportView.as_view(), name='report-summary'),
]