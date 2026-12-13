/**
 * ReportService.js
 *
 * Dedicated service for all report endpoints.
 * Kept separate from LoanService intentionally — reports are read-only
 * analytics views, not loan lifecycle operations.
 *
 * All data endpoints support ?format=excel and ?format=pdf for file exports.
 * Export methods trigger a browser download directly via window.open/anchor.
 */

import apiClient from "@/services/api/apiClient";

const BASE = "loans/reports";

// Shared blob-download logic used by both downloadReport (loans/reports/*)
// and downloadFinancialReport (reports/*) — same pattern, different base path.
async function _downloadFromPath(path, report, format, params = {}) {
  const response = await apiClient.get(path, {
    params: { ...params, format },
    responseType: "blob",
  });

  if (response.data?.type === "application/json") {
    const text = await response.data.text();
    throw new Error(text);
  }

  const ext      = format === "excel" ? "xlsx" : "pdf";
  const today    = new Date().toISOString().split("T")[0];
  const filename = `${report}_${today}.${ext}`;

  const url  = window.URL.createObjectURL(new Blob([response.data]));
  const link = document.createElement("a");
  link.href  = url;
  link.setAttribute("download", filename);
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.URL.revokeObjectURL(url);
}

const ReportService = {

  // ── Summary / Overview ─────────────────────────────────────────────────────

  /**
   * Dashboard summary stats for a date range.
   * Used by the Overview page cards and PAR strip.
   *
   * Returns:
   *   total_loans_count, total_disbursed, total_repaid, total_outstanding,
   *   total_profit, overdue_count, overdue_amount, collection_rate,
   *   par_30, par_60, par_90
   */
  getSummary: async (startDate, endDate, extra = {}) => {
    const response = await apiClient.get(`${BASE}/summary/`, {
      params: { start_date: startDate, end_date: endDate, ...extra },
    });
    return response.data;
  },

  downloadSummary: (startDate, endDate, format = "excel", extra = {}) =>
    ReportService.downloadReport("summary", format, { start_date: startDate, end_date: endDate, ...extra }),

  // ── Loan Book ──────────────────────────────────────────────────────────────

  /**
   * Full loan book — one row per loan.
   *
   * @param {string} startDate  YYYY-MM-DD (matches loans applied, approved, OR disbursed in range)
   * @param {string} endDate    YYYY-MM-DD
   * @param {string} status     "All" | "Active" | "Disbursed" | "Closed" | "Overdue"
   *
   * Row fields:
   *   member_name, membership_number, phone, application_ref, loan_product_name,
   *   application_date, approval_date, disbursement_date, due_date,
   *   principal_amount, interest_rate, loan_yield, legal_fee, processing_fee,
   *   total_repayment, amount_paid, outstanding_balance, loan_status,
   *   days_overdue, loan_penalty, profit, is_rollover
   */
  getLoanBook: async (startDate, endDate, status = "All", extra = {}) => {
    const response = await apiClient.get(`${BASE}/loan-book/`, {
      params: {
        start_date: startDate,
        end_date:   endDate,
        ...(status && status !== "All" && { status }),
        ...extra,
      },
    });
    return response.data?.results ?? response.data ?? [];
  },

  // ── Collections ────────────────────────────────────────────────────────────

  /**
   * All repayments received in a date range.
   *
   * @param {string} startDate  YYYY-MM-DD (filters by repayment_date)
   * @param {string} endDate    YYYY-MM-DD
   *
   * Row fields:
   *   repayment_date, member_name, membership_number, phone,
   *   application_ref, amount, repayment_method, repayment_type, reference
   *
   * Note: filters out is_totals_row from the response automatically.
   */
  getCollections: async (startDate, endDate, extra = {}) => {
    const response = await apiClient.get(`${BASE}/collections/`, {
      params: { start_date: startDate, end_date: endDate, ...extra },
    });
    const rows = response.data?.results ?? response.data ?? [];
    return Array.isArray(rows) ? rows.filter(r => !r.is_totals_row) : [];
  },

  // ── File exports ───────────────────────────────────────────────────────────

  /**
   * Trigger a browser file download for any report.
   * Uses an anchor click so it respects auth headers via cookie/session.
   * For token-based auth, opens the URL directly — the backend must accept
   * the token as a query param OR you can use a blob approach (see getBlob below).
   *
   * @param {"loan-book"|"collections"} report
   * @param {"excel"|"pdf"} format
   * @param {object} params  — same params as the JSON endpoint
   */
  downloadReport: async (report, format, params = {}) => {
    await _downloadFromPath(`${BASE}/${report}/`, report, format, params);
  },

  /**
   * Same as downloadReport, but for reports living under the `reports/` app
   * (Chart of Accounts, Profit & Loss) rather than `loans/reports/`.
   *
   * @param {"chart-of-accounts"|"profit-and-loss"} report
   * @param {"excel"|"pdf"} format
   * @param {object} params
   */
  downloadFinancialReport: async (report, format, params = {}) => {
    await _downloadFromPath(`reports/${report}/`, report, format, params);
  },

  // ── Convenience export wrappers ────────────────────────────────────────────

  downloadLoanBook: (startDate, endDate, status = "All", format = "excel", extra = {}) =>
    ReportService.downloadReport("loan-book", format, {
      start_date: startDate,
      end_date:   endDate,
      ...(status && status !== "All" && { status }),
      ...extra,
    }),

  // extra: { officer_id, view: "expected" } — view=expected exports what fell due instead of what was received.
  downloadCollections: (startDate, endDate, format = "excel", extra = {}) =>
    _downloadFromPath(`${BASE}/collections/`, extra.view === "expected" ? "expected_collections" : "collections",
      format, { start_date: startDate, end_date: endDate, ...extra }),

  // ── Chart of Accounts (reports app) ─────────────────────────────────────────

  /**
   * Categorized income (loan yield + legal fees + processing fees on loans
   * disbursed in the period) and expense (approved expenses by category)
   * accounts for a period. Requires the `accounting_advanced` feature.
   */
  getChartOfAccounts: async (startDate, endDate) => {
    const response = await apiClient.get("reports/chart-of-accounts/", {
      params: { start_date: startDate, end_date: endDate },
    });
    return response.data;
  },

  downloadChartOfAccounts: (startDate, endDate, format = "excel") =>
    ReportService.downloadFinancialReport("chart-of-accounts", format, {
      start_date: startDate,
      end_date:   endDate,
    }),

  // ── Profit & Loss (reports app) ─────────────────────────────────────────────

  /**
   * Total income minus total approved expenses for a period.
   * Requires the `accounting_advanced` feature.
   */
  getProfitAndLoss: async (startDate, endDate) => {
    const response = await apiClient.get("reports/profit-and-loss/", {
      params: { start_date: startDate, end_date: endDate },
    });
    return response.data;
  },

  downloadProfitAndLossSummary: (startDate, endDate, format = "excel") =>
    _downloadFromPath("reports/profit-and-loss/summary/", "profit_and_loss_summary", format, {
      start_date: startDate,
      end_date:   endDate,
    }),

  downloadProfitAndLoss: (startDate, endDate, format = "excel") =>
    ReportService.downloadFinancialReport("profit-and-loss", format, {
      start_date: startDate,
      end_date:   endDate,
    }),

  /**
   * Just total_income / total_expenses / net_profit — no per-category
   * breakdown, no export. Available on every plan (`accounting`), unlike
   * the itemized getProfitAndLoss above (`accounting_advanced` only).
   */
  getProfitAndLossSummary: async (startDate, endDate) => {
    const response = await apiClient.get("reports/profit-and-loss/summary/", {
      params: { start_date: startDate, end_date: endDate },
    });
    return response.data;
  },

  // ── Loan Repayment Report (reports app, paginated + summary) ───────────────
  repaymentReports: async (filters = {}) => {
    const response = await apiClient.get("reports/loan-repayments/", {
      params: filters,
    });
    return response.data;
  },

  // ── Loan Disbursement Report (reports app, paginated + summary) ─────────────
  disbursementReports: async (filters = {}) => {
    const response = await apiClient.get("reports/loan-disbursements/", {
      params: filters,
    });
    return response.data;
  },

  // ── Loan Applications Report (reports app, paginated + summary) ────────────
  // Was previously calling a method that didn't exist on this service —
  // the report page silently failed to load. Wired to the real endpoint.
  loanApplicationReports: async (filters = {}) => {
    const response = await apiClient.get("reports/loan-applications/", {
      params: filters,
    });
    return response.data;
  },

  exportLoanApplicationsExcel: async (filters = {}) => {
    const response = await apiClient.get("reports/loan-applications/export/excel/", {
      params: filters,
      responseType: "blob",
    });
    return response;
  },

  // ── Staff Performance Report (staff app) ────────────────────────────────────
  // One row per active loan officer for a given month (target/collected/
  // pending/rate), plus an org-wide week-by-week collections trend.
  getStaffPerformanceReport: async (month) => {
    const response = await apiClient.get("staff/performance-report/", {
      params: { month },
    });
    return response.data;
  },

  downloadStaffPerformanceReport: (month, format = "excel") =>
    _downloadFromPath("staff/performance-report/", "staff_performance", format, { month }),

  // ── Double-entry books (finance app, Pro) ───────────────────────────────────
  // statement: trial-balance | balance-sheet | income-statement | cash-flow |
  //            accounts | journal | ledger/<code>
  // A tenant without books enabled answers 409 { code: "ledger_disabled" }.

  getBooksStatus: async () => {
    const response = await apiClient.get("finance/accounting/status/");
    return response.data;
  },

  getBooksStatement: async (statement, params = {}) => {
    const response = await apiClient.get(`finance/accounting/${statement}/`, { params });
    return response.data;
  },

  // Writes (business admin): accounts/new, accounts/<code> (patch/delete),
  // journal/manual, journal/<id>/reverse, transfers, capital.
  // Invalid input → 400 { detail } with a user-facing message.
  sendBooks: async (method, path, payload = {}) => {
    const response = await apiClient[method](`finance/accounting/${path}`, method === "delete" ? undefined : payload);
    return response.data;
  },

  downloadBooksStatement: (statement, format = "excel", params = {}) =>
    _downloadFromPath(`finance/accounting/${statement}/`, statement.replace(/[/-]/g, "_"), format, params),

  // ── Report pack — one endpoint, self-describing columns ─────────────────────
  // report: arrears | collection-rate | mpesa-repayments | inactive-customers | borrowers | disbursements |
  //         par | fees | loan-products | loan-officers | written-off | branches | daily | monthly | cbk-*

  getReportPack: async (report, params = {}) => {
    const response = await apiClient.get(`${BASE}/pack/${report}/`, { params });
    return response.data;
  },

  downloadReportPack: (report, format = "excel", params = {}) =>
    _downloadFromPath(`${BASE}/pack/${report}/`, report.replace(/-/g, "_"), format, params),

  // ── Executive Analytics — open-book snapshot with charts (JSON) / multi-page PDF ──
  getExecutiveAnalytics: async (params = {}) => {
    const response = await apiClient.get(`${BASE}/executive/`, { params });
    return response.data;
  },

  downloadExecutiveAnalytics: (params = {}, format = "pdf") =>
    _downloadFromPath(`${BASE}/executive/`, "executive_analytics", format, params),

  // ── Collection sheets (loans app) — sheet: daily | missed | past_maturity ───
  // params: { date, include_arrears, officer_id } (date/include_arrears: daily only)

  getCollectionSheet: async (sheet, params = {}) => {
    const response = await apiClient.get(`loans/collection-sheets/${sheet}/`, { params });
    return response.data;
  },

  downloadCollectionSheet: (sheet, format = "pdf", params = {}) =>
    _downloadFromPath(`loans/collection-sheets/${sheet}/`, `${sheet}_collection_sheet`, format, params),

  // What Send would do: counts, who can't be reached, and sample message text.
  previewCollectionSheetSms: async (sheet, loanIds, date) => {
    const response = await apiClient.get(`loans/collection-sheets/${sheet}/send-sms/`, {
      params: { loan_ids: loanIds.join(","), ...(date ? { date } : {}) },
    });
    return response.data;
  },

  // Queues one SMS/email reminder per loan; resolves to { queued }.
  sendCollectionSheetSms: async (sheet, loanIds, date) => {
    const response = await apiClient.post(`loans/collection-sheets/${sheet}/send-sms/`, {
      loan_ids: loanIds,
      ...(date ? { date } : {}),
    });
    return response.data;
  },
};

export default ReportService;