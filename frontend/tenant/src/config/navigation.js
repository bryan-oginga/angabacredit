import { ROLES } from './roles';
import {
  Home, Users, UsersRound, CreditCard, Wallet, FileText, Headset, BarChart3, BookOpen, Brain, ShieldCheck, UserCog, ReceiptText, AlertCircle, Building2, TrendingUp, CheckCircle2, FolderOpen, Target, ClipboardList, CalendarDays, Smartphone, FilePlus2, Handshake, Calculator, MessageSquare, BriefcaseBusiness, PieChart, CalendarCheck,
} from 'lucide-react';

// ─────────────────────────────────────────────────────────────────────────────
// STAFF NAVIGATION
//
// One menu for every staff role, filtered per person by the Sidebar — what
// someone sees follows the permissions on their staff profile, not their
// role, so granting e.g. Reports to a loan officer shows them Reports.
//
// feature_key — matched against TenantFeatures.features from the backend.
//   null = always visible (no feature gate).
//   If the key is absent from the features object, the item is shown (fail-open).
//
// perm — 'module.action' the item needs (PERMISSION_CATALOG in the backend's
//   tenant_accounts/policy/role_policy.py). A parent shows when any of its
//   children does.
// adminOnly — business_admin only (areas that can't be delegated).
// roles — only these roles (pages about the viewer's own work).
//
// href — an outside link (type 'external'), opened in a new tab.
//
// labelKey — matched against TenantFeatures.labels. When set, the Sidebar
//   replaces the static label with the tenant's dynamic terminology.
//   e.g. labelKey:'members' → labels.members → "Members" or "Clients"
// ─────────────────────────────────────────────────────────────────────────────

// The LendPoint Android app — shown once the platform has switched the app on
// for this institution (Client.mobile_app_enabled → features.mobile_app).
const MOBILE_APP_ITEM = {
  path: 'mobile-app', href: 'https://play.google.com/store/apps/details?id=com.lendpoint.mobile',
  label: 'Mobile App', icon: Smartphone, type: 'external', feature_key: 'mobile_app',
};

export const STAFF_NAVIGATION = [
  {
    path: '/dashboard', label: 'Dashboard', icon: Home, type: 'single',
    feature_key: null,
  },
  {
    path: '/my-performance', label: 'My Performance', icon: TrendingUp, type: 'single',
    feature_key: null, roles: [ROLES.LOAN_OFFICER, ROLES.AGENT, ROLES.BRANCH_MANAGER],
  },
  {
    path: '/members', label: 'Clients', icon: Users, type: 'parent',
    feature_key: null, labelKey: 'members',
    children: [
      { path: '/members',     label: 'All Clients', labelKey: 'members', perm: 'members.view' },
      { path: '/members/add', label: 'Add Client',  labelKey: 'member', labelPrefix: 'Add ', perm: 'members.add' },
    ],
  },
  {
    path: '/staff', label: 'Staff', icon: UserCog, type: 'parent',
    feature_key: 'staff_management', adminOnly: true,
    children: [
      { path: '/staff',     label: 'All Staff' },
      { path: '/staff/add', label: 'Add Staff'  },
    ],
  },
  {
    path: '/branches', label: 'Branches', icon: Building2, type: 'single',
    feature_key: 'multi_branch', adminOnly: true,
  },
  {
    path: '/loan-applications', label: 'Loans', icon: CreditCard, type: 'parent',
    feature_key: 'loans',
    children: [
      { path: '/loan-applications',     label: 'Applications',     perm: 'loans.view' },
      { path: '/loan-applications/add', label: 'New Loan',         perm: 'loans.add' },
      { path: '/loan-products',         label: 'Loan Products',    perm: 'loan_products.view' },
      { path: '/loan-products/add',     label: 'New Product',      perm: 'loan_products.add' },
      { path: '/loans/collateral',      label: 'Collateral Register', perm: 'loans.view' },
      { path: '/loans/checkoff',        label: 'Check-off',        perm: 'loans.view' },
      { path: '/loans/import',          label: 'Import Loan Book', perm: 'loans.import' },
    ],
  },
  {
    // Quote a walk-in client on any product without creating an application.
    path: '/loan-calculator', label: 'Loan Calculator', icon: Calculator, type: 'single',
    feature_key: 'loans', perm: 'loan_products.view',
  },
  {
    path: '/finance', label: 'Finance', icon: Wallet, type: 'parent',
    feature_key: null,
    // Everyday money: what moved, for whom, and putting mistakes right.
    // Ledgers here are money-in / money-out records, not the double-entry books.
    children: [
      { path: '/finance/all-transactions', label: 'Money In & Out', perm: 'finance.view_all' },
      { path: '/finance/disbursements',    label: 'Disbursements',  perm: 'finance.view_disbursements' },
      { path: '/finance/repayments',       label: 'Repayments',     perm: 'finance.view_repayments' },
      { path: '/finance/approvals', label: 'Approvals', perm: ['loans.verify_repayment', 'loans.verify_actions', 'loans.repay'] },
      { path: '/finance/client-ledger',    label: 'Client Ledger',  perm: 'finance.view_all', feature_key: 'accounting' },
      { path: '/finance/loan-ledger',      label: 'Loan Ledger',    perm: 'finance.view_all', feature_key: 'accounting' },
      { path: '/finance/expenses',         label: 'Expenses',       perm: 'expenses.view', feature_key: 'accounting' },
      { path: '/finance/other-income',     label: 'Other Income',   perm: 'expenses.view', feature_key: 'accounting' },
      // Unmatched payments, member balances, reversals (Pro).
      { path: '/finance/reconciliation',   label: 'Reconciliation', perm: 'reconciliation.view', feature_key: 'reconciliation' },
    ],
  },
  {
    // Group lending: "groups" = on the plan (Pro) AND switched on in Organization Settings.
    path: '/groups', label: 'Groups', icon: UsersRound, type: 'parent',
    feature_key: 'groups',
    children: [
      { path: '/groups',           label: 'All Groups', perm: 'groups.view' },
      { path: '/groups/add-group', label: 'New Group',  perm: 'groups.add' },
    ],
  },
  {
    path: '/calendar', label: 'Calendar', icon: CalendarDays, type: 'single',
    feature_key: 'loans', perm: 'loans.view',
  },
  {
    path: '/collection-sheets', label: 'Collection Sheets', icon: ClipboardList, type: 'single',
    feature_key: 'collection_sheets', perm: 'collection_sheets.view',
  },
  {
    path: '/messages', label: 'Messages', icon: MessageSquare, type: 'parent',
    feature_key: null,
    children: [
      { path: '/messages/send',      label: 'Send Bulk SMS',  perm: 'messaging.send' },
      { path: '/messages/sent',      label: 'Sent Messages',  perm: 'messaging.view' },
      { path: '/messages/templates', label: 'Templates',      perm: 'messaging.view' },
    ],
  },
  {
    // The double-entry books only — shown once the organisation's books are on (Pro).
    path: '/accounting', label: 'Accounting', icon: BookOpen, type: 'parent',
    feature_key: 'books',
    children: [
      { path: '/accounting/books/accounts',         label: 'Chart of Accounts',    perm: 'accounting.view' },
      { path: '/accounting/books/journal',          label: 'Journal',              perm: 'accounting.view' },
      { path: '/accounting/books/manual-journal',   label: 'New Journal Entry',    perm: 'accounting.add' },
      { path: '/accounting/books/trial-balance',    label: 'Trial Balance',        perm: 'accounting.view' },
      { path: '/accounting/books/income-statement', label: 'Profit & Loss',        perm: 'accounting.view' },
      { path: '/accounting/books/balance-sheet',    label: 'Balance Sheet',        perm: 'accounting.view' },
      { path: '/accounting/books/cash-flow',        label: 'Cash Flow Statement',  perm: 'accounting.view' },
      { path: '/accounting/books/banking',          label: 'Cash & Bank Accounts', perm: 'accounting.view' },
    ],
  },
  {
    path: '/reports', label: 'Reports', icon: BarChart3, type: 'parent',
    feature_key: 'reports_basic',
    // Any report opens the menu; each item needs its own (reports.<key>).
    perm: ['reports.overview', 'reports.executive', 'reports.loan_book', 'reports.closed_loans', 'reports.collections', 'reports.arrears', 'reports.collection_rate', 'reports.mpesa_repayments', 'reports.inactive_customers', 'reports.outstanding_balance', 'reports.disbursed_summary', 'reports.income_per_officer', 'reports.income_statement', 'reports.expected_income', 'reports.branches', 'reports.par', 'reports.borrowers', 'reports.disbursements', 'reports.topups', 'reports.loan_products', 'reports.loan_officers', 'reports.fees', 'reports.written_off', 'reports.sold_collateral', 'reports.daily', 'reports.monthly', 'reports.cbk', 'reports.profit_and_loss'],
    children: [
      { path: '/reports',                 label: 'Portfolio Overview', icon: BarChart3, perm: 'reports.overview' },
      { path: '/reports/executive',       label: 'Executive Analytics', feature_key: 'reports_advanced', perm: 'reports.executive' },
      { path: '/reports/loan-book',       label: 'Loan Book',          icon: Wallet, perm: 'reports.loan_book' },
      { path: '/reports/closed-loans',    label: 'Closed Loans',       icon: CheckCircle2, perm: 'reports.closed_loans' },
      { path: '/reports/collections',     label: 'Collections Report', icon: ReceiptText, perm: 'reports.collections' },
      { path: '/reports/arrears',         label: 'Loan Arrears',       icon: AlertCircle, perm: 'reports.arrears' },
      { path: '/reports/pack/collection-rate',    label: 'Collection Rate',     feature_key: 'reports_advanced', perm: 'reports.collection_rate' },
      { path: '/reports/pack/repayments-by-method', label: 'Repayments by Method', perm: 'reports.mpesa_repayments' },
      { path: '/reports/pack/inactive-customers', label: 'Inactive Customers',  feature_key: 'reports_advanced', perm: 'reports.inactive_customers' },
      { path: '/reports/pack/outstanding-balance', label: 'Outstanding Loan Balance', feature_key: 'reports_advanced', perm: 'reports.outstanding_balance' },
      { path: '/reports/pack/disbursed-summary',  label: 'Disbursed per Month', feature_key: 'reports_advanced', perm: 'reports.disbursed_summary' },
      { path: '/reports/pack/income-per-officer', label: 'Income per Loan Officer', feature_key: 'reports_advanced', perm: 'reports.income_per_officer' },
      { path: '/reports/pack/income-statement',   label: 'Income Statement',     feature_key: 'reports_advanced', perm: 'reports.income_statement' },
      { path: '/reports/pack/expected-income',    label: 'Expected vs Actual Income', feature_key: 'reports_advanced', perm: 'reports.expected_income' },
      { path: '/reports/pack/branches',       label: 'Branch Performance', feature_key: 'multi_branch', perm: 'reports.branches' },
      { path: '/reports/pack/par',            label: 'Portfolio at Risk', perm: 'reports.par' },
      { path: '/reports/pack/borrowers',      label: 'Borrower Report', perm: 'reports.borrowers' },
      { path: '/reports/pack/disbursements',  label: 'Disbursement Report', perm: 'reports.disbursements' },
      { path: '/reports/pack/topups',         label: 'Top-ups', perm: 'reports.topups' },
      { path: '/reports/pack/loan-products',  label: 'Product Performance', feature_key: 'reports_advanced', perm: 'reports.loan_products' },
      { path: '/reports/pack/loan-officers',  label: 'Loan Officer Performance', feature_key: 'reports_advanced', perm: 'reports.loan_officers' },
      { path: '/reports/pack/fees',           label: 'Fees',          feature_key: 'reports_advanced', perm: 'reports.fees' },
      { path: '/reports/pack/written-off',    label: 'Written-Off Loans', feature_key: 'reports_advanced', perm: 'reports.written_off' },
      { path: '/reports/pack/sold-collateral', label: 'Sold Collateral', perm: 'reports.sold_collateral' },
      { path: '/reports/pack/daily',          label: 'Daily Report',  feature_key: 'reports_advanced', perm: 'reports.daily' },
      { path: '/reports/pack/monthly',        label: 'Monthly Report', feature_key: 'reports_advanced', perm: 'reports.monthly' },
      { path: '/reports/pack/cbk-classification', label: 'CBK Loan Classification', feature_key: 'cbk_reports', perm: 'reports.cbk' },
      { path: '/reports/pack/cbk-loan-register',  label: 'CBK Loan Register', feature_key: 'cbk_reports', perm: 'reports.cbk' },
      { path: '/reports/pack/cbk-summary',        label: 'CBK Return Summary', feature_key: 'cbk_reports', perm: 'reports.cbk' },
      // Without double-entry books; once they're on, Accounting → Profit & Loss replaces it.
      { path: '/reports/profit-and-loss',     label: 'Profit & Loss (Summary)', feature_key: 'accounting', hide_if_feature: 'books', perm: 'reports.profit_and_loss' },
    ],
  },
  {
    path: '/reports/staff-performance', label: 'Targets', icon: Target, type: 'single',
    feature_key: 'staff_management', perm: 'targets.view',
  },
  // Commissions for bringing in new clients — shown while the organisation has
  // them switched on (Settings → Commissions → features.commissions / staff_commissions).
  {
    path: '/commissions', label: 'Commissions', icon: Handshake, type: 'single',
    feature_key: 'commissions', perm: 'commissions.view',
  },
  {
    path: '/my-commissions', label: 'My Commissions', icon: Handshake, type: 'single',
    feature_key: 'staff_commissions',
    roles: [ROLES.BRANCH_MANAGER, ROLES.LOAN_OFFICER, ROLES.AGENT, ROLES.AUDITOR],
  },
  // Payroll (features.payroll): Professional and Enterprise, or switched on per client.
  {
    path: '/payroll', label: 'Payroll', icon: BriefcaseBusiness, type: 'parent',
    feature_key: 'payroll', perm: 'payroll.view',
    children: [
      { path: '/payroll',           label: 'Payrolls',  perm: 'payroll.view' },
      { path: '/payroll/employees', label: 'Employees', perm: 'payroll.view' },
    ],
  },
  {
    path: '/my-payslips', label: 'My Payslips', icon: FileText, type: 'single',
    feature_key: 'payroll',
  },
  // HR (Angaba hrm app) on the payroll's employees: same feature switch.
  {
    path: '/hr', label: 'HR', icon: UsersRound, type: 'parent',
    feature_key: 'payroll', perm: 'hrm.view',
    children: [
      { path: '/hr',          label: 'Overview',  perm: 'hrm.view' },
      { path: '/hr/leave',    label: 'Leave',     perm: 'hrm.view' },
      { path: '/hr/records',  label: 'Reviews & records', perm: 'hrm.view' },
      { path: '/hr/settings', label: 'Settings',  perm: 'hrm.view' },
    ],
  },
  {
    path: '/my-leave', label: 'My Leave', icon: CalendarCheck, type: 'single',
    feature_key: 'payroll',
  },
  // The owners (Angaba shareholders app).
  {
    path: '/shareholders', label: 'Shareholders', icon: PieChart, type: 'parent',
    feature_key: null, perm: 'shareholders.view',
    children: [
      { path: '/shareholders',           label: 'Register',  perm: 'shareholders.view' },
      { path: '/shareholders/dividends', label: 'Dividends', perm: 'shareholders.view' },
      { path: '/shareholders/payouts',   label: 'Payouts',   perm: 'shareholders.view' },
    ],
  },
  {
    path: '/insights', label: 'AI Insights', icon: Brain, type: 'parent',
    feature_key: 'ai_insights', perm: 'insights.view',
    children: [
      { path: '/insights/financial-insight', label: 'Financial Insight' },
    ],
  },
  {
    path: '/documents', label: 'Documents', icon: FolderOpen, type: 'single',
    feature_key: null, perm: 'documents.view',
  },
  {
    path: '/audit-trail', label: 'Audit Trail', icon: ShieldCheck, type: 'parent',
    feature_key: null, perm: 'tenantaudit.view',
    children: [
      { path: '/audit/activity',    label: 'Activity Log' },
      { path: '/audit/access-logs', label: 'Access Logs' },
      { path: '/audit/audit-logs',  label: 'Request Log' },
      { path: '/audit/compliance-report', label: 'System Audit Report' },
    ],
  },
  MOBILE_APP_ITEM,
  { path: '/support', label: 'Customer Inquiries', icon: Headset, type: 'single', feature_key: null, perm: 'inquiries.view' },
];

// Investors don't use the staff portal's pages — just their dashboard and insights.
export const INVESTOR_NAVIGATION = [
  { path: '/dashboard', label: 'Dashboard', icon: Home, type: 'single', feature_key: null },
  {
    path: '/insights', label: 'AI Insights', icon: Brain, type: 'parent',
    feature_key: 'ai_insights', perm: 'insights.view',
    children: [
      { path: '/insights/financial-insight', label: 'Financial Insight' },
    ],
  },
];

// ─────────────────────────────────────────────────────────────────────────────
// MEMBER NAVIGATION
// ─────────────────────────────────────────────────────────────────────────────

export const MEMBER_NAVIGATION = [
  { path: '/member/dashboard', label: 'Dashboard', icon: Home,       type: 'single', feature_key: null },
  { path: '/member/loans',     label: 'My Loans',  icon: CreditCard, type: 'single', feature_key: 'loans' },
  { path: '/member/apply',     label: 'Apply for a Loan', icon: FilePlus2, type: 'single', feature_key: 'loans' },
  { path: '/member/statement', label: 'Statement', icon: FileText,   type: 'single', feature_key: null },
  // Referral earnings — only while the organisation pays client commissions.
  { path: '/member/commissions', label: 'Commissions', icon: Handshake, type: 'single', feature_key: 'client_commissions' },
  MOBILE_APP_ITEM,
  { path: '/member/support',   label: 'Support',   icon: Headset,    type: 'single', feature_key: null },
];

// ─────────────────────────────────────────────────────────────────────────────
// HELPER — used by Sidebar
// ─────────────────────────────────────────────────────────────────────────────

export const getNavigationForRole = (role) => {
  if (role === ROLES.MEMBER) return MEMBER_NAVIGATION;
  if (role === ROLES.INVESTOR) return INVESTOR_NAVIGATION;
  return role ? STAFF_NAVIGATION : [];
};
