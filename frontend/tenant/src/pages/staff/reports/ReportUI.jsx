/**
 * ReportUI.jsx
 *
 * Small shared UI components used across all report tables.
 * Import only what you need in each report page.
 */

import { TableHead } from "@/components/ui/table";
import { Card, CardContent } from "@/components/ui/card";
import { Loader2, ChevronUp, ChevronDown, ChevronsUpDown, BarChart3, TrendingUp, TrendingDown } from "lucide-react";
import { cn } from "@/lib/utils";

// ── Format helpers ─────────────────────────────────────────────────────────────
export const fmtMoney = (n, symbol = "KSh") =>
  `${symbol} ${Number(n || 0).toLocaleString("en-KE", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;

// `d` is often a full instant (disbursement_date, created_at, ...), close to
// local midnight for early-morning transactions. Without an explicit
// timeZone, toLocaleDateString() resolves the calendar day using the
// VIEWER's browser/OS timezone rather than the workspace's — rendering the
// wrong day for anyone not physically in that timezone. Callers with access
// to useLocalization() should pass its `timezone`; this default covers the
// common case (and every call site that hasn't been updated yet).
export const fmtDate = (d, timeZone = "Africa/Nairobi") =>
  d ? new Date(d).toLocaleDateString("en-KE", {
    day: "numeric", month: "short", year: "numeric", timeZone,
  }) : "—";

export const fmtNum = (n) =>
  Number(n || 0).toLocaleString("en-KE");

// ── Sortable table header ──────────────────────────────────────────────────────
// Dark-green header row + header cell, shared by report and finance tables so
// every data table in the app looks the same.
export const HEAD_ROW = "bg-brand-primary hover:bg-brand-primary border-b-0 [&>th]:text-white [&>th:hover]:text-brand-secondary";
export const TH = "px-4 py-3 text-left text-[11px] font-semibold uppercase tracking-wider whitespace-nowrap";

export function SortTh({ label, field, sortField, sortDir, onSort }) {
  const active = sortField === field;
  return (
    <TableHead
      onClick={() => onSort(field)}
      className="cursor-pointer select-none whitespace-nowrap px-4 py-3 text-[11px] font-semibold uppercase tracking-wider text-white hover:text-brand-secondary transition-colors"
    >
      <span className="flex items-center gap-1">
        {label}
        {active
          ? sortDir === "asc"
            ? <ChevronUp className="h-3 w-3 text-brand-secondary" />
            : <ChevronDown className="h-3 w-3 text-brand-secondary" />
          : <ChevronsUpDown className="h-3 w-3 opacity-50" />}
      </span>
    </TableHead>
  );
}

// ── Stat card ─────────────────────────────────────────────────────────────────
export function StatCard({ label, value, sub, icon: Icon, accent = false }) {
  return (
    <Card className={cn(
      "border shadow-sm hover:shadow-md transition-shadow",
      accent ? "bg-brand-primary border-brand-primary" : "bg-card border-border"
    )}>
      <CardContent className="pt-5 pb-4">
        <Icon className={cn("h-4 w-4 mb-3", accent ? "text-white/70" : "text-brand-primary")} />
        <p className={cn("text-[10px] font-bold uppercase tracking-wider mb-1", accent ? "text-white/50" : "text-muted-foreground")}>
          {label}
        </p>
        <p className={cn("text-xl font-bold tracking-tight", accent ? "text-white" : "text-foreground")}>
          {value}
        </p>
        {sub && (
          <p className={cn("text-[11px] mt-0.5", accent ? "text-white/40" : "text-muted-foreground")}>
            {sub}
          </p>
        )}
      </CardContent>
    </Card>
  );
}

// ── Status badge ───────────────────────────────────────────────────────────────
export function StatusBadge({ status }) {
  // Plain coloured text — no pill, fill or border.
  const styles = {
    Active:    "text-brand-primary",
    Approved:  "text-emerald-700",
    Disbursed: "text-brand-primary",
    Pending:   "text-amber-600",
    Closed:    "text-muted-foreground",
    Rejected:  "text-red-600",
    Disbursement_Failed: "text-red-600",
    Written_Off: "text-muted-foreground",
  };
  return (
    <span className={cn("text-xs font-semibold", styles[status] ?? "text-muted-foreground")}>
      {status?.replace(/_/g, " ")}
    </span>
  );
}

// ── PAR bucket badge ───────────────────────────────────────────────────────────
export function PARBadge({ bucket }) {
  const styles = {
    "1-30":  "bg-amber-50 text-amber-700 border-amber-200",
    "31-60": "bg-orange-50 text-orange-700 border-orange-200",
    "61-90": "bg-red-50 text-red-600 border-red-200",
    "90+":   "bg-red-100 text-red-800 border-red-300 font-bold",
  };
  return (
    <span className={cn(
      "inline-flex items-center rounded-full px-2 py-0.5 text-[10px] font-bold border",
      styles[bucket] ?? "bg-muted text-muted-foreground border-border"
    )}>
      {bucket}d
    </span>
  );
}

// ── Empty state ────────────────────────────────────────────────────────────────
export function EmptyState({ message = "No data for this period", sub = "Try adjusting the date range or filters" }) {
  return (
    <div className="flex flex-col items-center justify-center py-20 gap-3">
      <BarChart3 className="h-5 w-5 text-muted-foreground/60" />
      <p className="text-sm font-semibold text-muted-foreground">{message}</p>
      <p className="text-xs text-muted-foreground/70">{sub}</p>
    </div>
  );
}

// ── Loading state ──────────────────────────────────────────────────────────────
export function ReportLoading() {
  return (
    <div className="flex flex-col items-center justify-center py-20 gap-3">
      <Loader2 className="h-6 w-6 animate-spin text-brand-primary" />
      <p className="text-sm text-muted-foreground">Loading report…</p>
    </div>
  );
}

// ── Sort hook ──────────────────────────────────────────────────────────────────
import { useState, useMemo } from "react";

export function useTableSort(rows) {
  const [sortField, setSortField] = useState("");
  const [sortDir,   setSortDir]   = useState("asc");

  const handleSort = (field) => {
    if (sortField === field) setSortDir(d => d === "asc" ? "desc" : "asc");
    else { setSortField(field); setSortDir("asc"); }
  };

  const sorted = useMemo(() => {
    if (!sortField) return rows;
    return [...rows].sort((a, b) => {
      const av = a[sortField] ?? "";
      const bv = b[sortField] ?? "";
      const cmp = typeof av === "number"
        ? av - bv
        : String(av).localeCompare(String(bv));
      return sortDir === "asc" ? cmp : -cmp;
    });
  }, [rows, sortField, sortDir]);

  return { sorted, sortField, sortDir, handleSort };
}

// ── Search hook ────────────────────────────────────────────────────────────────
export function useTableSearch(rows) {
  const [search, setSearch] = useState("");

  const filtered = useMemo(() => {
    if (!search.trim()) return rows;
    const q = search.toLowerCase();
    return rows.filter(r =>
      Object.values(r).some(v => String(v ?? "").toLowerCase().includes(q))
    );
  }, [rows, search]);

  return { filtered, search, setSearch };
}

// ── Export loading state hook ──────────────────────────────────────────────────
export function useExportLoading() {
  const [exporting, setExporting] = useState({ excel: false, pdf: false });

  const startExport = (format) => setExporting(e => ({ ...e, [format]: true }));
  const endExport   = (format) => setExporting(e => ({ ...e, [format]: false }));

  return { exporting, startExport, endExport };
}