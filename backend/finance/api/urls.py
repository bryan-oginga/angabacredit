from django.urls import path
from finance.api.views.general_ledger_view import GeneralLedgerListAPIView
from finance.api.views.repayments_view import RepaymentListAPIView
from finance.api.views.disbursements_view import DisbursementListAPIView
from finance.api.views.all_transctions_view import AllTransactionsView
from finance.api.views.table_export_view import TableExportView
from finance.api.views.reconciliation_views import (
    ActionDecisionView, ActionsView, BalancesView, MemberLookupView, ReconciliationSettingsView,
    ReconciliationSummaryView, RepaymentsView, UnmatchedDetailView, UnmatchedListView,
)
from finance.api.views.member_account_views import (
    AccountTypeDetailView, AccountTypeListView, MemberAccountsView,
)
from finance.api.views.accounting_views import (
    AccountingStatusView, AccountLedgerView, BalanceSheetView, CashFlowView, ChartOfAccountsView,
    IncomeStatementView, JournalView, TrialBalanceView,
    AccountCreateView, AccountDetailView, CapitalView, ManualJournalView, PostingFailuresView, ReverseEntryView,
    TransferView,
)


urlpatterns = [
    path("general-ledger/", GeneralLedgerListAPIView.as_view(), name="general-ledger"),
    path("repayments/", RepaymentListAPIView.as_view(), name="repayments"),
    path("disbursements/", DisbursementListAPIView.as_view(), name="disbursements"),
    path("all-transactions/", AllTransactionsView.as_view(), name="all-transactions"),
    path("export-table/", TableExportView.as_view(), name="export-table"),

    # Double-entry statements (Pro)
    # Member accounts (Repossession, … — paid in as <ID>#<code>)
    path("account-types/", AccountTypeListView.as_view(), name="account-types"),
    path("account-types/<int:pk>/", AccountTypeDetailView.as_view(), name="account-type-detail"),
    path("member-accounts/<int:member_id>/", MemberAccountsView.as_view(), name="member-accounts"),

    # Reconciliation
    path("reconciliation/summary/", ReconciliationSummaryView.as_view(), name="recon-summary"),
    path("reconciliation/unmatched/", UnmatchedListView.as_view(), name="recon-unmatched"),
    path("reconciliation/unmatched/<int:pk>/", UnmatchedDetailView.as_view(), name="recon-unmatched-detail"),
    path("reconciliation/members/", MemberLookupView.as_view(), name="recon-members"),
    path("reconciliation/balances/", BalancesView.as_view(), name="recon-balances"),
    path("reconciliation/repayments/", RepaymentsView.as_view(), name="recon-repayments"),
    path("reconciliation/actions/", ActionsView.as_view(), name="recon-actions"),
    path("reconciliation/actions/<int:pk>/<str:decision>/", ActionDecisionView.as_view(), name="recon-action-decision"),
    path("reconciliation/settings/", ReconciliationSettingsView.as_view(), name="recon-settings"),
    path("accounting/status/", AccountingStatusView.as_view(), name="accounting-status"),
    path("accounting/trial-balance/", TrialBalanceView.as_view(), name="accounting-trial-balance"),
    path("accounting/balance-sheet/", BalanceSheetView.as_view(), name="accounting-balance-sheet"),
    path("accounting/income-statement/", IncomeStatementView.as_view(), name="accounting-income-statement"),
    path("accounting/cash-flow/", CashFlowView.as_view(), name="accounting-cash-flow"),
    path("accounting/accounts/", ChartOfAccountsView.as_view(), name="accounting-accounts"),
    path("accounting/ledger/<str:code>/", AccountLedgerView.as_view(), name="accounting-ledger"),
    path("accounting/journal/", JournalView.as_view(), name="accounting-journal"),
    path("accounting/journal/manual/", ManualJournalView.as_view(), name="accounting-journal-manual"),
    path("accounting/journal/<int:pk>/reverse/", ReverseEntryView.as_view(), name="accounting-journal-reverse"),
    path("accounting/posting-failures/", PostingFailuresView.as_view(), name="accounting-posting-failures"),
    path("accounting/posting-failures/retry/", PostingFailuresView.as_view(), name="accounting-posting-failures-retry"),
    path("accounting/accounts/new/", AccountCreateView.as_view(), name="accounting-account-create"),
    path("accounting/accounts/<str:code>/", AccountDetailView.as_view(), name="accounting-account-detail"),
    path("accounting/transfers/", TransferView.as_view(), name="accounting-transfer"),
    path("accounting/capital/", CapitalView.as_view(), name="accounting-capital"),


]