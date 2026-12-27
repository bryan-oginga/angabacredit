from loans.api.views.collateral_actions import (
    BuyBackDecisionView, BuyBackListView, CollateralBuyBackQuoteView, CollateralBuyBackRequestView,
    CollateralRepossessView, CollateralSellView,
)
from loans.api.views.disbursement_correction import CorrectDisbursementView, UndoDisbursementView
from loans.api.views.loan_maturity import LoanMaturityActionView
from django.urls import path
from loans.api.views.loan_products import AddLoanProductCreateView
from loans.api.views.loan_products import LoanProductListView, LoanProductDetailView, UpdateLoanProductView
from loans.api.views.loan_applications import AddLoanApplicationCreateView
from loans.api.views.loan_applications import LoanApplicationsListView, LoanApplicationsExportView
from loans.api.views.loan_application_detail import LoanApplicationDetailView
from loans.api.views.loan_approval import ApproveLoanAPIView
from loans.api.views.loan_disbursement import DisburseLoanAPIView
from loans.api.views.retry_disbursement import RetryDisbursementAPIView
from loans.api.views.loan_rollover import RolloverLoanAPIView
from loans.api.views.loan_early_repayment import EarlyRepaymentDiscountAPIView
from loans.api.views.loan_update_delete import LoanApplicationUpdateDeleteView
from loans.api.views.manual_repayment import ManualRepaymentAPIView
from loans.api.views.follow_ups import FollowUpListView
from loans.api.views.collections_summary import CollectionsSummaryView
from loans.api.views.repayment_approvals import (
    ActionApprovalListView, ApprovalCountsView, ApproveActionView, ApprovePendingRepaymentView,
    PendingRepaymentListView, RejectActionView, RejectPendingRepaymentView,
)
from loans.api.views.loan_correction import ReturnForCorrectionAPIView
from loans.api.views.loan_review_reject import RejectLoanAPIView, FlagLoanForReviewAPIView
from loans.api.views.loan_reports import (
    LoanBookReportView,
    CollectionsReportView,
    ArrearsReportView,
    LoanSummaryReportView,
)
from loans.api.views.loan_repayment_list import LoanRepaymentListView
from loans.api.views.loan_transactions import LoanTransactionListView
from loans.api.views.loan_officer_assignment import AssignLoanOfficerAPIView
from loans.api.views.loan_calculator import LoanCalculationPreviewView, LoanQuoteEmailView, LoanSolveAmountView, ProductSchedulePreviewView
from loans.api.views.loan_bulk_import import LoanBulkImportView, LoanBulkImportTemplateView
from loans.api.views.payment_upload import PaymentUploadView, PaymentUploadTemplateView
from loans.api.views.staff_stk_push import StaffSTKPushView, StaffSTKStatusView
from loans.api.views.agreement import LoanAgreementView, AgreementPlaceholdersView
from loans.api.views.receipt import PaymentReceiptView
from loans.api.views.penalty_waiver import LoanChargeView, LoanPenaltiesView, WaivePenaltiesView
from loans.api.views.collection_sheets import CollectionSheetView, CollectionSheetReminderView
from loans.api.views.calendar import LoanCalendarView, CalendarEventCreateView, CalendarEventDetailView
from loans.api.views.portfolio_reports import PortfolioReportView
from loans.api.views.executive_analytics import ExecutiveAnalyticsView
from loans.api.views.loan_write_off import WriteOffLoanAPIView
from loans.api.views.sub_statuses import LoanSubStatusListView, LoanSubStatusDetailView, LoanSubStatusSetView, LoanProductChangeView
from loans.api.views.upfront_fee import UpfrontFeeView
from loans.api.views.penalty_rules import PenaltyRuleListCreateView, PenaltyRuleDetailView
from loans.api.views.settlement import SettlementQuoteView, SettlementView, SettlementCancelView
from loans.api.views.collateral_register import CollateralRegisterView
from loans.api.views.loan_extension import LoanExtensionView
from loans.api.views.loan_restructure import LoanRestructureView
from loans.api.views.checkoff import (
    EmployerListCreateView, EmployerDetailView, EmployerMonthView, IncomingView, ReceiveIncomingView,
    RemittanceCreateView, RemittanceDetailView, RemittanceAllocateView,
)
from loans.api.views.custom_fields import (
    CustomFieldListCreateView, CustomFieldDetailView, ProductTemplateListView, ApplyTemplateView,
    ProductFormView, LoanCustomFieldsView, LoanPayeeView, CollateralTypeListView, CollateralTypeDetailView,
    ProductCategoryListView, ProductCategoryDetailView,
)
from loans.api.views.loan_records import (
    LoanNoteListCreateView, LoanCollateralListCreateView, LoanCollateralDetailView,
    LoanDocumentListCreateView, LoanDocumentDetailView,
)


urlpatterns = [
    path('loan-products/add/', AddLoanProductCreateView.as_view(), name='loan-product-create'),
    path('loan-products/', LoanProductListView.as_view(), name='loan-product-list'),
    path('loan-products/preview-schedule/', ProductSchedulePreviewView.as_view(), name='loan-product-preview-schedule'),
    path('loan-applications/add/', AddLoanApplicationCreateView.as_view(), name='loan-application-create'),
    path('loan-applications/calculate-preview/', LoanCalculationPreviewView.as_view(), name='loan-application-calculate-preview'),
    path('loan-applications/solve-amount/', LoanSolveAmountView.as_view(), name='loan-application-solve-amount'),
    path('loan-applications/quote-email/', LoanQuoteEmailView.as_view(), name='loan-application-quote-email'),
    path('loan-applications/export/', LoanApplicationsExportView.as_view(), name='loan-application-export'),
    path('collateral-register/', CollateralRegisterView.as_view(), name='collateral-register'),
    path('loan-applications/', LoanApplicationsListView.as_view(), name='loan-application-list'),
    path('loan-applications/rollover/', RolloverLoanAPIView.as_view(), name='loan-application-rollover'),
    path('loan-applications/<int:id>/', LoanApplicationDetailView.as_view(), name='loan-application-detail'),
    path('loan-applications/<int:pk>/approve/', ApproveLoanAPIView.as_view(), name='loan-application-approve'),
    path('loan-applications/<int:pk>/disburse/', DisburseLoanAPIView.as_view(), name='loan-application-disburse'),
    path('loan-applications/<int:pk>/retry-disbursement/', RetryDisbursementAPIView.as_view(), name='loan-application-retry-disbursement'),
    path('loan-applications/<int:pk>/repay/', ManualRepaymentAPIView.as_view(), name='loan-application-manual-repayment'),
    path('loan-applications/<int:pk>/upfront-fee/', UpfrontFeeView.as_view(), name='loan-application-upfront-fee'),
    path('repayment-approvals/', PendingRepaymentListView.as_view(), name='repayment-approval-list'),
    path('repayment-approvals/<int:pk>/approve/', ApprovePendingRepaymentView.as_view(), name='repayment-approval-approve'),
    path('repayment-approvals/<int:pk>/reject/', RejectPendingRepaymentView.as_view(), name='repayment-approval-reject'),
    path('action-approvals/', ActionApprovalListView.as_view(), name='action-approval-list'),
    path('action-approvals/<int:pk>/approve/', ApproveActionView.as_view(), name='action-approval-approve'),
    path('action-approvals/<int:pk>/reject/', RejectActionView.as_view(), name='action-approval-reject'),
    path('approvals/counts/', ApprovalCountsView.as_view(), name='approval-counts'),
    path('follow-ups/', FollowUpListView.as_view(), name='loan-follow-ups'),
    path('collections-summary/', CollectionsSummaryView.as_view(), name='loan-collections-summary'),
    path('loan-applications/<int:pk>/stk-push/', StaffSTKPushView.as_view(), name='loan-application-stk-push'),
    path('stk-push/<uuid:id>/status/', StaffSTKStatusView.as_view(), name='loan-stk-push-status'),
    path('payment-upload/', PaymentUploadView.as_view(), name='loan-payment-upload'),
    path('payment-upload/template/', PaymentUploadTemplateView.as_view(), name='loan-payment-upload-template'),
    path('loan-applications/<int:pk>/early-repayment-discount/', EarlyRepaymentDiscountAPIView.as_view(), name='loan-application-early-repayment-discount'),
    path('loan-applications/<int:pk>/reject/', RejectLoanAPIView.as_view(), name='loan-application-reject'),
    path('loan-applications/<int:pk>/return-for-correction/', ReturnForCorrectionAPIView.as_view(), name='loan-application-return-for-correction'),
    path('loan-applications/<int:pk>/write-off/', WriteOffLoanAPIView.as_view(), name='loan-application-write-off'),
    path('loan-applications/<int:pk>/sub-status/', LoanSubStatusSetView.as_view(), name='loan-application-sub-status'),
    path('loan-applications/<int:pk>/product/', LoanProductChangeView.as_view(), name='loan-application-product'),
    path('loan-applications/<int:pk>/extend/', LoanExtensionView.as_view(), name='loan-application-extend'),
    path('loan-applications/<int:pk>/restructure/', LoanRestructureView.as_view(), name='loan-application-restructure'),
    path('sub-statuses/', LoanSubStatusListView.as_view(), name='loan-sub-status-list'),
    path('sub-statuses/<int:pk>/', LoanSubStatusDetailView.as_view(), name='loan-sub-status-detail'),
    path('loan-applications/<int:pk>/disbursement/', CorrectDisbursementView.as_view(), name='loan-correct-disbursement'),
    path('loan-applications/<int:pk>/disbursement/undo/', UndoDisbursementView.as_view(), name='loan-undo-disbursement'),
    path('loan-applications/<int:pk>/maturity-action/', LoanMaturityActionView.as_view(), name='loan-maturity-action'),
    path('loan-applications/<int:pk>/flag-review/', FlagLoanForReviewAPIView.as_view(), name='loan-application-flag-review'),
    path('loan-applications/<int:pk>/assign-officer/', AssignLoanOfficerAPIView.as_view(), name='loan-application-assign-officer'),
    path('loan-applications/<int:pk>/notes/', LoanNoteListCreateView.as_view(), name='loan-application-notes'),
    path('loan-applications/<int:pk>/settlement/', SettlementView.as_view(), name='loan-application-settlement'),
    path('loan-applications/<int:pk>/settlement/quote/', SettlementQuoteView.as_view(), name='loan-application-settlement-quote'),
    path('loan-applications/<int:pk>/settlement/cancel/', SettlementCancelView.as_view(), name='loan-application-settlement-cancel'),
    path('loan-applications/<int:pk>/collateral/', LoanCollateralListCreateView.as_view(), name='loan-application-collateral'),
    path('loan-applications/<int:pk>/collateral/<int:cid>/', LoanCollateralDetailView.as_view(), name='loan-application-collateral-detail'),
    path('loan-applications/<int:pk>/collateral/<int:cid>/repossess/', CollateralRepossessView.as_view(), name='collateral-repossess'),
    path('loan-applications/<int:pk>/collateral/<int:cid>/sell/', CollateralSellView.as_view(), name='collateral-sell'),
    path('loan-applications/<int:pk>/collateral/<int:cid>/buy-back/quote/', CollateralBuyBackQuoteView.as_view(), name='collateral-buyback-quote'),
    path('loan-applications/<int:pk>/collateral/<int:cid>/buy-back/', CollateralBuyBackRequestView.as_view(), name='collateral-buyback'),
    path('collateral-buy-backs/', BuyBackListView.as_view(), name='collateral-buyback-list'),
    path('collateral-buy-backs/<int:pk>/<str:action>/', BuyBackDecisionView.as_view(), name='collateral-buyback-decision'),
    path('loan-applications/<int:pk>/documents/', LoanDocumentListCreateView.as_view(), name='loan-application-documents'),
    path('documents/<int:doc_id>/', LoanDocumentDetailView.as_view(), name='loan-document'),
    path('documents/<int:doc_id>/download/', LoanDocumentDetailView.as_view(), name='loan-document-download'),
    path('loan-products/<int:id>/', LoanProductDetailView.as_view(), name='loan-product-detail'),
    path('loan-products/<int:id>/update/', UpdateLoanProductView.as_view(), name='loan-product-update'),
    path('loan-products/<int:id>/penalty-rules/', PenaltyRuleListCreateView.as_view(), name='loan-product-penalty-rules'),
    path('loan-products/<int:id>/penalty-rules/<int:rid>/', PenaltyRuleDetailView.as_view(), name='loan-product-penalty-rule'),
    path('loan-products/<int:id>/apply-template/', ApplyTemplateView.as_view(), name='loan-product-apply-template'),
    path('loan-products/<int:id>/form/', ProductFormView.as_view(), name='loan-product-form'),
    path('loan-products/<int:id>/categories/', ProductCategoryListView.as_view(), name='loan-product-categories'),
    path('product-categories/<int:pk>/', ProductCategoryDetailView.as_view(), name='loan-product-category-detail'),
    path('product-templates/', ProductTemplateListView.as_view(), name='loan-product-templates'),
    path('checkoff/employers/', EmployerListCreateView.as_view(), name='checkoff-employers'),
    path('checkoff/employers/<int:pk>/', EmployerDetailView.as_view(), name='checkoff-employer'),
    path('checkoff/employers/<int:pk>/month/', EmployerMonthView.as_view(), name='checkoff-employer-month'),
    path('checkoff/incoming/', IncomingView.as_view(), name='checkoff-incoming'),
    path('checkoff/incoming/<int:pk>/receive/', ReceiveIncomingView.as_view(), name='checkoff-receive'),
    path('checkoff/remittances/', RemittanceCreateView.as_view(), name='checkoff-remittances'),
    path('checkoff/remittances/<int:pk>/', RemittanceDetailView.as_view(), name='checkoff-remittance'),
    path('checkoff/remittances/<int:pk>/allocate/', RemittanceAllocateView.as_view(), name='checkoff-allocate'),
    path('collateral-types/', CollateralTypeListView.as_view(), name='collateral-type-list'),
    path('collateral-types/<int:pk>/', CollateralTypeDetailView.as_view(), name='collateral-type-detail'),
    path('custom-fields/', CustomFieldListCreateView.as_view(), name='custom-field-list'),
    path('custom-fields/<int:pk>/', CustomFieldDetailView.as_view(), name='custom-field-detail'),
    path('loan-applications/<int:pk>/custom-fields/', LoanCustomFieldsView.as_view(), name='loan-application-custom-fields'),
    path('loan-applications/<int:pk>/payee/', LoanPayeeView.as_view(), name='loan-application-payee'),
    path('loan-applications/<int:pk>/agreement/', LoanAgreementView.as_view(), name='loan-application-agreement'),
    path('agreement-placeholders/', AgreementPlaceholdersView.as_view(), name='loan-agreement-placeholders'),
    path('receipts/<int:ledger_id>/', PaymentReceiptView.as_view(), name='loan-payment-receipt'),
    path('loan-applications/<int:pk>/penalties/', LoanPenaltiesView.as_view(), name='loan-application-penalties'),
    path('loan-applications/<int:pk>/penalties/waive/', WaivePenaltiesView.as_view(), name='loan-application-penalties-waive'),
    path('loan-applications/<int:pk>/charges/', LoanChargeView.as_view(), name='loan-application-charges'),
    path('loan-applications/<int:pk>/edit/', LoanApplicationUpdateDeleteView.as_view(), name='loan-application-update-delete'),
    path('calendar/', LoanCalendarView.as_view(), name='loan-calendar'),
    path('calendar/events/', CalendarEventCreateView.as_view(), name='calendar-event-create'),
    path('calendar/events/<int:pk>/', CalendarEventDetailView.as_view(), name='calendar-event-detail'),
    path('collection-sheets/<str:sheet>/', CollectionSheetView.as_view(), name='collection-sheet'),
    path('collection-sheets/<str:sheet>/send-sms/', CollectionSheetReminderView.as_view(), name='collection-sheet-send-sms'),
    path('bulk-import/<str:kind>/', LoanBulkImportView.as_view(), name='loan-bulk-import'),
    path('bulk-import/<str:kind>/template/', LoanBulkImportTemplateView.as_view(), name='loan-bulk-import-template'),
    path('repayments/', LoanRepaymentListView.as_view(), name='loan-repayment-list'),
    path('transactions/', LoanTransactionListView.as_view(), name='loan-transaction-list'),
    # ── Reports ────────────────────────────────────────────────────────────────
    path('reports/loan-book/',   LoanBookReportView.as_view(),    name='report-loan-book'),
    path('reports/collections/', CollectionsReportView.as_view(), name='report-collections'),
    path('reports/arrears/',     ArrearsReportView.as_view(),     name='report-arrears'),
    path('reports/summary/',     LoanSummaryReportView.as_view(), name='report-summary'),
    path('reports/pack/<str:report>/', PortfolioReportView.as_view(), name='report-pack'),
    path('reports/executive/', ExecutiveAnalyticsView.as_view(), name='report-executive'),
]
