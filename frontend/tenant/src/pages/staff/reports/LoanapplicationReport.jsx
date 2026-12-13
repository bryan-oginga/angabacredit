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
import {PermissionGate} from "@/components/guards/PermissionGate";
import  {RoleGate}  from "@/components/guards/RoleGate";
import { OfficerFilterSelect } from "@/components/reports/OfficerFilterSelect";

import { HEAD_ROW } from "./ReportUI";
import {
  Search, SlidersHorizontal, RefreshCw,
  FileSpreadsheet, FileText, Download,
  ClipboardList, CheckCircle2, TrendingUp, Banknote,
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

const STATUS_STYLES = {
  Approved:  "bg-emerald-50 text-emerald-700 border-emerald-200",
  Rejected:  "bg-red-50 text-red-700 border-red-200",
  Disbursed: "bg-sky-50 text-sky-700 border-sky-200",
  Pending:   "bg-amber-50 text-amber-700 border-amber-200",
};

const StatusBadge = ({ status }) => (
  <span className={`inline-flex items-center rounded-md border px-2 py-0.5 text-[11px] font-semibold uppercase tracking-wider ${STATUS_STYLES[status] ?? "bg-muted text-muted-foreground border-border"}`}>
    {status}
  </span>
);

/* ------------------------------------------------------------------ */
/*  Sub-components                                                      */
/* ------------------------------------------------------------------ */
function StatCard({ label, value, icon: Icon }) {
  return (
    <Card className="border border-border/60">
      <CardContent className="p-5">
        <div className="flex items-start justify-between">
          <div className="space-y-1">
            <p className="text-[11px] font-semibold uppercase tracking-widest text-muted-foreground">{label}</p>
            <p className="text-2xl font-semibold tracking-tight">{value}</p>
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

function TableSkeleton({ cols = 7 }) {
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
export default function LoanApplicationReport() {
  const { fmt } = useCurrency();
  const [rows, setRows]       = useState([]);
  const [summary, setSummary] = useState(null);
  const [loading, setLoading] = useState(true);
  const [filtersOpen, setFiltersOpen] = useState(false);

  const [filters, setFilters] = useState({ search: "", status: "", officer_id: "" });

  /* ---------- fetch ---------- */
  const fetchReport = async () => {
    setLoading(true);
    try {
      const res = await ReportService.loanApplicationReports(filters);
      setRows(res.results.results);
      setSummary(res.results.summary);
    } catch (err) {
      console.error("Failed to load report", err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { fetchReport(); }, []);

  /* ---------- handlers ---------- */
  const handleChange = (e) =>
    setFilters((prev) => ({ ...prev, [e.target.name]: e.target.value }));

  const handleExcelExport = async () => {
    const res = await ReportService.exportLoanApplicationsExcel(filters);
    downloadFile(res.data, "loan_applications_report.xlsx");
  };

  /* ---------- client-side filter ---------- */
  const visible = rows.filter((r) => {
    const q = filters.search.toLowerCase();
    if (q && !r.applicant_name?.toLowerCase().includes(q) && !r.application_ref?.toLowerCase().includes(q)) return false;
    if (filters.status && r.loan_status !== filters.status) return false;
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
            <h1 className="text-lg font-semibold leading-tight tracking-tight">Loan Applications</h1>
          </div>
          <div className="flex items-center gap-2">
            <Button variant="ghost" size="sm" className="gap-1.5 text-muted-foreground" onClick={fetchReport}>
              <RefreshCw className="h-3.5 w-3.5" /> Refresh
            </Button>
            <Separator orientation="vertical" className="h-5" />
            <Button variant="ghost" size="sm" className="gap-1.5 text-muted-foreground" onClick={handleExcelExport}>
              <FileSpreadsheet className="h-3.5 w-3.5" /> Excel
            </Button>
            {/* limit export to admin only - we import permissions gates from components/guards */}
            <RoleGate anyRole={['business_admin']}>
              <Button variant="outline" size="sm" className="gap-1.5" onClick={handleExcelExport}>
                <Download className="h-3.5 w-3.5" /> Export
              </Button>
            </RoleGate>
          </div>
        </div>
      </header>

      <main className="py-6 px-4 sm:px-6 lg:px-16 xl:px-28 space-y-8">

        {/* ── Summary ── */}
        {loading ? (
          <div className="grid grid-cols-1 sm:grid-cols-4 gap-4">
            {[...Array(4)].map((_, i) => <Skeleton key={i} className="h-24 rounded-xl" />)}
          </div>
        ) : summary && (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            <StatCard label="Applications" value={summary.total_applications} icon={ClipboardList} />
            <StatCard label="Approved" value={summary.approved} icon={CheckCircle2} />
            <StatCard label="Approval Rate" value={`${summary.approval_rate}%`} icon={TrendingUp} />
            <StatCard label="Total Principal" value={fmt(summary.total_principal)} icon={Banknote} />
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
                  placeholder="Applicant or reference…"
                  value={filters.search}
                  onChange={handleChange}
                  className="pl-8 h-8 text-sm"
                />
              </div>

              <select
                name="status"
                value={filters.status}
                onChange={handleChange}
                className="h-8 rounded-md border border-input bg-background px-3 text-sm text-foreground focus:outline-none focus:ring-1 focus:ring-ring"
              >
                <option value="">All statuses</option>
                <option value="Pending">Pending</option>
                <option value="Approved">Approved</option>
                <option value="Rejected">Rejected</option>
                <option value="Disbursed">Disbursed</option>
              </select>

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
                {filtersOpen ? "Hide filters" : "More filters"}
              </Button>

              <Button size="sm" onClick={fetchReport} className="h-8">Apply</Button>
            </div>
          </CardContent>
        </Card>

        {/* ── Table ── */}
        <Card className="border border-border/60">
          <CardHeader className="px-5 py-4 border-b border-border/60">
            <div className="flex items-center justify-between">
              <CardTitle className="text-sm font-semibold tracking-tight">Application Records</CardTitle>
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
                      {["Ref", "Applicant", "Product", "Principal", "Outstanding", "Status", "Applied On"].map((h) => (
                        <TableHead key={h} className="px-5 py-3 text-[11px] font-semibold uppercase tracking-widest text-muted-foreground">
                          {h}
                        </TableHead>
                      ))}
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {visible.length === 0 ? (
                      <TableRow>
                        <TableCell colSpan={7} className="text-center py-16 text-sm text-muted-foreground">
                          No records match your filters.
                        </TableCell>
                      </TableRow>
                    ) : visible.map((row) => (
                      <TableRow key={row.id} className="border-b border-border/40 last:border-0 hover:bg-muted/40 transition-colors">
                        <TableCell className="px-5 py-3.5 font-mono text-xs text-muted-foreground">{row.application_ref}</TableCell>
                        <TableCell className="px-5 py-3.5 font-medium text-sm">{row.applicant_name}</TableCell>
                        <TableCell className="px-5 py-3.5 text-sm text-muted-foreground">{row.loan_product_name}</TableCell>
                        <TableCell className="px-5 py-3.5 text-sm font-semibold tabular-nums">{fmt(row.principal_amount)}</TableCell>
                        <TableCell className="px-5 py-3.5 text-sm tabular-nums text-muted-foreground">{fmt(row.outstanding_balance)}</TableCell>
                        <TableCell className="px-5 py-3.5"><StatusBadge status={row.loan_status} /></TableCell>
                        <TableCell className="px-5 py-3.5 text-sm text-muted-foreground tabular-nums">
                          {new Date(row.application_date).toLocaleDateString("en-KE", { day: "numeric", month: "short", year: "numeric", timeZone: "Africa/Nairobi" })}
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