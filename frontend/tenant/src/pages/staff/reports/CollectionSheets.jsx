/**
 * pages/staff/reports/CollectionSheets.jsx
 *
 * Route: /collection-sheets   (plan feature: collection_sheets)
 * Field-collection worklists: Daily, Missed Repayments, Past Maturity, and
 * By Due Date (loans whose own due date is in a range, future included).
 * Print (PDF has blank Collected/Signature columns), export, or text the
 * selected borrowers. Loan officers only see their own loans (server-side).
 */

import { useState, useEffect, useCallback, useMemo } from "react";
import ReportService from "@/services/api/ReportService";
import { useLocalization } from "@/contexts/localization/LocalizationContext";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import {
  Table, TableBody, TableCell, TableHead, TableHeader, TableRow,
} from "@/components/ui/table";
import {
  Loader2, MessageSquare, Search,
  CheckCircle2, AlertCircle,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { presetPillClass } from "@/components/common/presetPill";
import RecordRepaymentDialog from "@/pages/staff/loans/RecordRepaymentDialog";
import { usePermissions } from "@/hooks/permissions/usePermissions";
import SendRemindersDialog from "@/pages/staff/reports/SendRemindersDialog";
import ExportButtons from "@/components/common/ExportButtons";
import { OfficerFilterSelect } from "@/components/reports/OfficerFilterSelect";
import { SortTh, EmptyState, ReportLoading, useTableSort, useTableSearch, useExportLoading, fmtMoney, fmtDate, HEAD_ROW } from "./ReportUI";

const todayISO = () => new Date().toLocaleDateString("en-CA"); // YYYY-MM-DD, local day
const shiftISO = (days) => { const d = new Date(); d.setDate(d.getDate() + days); return d.toLocaleDateString("en-CA"); };
const monthStartISO = () => { const d = new Date(); d.setDate(1); return d.toLocaleDateString("en-CA"); };
const monthEndISO = () => { const d = new Date(); d.setMonth(d.getMonth() + 1, 0); return d.toLocaleDateString("en-CA"); };

// Date presets. Daily: one day. Missed / past maturity: a range ("due between" /
// "matured between"); "All time" sends no dates — everything outstanding.
const DAY_PRESETS = [
  { key: "today", label: "Today", from: () => todayISO() },
  { key: "yesterday", label: "Yesterday", from: () => shiftISO(-1) },
  { key: "tomorrow", label: "Tomorrow", from: () => shiftISO(1) },
];
const RANGE_PRESETS = [
  { key: "today", label: "Today", from: () => todayISO(), to: () => todayISO() },
  { key: "yesterday", label: "Yesterday", from: () => shiftISO(-1), to: () => shiftISO(-1) },
  { key: "week", label: "Last 7 days", from: () => shiftISO(-6), to: () => todayISO() },
  { key: "month", label: "This month", from: () => monthStartISO(), to: () => todayISO() },
  { key: "all", label: "All time", from: () => "", to: () => "" },
];
// By due date: a look-ahead, so the presets run forward.
const DUE_PRESETS = [
  { key: "today", label: "Today", from: () => todayISO(), to: () => todayISO() },
  { key: "tomorrow", label: "Tomorrow", from: () => shiftISO(1), to: () => shiftISO(1) },
  { key: "next7", label: "Next 7 days", from: () => todayISO(), to: () => shiftISO(6) },
  { key: "next30", label: "Next 30 days", from: () => todayISO(), to: () => shiftISO(30) },
  { key: "month", label: "This month", from: () => monthStartISO(), to: () => monthEndISO() },
];

function DateFilter({ mode, label, preset, from, to, onChange, presets: own, future = false }) {
  const presets = own || (mode === "day" ? DAY_PRESETS : RANGE_PRESETS);
  const pick = (p) => onChange({ preset: p.key, from: p.from(), to: p.to ? p.to() : "" });
  const custom = (patch) => onChange({ preset: "custom", from, to, ...patch });
  const input = "h-8 rounded-md border border-input bg-background px-2 text-xs focus:outline-none focus:ring-2 focus:ring-brand-primary/20";
  return (
    <div className="flex flex-wrap items-center gap-2">
      <span className="text-[11px] font-bold uppercase tracking-wider text-muted-foreground">{label}</span>
      <div className="flex flex-wrap gap-1.5">
        {presets.map((p) => (
          <button key={p.key} type="button" onClick={() => pick(p)}
                  className={presetPillClass(preset === p.key)}>
            {p.label}
          </button>
        ))}
      </div>
      {mode === "day" ? (
        <input type="date" aria-label={label} value={from} className={input}
               onChange={(e) => custom({ from: e.target.value || todayISO() })} />
      ) : (
        <div className="flex items-center gap-1.5">
          <input type="date" aria-label="From" value={from} max={to || undefined} className={input}
                 onChange={(e) => custom({ from: e.target.value })} />
          <span className="text-xs text-muted-foreground">to</span>
          <input type="date" aria-label="To" value={to} min={from || undefined} max={future ? undefined : todayISO()} className={input}
                 onChange={(e) => custom({ to: e.target.value })} />
        </div>
      )}
    </div>
  );
}

const SHEETS = {
  daily: {
    label: "Daily Collection",
    empty: "Nothing falls due on this day",
    total: { field: "to_collect", label: "To collect" },
    columns: [
      { field: "due_today", label: "Due Today", money: true },
      { field: "arrears", label: "Arrears", money: true, tone: "text-red-600" },
      { field: "to_collect", label: "To Collect", money: true, tone: "font-bold text-brand-primary" },
      { field: "paid_today", label: "Paid", money: true, tone: "text-emerald-600" },
      { field: "outstanding_balance", label: "Outstanding", money: true },
    ],
  },
  missed: {
    label: "Missed Repayments",
    empty: "No missed repayments",
    total: { field: "missed_amount", label: "Missed amount" },
    columns: [
      { field: "missed_count", label: "Missed" },
      { field: "missed_amount", label: "Missed Amount", money: true, tone: "font-bold text-red-600" },
      { field: "oldest_missed_date", label: "Oldest Missed", date: true },
      { field: "days_late", label: "Days Late", tone: "font-bold text-red-600", suffix: "d" },
      { field: "next_due_date", label: "Next Due", date: true },
      { field: "last_payment_date", label: "Last Payment", date: true },
      { field: "outstanding_balance", label: "Outstanding", money: true },
    ],
  },
  past_maturity: {
    label: "Past Maturity",
    empty: "No loans past maturity",
    total: { field: "outstanding_balance", label: "Outstanding" },
    columns: [
      { field: "loan_product_name", label: "Product" },
      { field: "maturity_date", label: "Maturity", date: true },
      { field: "days_past_maturity", label: "Days Past", tone: "font-bold text-red-600", suffix: "d" },
      { field: "loan_penalty", label: "Penalty", money: true },
      { field: "last_payment_date", label: "Last Payment", date: true },
      { field: "outstanding_balance", label: "Outstanding", money: true, tone: "font-bold text-brand-primary" },
    ],
  },
  due_date: {
    label: "By Due Date",
    empty: "No loans fall due on these dates",
    total: { field: "outstanding_balance", label: "Balance due" },
    columns: [
      { field: "maturity_date", label: "Due Date", date: true },
      { field: "days_to_due", label: "Days", render: (v) => (v === 0 ? "Today" : v > 0 ? `in ${v}d` : `${-v}d late`),
        toneFor: (v) => (v < 0 ? "font-bold text-red-600" : "") },
      { field: "principal_amount", label: "Principal", money: true },
      { field: "total_repayable", label: "Total Repayable", money: true },
      { field: "amount_paid", label: "Paid", money: true, tone: "text-emerald-600" },
      { field: "outstanding_balance", label: "Balance", money: true, tone: "font-bold text-brand-primary" },
    ],
  },
};

const MONEY_FIELDS = [
  "due_today", "arrears", "to_collect", "paid_today", "scheduled", "outstanding_balance",
  "missed_amount", "loan_penalty", "principal_amount", "total_repayable", "amount_paid",
];

export default function CollectionSheets() {
  const { currencySymbol: symbol } = useLocalization();
  const fmt = (n) => fmtMoney(n, symbol);

  const [sheet, setSheet] = useState("daily");
  const [date, setDate] = useState(todayISO());
  const [dayPreset, setDayPreset] = useState("today");
  // Missed / past maturity: due / matured between — defaults to today.
  const [range, setRange] = useState({ preset: "today", from: todayISO(), to: todayISO() });
  // By due date: the loan's own due date between — defaults to today.
  const [dueRange, setDueRange] = useState({ preset: "today", from: todayISO(), to: todayISO() });
  const [includeArrears, setIncludeArrears] = useState(false);
  const [officerId, setOfficerId] = useState("");
  const [ownOnly, setOwnOnly] = useState(false);   // only my loans: no officer to pick
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [selected, setSelected] = useState(new Set());
  const [sending, setSending] = useState(false);
  const [notice, setNotice] = useState(null);
  const { exporting, startExport, endExport } = useExportLoading();

  const params = useMemo(() => ({
    ...(sheet === "daily"
      ? { date, include_arrears: includeArrears ? 1 : 0 }
      : sheet === "due_date"
        ? { ...(dueRange.from && { from: dueRange.from }), ...(dueRange.to && { to: dueRange.to }) }
        : { ...(range.from && { from: range.from }), ...(range.to && { to: range.to }) }),
    ...(officerId ? { officer_id: officerId } : {}),
  }), [sheet, date, includeArrears, officerId, range, dueRange]);

  const fetchData = useCallback(async () => {
    setLoading(true); setError(null); setSelected(new Set());
    try {
      const data = await ReportService.getCollectionSheet(sheet, params);
      setOwnOnly(!!data.own_only);
      // Decimals arrive as strings — numbers so sorting and totals work.
      setRows((data.rows || []).map((r) => {
        const out = { ...r };
        MONEY_FIELDS.forEach((f) => { if (out[f] != null) out[f] = Number(out[f]); });
        return out;
      }));
    } catch (e) {
      setRows([]);
      setError(e?.response?.status === 403
        ? "Collection sheets aren't included in your current plan."
        : "Could not load the collection sheet.");
    } finally { setLoading(false); }
  }, [sheet, params]);

  useEffect(() => { fetchData(); }, [fetchData]);

  const { filtered, search, setSearch } = useTableSearch(rows);
  const { sorted, sortField, sortDir, handleSort } = useTableSort(filtered);
  const config = SHEETS[sheet];
  const total = sorted.reduce((a, r) => a + Number(r[config.total.field] || 0), 0);

  const allSelected = sorted.length > 0 && sorted.every((r) => selected.has(r.loan_id));
  const toggleAll = () => setSelected(allSelected ? new Set() : new Set(sorted.map((r) => r.loan_id)));
  const toggle = (id) => setSelected((s) => {
    const next = new Set(s);
    next.has(id) ? next.delete(id) : next.add(id);
    return next;
  });

  const handleExport = async (format) => {
    startExport(format);
    try { await ReportService.downloadCollectionSheet(sheet, format, params); }
    catch (e) { console.error(e); setError("Export failed."); }
    finally { endExport(format); }
  };

  const { hasPermission } = usePermissions();
  const canRepay = hasPermission("loans.repay");
  const [paying, setPaying] = useState(null);   // the row a repayment is being recorded for
  const [smsOpen, setSmsOpen] = useState(false);
  const selectedIds = useMemo(() => [...selected], [selected]);
  const sendSms = () => { if (selected.size) { setNotice(null); setSmsOpen(true); } };
  const remindersSent = (queued) => {
    setSmsOpen(false);
    setNotice(`${queued} reminder${queued === 1 ? "" : "s"} queued — they'll go out in the next few minutes.`);
    setSelected(new Set());
  };

  return (
    <div className="min-h-screen bg-background py-6 px-4 sm:px-6 lg:px-16 xl:px-28">
      <div className="max-w-screen-xl mx-auto space-y-5">

        {/* Header */}
        <div className="flex flex-col sm:flex-row sm:items-start sm:justify-between gap-4">
          <div className="space-y-1">
            <h1 className="text-3xl font-bold text-brand-primary flex items-center gap-3">
              Collection Sheets
            </h1>
            <p className="text-sm text-muted-foreground">
              Who to collect from today — print for collectors or text borrowers directly
            </p>
          </div>
        </div>

        {/* Sheet tabs */}
        <div className="inline-flex flex-wrap gap-1 rounded-lg border border-border bg-card p-1 shadow-sm">
          {Object.entries(SHEETS).map(([key, s]) => (
            <button
              key={key}
              onClick={() => setSheet(key)}
              aria-pressed={sheet === key}
              className={cn(
                "rounded-md px-4 py-2 text-sm font-semibold transition-colors",
                sheet === key
                  ? "bg-brand-primary text-white shadow-sm"
                  : "text-foreground/80 hover:bg-brand-primary/10 hover:text-brand-primary dark:hover:text-brand-secondary",
              )}
            >
              {s.label}
            </button>
          ))}
        </div>

        {error && (
          <div className="flex items-center gap-2 rounded-md border border-destructive/20 bg-destructive/10 px-3 py-2 text-sm text-destructive">
            <AlertCircle className="h-4 w-4 shrink-0" /> {error}
          </div>
        )}
        {notice && (
          <div className="flex items-center gap-2 rounded-md border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-sm text-emerald-700">
            <CheckCircle2 className="h-4 w-4 shrink-0" /> {notice}
          </div>
        )}

        {/* Totals */}
        {!loading && sorted.length > 0 && (
          <div className="rounded-xl border-2 border-brand-primary/20 bg-brand-primary/5 px-5 py-4 flex items-center justify-between">
            <div>
              <p className="text-[11px] font-bold uppercase tracking-wider text-muted-foreground mb-1">{config.total.label}</p>
              <p className="text-2xl font-bold text-brand-primary">{fmt(total)}</p>
            </div>
            <div className="text-right">
              <p className="text-[11px] font-bold uppercase tracking-wider text-muted-foreground mb-1">Loans</p>
              <p className="text-2xl font-bold text-brand-primary">{sorted.length}</p>
            </div>
          </div>
        )}

        <Card className="border border-border shadow-sm">
          <CardHeader className="pb-3 border-b border-border bg-muted/60">
            <div className="flex flex-wrap items-center gap-3">
              {sheet === "daily" ? (
                <>
                  <DateFilter mode="day" label="Due on" preset={dayPreset} from={date}
                              onChange={(v) => { setDayPreset(v.preset); setDate(v.from || todayISO()); }} />
                  <label className="flex items-center gap-1.5 text-xs text-muted-foreground">
                    <input type="checkbox" checked={includeArrears} onChange={(e) => setIncludeArrears(e.target.checked)} />
                    Also list loans only in arrears
                  </label>
                </>
              ) : sheet === "due_date" ? (
                <DateFilter mode="range" label="Loan due between" presets={DUE_PRESETS} future
                            preset={dueRange.preset} from={dueRange.from} to={dueRange.to} onChange={setDueRange} />
              ) : (
                <DateFilter mode="range" label={sheet === "missed" ? "Due between" : "Matured between"}
                            preset={range.preset} from={range.from} to={range.to} onChange={setRange} />
              )}
              {!ownOnly && <OfficerFilterSelect value={officerId} onChange={(e) => setOfficerId(e.target.value)} />}
              <div className="ml-auto flex items-center gap-2">
                <Button size="sm" className="h-8 gap-1.5 text-xs" onClick={sendSms} disabled={!selected.size || sending}>
                  {sending ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <MessageSquare className="h-3.5 w-3.5" />}
                  Send SMS{selected.size ? ` (${selected.size})` : ""}
                </Button>
                <div className="relative">
                  <Search className="absolute left-2.5 top-1/2 -translate-y-1/2 h-3.5 w-3.5 text-muted-foreground" />
                  <Input placeholder="Search client, ref…" value={search} onChange={(e) => setSearch(e.target.value)} className="h-8 pl-8 w-44 text-xs" />
                </div>
                <ExportButtons
                  pdf={() => handleExport("pdf")}
                  excel={() => handleExport("excel")}
                  busy={exporting}
                  labels={{ pdf: "Print / PDF" }}
                  onRefresh={fetchData}
                  className="sm:ml-0"
                />
              </div>
            </div>
          </CardHeader>

          <CardContent className="p-0">
            {loading ? <ReportLoading /> : sorted.length === 0 ? (
              <EmptyState message={config.empty} sub={sheet === "daily" ? "Pick another date, or include loans in arrears" : sheet === "due_date" ? "Try a wider date range" : range.preset === "all" ? "Nothing to chase right now" : "Try a wider date range, or All time"} />
            ) : (
              <div className="overflow-x-auto">
                <Table>
                  <TableHeader>
                    <TableRow className={HEAD_ROW}>
                      <TableHead className="px-4 py-3 w-8">
                        <input type="checkbox" aria-label="Select all" checked={allSelected} onChange={toggleAll} />
                      </TableHead>
                      <SortTh label="Client"   field="member_name"     sortField={sortField} sortDir={sortDir} onSort={handleSort} />
                      <SortTh label="Phone"    field="phone"           sortField={sortField} sortDir={sortDir} onSort={handleSort} />
                      <SortTh label="Loan Ref" field="application_ref" sortField={sortField} sortDir={sortDir} onSort={handleSort} />
                      <SortTh label="Officer"  field="officer_name"    sortField={sortField} sortDir={sortDir} onSort={handleSort} />
                      {config.columns.map((c) => (
                        <SortTh key={c.field} label={c.label} field={c.field} sortField={sortField} sortDir={sortDir} onSort={handleSort} />
                      ))}
                      {canRepay && <TableHead className="px-4 py-3" aria-label="Actions" />}
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {sorted.map((r) => (
                      <TableRow key={r.loan_id} className={cn("border-b border-border hover:bg-accent", selected.has(r.loan_id) && "bg-brand-primary/5")}>
                        <TableCell className="px-4 py-3">
                          <input type="checkbox" aria-label={`Select ${r.member_name}`} checked={selected.has(r.loan_id)} onChange={() => toggle(r.loan_id)} />
                        </TableCell>
                        <TableCell className="px-4 py-3 font-semibold text-foreground text-sm whitespace-nowrap">{r.member_name}</TableCell>
                        <TableCell className="px-4 py-3 text-xs text-muted-foreground whitespace-nowrap">{r.phone}</TableCell>
                        <TableCell className="px-4 py-3 font-mono text-xs font-bold whitespace-nowrap">{r.application_ref}</TableCell>
                        <TableCell className="px-4 py-3 text-xs text-muted-foreground whitespace-nowrap">{r.officer_name || "—"}</TableCell>
                        {config.columns.map((c) => {
                          const v = r[c.field];
                          const shown = v == null || v === "" ? "—"
                            : c.render ? c.render(v) : c.money ? fmt(v) : c.date ? fmtDate(v) : `${v}${c.suffix || ""}`;
                          return (
                            <TableCell key={c.field} className={cn("px-4 py-3 text-sm tabular-nums whitespace-nowrap", c.tone, c.toneFor?.(v))}>
                              {shown}
                            </TableCell>
                          );
                        })}
                        {canRepay && (
                          <TableCell className="px-4 py-3 text-right">
                            <Button size="sm" variant="outline" className="h-7 whitespace-nowrap text-xs" onClick={() => { setNotice(null); setPaying(r); }}>
                              Record repayment
                            </Button>
                          </TableCell>
                        )}
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </div>
            )}
          </CardContent>
        </Card>
      </div>
      {paying && (
        <RecordRepaymentDialog
          loan={{ id: paying.loan_id, ref: paying.application_ref, client: paying.member_name, outstanding: paying.outstanding_balance }}
          fmt={fmt} onClose={() => setPaying(null)}
          onDone={(text) => { setPaying(null); setNotice(text); fetchData(); }}
        />
      )}
      <SendRemindersDialog
        open={smsOpen}
        onClose={() => setSmsOpen(false)}
        sheet={sheet}
        loanIds={selectedIds}
        date={sheet === "daily" ? date : undefined}
        onSent={remindersSent}
      />
    </div>
  );
}
