/**
 * pages/staff/reports/PackReport.jsx
 *
 * Route: /reports/pack/:report (and /reports/arrears, mounted with report="arrears")
 * Renders any report from the report pack (loans/reports/pack/<report>/).
 * The backend sends the column definitions with the data, so adding a report
 * there needs no new page here — just a nav link. A report may also send
 * `filters` ([{key, label, type: "int" | "select", value, options?: [[value, label]]}])
 * — shown as inputs and sent back as query params. A report with `group_by` (keys, outermost first) is
 * shown in bands with subtotals — the same bands its Excel/PDF exports print.
 */

import { useCallback, useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { usePermissions } from "@/hooks/permissions/usePermissions";
import ReportService from "@/services/api/ReportService";
import { useLocalization } from "@/contexts/localization/LocalizationContext";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import {
  Table, TableBody, TableCell, TableHead, TableHeader, TableRow,
} from "@/components/ui/table";
import { AlertCircle, BarChart3, MessageSquare, Search } from "lucide-react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import ReportLayout from "./ReportLayout";
import { ColumnPicker, useColumnChoice } from "./ColumnPicker";
import { useReportDates } from "./useReportDates";
import { OfficerFilterSelect } from "@/components/reports/OfficerFilterSelect";
import { SortTh, EmptyState, ReportLoading, useTableSort, useTableSearch, useExportLoading, fmtMoney, fmtDate, HEAD_ROW } from "./ReportUI";

// Reports that are an as-at-today snapshot (date range not applied).
const SNAPSHOT = new Set([
  "borrowers", "par", "cbk-classification", "cbk-loan-register", "arrears", "inactive-customers", "outstanding-balance",
]);
const NUMERIC = new Set(["int", "money", "pct"]);

// ── Grouped rows (mirrors _grouped / _subtotal in portfolio_reports.py) ─────────
function subtotalOf(rows, cols) {
  const out = {};
  const sum = (k) => rows.reduce((a, r) => a + (Number(r[k]) || 0), 0);
  cols.forEach((c) => {
    if (c.subtotal === false) return;
    if (c.type === "int" || c.type === "money") out[c.key] = sum(c.key);
    else if (c.type === "pct" && c.ratio) {
      const whole = sum(c.ratio[1]);
      out[c.key] = whole ? (sum(c.ratio[0]) / whole) * 100 : 0;
    }
  });
  return out;
}

// [{kind: "row" | "sub", row}] — bands in the order they first appear, a band's
// name on its first row only, each band closed by "Total <name>".
function groupRows(rows, cols, groupBy, visibleKeys) {
  const walk = (members, level) => {
    if (level === groupBy.length) return members.map((r) => ({ kind: "row", row: { ...r } }));
    const key = groupBy[level];
    const bands = new Map();
    members.forEach((r) => {
      const v = r[key] || "";
      if (!bands.has(v)) bands.set(v, []);
      bands.get(v).push(r);
    });
    const out = [];
    bands.forEach((band, value) => {
      const inner = walk(band, level + 1);
      inner.forEach((item, i) => { if (item.kind === "row" && i > 0) item.row[key] = ""; });
      const sub = subtotalOf(band, cols);
      sub[visibleKeys.includes(key) ? key : visibleKeys[0]] = `Total ${value || "Unassigned"}`;
      out.push(...inner, { kind: "sub", row: sub });
    });
    return out;
  };
  return walk(rows, 0);
}

// A report-specific number filter (e.g. "Idle at least (days)"): applied on Enter or blur.
function NumberFilter({ filter, value, onApply }) {
  const [draft, setDraft] = useState(String(value ?? filter.value ?? ""));
  useEffect(() => { setDraft(String(value ?? filter.value ?? "")); }, [value, filter.value]);
  const apply = () => { const v = draft.trim(); if (/^\d*$/.test(v) && v !== String(value ?? filter.value ?? "")) onApply(v); };
  return (
    <label className="flex items-center gap-2 text-xs text-muted-foreground">
      {filter.label}
      <Input type="number" min="0" inputMode="numeric" value={draft} onChange={(e) => setDraft(e.target.value)}
             onBlur={apply} onKeyDown={(e) => { if (e.key === "Enter") apply(); }} className="h-8 w-20 text-xs" />
    </label>
  );
}

// A report-specific choice (e.g. "Paid by": MTN / Airtel / Bank / Cash): applied on change.
function SelectFilter({ filter, value, onApply }) {
  return (
    <label className="flex items-center gap-2 text-xs text-muted-foreground">
      {filter.label}
      <select value={value ?? filter.value ?? ""} onChange={(e) => onApply(e.target.value)}
              className="h-8 rounded-md border border-input bg-background px-2 text-xs text-foreground">
        {(filter.options || []).map(([v, label]) => <option key={v} value={v}>{label}</option>)}
      </select>
    </label>
  );
}

export default function PackReport({ report: fixedReport }) {
  const params_ = useParams();
  const report = fixedReport || params_.report;
  const navigate = useNavigate();
  const { hasPermission } = usePermissions();
  // Reports whose list can be texted straight from here (Messages → Send Bulk SMS).
  const smsAudience = hasPermission("messaging.send") ? { "inactive-customers": "inactive", arrears: "overdue" }[report] : null;
  const { currencySymbol: symbol } = useLocalization();
  const dates = useReportDates("month");
  const [officerId, setOfficerId] = useState("");
  const [extra, setExtra] = useState({});
  const [subtotals, setSubtotals] = useState(true);
  useEffect(() => { setExtra({}); setSubtotals(true); }, [report]);
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const { exporting, startExport, endExport } = useExportLoading();
  const snapshot = SNAPSHOT.has(report);

  const params = {
    ...(snapshot ? {} : { start_date: dates.startDate, end_date: dates.endDate }),
    ...(officerId ? { officer_id: officerId } : {}),
    ...Object.fromEntries(Object.entries(extra).filter(([, v]) => v !== "")),
  };
  const paramsKey = JSON.stringify(params);

  const fetchData = useCallback(async () => {
    setLoading(true); setError(null);
    try {
      const res = await ReportService.getReportPack(report, JSON.parse(paramsKey));
      // Decimals arrive as strings — numbers so sorting works.
      const numericKeys = res.columns.filter((c) => NUMERIC.has(c.type)).map((c) => c.key);
      res.rows = res.rows.map((r) => {
        const out = { ...r };
        numericKeys.forEach((k) => { if (out[k] != null) out[k] = Number(out[k]); });
        return out;
      });
      setData(res);
    } catch (e) {
      setData(null);
      setError(e?.response?.data?.detail || "Could not load this report.");
    } finally { setLoading(false); }
  }, [report, paramsKey]);

  useEffect(() => { fetchData(); }, [fetchData]);

  const rows = data?.rows || [];
  const { filtered, search, setSearch } = useTableSearch(rows);
  const { sorted, sortField, sortDir, handleSort } = useTableSort(filtered);

  const show = (value, type) => {
    if (value == null || value === "") return "—";
    if (type === "money") return fmtMoney(value, symbol);
    if (type === "pct") return `${Number(value).toFixed(2)}%`;
    if (type === "date") return fmtDate(value);
    return value;
  };

  const handleExport = async (format) => {
    startExport(format);
    try {
      await ReportService.downloadReportPack(report, format, {
        ...params,
        // Exports carry every column until the user picks their own.
        ...(colChoice.custom ? { columns: colChoice.keys.join(",") } : {}),
        ...(grouped ? {} : { grouped: "0" }),
      });
    }
    catch (e) { console.error(e); setError("Export failed."); }
    finally { endExport(format); }
  };

  const allColumns = data?.columns || [];
  // Opens on the report's short default set; the Columns menu adds the rest.
  const colChoice = useColumnChoice(report, allColumns, data?.default_columns);
  const columns = colChoice.columns;
  const totals = data?.totals;
  const groupBy = data?.group_by?.length ? data.group_by : null;
  const grouped = Boolean(groupBy && subtotals);
  const items = grouped
    ? groupRows(sorted, allColumns, groupBy, columns.map((c) => c.key))
    : sorted.map((row) => ({ kind: "row", row }));

  return (
    <ReportLayout
      title={data?.title || "Report"}
      icon={BarChart3}
      description={data?.subtitle}
      showDates={!snapshot}
      startDate={dates.startDate}
      endDate={dates.endDate}
      preset={dates.preset}
      onPresetChange={dates.applyPreset}
      onStartChange={dates.setCustomStart}
      onEndChange={dates.setCustomEnd}
      onRefresh={fetchData}
      onExcelExport={() => handleExport("excel")}
      onPdfExport={() => handleExport("pdf")}
      excelLoading={exporting.excel}
      pdfLoading={exporting.pdf}
    >
      {error && (
        <div className="flex items-center gap-2 rounded-md border border-destructive/20 bg-destructive/10 px-3 py-2 text-sm text-destructive">
          <AlertCircle className="h-4 w-4 shrink-0" /> {error}
        </div>
      )}

      {data?.summary && (
        // One row of equal-width cards on desktop, however many the report sends.
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-flow-col lg:auto-cols-fr lg:grid-cols-none">
          {(data.summary.cards
            ? data.summary.cards.map((c) => ({ label: c.label, value: show(c.value, c.type) }))
            : [
              { label: "PAR1 (any overdue)", value: `${Number(data.summary.par1_pct).toFixed(2)}%` },
              { label: "PAR30", value: `${Number(data.summary.par30_pct).toFixed(2)}%` },
              { label: "Outstanding portfolio", value: fmtMoney(data.summary.portfolio, symbol) },
            ]
          ).map((s) => (
            <div key={s.label} className="min-w-0 rounded-xl border border-border bg-card px-3 py-2.5">
              <p className="truncate text-[10px] font-bold uppercase tracking-wider text-muted-foreground" title={s.label}>{s.label}</p>
              <p className="mt-1 truncate text-lg font-bold tabular-nums text-brand-primary" title={String(s.value)}>{s.value}</p>
            </div>
          ))}
        </div>
      )}

      <Card className="border border-border shadow-sm">
        <CardHeader className="pb-3 border-b border-border bg-muted/60">
          <div className="flex flex-wrap items-center gap-3">
            <CardTitle className="text-base text-foreground">{sorted.length} rows</CardTitle>
            <OfficerFilterSelect value={officerId} onChange={(e) => setOfficerId(e.target.value)} />
            {(data?.filters || []).map((f) => {
              const Filter = f.type === "select" ? SelectFilter : NumberFilter;
              return <Filter key={f.key} filter={f} value={extra[f.key]}
                             onApply={(v) => setExtra((prev) => ({ ...prev, [f.key]: v }))} />;
            })}
            {groupBy && (
              <label className="flex items-center gap-2 text-xs text-muted-foreground">
                <input type="checkbox" checked={subtotals} onChange={(e) => setSubtotals(e.target.checked)}
                       className="accent-brand-primary" />
                Subtotals
              </label>
            )}
            <div className="ml-auto flex flex-wrap items-center gap-2">
            {smsAudience && (
              <Button variant="outline" size="sm" className="h-8 gap-1.5 text-xs"
                      onClick={() => navigate(`/messages/send?audience=${smsAudience}&min_days=${extra.min_days || data?.filters?.find((f) => f.key === "min_days")?.value || (smsAudience === "overdue" ? 1 : 30)}`)}>
                <MessageSquare className="h-3.5 w-3.5 text-brand-primary dark:text-brand-secondary" /> Send SMS
              </Button>
            )}
            <ColumnPicker {...colChoice.pickerProps} />
            <div className="relative">
              <Search className="absolute left-2.5 top-1/2 -translate-y-1/2 h-3.5 w-3.5 text-muted-foreground" />
              <Input placeholder="Search…" value={search} onChange={(e) => setSearch(e.target.value)} className="h-8 pl-8 w-full sm:w-44 text-xs" />
            </div>
            </div>
          </div>
        </CardHeader>
        <CardContent className="p-0">
          {loading ? <ReportLoading /> : sorted.length === 0 ? (
            <EmptyState sub={snapshot ? "Nothing to show yet" : undefined} />
          ) : (
            <div className="overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow className={HEAD_ROW}>
                    {columns.map((c) => (
                      <SortTh key={c.key} label={c.label} field={c.key} sortField={sortField} sortDir={sortDir} onSort={handleSort} />
                    ))}
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {items.map(({ kind, row: r }, i) => (
                    <TableRow key={i} className={cn(
                      "border-b border-border",
                      kind === "sub" ? "bg-brand-primary/5 font-semibold text-brand-primary dark:text-brand-secondary" : "hover:bg-accent",
                    )}>
                      {columns.map((c, ci) => (
                        <TableCell key={c.key} className={cn(
                          "px-4 py-3 text-sm whitespace-nowrap",
                          NUMERIC.has(c.type) && "tabular-nums",
                          kind === "row" && ci === 0 && "font-semibold text-foreground",
                        )}>
                          {(kind === "sub" && r[c.key] == null) || (grouped && groupBy.includes(c.key) && r[c.key] === "")
                            ? "" : show(r[c.key], c.type)}
                        </TableCell>
                      ))}
                    </TableRow>
                  ))}
                  {totals && (
                    <TableRow className="bg-muted/60 font-bold">
                      {columns.map((c, ci) => (
                        <TableCell key={c.key} className="px-4 py-3 text-sm whitespace-nowrap tabular-nums">
                          {ci === 0 ? (data?.totals_label || "Total") : totals[c.key] != null ? show(totals[c.key], c.type) : ""}
                        </TableCell>
                      ))}
                    </TableRow>
                  )}
                </TableBody>
              </Table>
            </div>
          )}
        </CardContent>
      </Card>
    </ReportLayout>
  );
}
