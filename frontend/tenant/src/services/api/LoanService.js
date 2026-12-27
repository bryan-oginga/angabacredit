// src/services/api/LoanService.js
import apiClient from '@/services/api/apiClient';

const LoanService = {

  // ── Loan Products ──────────────────────────────────────────────────────────

  listLoanProducts: async () => {
    const res = await apiClient.get('loans/loan-products/');
    return res.data.results ?? res.data;
  },

  getLoanProduct: async (id) => {
    const res = await apiClient.get(`loans/loan-products/${id}/`);
    return res.data;
  },

  addLoanProduct: async (data) => {
    const res = await apiClient.post('loans/loan-products/add/', data);
    return res.data;
  },

  // At-maturity action for one loan: GET info, POST {action} ("" = product default, "none" = off).
  getMaturityAction: async (loanId) => {
    const res = await apiClient.get(`loans/loan-applications/${loanId}/maturity-action/`);
    return res.data;
  },
  // extra: { cycle_rate, cycle_days } for the monthly rollover ("" = from the loan / monthly).
  setMaturityAction: async (loanId, action, extra = {}) => {
    const res = await apiClient.post(`loans/loan-applications/${loanId}/maturity-action/`, { action, ...extra });
    return res.data;
  },

  updateLoanProduct: async (id, data) => {
    const res = await apiClient.patch(`loans/loan-products/${id}/update/`, data);
    return res.data;
  },

  deleteLoanProduct: async (id) => {
    const res = await apiClient.delete(`loans/loan-products/${id}/update/`);
    return res.data;
  },

  // ── Loan Applications ──────────────────────────────────────────────────────

  listLoanApplications: async (params = {}) => {
    const query = new URLSearchParams(params).toString();
    const res   = await apiClient.get(`loans/loan-applications/${query ? `?${query}` : ''}`);
    return res.data.results ?? res.data;
  },

  // The rows filtered on screen as a file. type: "xlsx" | "pdf"; ids omitted = all.
  exportLoanApplications: async ({ type = 'xlsx', ids, filters } = {}) => {
    const res = await apiClient.post('loans/loan-applications/export/', { type, ids, filters }, { responseType: 'blob' });
    return res.data;
  },

  getLoanApplication: async (id) => {
    const res = await apiClient.get(`loans/loan-applications/${id}/`);
    return res.data;
  },

  getLoanApplicationForEdit: async (id) => {
    const res = await apiClient.get(`loans/loan-applications/${id}/edit/`);
    return res.data;
  },

  addLoanApplication: async (data) => {
    const res = await apiClient.post('loans/loan-applications/add/', data);
    return res.data;
  },

  updateLoanApplication: async (id, data) => {
    const res = await apiClient.patch(`loans/loan-applications/${id}/edit/`, data);
    return res.data;
  },

  deleteLoanApplication: async (id) => {
    const res = await apiClient.delete(`loans/loan-applications/${id}/edit/`);
    return res.data;
  },

  /**
   * Read-only fee/interest/schedule preview — no DB writes. Reuses the exact
   * same backend calculation LoanApprovalService.approve() runs at approval
   * time, so this preview can never drift from the approved/disbursed totals.
   *
   * @param {object} data
   * @param {string|number} data.loan_product
   * @param {string|number} data.principal_amount
   * @param {string|number} [data.interest_rate]
   * @param {string|number} [data.legal_fee_rate]
   * @param {string|number} [data.processing_fee]
   */
  calculateLoanPreview: async (data) => {
    const res = await apiClient.post('loans/loan-applications/calculate-preview/', data);
    return res.data;
  },

  /**
   * Loan Calculator, worked backwards: the loan amount for a target repayment
   * (target: 'installment') or a target payout (target: 'receive'). Takes the
   * same product/override fields as calculateLoanPreview, minus principal_amount.
   * Returns { principal_amount, capped, below_minimum }.
   */
  /**
   * Email a Loan Calculator quote to a client from the organisation's address.
   * Same fields as calculateLoanPreview plus { email, client_name, show_apr };
   * the backend recalculates the quote itself. Returns { detail }.
   */
  emailLoanQuote: async (data) => {
    const res = await apiClient.post('loans/loan-applications/quote-email/', data);
    return res.data;
  },

  solveLoanAmount: async (data) => {
    const res = await apiClient.post('loans/loan-applications/solve-amount/', data);
    return res.data;
  },

  // ── Loan Actions ───────────────────────────────────────────────────────────

  approveLoan: async (id, approvalDate) => {
    const res = await apiClient.patch(`loans/loan-applications/${id}/approve/`, approvalDate ? { approval_date: approvalDate } : {});
    return res.data;
  },

  /** Business admin: fix the date, code, method or account of a payout recorded by hand. */
  correctDisbursement: async (id, data) => {
    const res = await apiClient.patch(`loans/loan-applications/${id}/disbursement/`, data);
    return res.data;
  },

  /** Business admin: take back a payout recorded by mistake; the loan goes back to Approved. */
  undoDisbursement: async (id, reason) => {
    const res = await apiClient.post(`loans/loan-applications/${id}/disbursement/undo/`, { reason });
    return res.data;
  },

  /** Processing fee paid before disbursement: { amount, receipt, method } → the loan's upfront_fee status. */
  recordUpfrontFee: async (id, data) => {
    const res = await apiClient.post(`loans/loan-applications/${id}/upfront-fee/`, data);
    return res.data;
  },

  disburseLoan: async (id, data = {}) => {
    const res = await apiClient.patch(`loans/loan-applications/${id}/disburse/`, data);
    return res.data;
  },

  /** Payouts answer 428 { code: "otp_required", otp_ref } until resent with { otp_ref, otp_code }. */
  retryDisbursement: async (id, data = {}) => {
    const res = await apiClient.patch(`loans/loan-applications/${id}/retry-disbursement/`, data);
    return res.data;
  },

  rolloverLoan: async (data) => {
    const res = await apiClient.post('loans/loan-applications/rollover/', data);
    return res.data;
  },

  applyEarlyRepaymentDiscount: async (id) => {
    const res = await apiClient.post(`loans/loan-applications/${id}/early-repayment-discount/`);
    return res.data;
  },

  /**
   * Record a manual repayment against a disbursed/active loan.
   *
   * @param {string|number} id   - Loan application PK
   * @param {object} data
   * @param {number}  data.amount         - Payment amount
   * @param {string}  data.payment_date   - ISO date string "YYYY-MM-DD"
   * @param {string}  data.payment_method - "mpesa" | "bank" | "cash"
   * @param {string}  [data.reference]    - Payment reference (e.g. M-Pesa receipt)
   * @param {string}  [data.notes]        - Free-text notes
   */
  recordRepayment: async (id, data) => {
    const res = await apiClient.post(`loans/loan-applications/${id}/repay/`, data);
    return res.data;
  },

  // Maker-checker. With "Approve repayments recorded by staff" on, recordRepayment
  // returns 202 { pending_approval: true } for staff without loans.verify_repayment.
  listRepaymentApprovals: async (params = {}) => {
    const res = await apiClient.get('loans/repayment-approvals/', { params });
    return res.data?.results ?? res.data;
  },
  approveRepayment: async (pendingId, note = '') => {
    const res = await apiClient.post(`loans/repayment-approvals/${pendingId}/approve/`, { note });
    return res.data;
  },
  // Other held actions: write-offs, waivers, charges, cash disbursements, collateral, limits.
  listActionApprovals: async (params = {}) => {
    const res = await apiClient.get('loans/action-approvals/', { params });
    return res.data?.results ?? res.data;
  },
  approveAction: async (id, note = '') => (await apiClient.post(`loans/action-approvals/${id}/approve/`, { note })).data,
  rejectAction: async (id, reason) => (await apiClient.post(`loans/action-approvals/${id}/reject/`, { reason })).data,
  getApprovalCounts: async () => (await apiClient.get('loans/approvals/counts/')).data,

  rejectRepayment: async (pendingId, reason) => {
    const res = await apiClient.post(`loans/repayment-approvals/${pendingId}/reject/`, { reason });
    return res.data;
  },

  // Staff sends an M-Pesa STK prompt to the borrower's phone (or another number).
  // Returns { id, status, phone_hint, expires_in }; poll getStkPushStatus(id).
  sendStkPush: async (id, { amount, phone = '' }) => {
    const res = await apiClient.post(`loans/loan-applications/${id}/stk-push/`, { amount, phone });
    return res.data;
  },

  getStkPushStatus: async (stkId) => {
    const res = await apiClient.get(`loans/stk-push/${stkId}/status/`);
    return res.data;
  },

  // Business admin only — removes the loan from the open portfolio as a bad debt.
  // subStatus: optional Defaulted sub-status id ("Mark as Defaulted → Legal").
  writeOffLoan: async (id, reason, subStatus = null) => {
    const res = await apiClient.post(`loans/loan-applications/${id}/write-off/`,
      { reason, ...(subStatus ? { sub_status: subStatus } : {}) });
    return res.data;
  },

  // The organisation's own loan sub-statuses (Legal, Collateral Sold, Restructured…).
  listSubStatuses: async () => {
    const res = await apiClient.get("loans/sub-statuses/");
    return res.data;
  },
  createSubStatus: async (data) => {
    const res = await apiClient.post("loans/sub-statuses/", data);
    return res.data;
  },
  updateSubStatus: async (id, data) => {
    const res = await apiClient.patch(`loans/sub-statuses/${id}/`, data);
    return res.data;
  },
  deleteSubStatus: async (id) => {
    await apiClient.delete(`loans/sub-statuses/${id}/`);
  },
  // Migrated opening-balance loans only (business admin): move to another product; the balance doesn't change.
  changeLoanProduct: async (loanId, productId, note = "") => {
    const res = await apiClient.post(`loans/loan-applications/${loanId}/product/`, { loan_product: productId, note });
    return res.data;
  },
  setLoanSubStatus: async (loanId, subStatus, note = "") => {
    const res = await apiClient.post(`loans/loan-applications/${loanId}/sub-status/`, { sub_status: subStatus, note });
    return res.data;
  },

  rejectLoan: async (id, reason) => {
    const res = await apiClient.patch(`loans/loan-applications/${id}/reject/`, { reason });
    return res.data;
  },

  // Approved → Pending (admins, before payout), to edit and approve again.
  returnForCorrection: async (id, reason) => {
    const res = await apiClient.patch(`loans/loan-applications/${id}/return-for-correction/`, { reason });
    return res.data;
  },

  flagLoanForReview: async (id, reason) => {
    const res = await apiClient.patch(`loans/loan-applications/${id}/flag-review/`, { reason });
    return res.data;
  },

  assignOfficer: async (id, officerId) => {
    const res = await apiClient.patch(`loans/loan-applications/${id}/assign-officer/`, {
      officer_id: officerId,
    });
    return res.data;
  },

  // ── Loan Detail (member-scoped) ────────────────────────────────────────────

  getLoanDetail: async (memberId, loanId) => {
    const res = await apiClient.get(`members/${memberId}/loans/${loanId}/loan-detail/`);
    return res.data;
  },

  /**
   * Manually (re)send the payment-reminder SMS/email for one installment —
   * for retrying a reminder that never went out, without waiting for the
   * next automated run. Bypasses the automation's "already sent" dedup.
   */
  resendLoanReminder: async (memberId, loanId, scheduleId) => {
    const res = await apiClient.post(
      `members/${memberId}/loans/${loanId}/schedule/${scheduleId}/resend-reminder/`
    );
    return res.data;
  },

  // ── Statements ────────────────────────────────────────────────────────────

  getClientLoans: async (memberId) => {
    const res = await apiClient.get(`loans/loan-applications/?applicant=${memberId}`);
    return res.data.results ?? res.data;
  },

  getClientRepayments: async (memberId) => {
    const res = await apiClient.get(`loans/transactions/?member=${memberId}`);
    return res.data.results ?? res.data;
  },

  getLoanTransactions: async (loanId) => {
    const res = await apiClient.get(`loans/transactions/?loan=${loanId}`);
    return res.data.results ?? res.data;
  },

  getBusinessSettings: async () => {
    const res = await apiClient.get('settings/business-settings/');
    return res.data;
  },

  // ── Reports ────────────────────────────────────────────────────────────────

  getLoanBookReport: async (params = {}) => {
    const query = new URLSearchParams(params).toString();
    const res   = await apiClient.get(`loans/reports/loan-book/${query ? `?${query}` : ''}`);
    return res.data;
  },

  getCollectionsReport: async (params = {}) => {
    const query = new URLSearchParams(params).toString();
    const res   = await apiClient.get(`loans/reports/collections/${query ? `?${query}` : ''}`);
    return res.data;
  },

  getArrearsReport: async (params = {}) => {
    const query = new URLSearchParams(params).toString();
    const res   = await apiClient.get(`loans/reports/arrears/${query ? `?${query}` : ''}`);
    return res.data;
  },

  getLoanSummaryReport: async (params = {}) => {
    const query = new URLSearchParams(params).toString();
    const res   = await apiClient.get(`loans/reports/summary/${query ? `?${query}` : ''}`);
    return res.data;
  },

  // Schedule an unsaved product would produce for a sample loan (product form preview).
  previewProductSchedule: async (settings) => {
    const res = await apiClient.post('loans/loan-products/preview-schedule/', settings);
    return res.data;
  },

  // ── Calendar ───────────────────────────────────────────────────────────────
  // params: { start, end, types: 'disbursed,expiring,due,payments,events', officer_id }

  getCalendar: async (params) => {
    const res = await apiClient.get('loans/calendar/', { params });
    return res.data;
  },

  createCalendarEvent: async (data) => {
    const res = await apiClient.post('loans/calendar/events/', data);
    return res.data;
  },

  deleteCalendarEvent: async (id) => {
    await apiClient.delete(`loans/calendar/events/${id}/`);
  },

  // ── Bulk import (loan book migration) — kind: loans | schedules | repayments ──

  downloadImportTemplate: async (kind) => {
    const res  = await apiClient.get(`loans/bulk-import/${kind}/template/`, { responseType: 'blob' });
    const url  = window.URL.createObjectURL(new Blob([res.data]));
    const link = document.createElement('a');
    link.href  = url;
    link.setAttribute('download', `${kind}-import-template.xlsx`);
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.URL.revokeObjectURL(url);
  },

  // dryRun=true validates and returns a per-row preview without saving.
  bulkImport: async (kind, file, { dryRun = true, dateOrder = 'dmy', defaultProduct = '' } = {}) => {
    const fd = new FormData();
    fd.append('file', file);
    fd.append('dry_run', dryRun ? 'true' : 'false');
    fd.append('date_order', dateOrder);
    if (defaultProduct) fd.append('default_product', defaultProduct);
    const res = await apiClient.post(`loans/bulk-import/${kind}/`, fd, { timeout: 300000 });
    return res.data;
  },

  // ── Payment upload (M-Pesa / bank statement or our template) ───────────────

  downloadPaymentTemplate: async () => {
    const res  = await apiClient.get('loans/payment-upload/template/', { responseType: 'blob' });
    const url  = window.URL.createObjectURL(new Blob([res.data]));
    const link = document.createElement('a');
    link.href  = url;
    link.setAttribute('download', 'payments-upload-template.xlsx');
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.URL.revokeObjectURL(url);
  },

  // dryRun=true validates and returns a per-row preview without posting anything.
  uploadPayments: async (file, { dryRun = true, dateOrder = 'dmy', defaultMethod = 'mpesa' } = {}) => {
    const fd = new FormData();
    fd.append('file', file);
    fd.append('dry_run', dryRun ? 'true' : 'false');
    fd.append('date_order', dateOrder);
    fd.append('default_method', defaultMethod);
    const res = await apiClient.post('loans/payment-upload/', fd, { timeout: 300000 });
    return res.data;
  },

  // ── Custom fields, product templates, application form ─────────────────────

  getProductForm: async (productId) => {
    const res = await apiClient.get(`loans/loan-products/${productId}/form/`);
    return res.data;
  },

  listProductTemplates: async () => {
    const res = await apiClient.get('loans/product-templates/');
    return res.data;
  },

  applyProductTemplate: async (productId, template) => {
    const res = await apiClient.post(`loans/loan-products/${productId}/apply-template/`, { template });
    return res.data;
  },

  // Item types under a product (TV, Laptop…). → [{id, name, order, is_active, loans}]
  listProductCategories: async (productId) => {
    const res = await apiClient.get(`loans/loan-products/${productId}/categories/`);
    return res.data;
  },

  // { name } adds one; { defaults: true } adds TV, Laptop, Tablet, Phone and their fields.
  addProductCategory: async (productId, data) => {
    const res = await apiClient.post(`loans/loan-products/${productId}/categories/`, data);
    return res.data;
  },

  updateProductCategory: async (id, data) => {
    const res = await apiClient.patch(`loans/product-categories/${id}/`, data);
    return res.data;
  },

  // → { hidden, detail?, categories } — a type on existing loans is hidden instead of deleted.
  deleteProductCategory: async (id) => {
    const res = await apiClient.delete(`loans/product-categories/${id}/`);
    return res.data;
  },

  // filters: { entity, product }
  listCustomFields: async (filters = {}) => {
    const res = await apiClient.get('loans/custom-fields/', { params: filters });
    return res.data;
  },

  addCustomField: async (data) => {
    const res = await apiClient.post('loans/custom-fields/', data);
    return res.data;
  },

  updateCustomField: async (id, data) => {
    const res = await apiClient.patch(`loans/custom-fields/${id}/`, data);
    return res.data;
  },

  deleteCustomField: async (id) => {
    await apiClient.delete(`loans/custom-fields/${id}/`);
  },

  // Collateral types (built-in + the lender's own) with their fields.
  // → { types, custom_fields, standard_fields, statuses }
  listCollateralTypes: async ({ all = false } = {}) => {
    const res = await apiClient.get('loans/collateral-types/', { params: all ? { all: 1 } : {} });
    return res.data;
  },

  addCollateralType: async (label) => {
    const res = await apiClient.post('loans/collateral-types/', { label });
    return res.data;
  },

  updateCollateralType: async (id, data) => {
    const res = await apiClient.patch(`loans/collateral-types/${id}/`, data);
    return res.data;
  },

  deleteCollateralType: async (id) => {
    await apiClient.delete(`loans/collateral-types/${id}/`);
  },

  updateLoanCustomFields: async (loanId, customFields) => {
    const res = await apiClient.patch(`loans/loan-applications/${loanId}/custom-fields/`, { custom_fields: customFields });
    return res.data;
  },

  updateProductCollateralRule: async (productId, data) => {
    const res = await apiClient.patch(`loans/loan-products/${productId}/update/`, data);
    return res.data;
  },

  // ── Employer check-off ─────────────────────────────────────────────────────

  listEmployers: async () => (await apiClient.get('loans/checkoff/employers/')).data,
  addEmployer: async (data) => (await apiClient.post('loans/checkoff/employers/', data)).data,
  updateEmployer: async (id, data) => (await apiClient.patch(`loans/checkoff/employers/${id}/`, data)).data,
  getEmployerMonth: async (id, month) => (await apiClient.get(`loans/checkoff/employers/${id}/month/`, { params: { month } })).data,
  listIncomingRemittances: async () => (await apiClient.get('loans/checkoff/incoming/')).data,
  receiveIncoming: async (suspenseId, month) => (await apiClient.post(`loans/checkoff/incoming/${suspenseId}/receive/`, { month })).data,
  recordRemittance: async (data) => (await apiClient.post('loans/checkoff/remittances/', data)).data,
  getRemittance: async (id) => (await apiClient.get(`loans/checkoff/remittances/${id}/`)).data,
  allocateRemittance: async (id, lines) => (await apiClient.post(`loans/checkoff/remittances/${id}/allocate/`, { lines })).data,

  downloadDeductionSchedule: async (employerId, month, code = 'employer') => {
    const res  = await apiClient.get(`loans/checkoff/employers/${employerId}/month/`, { params: { month, export: 'xlsx' }, responseType: 'blob' });
    const url  = window.URL.createObjectURL(new Blob([res.data]));
    const link = document.createElement('a');
    link.href  = url;
    link.setAttribute('download', `deductions-${code}-${month}.xlsx`);
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.URL.revokeObjectURL(url);
  },

  // ── Loan agreement ─────────────────────────────────────────────────────────

  getLoanAgreement: async (loanId) => {
    const res = await apiClient.get(`loans/loan-applications/${loanId}/agreement/`);
    return res.data;
  },

  // ── Penalties ──────────────────────────────────────────────────────────────

  previewExtension: async (loanId, { days, rate } = {}) => {
    const res = await apiClient.get(`loans/loan-applications/${loanId}/extend/`, { params: { days, rate } });
    return res.data;
  },

  extendLoan: async (loanId, { days, rate }) => {
    const res = await apiClient.post(`loans/loan-applications/${loanId}/extend/`, { days, rate });
    return res.data;
  },

  previewRestructure: async (loanId, terms) => {
    const res = await apiClient.get(`loans/loan-applications/${loanId}/restructure/`, { params: terms });
    return res.data;
  },

  restructureLoan: async (loanId, terms) => {
    const res = await apiClient.post(`loans/loan-applications/${loanId}/restructure/`, terms);
    return res.data;
  },

  getLoanPenalties: async (loanId) => {
    const res = await apiClient.get(`loans/loan-applications/${loanId}/penalties/`);
    return res.data;
  },

  // rows: null = every unpaid penalty
  waivePenalties: async (loanId, { rows = null, reason, stopFuture = false }) => {
    const res = await apiClient.post(`loans/loan-applications/${loanId}/penalties/waive/`,
      { ...(rows ? { rows } : {}), reason, stop_future: stopFuture });
    return res.data;
  },

  // Add a penalty or fee by hand: { kind: "penalty" | "fee", amount, reason, date? }
  chargeLoan: async (loanId, payload) => {
    const res = await apiClient.post(`loans/loan-applications/${loanId}/charges/`, payload);
    return res.data;
  },

  getPaymentReceipt: async (ledgerId) => {
    const res = await apiClient.get(`loans/receipts/${ledgerId}/`);
    return res.data;
  },

  getAgreementPlaceholders: async () => {
    const res = await apiClient.get('loans/agreement-placeholders/');
    return res.data;
  },

  // ── Early settlement ───────────────────────────────────────────────────────

  getSettlementQuote: async (loanId, { date, interest = '', fees = '' } = {}) => {
    const res = await apiClient.get(`loans/loan-applications/${loanId}/settlement/quote/`,
      { params: { date, ...(interest && { interest }), ...(fees && { fees }) } });
    return res.data;
  },

  listSettlements: async (loanId) => {
    const res = await apiClient.get(`loans/loan-applications/${loanId}/settlement/`);
    return res.data;
  },

  applySettlement: async (loanId, data) => {
    const res = await apiClient.post(`loans/loan-applications/${loanId}/settlement/`, data);
    return res.data;
  },

  cancelSettlement: async (loanId) => {
    const res = await apiClient.post(`loans/loan-applications/${loanId}/settlement/cancel/`);
    return res.data;
  },

  // ── Product penalty rules ──────────────────────────────────────────────────

  listPenaltyRules: async (productId) => {
    const res = await apiClient.get(`loans/loan-products/${productId}/penalty-rules/`);
    return res.data;
  },

  addPenaltyRule: async (productId, data) => {
    const res = await apiClient.post(`loans/loan-products/${productId}/penalty-rules/`, data);
    return res.data;
  },

  updatePenaltyRule: async (productId, id, data) => {
    const res = await apiClient.patch(`loans/loan-products/${productId}/penalty-rules/${id}/`, data);
    return res.data;
  },

  deletePenaltyRule: async (productId, id) => {
    await apiClient.delete(`loans/loan-products/${productId}/penalty-rules/${id}/`);
  },

  // ── Notes & collateral on a loan ───────────────────────────────────────────

  listLoanNotes: async (loanId) => {
    const res = await apiClient.get(`loans/loan-applications/${loanId}/notes/`);
    return res.data;
  },

  addLoanNote: async (loanId, data) => {
    const res = await apiClient.post(`loans/loan-applications/${loanId}/notes/`, data);
    return res.data;
  },

  listMemberNotes: async (memberId) => {
    const res = await apiClient.get(`members/${memberId}/notes/`);
    return res.data;
  },

  addMemberNote: async (memberId, data) => {
    const res = await apiClient.post(`members/${memberId}/notes/`, data);
    return res.data;
  },

  listLoanCollateral: async (loanId) => {
    const res = await apiClient.get(`loans/loan-applications/${loanId}/collateral/`);
    return res.data;
  },

  addLoanCollateral: async (loanId, data) => {
    const res = await apiClient.post(`loans/loan-applications/${loanId}/collateral/`, data);
    return res.data;
  },

  // Collateral after default: repossess, sell, buy back.
  repossessCollateral: async (loanId, id, data = {}) =>
    (await apiClient.post(`loans/loan-applications/${loanId}/collateral/${id}/repossess/`, data)).data,
  sellCollateral: async (loanId, id, data) =>
    (await apiClient.post(`loans/loan-applications/${loanId}/collateral/${id}/sell/`, data)).data,
  buyBackQuote: async (loanId, id) =>
    (await apiClient.get(`loans/loan-applications/${loanId}/collateral/${id}/buy-back/quote/`)).data,
  requestBuyBack: async (loanId, id, data) =>
    (await apiClient.post(`loans/loan-applications/${loanId}/collateral/${id}/buy-back/`, data)).data,
  decideBuyBack: async (id, action, note = "") =>
    (await apiClient.post(`loans/collateral-buy-backs/${id}/${action}/`, { note })).data,

  updateLoanCollateral: async (loanId, id, data) => {
    const res = await apiClient.patch(`loans/loan-applications/${loanId}/collateral/${id}/`, data);
    return res.data;
  },

  deleteLoanCollateral: async (loanId, id) => {
    await apiClient.delete(`loans/loan-applications/${loanId}/collateral/${id}/`);
  },

  // ── Documents on a loan / client ───────────────────────────────────────────

  // kind: 'loan' | 'member'
  listDocuments: async (kind, id) => {
    const url = kind === 'loan' ? `loans/loan-applications/${id}/documents/` : `members/${id}/files/`;
    const res = await apiClient.get(url);
    return res.data;
  },

  uploadDocument: async (kind, id, file, { title = '', category = 'other', collateral = '' } = {}) => {
    const fd = new FormData();
    fd.append('file', file);
    fd.append('title', title);
    fd.append('category', category);
    if (collateral) fd.append('collateral', collateral);
    const url = kind === 'loan' ? `loans/loan-applications/${id}/documents/` : `members/${id}/files/`;
    const res = await apiClient.post(url, fd, { timeout: 120000 });
    return res.data;
  },

  // Fetched with the auth header, then opened from a blob URL.
  openDocument: async (doc) => {
    const res = await apiClient.get(`loans/documents/${doc.id}/download/`, { responseType: 'blob' });
    const url = window.URL.createObjectURL(res.data);
    window.open(url, '_blank', 'noopener');
    setTimeout(() => window.URL.revokeObjectURL(url), 60000);
  },

  getDocumentBlob: async (doc) =>
    (await apiClient.get(`loans/documents/${doc.id}/download/`, { responseType: 'blob' })).data,

  deleteDocument: async (doc) => {
    await apiClient.delete(`loans/documents/${doc.id}/`);
  },

  attachDocumentsInBulk: async (files, { dryRun = true } = {}) => {
    const fd = new FormData();
    files.forEach((f) => fd.append('files', f));
    fd.append('dry_run', dryRun ? 'true' : 'false');
    const res = await apiClient.post('migration/documents/', fd, { timeout: 600000 });
    return res.data;
  },

  // ── Migration from Loandisk ────────────────────────────────────────────────

  // dryRun=true imports inside a transaction and rolls back: the preview
  // (issues + reconciliation) is exactly what the real run will do.
  migrateFromLoandisk: async (files, { dryRun = true, defaultProduct = '', products = {} } = {}) => {
    const fd = new FormData();
    files.forEach((f) => fd.append('files', f));
    fd.append('dry_run', dryRun ? 'true' : 'false');
    if (defaultProduct) fd.append('default_product', defaultProduct);
    fd.append('products', JSON.stringify(products));
    const res = await apiClient.post('migration/loandisk/', fd, { timeout: 600000 });
    return res.data;
  },

  downloadMigrationReport: async (batchId) => {
    const res  = await apiClient.get(`migration/batches/${batchId}/report/`, { responseType: 'blob' });
    const url  = window.URL.createObjectURL(new Blob([res.data]));
    const link = document.createElement('a');
    link.href  = url;
    link.setAttribute('download', `loandisk-reconciliation-${batchId}.xlsx`);
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.URL.revokeObjectURL(url);
  },

  // kind: 'loan' | 'member' — the original rows a record was imported from.
  getSourceRecords: async (kind, id) => {
    const res = await apiClient.get(`migration/records/${kind}/${id}/`);
    return res.data;
  },
};

export default LoanService;
