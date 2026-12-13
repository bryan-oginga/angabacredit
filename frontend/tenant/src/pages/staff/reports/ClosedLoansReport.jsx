/**
 * pages/staff/reports/ClosedLoansReport.jsx
 *
 * Route: /reports/closed-loans
 *
 * Archive view of loans that are no longer active in the portfolio —
 * Closed (fully repaid), Rejected, or Disbursement Failed. These loans
 * still appear in the Loan Book report too; this page exists so staff
 * can review the closed book on its own without wading through active
 * loans, and without a stray "overdue" label on a loan that's done.
 */

import { useState, useEffect, useCallback } from "react";
import ReportService from "@/services/api/ReportService";
import OrganizationService from "@/services/api/OrganizationService";
import { useLocalization } from "@/contexts/localization/LocalizationContext";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import { Search, CheckCircle2 } from "lucide-react";
import { cn } from "@/lib/utils";
import ReportLayout from "./ReportLayout";
import { ColumnPicker, useColumnChoice } from "./ColumnPicker";
import { LoanRegisterTable, loanRegisterColumns } from "./LoanRegisterTable";
import { StatusBadge, EmptyState, ReportLoading, useTableSort, useTableSearch, useExportLoading, fmtMoney } from "./ReportUI";
import { useReportDates } from "./useReportDates";
import { OfficerFilterSelect } from "@/components/reports/OfficerFilterSelect";

// Terminal statuses only — loans that are no longer active in the portfolio.
const STATUS_OPTIONS = ["Closed", "Rejected", "Disbursement_Failed", "Written_Off"];
const STATUS_LABELS = {
  Closed: "Closed",
  Rejected: "Rejected",
  Disbursement_Failed: "Disbursement Failed",
  Written_Off: "Written Off",
};

const shortDateTz = (raw, timeZone = "Africa/Nairobi") => {
  if (!raw) return "—";
  const d = new Date(raw);
  if (isNaN(d)) return raw;
  const parts = new Intl.DateTimeFormat("en-US", { timeZone, day: "numeric", month: "short", year: "2-digit" }).formatToParts(d);
  const val = (t) => parts.find(p => p.type === t)?.value ?? "";
  return `${val("day")} ${val("month")} '${val("year")}`;
};

export default function ClosedLoansReport() {
  const { currencySymbol: symbol, timezone } = useLocalization();
  const fmt = (n) => fmtMoney(n, symbol);
  const shortDate = (raw) => shortDateTz(raw, timezone);

  const { preset, startDate, endDate, applyPreset, setCustomStart, setCustomEnd } = useReportDates("month");

  const [rows,         setRows]        = useState([]);
  const [loading,      setLoading]     = useState(false);
  const [exportError,  setExportError] = useState(null);
  const [statusFilter, setStatusFilter] = useState("Closed");
  const [orgInfo,      setOrgInfo]     = useState(null);

  const { exporting, startExport, endExport } = useExportLoading();
  const [officerId,    setOfficerId]   = useState("");
  const extra = officerId ? { officer_id: officerId } : {};

  useEffect(() => {
    OrganizationService.getSettings().then(d => setOrgInfo(d)).catch(() => {});
  }, []);

  const fetchData = useCallback(async () => {
    setLoading(true);
    try {
      const data = await ReportService.getLoanBook(startDate, endDate, statusFilter, officerId ? { officer_id: officerId } : {});
      setRows(data);
    } catch (e) {
      console.error("Closed loans fetch failed", e);
    } finally {
      setLoading(false);
    }
  }, [startDate, endDate, statusFilter, officerId]);

  useEffect(() => { fetchData(); }, [fetchData]);

  const { filtered, search, setSearch } = useTableSearch(rows);
  const { sorted, sortField, sortDir, handleSort } = useTableSort(filtered);

  const sum       = (key) => sorted.reduce((acc, r) => acc + Number(r[key] || 0), 0);

  // Opens on a short set of columns; the Columns menu adds the rest.
  const colChoice = useColumnChoice("closed-loans",
    loanRegisterColumns({ fmt, shortDate, showFees: true }),
    ["member_name", "application_ref", "loan_product_name", "disbursement_date", "principal_amount", "amount_paid", "outstanding_balance", "loan_status", "profit"]);

  const handleExcelExport = async () => {
    setExportError(null);
    startExport("excel");
    try {
      await ReportService.downloadLoanBook(startDate, endDate, statusFilter, "excel", extra);
    } catch (e) {
      setExportError(
        e.response?.status === 404
          ? "Excel export not available — ask your developer to enable ?format=excel on the backend."
          : `Export failed: ${e.message}`
      );
    } finally {
      endExport("excel");
    }
  };

  const handlePdfExport = async () => {
    setExportError(null);
    startExport("pdf");
    try {
      await ReportService.downloadLoanBook(startDate, endDate, statusFilter, "pdf", extra);
    } catch (e) {
      setExportError(`PDF failed: ${e.message}`);
    } finally {
      endExport("pdf");
    }
  };

  return (
    <ReportLayout
      title="Closed Loans"
      icon={CheckCircle2}
      description="Loans no longer active — closed, rejected, or failed disbursement"
      startDate={startDate}
      endDate={endDate}
      preset={preset}
      onPresetChange={applyPreset}
      onStartChange={setCustomStart}
      onEndChange={setCustomEnd}
      onRefresh={fetchData}
      filters={<OfficerFilterSelect value={officerId} onChange={(e) => setOfficerId(e.target.value)} />}
      onExcelExport={handleExcelExport}
      onPdfExport={handlePdfExport}
      excelLoading={exporting.excel}
      pdfLoading={exporting.pdf}
    >
      {exportError && (
        <div className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 flex items-center justify-between gap-3">
          <p className="text-sm text-amber-700">{exportError}</p>
          <button onClick={() => setExportError(null)} className="text-amber-400 hover:text-amber-600 shrink-0">✕</button>
        </div>
      )}

      <div>
        <Card className="shadow-sm overflow-hidden rounded-2xl border-border">

          <CardHeader className="pb-3 border-b border-border bg-muted/60 px-4 sm:px-6">
            <div className="flex flex-col gap-3 w-full lg:flex-row lg:items-center">
              <div className="shrink-0">
                <CardTitle className="text-base text-foreground">Closed Loans</CardTitle>
                <p className="text-xs text-muted-foreground mt-0.5">
                  {startDate} — {endDate} · {sorted.length} loans
                </p>
              </div>
              <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-2 lg:ml-auto">
                <Select value={statusFilter} onValueChange={setStatusFilter}>
                  <SelectTrigger className="h-8 w-full sm:w-44 text-xs">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {STATUS_OPTIONS.map(s => (
                      <SelectItem key={s} value={s} className="text-xs">{STATUS_LABELS[s]}</SelectItem>
                    ))}
                  </SelectContent>
                </Select>
                <div className="hidden lg:block"><ColumnPicker {...colChoice.pickerProps} /></div>
                <div className="relative w-full sm:w-64">
                  <Search className="absolute left-2.5 top-1/2 -translate-y-1/2 h-3.5 w-3.5 text-muted-foreground" />
                  <Input
                    placeholder="Search client, ref, product…"
                    value={search}
                    onChange={e => setSearch(e.target.value)}
                    className="h-8 pl-8 w-full text-xs"
                  />
                </div>
              </div>
            </div>
          </CardHeader>

          <CardContent className="p-0">
            {loading ? <ReportLoading /> : sorted.length === 0 ? <EmptyState /> : (
              <>
              {/* Mobile / tablet — stacked cards */}
              <div className="lg:hidden divide-y divide-border">
                {sorted.map((r, idx) => (
                  <div key={r.id ?? idx} className="p-4 space-y-3">
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <p className="font-semibold text-foreground truncate">{r.member_name}</p>
                        <p className="text-xs text-muted-foreground truncate">
                          {r.membership_number || "—"} · {r.phone || "—"}
                        </p>
                      </div>
                      <StatusBadge status={r.loan_status} />
                    </div>

                    <div className="flex items-center justify-between gap-2 text-xs">
                      <span className="font-mono font-bold text-foreground truncate">{r.application_ref}</span>
                      <span className="text-muted-foreground truncate">{r.loan_product_name || "—"}</span>
                    </div>

                    <div className="grid grid-cols-2 gap-x-3 gap-y-2 text-xs">
                      <div>
                        <p className="text-muted-foreground">Principal</p>
                        <p className="font-bold tabular-nums text-foreground">{fmt(r.principal_amount)}</p>
                      </div>
                      <div>
                        <p className="text-muted-foreground">Repaid</p>
                        <p className="font-semibold tabular-nums text-green-700">{fmt(r.amount_paid)}</p>
                      </div>
                      <div>
                        <p className="text-muted-foreground">Balance</p>
                        <p className="font-bold tabular-nums text-brand-primary">{fmt(r.outstanding_balance)}</p>
                      </div>
                      <div>
                        <p className="text-muted-foreground">Margin</p>
                        <p className="font-bold tabular-nums text-emerald-700">{fmt(r.profit)}</p>
                      </div>
                    </div>

                    <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 text-[11px] text-muted-foreground pt-2 border-t border-border">
                      <span>App {shortDate(r.application_date)}</span>
                      <span>Disb {shortDate(r.disbursement_date)}</span>
                      <span className={cn(r.loan_status === "Closed" && r.days_overdue > 0 && "text-amber-600 font-semibold")}>
                        {r.loan_status === "Closed" && r.days_overdue > 0
                          ? `Was ${r.days_overdue}d overdue`
                          : STATUS_LABELS[r.loan_status] || r.loan_status}
                      </span>
                    </div>
                  </div>
                ))}

                {/* Totals summary */}
                <div className="p-4 bg-brand-primary/5">
                  <p className="text-xs font-bold text-brand-primary uppercase tracking-wider mb-2">
                    Totals — {sorted.length} loans
                  </p>
                  <div className="grid grid-cols-2 gap-x-3 gap-y-2 text-xs">
                    <div>
                      <p className="text-muted-foreground">Principal</p>
                      <p className="font-bold tabular-nums text-brand-primary">{fmt(sum("principal_amount"))}</p>
                    </div>
                    <div>
                      <p className="text-muted-foreground">Repaid</p>
                      <p className="font-bold tabular-nums text-green-700">{fmt(sum("amount_paid"))}</p>
                    </div>
                    <div>
                      <p className="text-muted-foreground">Balance</p>
                      <p className="font-bold tabular-nums text-brand-primary">{fmt(sum("outstanding_balance"))}</p>
                    </div>
                    <div>
                      <p className="text-muted-foreground">Margin</p>
                      <p className="font-bold tabular-nums text-emerald-700">{fmt(sum("profit"))}</p>
                    </div>
                  </div>
                </div>
              </div>

              {/* Desktop — the picked columns */}
              <LoanRegisterTable columns={colChoice.columns} rows={sorted} fmt={fmt}
                                 sortField={sortField} sortDir={sortDir} onSort={handleSort} />
              </>
            )}
          </CardContent>
        </Card>
      </div>

      {sorted.length > 0 && (
        <p className="text-[11px] text-muted-foreground text-right mt-1 px-1">
          * Fees = Legal Fee + Processing Fee combined
        </p>
      )}
    </ReportLayout>
  );
}
