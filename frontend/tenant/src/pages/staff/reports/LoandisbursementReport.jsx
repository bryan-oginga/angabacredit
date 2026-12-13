import { useEffect, useState } from "react";
import ReportService from "@/services/api/ReportService";
import { useCurrency } from "@/hooks/useCurrency";

import { Card, CardHeader, CardTitle, CardContent } from "@/components/ui/card";
import { Table, TableHeader, TableRow, TableHead, TableBody, TableCell } from "@/components/ui/table";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Separator } from "@/components/ui/separator";
import { Skeleton } from "@/components/ui/skeleton";
import { OfficerFilterSelect } from "@/components/reports/OfficerFilterSelect";

import { HEAD_ROW } from "./ReportUI";
import {
  Search, SlidersHorizontal, RefreshCw,
  FileSpreadsheet, FileText, Download,
  ArrowUpRight, TrendingUp, Layers,
} from "lucide-react";

/* ------------------------------------------------------------------ */
/*  Utils                                                               */
/* ------------------------------------------------------------------ */

const downloadFile = (blob, filename) => {
  const url = window.URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  window.URL.revokeObjectURL(url);
};

/* ------------------------------------------------------------------ */
/*  Sub-components                                                      */
/* ------------------------------------------------------------------ */
function StatCard({ label, value, sub, icon: Icon }) {
  return (
    <Card className="border border-border/60">
      <CardContent className="p-5">
        <div className="flex items-start justify-between">
          <div className="space-y-1">
            <p className="text-[11px] font-semibold uppercase tracking-widest text-muted-foreground">{label}</p>
            <p className="text-2xl font-semibold tracking-tight">{value}</p>
            {sub && <p className="text-xs text-muted-foreground mt-0.5">{sub}</p>}
          </div>
          {Icon && (
            <span className="rounded-lg border border-border/60 p-2 text-muted-foreground">
              <Icon className="h-4 w-4" />
            </span>
          )}
        </div>
      </CardContent>
    </Card>
  );
}

function TableSkeleton() {
  return (
    <div className="space-y-2 p-4">
      {Array.from({ length: 7 }).map((_, i) => (
        <Skeleton key={i} className="h-10 w-full rounded-md" />
      ))}
    </div>
  );
}

/* ------------------------------------------------------------------ */
/*  Page                                                                */
/* ------------------------------------------------------------------ */
export default function LoanDisbursementReport() {
  const { fmt } = useCurrency();
  const [rows, setRows]       = useState([]);
  const [summary, setSummary] = useState(null);
  const [loading, setLoading] = useState(true);
  const [filtersOpen, setFiltersOpen] = useState(false);

  const [filters, setFilters] = useState({
    search: "",
    start_date: "",
    end_date: "",
    officer_id: "",
  });

  /* ---------- fetch ---------- */
  const fetchReport = async () => {
    setLoading(true);
    try {
      const res = await ReportService.disbursementReports(filters);
      setRows(res.results.results);
      setSummary(res.results.summary);
    } catch (err) {
      console.error("Failed to load disbursement report", err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { fetchReport(); }, []);

  /* ---------- handlers ---------- */
  const handleChange = (e) =>
    setFilters((prev) => ({ ...prev, [e.target.name]: e.target.value }));

  /* ---------- client-side filter ---------- */
  const visible = rows.filter((r) => {
    const q = filters.search.toLowerCase();
    if (q &&
      !r.member_name?.toLowerCase().includes(q) &&
      !r.loan_number?.toLowerCase().includes(q) &&
      !(r.mpesa_receipt || "").toLowerCase().includes(q)
    ) return false;
    if (filters.start_date && r.transaction_date < filters.start_date) return false;
    if (filters.end_date   && r.transaction_date > filters.end_date)   return false;
    return true;
  });

  /* ---------- render ---------- */
  return (
    <div className="min-h-screen bg-background text-foreground">
      {/* ── Top bar ── */}
      <header className="sticky top-0 z-20 border-b border-border/60 bg-background/90 backdrop-blur-sm">
        <div className="flex items-center justify-between px-4 sm:px-6 lg:px-16 xl:px-28 py-3.5">
          <div>
            <p className="text-[11px] font-semibold uppercase tracking-widest text-muted-foreground">Reports</p>
            <h1 className="text-lg font-semibold leading-tight tracking-tight">Loan Disbursements</h1>
          </div>
          <div className="flex items-center gap-2">
            <Button variant="ghost" size="sm" className="gap-1.5 text-muted-foreground" onClick={fetchReport}>
              <RefreshCw className="h-3.5 w-3.5" /> Refresh
            </Button>
            <Separator orientation="vertical" className="h-5" />
            <Button variant="ghost" size="sm" className="gap-1.5 text-muted-foreground">
              <FileSpreadsheet className="h-3.5 w-3.5" /> Excel
            </Button>
            <Button variant="ghost" size="sm" className="gap-1.5 text-muted-foreground">
              <FileText className="h-3.5 w-3.5" /> PDF
            </Button>
            <Button variant="outline" size="sm" className="gap-1.5">
              <Download className="h-3.5 w-3.5" /> Export
            </Button>
          </div>
        </div>
      </header>

      <main className="py-6 px-4 sm:px-6 lg:px-16 xl:px-28 space-y-8">

        {/* ── Summary ── */}
        {loading ? (
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
            {[...Array(3)].map((_, i) => <Skeleton key={i} className="h-24 rounded-xl" />)}
          </div>
        ) : summary && (
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
            <StatCard
              label="Total Disbursements"
              value={summary.total_disbursements}
              sub="All time"
              icon={TrendingUp}
            />
            <StatCard
              label="Total Disbursed"
              value={fmt(summary.total_amount_disbursed)}
              sub={summary.by_origin?.map((o) => `${o.count} via ${o.ledger_origin}`).join(" · ")}
              icon={ArrowUpRight}
            />
            <StatCard
              label="Channels"
              value={summary.by_origin?.length ?? "—"}
              sub={summary.by_origin?.map((o) => o.ledger_origin).join(", ")}
              icon={Layers}
            />
          </div>
        )}

        {/* ── Filter bar ── */}
        <Card className="border border-border/60">
          <CardContent className="p-0">
            <div className="flex flex-wrap items-center gap-3 px-4 py-3">
              <div className="relative flex-1 min-w-[200px] max-w-sm">
                <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-3.5 w-3.5 text-muted-foreground pointer-events-none" />
                <Input
                  name="search"
                  placeholder="Client, loan no. or receipt…"
                  value={filters.search}
                  onChange={handleChange}
                  className="pl-8 h-8 text-sm"
                />
              </div>

              <OfficerFilterSelect
                value={filters.officer_id}
                onChange={handleChange}
              />

              <Button
                variant="ghost" size="sm"
                className="gap-1.5 text-muted-foreground ml-auto"
                onClick={() => setFiltersOpen((v) => !v)}
              >
                <SlidersHorizontal className="h-3.5 w-3.5" />
                {filtersOpen ? "Hide filters" : "Date range"}
              </Button>

              <Button size="sm" onClick={fetchReport} className="h-8">Apply</Button>
            </div>

            {filtersOpen && (
              <>
                <Separator />
                <div className="flex flex-wrap gap-3 px-4 py-3">
                  <div className="flex flex-col gap-1">
                    <label className="text-[11px] font-medium uppercase tracking-widest text-muted-foreground">From</label>
                    <Input type="date" name="start_date" value={filters.start_date} onChange={handleChange} className="h-8 text-sm w-40" />
                  </div>
                  <div className="flex flex-col gap-1">
                    <label className="text-[11px] font-medium uppercase tracking-widest text-muted-foreground">To</label>
                    <Input type="date" name="end_date" value={filters.end_date} onChange={handleChange} className="h-8 text-sm w-40" />
                  </div>
                </div>
              </>
            )}
          </CardContent>
        </Card>

        {/* ── Table ── */}
        <Card className="border border-border/60">
          <CardHeader className="px-5 py-4 border-b border-border/60">
            <div className="flex items-center justify-between">
              <CardTitle className="text-sm font-semibold tracking-tight">Disbursement Records</CardTitle>
              <span className="text-xs text-muted-foreground tabular-nums">
                {loading ? "—" : `${visible.length} of ${rows.length} entries`}
              </span>
            </div>
          </CardHeader>

          <CardContent className="p-0">
            {loading ? <TableSkeleton /> : (
              <div className="overflow-x-auto">
                <Table>
                  <TableHeader>
                    <TableRow className={HEAD_ROW}>
                      {["Client", "Loan No.", "Amount", "Receipt", "Origin", "Date"].map((h) => (
                        <TableHead key={h} className="px-5 py-3 text-[11px] font-semibold uppercase tracking-widest text-muted-foreground">
                          {h}
                        </TableHead>
                      ))}
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {visible.length === 0 ? (
                      <TableRow>
                        <TableCell colSpan={6} className="text-center py-16 text-sm text-muted-foreground">
                          No records match your filters.
                        </TableCell>
                      </TableRow>
                    ) : visible.map((row) => (
                      <TableRow key={row.id} className="border-b border-border/40 last:border-0 hover:bg-muted/40 transition-colors">
                        <TableCell className="px-5 py-3.5 font-medium text-sm">{row.member_name}</TableCell>
                        <TableCell className="px-5 py-3.5 font-mono text-xs text-muted-foreground">{row.loan_number}</TableCell>
                        <TableCell className="px-5 py-3.5 text-sm font-semibold tabular-nums">{fmt(row.disbursed_amount)}</TableCell>
                        <TableCell className="px-5 py-3.5 font-mono text-xs text-muted-foreground">
                          {row.mpesa_receipt || <span className="text-muted-foreground/40">—</span>}
                        </TableCell>
                        <TableCell className="px-5 py-3.5">
                          <Badge variant="secondary" className="text-[11px] font-semibold uppercase tracking-wider">
                            {row.ledger_origin}
                          </Badge>
                        </TableCell>
                        <TableCell className="px-5 py-3.5 text-sm text-muted-foreground tabular-nums">
                          {new Date(row.transaction_date).toLocaleDateString("en-KE", { day: "numeric", month: "short", year: "numeric", timeZone: "Africa/Nairobi" })}
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </div>
            )}
          </CardContent>
        </Card>

      </main>
    </div>
  );
}