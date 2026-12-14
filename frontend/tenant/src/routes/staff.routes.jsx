import { Navigate, Route, useParams } from 'react-router-dom';
import StaffDashboardLayout from '@/layouts/StaffDashboardLayout';
import { RoleGuard } from '@/guards/RoleGuard';
import { PermissionGuard } from '@/guards/PermissionGuard';

// Core
import StaffDashboardPage from '@/pages/staff/StaffDashboardPage';
import MyPerformancePage from '@/pages/staff/staff/MyPerformancePage';
import CommissionsPage from '@/pages/staff/commissions/CommissionsPage';
import MyCommissionsPage from '@/pages/staff/commissions/MyCommissionsPage';
import PayrollRunsPage from '@/pages/staff/payroll/PayrollRunsPage';
import PayrollRunDetailPage from '@/pages/staff/payroll/PayrollRunDetailPage';
import EmployeesPage from '@/pages/staff/payroll/EmployeesPage';
import EmployeeFormPage from '@/pages/staff/payroll/EmployeeFormPage';
import EmployeeDetailPage from '@/pages/staff/payroll/EmployeeDetailPage';
import MyPayslipsPage from '@/pages/staff/payroll/MyPayslipsPage';
// HR and Shareholders (Angaba: hrm and shareholders apps)
import HrOverviewPage from '@/pages/staff/hrm/HrOverviewPage';
import LeaveRequestsPage from '@/pages/staff/hrm/LeaveRequestsPage';
import HrRecordsPage from '@/pages/staff/hrm/HrRecordsPage';
import HrSettingsPage from '@/pages/staff/hrm/HrSettingsPage';
import MyHrPage from '@/pages/staff/hrm/MyHrPage';
import ShareholdersPage from '@/pages/staff/shareholders/ShareholdersPage';
import ShareholderFormPage from '@/pages/staff/shareholders/ShareholderFormPage';
import ShareholderDetailPage from '@/pages/staff/shareholders/ShareholderDetailPage';
import DividendsPage from '@/pages/staff/shareholders/DividendsPage';
import DividendDetailPage from '@/pages/staff/shareholders/DividendDetailPage';
import PayoutsPage from '@/pages/staff/shareholders/PayoutsPage';
import PayoutDetailPage from '@/pages/staff/shareholders/PayoutDetailPage';
import ProfilePage from '@/pages/staff/profile/ProfilePage';
import SupportPage from '@/pages/staff/support/SupportPage';

// Members
import MembersList from '@/pages/staff/members/Members';
import AddMember from '@/pages/staff/members/AddMember';
import MemberDetail from '@/pages/staff/members/MemberDetailPage';
import UpdateMember from '@/pages/staff/members/MemberUpdatePage';
import LoanScheduleDetail from '@/pages/staff/members/LoanSchedulePage';
import ClientStatementPage from '@/pages/staff/members/ClientStatement';
import LoanStatementPage from '@/pages/staff/loans/LoanStatement';
import LoanAgreementPage from '@/pages/staff/loans/LoanAgreement';
import PaymentReceiptPage from '@/pages/staff/loans/PaymentReceipt';

// Loans
import LoanApplications from '@/pages/staff/loans/LoanApplicationsPage';
import LoanApplicationDetail from '@/pages/staff/loans/LoanDetailPage';
import AddLoanApplication from '@/pages/staff/loans/AddLoanApplication';
import LoanProducts from '@/pages/staff/loans/LoanProducts';
import ImportLoanBook from '@/pages/staff/loans/ImportLoanBook';
import CheckoffPage from '@/pages/staff/loans/CheckoffPage';
import LoanCalendar from '@/pages/staff/loans/LoanCalendar';
import LoanCalculator from '@/pages/staff/loans/LoanCalculator';
import AddLoanProduct from '@/pages/staff/loans/AddLoanProduct';
import UpdateLoanProduct from '@/pages/staff/loans/UpdateLoanProduct';
import EditLoanApplication from '@/pages/staff/loans/UpdateLoanApplication';

import ReportsOverview    from "@/pages/staff/reports/ReportsOverview";
import LoanBookReport     from "@/pages/staff/reports/LoanBookReport";
import ClosedLoansReport  from "@/pages/staff/reports/ClosedLoansReport";
import CollectionsReport  from "@/pages/staff/reports/CollectionsReport";
import StaffPerformanceReport from "@/pages/staff/reports/StaffPerformanceReport";
import CollectionSheets from "@/pages/staff/reports/CollectionSheets";

// Messages (bulk SMS)
import BulkSMSPage from "@/pages/staff/messages/BulkSMSPage";
import SentMessagesPage from "@/pages/staff/messages/SentMessagesPage";
import CampaignDetailPage from "@/pages/staff/messages/CampaignDetailPage";
import SMSTemplatesPage from "@/pages/staff/messages/SMSTemplatesPage";
import PackReport from "@/pages/staff/reports/PackReport";
import ExecutiveAnalytics from "@/pages/staff/reports/ExecutiveAnalytics";

// Finance
import AllTransactions from '@/pages/staff/finance/TransactionsPage';
import LoanDisbursements from '@/pages/staff/finance/LoanDisbursementsPage';
import LoanRepayments from '@/pages/staff/finance/LoanRepaymentsPage';
import CollateralRegisterPage from '@/pages/staff/loans/CollateralRegisterPage';
import RepaymentApprovalsPage from '@/pages/staff/finance/RepaymentApprovalsPage';

// Accounting
import LoanLedger from '@/pages/staff/accounting/LoanLedger';
import Reconciliation from '@/pages/staff/accounting/Reconciliation';
import MemberLedger from '@/pages/staff/accounting/MemberLedger';
import ProfitAndLoss from '@/pages/staff/accounting/ProfitAndLoss';
import ExpensesPage from '@/pages/staff/accounting/ExpensesPage';
import OtherIncomePage from '@/pages/staff/accounting/OtherIncomePage';
import {
  BooksAccounts, BooksBalanceSheet, BooksCashFlow, BooksIncomeStatement, BooksJournal, BooksLedger,
  BooksTrialBalance,
} from '@/pages/staff/accounting/books/BooksPages';
import { BankingPage, ManualJournalPage } from '@/pages/staff/accounting/books/BooksActions';

// Groups
import AllGroups from '@/pages/staff/groups/AllGroups';
import AddGroup from '@/pages/staff/groups/AddGroup';
import GroupDetail from '@/pages/staff/groups/GroupDetail';

// Documents
import DocumentsPage from '@/pages/staff/documents/DocumentsPage';

// Insights
import FinancialInsight from '@/pages/staff/insights/FinancialInsight';
import IdentityInsight from '@/pages/staff/insights/IdentityInsight';

// Billing
import BillingPage from '@/pages/staff/billing/BillingPage';
import InvoiceDetailPage from '@/pages/staff/billing/InvoiceDetailPage';

// Audits
import AccessLogs from '@/pages/staff/audits/AcessLogs';
import AuditLogs from '@/pages/staff/audits/AuditLog';
import ActivityLog from '@/pages/staff/audits/ActivityLog';
import ComplianceReport from '@/pages/staff/audits/ComplianceReport';

// Reports
import LoanApplicationReport from '@/pages/staff/reports/LoanapplicationReport';
import LoanPortfolioReport from '@/pages/staff/reports/LoanportfolioReport';
import LoanRepaymentReport from '@/pages/staff/reports/LoanrepaymentReport';
import LoanDisbursementReport from '@/pages/staff/reports/LoandisbursementReport';

// Admin-only imports
import StaffList from '@/pages/staff/staff/StaffList';
import AddStaff from '@/pages/staff/staff/AddStaff';
import UpdateStaff from '@/pages/staff/staff/UpdateStaffPage';
import StaffDetail from '@/pages/staff/staff/StaffDetailPage';
import BranchesPage from '@/pages/staff/branches/BranchesPage';
import OrganizationSettingsPage from '@/pages/staff/settings/OrganizationSettings';
import OrganizationSettingsModal from '@/pages/staff/settings/OrganizationSettingsModal';
import MpesaConfig from '@/pages/staff/integrations/MpesaConfigPage';
import MpesaConfigModal from '@/pages/staff/integrations/MpesaConfigModal';
import BankConfig from '@/pages/staff/integrations/BankConfig';
import CrbConfig from '@/pages/staff/integrations/CrbConfig';
import KopoKopoConfig from '@/pages/staff/integrations/KopoKopoConfig';
import SMSConfig from '@/pages/staff/integrations/SMSConfig';
import SMSConfigModal from '@/pages/staff/integrations/SMSConfigModal';
import USSDConfig from '@/pages/staff/integrations/USSDConfig';
import USSDConfigModal from '@/pages/staff/integrations/USSDModal';
import PartnerApiPage from '@/pages/staff/integrations/PartnerApiPage';
import AutomationsPage from '@/pages/staff/automations/AutomationsPage';
import AutomationsModal from '@/pages/staff/automations/AutomationsModal';

const AdminRoute = ({ children }) => (
  <RoleGuard allowedRoles={['business_admin']} fallbackPath="/unauthorized">
    {children}
  </RoleGuard>
);

// Pages tied to a module in the staff permissions (PERMISSION_CATALOG) —
// the same grants the API enforces, so the page and its data agree.
const Perm = ({ perm, children }) => (
  <PermissionGuard permission={perm} fallbackPath="/unauthorized">
    {children}
  </PermissionGuard>
);

// Each report has its own permission (reports.<key>); the pack reports' key is
// their slug with "-" → "_", and the CBK returns share "reports.cbk".
export const reportPerm = (slug) => `reports.${slug.startsWith('cbk-') ? 'cbk' : slug.replace(/-/g, '_')}`;
const PackPerm = ({ children, report }) => {
  const params = useParams();
  return <Perm perm={reportPerm(report || params.report || '')}>{children}</Perm>;
};

export const staffRoutes = (
  <Route element={<StaffDashboardLayout />}>
    <Route path="/dashboard" element={<StaffDashboardPage />} />
    <Route path="/my-performance" element={<MyPerformancePage />} />
    <Route path="/my-commissions" element={<MyCommissionsPage />} />
    <Route path="/commissions" element={<Perm perm="commissions.view"><CommissionsPage /></Perm>} />

    {/* Payroll */}
    <Route path="/my-payslips" element={<MyPayslipsPage />} />
    <Route path="/payroll" element={<Perm perm="payroll.view"><PayrollRunsPage /></Perm>} />
    <Route path="/payroll/runs/:id" element={<Perm perm="payroll.view"><PayrollRunDetailPage /></Perm>} />
    <Route path="/payroll/employees" element={<Perm perm="payroll.view"><EmployeesPage /></Perm>} />
    <Route path="/payroll/employees/add" element={<Perm perm="payroll.change"><EmployeeFormPage /></Perm>} />
    <Route path="/payroll/employees/:id" element={<Perm perm="payroll.view"><EmployeeDetailPage /></Perm>} />
    <Route path="/payroll/employees/:id/edit" element={<Perm perm="payroll.change"><EmployeeFormPage /></Perm>} />

    {/* HR */}
    <Route path="/my-leave" element={<MyHrPage />} />
    <Route path="/hr" element={<Perm perm="hrm.view"><HrOverviewPage /></Perm>} />
    <Route path="/hr/leave" element={<Perm perm="hrm.view"><LeaveRequestsPage /></Perm>} />
    <Route path="/hr/records" element={<Perm perm="hrm.view"><HrRecordsPage /></Perm>} />
    <Route path="/hr/settings" element={<Perm perm="hrm.view"><HrSettingsPage /></Perm>} />

    {/* Shareholders & dividends */}
    <Route path="/shareholders" element={<Perm perm="shareholders.view"><ShareholdersPage /></Perm>} />
    <Route path="/shareholders/add" element={<Perm perm="shareholders.change"><ShareholderFormPage /></Perm>} />
    <Route path="/shareholders/dividends" element={<Perm perm="shareholders.view"><DividendsPage /></Perm>} />
    <Route path="/shareholders/dividends/:id" element={<Perm perm="shareholders.view"><DividendDetailPage /></Perm>} />
    <Route path="/shareholders/payouts" element={<Perm perm="shareholders.view"><PayoutsPage /></Perm>} />
    <Route path="/shareholders/payouts/:id" element={<Perm perm="shareholders.view"><PayoutDetailPage /></Perm>} />
    <Route path="/shareholders/:id" element={<Perm perm="shareholders.view"><ShareholderDetailPage /></Perm>} />
    <Route path="/shareholders/:id/edit" element={<Perm perm="shareholders.change"><ShareholderFormPage /></Perm>} />

    {/* Members */}
    <Route path="/members" element={<MembersList />} />
    <Route path="/members/add" element={<Perm perm="members.add"><AddMember /></Perm>} />
    <Route path="/members/:member_id/detail" element={<MemberDetail />} />
    <Route path="/members/:id/update" element={<UpdateMember />} />
    <Route path="/members/:member_id/loans/:loan_id/loan-detail" element={<LoanScheduleDetail />} />
    <Route path="/members/:memberId/statement" element={<ClientStatementPage />} />

    {/* Loans */}
    <Route path="/loan-applications" element={<LoanApplications />} />
    <Route path="/loan-applications/:id" element={<LoanApplicationDetail />} />
    <Route path="/loan-applications/add" element={<Perm perm="loans.add"><AddLoanApplication /></Perm>} />
    <Route path="/loans/import" element={<Perm perm="loans.import"><ImportLoanBook /></Perm>} />
    <Route path="/loans/checkoff" element={<Perm perm="loans.view"><CheckoffPage /></Perm>} />
    <Route path="/loans/collateral" element={<Perm perm="loans.view"><CollateralRegisterPage /></Perm>} />
    <Route path="/collection-sheets" element={<Perm perm="collection_sheets.view"><CollectionSheets /></Perm>} />

    {/* Messages (bulk SMS) */}
    <Route path="/messages" element={<Navigate to="/messages/sent" replace />} />
    <Route path="/messages/send" element={<Perm perm="messaging.send"><BulkSMSPage /></Perm>} />
    <Route path="/messages/sent" element={<Perm perm="messaging.view"><SentMessagesPage /></Perm>} />
    <Route path="/messages/sent/:id" element={<Perm perm="messaging.view"><CampaignDetailPage /></Perm>} />
    <Route path="/messages/templates" element={<Perm perm="messaging.view"><SMSTemplatesPage /></Perm>} />
    <Route path="/calendar" element={<Perm perm="loans.view"><LoanCalendar /></Perm>} />
    <Route path="/loan-calculator" element={<Perm perm="loan_products.view"><LoanCalculator /></Perm>} />
    <Route path="/loan-products" element={<LoanProducts />} />
    <Route path="/loan-products/add" element={<Perm perm="loan_products.add"><AddLoanProduct /></Perm>} />
    <Route path="/loan-products/:id/update" element={<Perm perm="loan_products.change"><UpdateLoanProduct /></Perm>} />  
    <Route path="/loan-applications/:id/edit" element={<EditLoanApplication />} />
    <Route path="/loan-applications/:loanId/statement" element={<LoanStatementPage />} />
    <Route path="/loan-applications/:loanId/agreement" element={<LoanAgreementPage />} />
    <Route path="/receipts/:ledgerId" element={<PaymentReceiptPage />} />
    <Route path="/members/:memberId/registration-fee/:paymentId/receipt" element={<PaymentReceiptPage />} />

    {/* Finance */}
    <Route path="/finance/all-transactions" element={<Perm perm="finance.view_all"><AllTransactions /></Perm>} />
    <Route path="/finance/money" element={<Navigate to="/finance/all-transactions" replace />} />
    <Route path="/finance/disbursements" element={<Perm perm="finance.view_disbursements"><LoanDisbursements /></Perm>} />
    <Route path="/finance/repayments" element={<Perm perm="finance.view_repayments"><LoanRepayments /></Perm>} />
    <Route path="/finance/approvals" element={<RepaymentApprovalsPage />} />
    <Route path="/finance/client-ledger" element={<Perm perm="finance.view_all"><MemberLedger /></Perm>} />
    <Route path="/finance/loan-ledger" element={<Perm perm="finance.view_all"><LoanLedger /></Perm>} />
    <Route path="/finance/expenses" element={<Perm perm="expenses.view"><ExpensesPage /></Perm>} />
    <Route path="/finance/other-income" element={<Perm perm="expenses.view"><OtherIncomePage /></Perm>} />
    <Route path="/finance/reconciliation" element={<Perm perm="reconciliation.view"><Reconciliation /></Perm>} />

    {/* Old addresses — pages moved to Finance / Reports; keep bookmarks working */}
    <Route path="/accounting/general-ledger" element={<Navigate to="/finance/client-ledger" replace />} />
    <Route path="/accounting/members-ledger" element={<Navigate to="/finance/client-ledger" replace />} />
    <Route path="/accounting/loan-ledger" element={<Navigate to="/finance/loan-ledger" replace />} />
    <Route path="/accounting/expenses" element={<Navigate to="/finance/expenses" replace />} />
    <Route path="/accounting/reconciliation" element={<Navigate to="/finance/reconciliation" replace />} />
    <Route path="/accounting/profit-and-loss" element={<Navigate to="/reports/profit-and-loss" replace />} />
    <Route path="/accounting/chart-of-accounts" element={<Navigate to="/accounting/books/accounts" replace />} />

    {/* Accounting — the double-entry books */}
    <Route path="/accounting/books/accounts" element={<Perm perm="accounting.view"><BooksAccounts /></Perm>} />
    <Route path="/accounting/books/ledger/:code" element={<Perm perm="accounting.view"><BooksLedger /></Perm>} />
    <Route path="/accounting/books/trial-balance" element={<Perm perm="accounting.view"><BooksTrialBalance /></Perm>} />
    <Route path="/accounting/books/balance-sheet" element={<Perm perm="accounting.view"><BooksBalanceSheet /></Perm>} />
    <Route path="/accounting/books/income-statement" element={<Perm perm="accounting.view"><BooksIncomeStatement /></Perm>} />
    <Route path="/accounting/books/cash-flow" element={<Perm perm="accounting.view"><BooksCashFlow /></Perm>} />
    <Route path="/accounting/books/journal" element={<Perm perm="accounting.view"><BooksJournal /></Perm>} />
    <Route path="/accounting/books/manual-journal" element={<Perm perm="accounting.add"><ManualJournalPage /></Perm>} />
    <Route path="/accounting/books/banking" element={<Perm perm="accounting.view"><BankingPage /></Perm>} />

    {/* Groups */}
    <Route path="/groups" element={<Perm perm="groups.view"><AllGroups /></Perm>} />
    <Route path="/groups/add-group" element={<Perm perm="groups.add"><AddGroup /></Perm>} />
    <Route path="/groups/:groupId" element={<Perm perm="groups.view"><GroupDetail /></Perm>} />

    {/* Insights */}
    <Route path="/insights/identity-insight" element={<Perm perm="insights.view"><IdentityInsight /></Perm>} />
    <Route path="/insights/financial-insight" element={<Perm perm="insights.view"><FinancialInsight /></Perm>} />

    {/* Billing — business_admin only */}
    <Route path="/billing" element={<AdminRoute><BillingPage /></AdminRoute>} />
    <Route path="/billing/invoices/:id" element={<AdminRoute><InvoiceDetailPage /></AdminRoute>} />
    {/* The invoice PDF's QR code opens this: the Billing page with that invoice's payment open. */}
    <Route path="/billing/invoices/:id/pay" element={<AdminRoute><BillingPage /></AdminRoute>} />

    {/* Audit */}
    <Route path="/audit/access-logs" element={<Perm perm="tenantaudit.view"><AccessLogs /></Perm>} />
    <Route path="/audit/audit-logs" element={<Perm perm="tenantaudit.view"><AuditLogs /></Perm>} />
    <Route path="/audit/activity" element={<Perm perm="tenantaudit.view"><ActivityLog /></Perm>} />
    <Route path="/audit/compliance-report" element={<Perm perm="tenantaudit.view"><ComplianceReport /></Perm>} />

    {/* Documents */}
    <Route path="/documents" element={<Perm perm="documents.view"><DocumentsPage /></Perm>} />

    {/* Profile */}
    <Route path="/profile" element={<ProfilePage />} />

    {/* Support */}
    <Route path="/support" element={<SupportPage />} />

    {/* Reports */}
 
    <Route path="/reports"             element={<Perm perm="reports.overview"><ReportsOverview /></Perm>} />
    <Route path="/reports/loan-book"   element={<Perm perm="reports.loan_book"><LoanBookReport /></Perm>} />
    <Route path="/reports/closed-loans" element={<Perm perm="reports.closed_loans"><ClosedLoansReport /></Perm>} />
    <Route path="/reports/collections" element={<Perm perm="reports.collections"><CollectionsReport /></Perm>} />
    <Route path="/reports/arrears"     element={<Perm perm="reports.arrears"><PackReport report="arrears" /></Perm>} />
    <Route path="/reports/staff-performance" element={<Perm perm="targets.view"><StaffPerformanceReport /></Perm>} />
    <Route path="/reports/pack/:report" element={<PackPerm><PackReport /></PackPerm>} />
    <Route path="/reports/executive" element={<Perm perm="reports.executive"><ExecutiveAnalytics /></Perm>} />
    <Route path="/reports/profit-and-loss" element={<Perm perm="reports.profit_and_loss"><ProfitAndLoss /></Perm>} />


    {/* ── Admin-only routes ───────────────────────────────────────────────── */}

    {/* Staff Management */}
    <Route path="/staff" element={<AdminRoute><StaffList /></AdminRoute>} />
    <Route path="/staff/add" element={<AdminRoute><AddStaff /></AdminRoute>} />
    <Route path="/staff/:id/update" element={<AdminRoute><UpdateStaff /></AdminRoute>} />
    <Route path="/staff/:id/detail" element={<AdminRoute><StaffDetail /></AdminRoute>} />

    {/* Branches */}
    <Route path="/branches" element={<AdminRoute><BranchesPage /></AdminRoute>} />

    {/* Settings */}
    <Route path="/settings" element={<AdminRoute><OrganizationSettingsPage /></AdminRoute>} />
    <Route path="/settings/organization" element={<AdminRoute><OrganizationSettingsModal /></AdminRoute>} />

    {/* Integrations */}
    <Route path="/integrations/" element={<Navigate to="/settings?tab=integrations" replace />} />
    <Route path="/integrations/mpesa-config" element={<AdminRoute><MpesaConfig /></AdminRoute>} />
    <Route path="/integrations/mpesa-config/add" element={<AdminRoute><MpesaConfigModal /></AdminRoute>} />
    <Route path="/integrations/bank-config" element={<AdminRoute><BankConfig /></AdminRoute>} />
    <Route path="/integrations/kopokopo" element={<AdminRoute><KopoKopoConfig /></AdminRoute>} />
    <Route path="/integrations/crb" element={<AdminRoute><CrbConfig /></AdminRoute>} />
    <Route path="/integrations/bank-config/add" element={<Navigate to="/integrations/bank-config" replace />} />
    <Route path="/integrations/sms-config" element={<AdminRoute><SMSConfig /></AdminRoute>} />
    <Route path="/integrations/sms-config/add" element={<AdminRoute><SMSConfigModal /></AdminRoute>} />
    <Route path="/integrations/ussd-config" element={<AdminRoute><USSDConfig /></AdminRoute>} />
    <Route path="/integrations/ussd-config/add" element={<AdminRoute><USSDConfigModal /></AdminRoute>} />
    <Route path="/integrations/api" element={<AdminRoute><PartnerApiPage /></AdminRoute>} />

    {/* Automations */}
    <Route path="/automations/" element={<AdminRoute><AutomationsPage /></AdminRoute>} />
    <Route path="/automations/add" element={<AdminRoute><AutomationsModal /></AdminRoute>} />
  </Route>
);