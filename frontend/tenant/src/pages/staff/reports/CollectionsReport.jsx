/**
 * pages/staff/reports/CollectionsReport.jsx
 *
 * Route: /reports/collections  (?view=expected opens on the Expected list, ?preset=today on today)
 * Two lists for the period:
 *   - Received — every repayment received, with totals
 *   - Expected — every instalment that falls due, what's paid and what's left
 * Cards compare expected against collected. When nothing has been received
 * yet (e.g. "Today" first thing in the morning) the page shows what is due
 * instead of an empty table.
 */

import { useState, useEffect, useCallback } from "react";
import { useSearchParams } from "react-router-dom";
import ReportService from "@/services/api/ReportService";
import { useLocalization } from "@/contexts/localization/LocalizationContext";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import {
  Table, TableBody, TableCell, TableHead, TableHeader, TableRow,
} from "@/components/ui/table";
import { Search, ClipboardList, CheckCircle, CalendarClock, Percent, Users } from "lucide-react";
import { cn } from "@/lib/utils";
import ReportLayout from "./ReportLayout";
import { SortTh, StatCard, EmptyState, ReportLoading, useTableSort, useTableSearch, useExportLoading, fmtMoney, fmtDate, HEAD_ROW } from "./ReportUI";
import { useReportDates } from "./useReportDates";
import { OfficerFilterSelect } from "@/components/reports/OfficerFilterSelect";

// "MANUAL_REPAYMENT" → "Manual repayment", "MPESA" → "M-Pesa".
const readable = (v) => {
  if (!v) return "—";
  if (["MPESA", "M-PESA"].includes(v.toUpperCase())) return "Mobile money";
  const s = v.replace(/_/g, " ").toLowerCase();
  return s.charAt(0).toUpperCase() + s.slice(1);
};

const STATUS_STYLE = {
  Paid: "text-brand-primary dark:text-brand-secondary",
  "Partly paid": "text-amber-600",
  Missed: "text-red-600",
  Due: "text-muted-foreground",
};

const sumOf = (rows, key) => rows.reduce((a, r) => a + Number(r[key] || 0), 0);

export default function CollectionsReport() {
  const { currencySymbol: symbol } = useLocalization();
  const fmt = (n) => fmtMoney(n, symbol);
  const [searchParams] = useSearchParams();

  const { preset, startDate, endDate, applyPreset, setCustomStart, setCustomEnd } = useReportDates(searchParams.get("preset") || "month");

  const [received, setReceived] = useState([]);
  const [expected, setExpected] = useState([]);
  const [loading,  setLoading]  = useState(false);
  const [error,    setError]    = useState(null);
  const [officerId, setOfficerId] = useState("");
  // null = automatic: Received, or Expected when nothing was received in the period.
  const [picked, setPicked] = useState(searchParams.get("view") === "expected" ? "expected" : null);

  const { exporting, startExport, endExport } = useExportLoading();
  const extra = officerId ? { officer_id: officerId } : {};
  const extraKey = JSON.stringify(extra);

  const fetchData = useCallback(async () => {
    setLoading(true);
    setError(null);
    const params = JSON.parse(extraKey);
    try {
      const [got, due] = await Promise.all([
        ReportService.getCollections(startDate, endDate, params),
        ReportService.getCollections(startDate, endDate, { ...params, view: "expected" }),
      ]);
      setReceived(got);
      setExpected(due);
    } catch (e) {
      console.error(e);
      setError("Could not load collections. Please try again.");
    } finally { setLoading(false); }
  }, [startDate, endDate, extraKey]);

  useEffect(() => { fetchData(); }, [fetchData]);

  const view = picked ?? (received.length === 0 && expected.length > 0 ? "expected" : "received");
  const rows = view === "expected" ? expected : received;

  const { filtered, search, setSearch } = useTableSearch(rows);
  const { sorted, sortField, sortDir, handleSort } = useTableSort(filtered);

  const handleExport = async (format) => {
    startExport(format);
    try {
      await ReportService.downloadCollections(startDate, endDate, format,
        { ...extra, ...(view === "expected" ? { view: "expected" } : {}) });
    } catch (e) { console.error(e); setError("Export failed."); }
    finally { endExport(format); }
  };

  // Cards: what was supposed to come in vs what did.
  const totalCollected = sumOf(received, "amount");
  const expectedTotal  = sumOf(expected, "amount_due");
  const expectedPaid   = expected.reduce((a, r) => a + Math.min(Number(r.amount_paid || 0), Number(r.amount_due || 0)), 0);
  const expectedLeft   = sumOf(expected, "balance");
  const rate           = expectedTotal > 0 ? (expectedPaid / expectedTotal) * 100 : 0;
  const uniqueMembers  = new Set(received.map(r => r.membership_number)).size;
  const uniqueLoans    = new Set(received.map(r => r.application_ref)).size;
  const loansDue       = new Set(expected.map(r => r.application_ref)).size;

  const sortProps = { sortField, sortDir, onSort: handleSort };

  return (
    <ReportLayout
      title="Collections Report"
      icon={ClipboardList}
      description="What was expected and what was received in the selected period"
      startDate={startDate}
      endDate={endDate}
      preset={preset}
      onPresetChange={applyPreset}
      onStartChange={setCustomStart}
      onEndChange={setCustomEnd}
      onRefresh={fetchData}
      filters={<OfficerFilterSelect value={officerId} onChange={(e) => setOfficerId(e.target.value)} />}
      onExcelExport={() => handleExport("excel")}
      onPdfExport={() => handleExport("pdf")}
      excelLoading={exporting.excel}
      pdfLoading={exporting.pdf}
    >
      {error && (
        <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-600">{error}</div>
      )}

      {/* Summary strip */}
      {!loading && (
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
          <StatCard label="Expected" value={fmt(expectedTotal)}
                    sub={`${loansDue} loans due · ${fmt(expectedLeft)} unpaid`} icon={CalendarClock} />
          <StatCard label="Collected" value={fmt(totalCollected)}
                    sub={`${received.length} payments`} icon={CheckCircle} accent />
          <StatCard label="Collection Rate" value={`${rate.toFixed(1)}%`}
                    sub={`${fmt(expectedPaid)} of ${fmt(expectedTotal)} due is paid`} icon={Percent} />
          <StatCard label="Clients Paid" value={uniqueMembers}
                    sub={`across ${uniqueLoans} loans`} icon={Users} />
        </div>
      )}

      <Card className="border border-border shadow-sm">
        <CardHeader className="pb-3 border-b border-border bg-muted/60">
          <div className="flex flex-col sm:flex-row sm:items-center gap-3">
            <div>
              <div className="flex items-center gap-1.5">
                {[["received", "Received"], ["expected", "Expected"]].map(([key, label]) => (
                  <button
                    key={key}
                    onClick={() => setPicked(key)}
                    className={cn(
                      "px-3 py-1.5 rounded-lg text-xs font-semibold transition-all",
                      view === key ? "bg-brand-primary text-white shadow-sm" : "bg-muted text-muted-foreground hover:bg-accent",
                    )}
                  >
                    {label} ({key === "expected" ? expected.length : received.length})
                  </button>
                ))}
              </div>
              <CardTitle className="sr-only">{view === "expected" ? "Expected collections" : "Collections"}</CardTitle>
              <p className="text-xs text-muted-foreground mt-1.5">
                {startDate} — {endDate} · {view === "expected"
                  ? `${sorted.length} instalments due`
                  : `${sorted.length} payments`}
                {!picked && view === "expected" && received.length === 0 && " · nothing received yet, showing what is due"}
              </p>
            </div>
            <div className="relative ml-auto">
              <Search className="absolute left-2.5 top-1/2 -translate-y-1/2 h-3.5 w-3.5 text-muted-foreground" />
              <Input
                placeholder="Search…"
                value={search}
                onChange={e => setSearch(e.target.value)}
                className="h-8 pl-8 w-44 text-xs"
              />
            </div>
          </div>
        </CardHeader>

        <CardContent className="p-0">
          {loading ? <ReportLoading /> : sorted.length === 0 ? (
            <EmptyState
              message={view === "expected" ? "Nothing falls due in this period" : "No payments received in this period"}
            />
          ) : view === "expected" ? (
            <div className="overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow className={HEAD_ROW}>
                    <SortTh label="Due Date"     field="due_date"          {...sortProps} />
                    <SortTh label="Client"       field="member_name"       {...sortProps} />
                    <SortTh label="Membership #" field="membership_number" {...sortProps} />
                    <SortTh label="Phone"        field="phone"             {...sortProps} />
                    <SortTh label="Loan Ref"     field="application_ref"   {...sortProps} />
                    <SortTh label="Officer"      field="officer_name"      {...sortProps} />
                    <SortTh label="Inst."        field="installment_number" {...sortProps} />
                    <SortTh label="Amount Due"   field="amount_due"        {...sortProps} />
                    <SortTh label="Paid"         field="amount_paid"       {...sortProps} />
                    <SortTh label="Balance"      field="balance"           {...sortProps} />
                    <SortTh label="Status"       field="status"            {...sortProps} />
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {sorted.map((r, idx) => (
                    <TableRow key={`${r.application_ref}-${r.installment_number}-${idx}`} className="border-b border-border hover:bg-brand-primary/3 transition-colors">
                      <TableCell className="px-4 py-3 text-xs text-muted-foreground whitespace-nowrap">{fmtDate(r.due_date)}</TableCell>
                      <TableCell className="px-4 py-3 font-semibold text-foreground text-sm whitespace-nowrap">{r.member_name}</TableCell>
                      <TableCell className="px-4 py-3 font-mono text-xs text-brand-primary">{r.membership_number}</TableCell>
                      <TableCell className="px-4 py-3 text-xs text-muted-foreground whitespace-nowrap">{r.phone}</TableCell>
                      <TableCell className="px-4 py-3 font-mono text-xs font-bold text-foreground whitespace-nowrap">{r.application_ref}</TableCell>
                      <TableCell className="px-4 py-3 text-xs text-muted-foreground whitespace-nowrap">{r.officer_name || "—"}</TableCell>
                      <TableCell className="px-4 py-3 text-xs tabular-nums">{r.installment_number}</TableCell>
                      <TableCell className="px-4 py-3 text-sm font-semibold tabular-nums whitespace-nowrap">{fmt(r.amount_due)}</TableCell>
                      <TableCell className="px-4 py-3 text-sm tabular-nums text-green-700 whitespace-nowrap">{fmt(r.amount_paid)}</TableCell>
                      <TableCell className="px-4 py-3 text-sm tabular-nums whitespace-nowrap">{fmt(r.balance)}</TableCell>
                      <TableCell className={cn("px-4 py-3 text-xs font-semibold whitespace-nowrap", STATUS_STYLE[r.status])}>{r.status}</TableCell>
                    </TableRow>
                  ))}

                  <TableRow className="bg-brand-primary/5 border-t-2 border-brand-primary/20">
                    <TableCell colSpan={7} className="px-4 py-3 text-xs font-bold text-brand-primary uppercase tracking-wider">
                      TOTALS — {sorted.length} instalments
                    </TableCell>
                    <TableCell className="px-4 py-3 text-sm font-bold tabular-nums whitespace-nowrap">{fmt(sumOf(sorted, "amount_due"))}</TableCell>
                    <TableCell className="px-4 py-3 text-sm font-bold text-green-700 tabular-nums whitespace-nowrap">{fmt(sumOf(sorted, "amount_paid"))}</TableCell>
                    <TableCell className="px-4 py-3 text-sm font-bold tabular-nums whitespace-nowrap">{fmt(sumOf(sorted, "balance"))}</TableCell>
                    <TableCell />
                  </TableRow>
                </TableBody>
              </Table>
            </div>
          ) : (
            <div className="overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow className={HEAD_ROW}>
                    <SortTh label="Date"          field="repayment_date"   {...sortProps} />
                    <SortTh label="Client"        field="member_name"      {...sortProps} />
                    <SortTh label="Membership #"  field="membership_number" {...sortProps} />
                    <SortTh label="Phone"         field="phone"            {...sortProps} />
                    <SortTh label="Loan Ref"      field="application_ref"  {...sortProps} />
                    <SortTh label="Amount Paid"   field="amount"           {...sortProps} />
                    <SortTh label="Method"        field="repayment_method" {...sortProps} />
                    <SortTh label="Type"          field="repayment_type"   {...sortProps} />
                    <TableHead className="px-4 py-3 text-[11px] font-semibold uppercase tracking-wider text-white">Receipt #</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {sorted.map((r, idx) => (
                    <TableRow key={r.id ?? idx} className="border-b border-border hover:bg-brand-primary/3 transition-colors">
                      <TableCell className="px-4 py-3 text-xs text-muted-foreground whitespace-nowrap">{fmtDate(r.repayment_date)}</TableCell>
                      <TableCell className="px-4 py-3 font-semibold text-foreground text-sm whitespace-nowrap">{r.member_name}</TableCell>
                      <TableCell className="px-4 py-3 font-mono text-xs text-brand-primary">{r.membership_number}</TableCell>
                      <TableCell className="px-4 py-3 text-xs text-muted-foreground whitespace-nowrap">{r.phone}</TableCell>
                      <TableCell className="px-4 py-3 font-mono text-xs font-bold text-foreground whitespace-nowrap">{r.application_ref}</TableCell>
                      <TableCell className="px-4 py-3 text-sm font-bold tabular-nums text-green-700 whitespace-nowrap">{fmt(r.amount)}</TableCell>
                      <TableCell className="px-4 py-3 text-xs font-medium text-muted-foreground whitespace-nowrap">
                        {readable(r.repayment_method)}
                      </TableCell>
                      <TableCell className="px-4 py-3 text-xs font-medium text-foreground whitespace-nowrap">
                        {readable(r.repayment_type)}
                      </TableCell>
                      <TableCell className="px-4 py-3 font-mono text-[11px] text-muted-foreground">{r.reference || "—"}</TableCell>
                    </TableRow>
                  ))}

                  {/* Totals */}
                  <TableRow className="bg-brand-primary/5 border-t-2 border-brand-primary/20">
                    <TableCell colSpan={5} className="px-4 py-3 text-xs font-bold text-brand-primary uppercase tracking-wider">
                      TOTALS — {sorted.length} payments
                    </TableCell>
                    <TableCell className="px-4 py-3 text-sm font-bold text-green-700 tabular-nums whitespace-nowrap">
                      {fmt(sumOf(sorted, "amount"))}
                    </TableCell>
                    <TableCell colSpan={3} />
                  </TableRow>
                </TableBody>
              </Table>
            </div>
          )}
        </CardContent>
      </Card>
    </ReportLayout>
  );
}
