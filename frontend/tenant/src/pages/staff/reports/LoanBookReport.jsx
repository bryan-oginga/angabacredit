/**
 * pages/staff/reports/LoanBookReport.jsx
 *
 * Route: /reports/loan-book
 * Every loan in the period, full width. Opens on a short set of columns; the
 * Columns menu adds the rest (phone, interest, fees, margin…). Below lg the
 * loans show as cards. PDF/Excel come from the backend (?format=pdf|excel).
 */

import { useState, useEffect, useCallback } from "react";
import ReportService from "@/services/api/ReportService";
import OrganizationSettingsService from "@/services/api/SettingsService";
import { useLocalization } from "@/contexts/localization/LocalizationContext";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import { Search, Wallet } from "lucide-react";
import { cn } from "@/lib/utils";
import ReportLayout from "./ReportLayout";
import { ColumnPicker, useColumnChoice } from "./ColumnPicker";
import { LoanRegisterTable, loanRegisterColumns } from "./LoanRegisterTable";
import { StatusBadge, EmptyState, ReportLoading, useTableSort, useTableSearch, useExportLoading, fmtMoney } from "./ReportUI";
import { useReportDates } from "./useReportDates";
import { OfficerFilterSelect } from "@/components/reports/OfficerFilterSelect";

const STATUS_OPTIONS = ["All", "Active", "Disbursed", "Approved", "Pending", "Closed"];

// Timestamps like application_date/disbursement_date are real instants, often
// close to local midnight. Reading the calendar day via d.getDate()/getMonth()
// (or toLocaleDateString() with no timeZone) resolves it in the VIEWER's
// browser/OS timezone, not the tenant's — silently rendering the wrong day.
// The helper takes an explicit timeZone; the component below binds it to the
// workspace's own timezone from useLocalization().
const shortDateTz = (raw, timeZone = "Africa/Nairobi") => {
  if (!raw) return "—";
  const d = new Date(raw);
  if (isNaN(d)) return raw;
  const parts = new Intl.DateTimeFormat("en-US", { timeZone, day: "numeric", month: "short", year: "2-digit" }).formatToParts(d);
  const val = (t) => parts.find(p => p.type === t)?.value ?? "";
  return `${val("day")} ${val("month")} '${val("year")}`;
};


// ─── Component ────────────────────────────────────────────────────────────────
export default function LoanBookReport() {
  const { currencySymbol: symbol, timezone } = useLocalization();
  const fmt = (n) => fmtMoney(n, symbol);
  const shortDate = (raw) => shortDateTz(raw, timezone);

  const { preset, startDate, endDate, applyPreset, setCustomStart, setCustomEnd } = useReportDates("month");

  const [rows,         setRows]        = useState([]);
  const [loading,      setLoading]     = useState(false);
  const [exportError,  setExportError] = useState(null);
  const [statusFilter, setStatusFilter] = useState("All");

  const { exporting, startExport, endExport } = useExportLoading();
  const [officerId,    setOfficerId]   = useState("");
  const extra = officerId ? { officer_id: officerId } : {};

  const [feeToggles,   setFeeToggles]  = useState({ legal: false, processing: false });

  useEffect(() => {
    OrganizationSettingsService.getSettings()
      .then((st) => setFeeToggles({
        legal:      Boolean(st?.financial?.legal_fee_enabled),
        processing: Boolean(st?.financial?.processing_fee_enabled),
      }))
      .catch(() => {});
  }, []);

  const fetchData = useCallback(async () => {
    setLoading(true);
    try {
      const data = await ReportService.getLoanBook(startDate, endDate, statusFilter, officerId ? { officer_id: officerId } : {});
      setRows(data);
    } catch (e) {
      console.error("Loan book fetch failed", e);
    } finally {
      setLoading(false);
    }
  }, [startDate, endDate, statusFilter, officerId]);

  useEffect(() => { fetchData(); }, [fetchData]);

  const { filtered, search, setSearch } = useTableSearch(rows);
  const { sorted, sortField, sortDir, handleSort } = useTableSort(filtered);

  const sum       = (key) => sorted.reduce((acc, r) => acc + Number(r[key] || 0), 0);

  // Which fees this organisation charges: switched on in settings, or present on
  // a loan in the report (imported / older loans). No fees at all → no Fees column.
  const showChattel    = feeToggles.legal      || rows.some((r) => Number(r.legal_fee || 0) > 0);
  const showProcessing = feeToggles.processing || rows.some((r) => Number(r.processing_fee || 0) > 0);
  const feeParts = [showChattel && "Chattel Fee", showProcessing && "Processing Fee"].filter(Boolean);
  const feeNote  = feeParts.length === 2 ? "* Fees = Chattel Fee + Processing Fee combined"
                 : feeParts.length === 1 ? `* Fees = ${feeParts[0]}` : null;

  // Opens on a short set of columns; the Columns menu adds the rest.
  const colChoice = useColumnChoice("loan-book",
    loanRegisterColumns({ fmt, shortDate, showFees: Boolean(feeNote) }),
    ["member_name", "application_ref", "loan_product_name", "disbursement_date", "principal_amount", "amount_paid", "outstanding_balance", "due_date", "loan_status"]);

  // ── Excel ──────────────────────────────────────────────────────────────────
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

  // ── PDF (backend) ──────────────────────────────────────────────────────────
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

  // ─── JSX ──────────────────────────────────────────────────────────────────
  return (
    <ReportLayout
      title="Loan Book"
      icon={Wallet}
      description="Full loan portfolio — principal, interest, fees, balance and profit"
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

          {/* Toolbar */}
          <CardHeader className="pb-3 border-b border-border bg-muted/60 px-4 sm:px-6">
            <div className="flex flex-col gap-3 w-full lg:flex-row lg:items-center">
              <div className="shrink-0">
                <CardTitle className="text-base text-foreground">Loan Book</CardTitle>
                <p className="text-xs text-muted-foreground mt-0.5">
                  {startDate} — {endDate} · {sorted.length} loans
                </p>
              </div>
              <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-2 lg:ml-auto">
                <Select value={statusFilter} onValueChange={setStatusFilter}>
                  <SelectTrigger className="h-8 w-full sm:w-36 text-xs">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {STATUS_OPTIONS.map(s => (
                      <SelectItem key={s} value={s} className="text-xs">{s}</SelectItem>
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
              {/* Mobile / tablet — stacked cards. 15 dense numeric columns don't
                  work in any table layout below lg, even with horizontal scroll. */}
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
                      <span className={cn(
                        r.loan_status === "Closed"
                          ? r.days_overdue > 0 && "text-amber-600 font-medium"
                          : r.days_overdue > 0 && "text-red-600 font-semibold"
                      )}>
                        {r.loan_status === "Closed"
                          ? (r.days_overdue > 0 ? `Closed · was ${r.days_overdue}d overdue` : "Closed")
                          : `Due ${shortDate(r.due_date)}${r.days_overdue > 0 ? ` · ${r.days_overdue}d overdue` : ""}`}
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

      {sorted.length > 0 && feeNote && (
        <p className="text-[11px] text-muted-foreground text-right mt-1 px-1">{feeNote}</p>
      )}
    </ReportLayout>
  );
}