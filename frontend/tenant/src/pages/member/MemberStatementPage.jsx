import { useEffect, useState, useCallback } from "react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Separator } from "@/components/ui/separator";
import {
  FileDown,
  Printer,
  ArrowDownRight,
  ArrowUpRight,
  Filter,
  Calendar,
  X,
  Loader2,
} from "lucide-react";
import MemberPortalService from "@/services/api/MemberPortalService";
import { useCurrency } from "@/hooks/useCurrency";

const RANGES = [
  { label: "Last 30 days", value: "30d" },
  { label: "Last 3 months", value: "3m" },
  { label: "Last 6 months", value: "6m" },
  { label: "This year", value: "year" },
  { label: "Custom", value: "custom" },
];

const CATEGORIES = ["all", "loan"];

const CATEGORY_COLORS = {
  loan:  "bg-brand-primary/10 text-brand-primary border-brand-primary/20 dark:text-brand-secondary",
  other: "bg-muted text-muted-foreground border-border",
};

const Skeleton = ({ className }) => (
  <div className={`bg-muted rounded animate-pulse ${className}`} />
);

export default function MemberStatementPage() {
  const { fmt, sym } = useCurrency();
  const [transactions, setTransactions] = useState([]);
  const [loading, setLoading]           = useState(true);
  const [error, setError]               = useState(null);
  const [range, setRange]               = useState("3m");
  const [customFrom, setCustomFrom]     = useState("");
  const [customTo, setCustomTo]         = useState("");
  const [category, setCategory]         = useState("all");
  const [totalCount, setTotalCount]     = useState(0);

  const fetchStatement = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const params = { range, limit: 200 };
      if (range === "custom") {
        if (customFrom) params.from = customFrom;
        if (customTo)   params.to   = customTo;
      }
      if (category !== "all") params.category = category;

      const data = await MemberPortalService.getStatement(params);
      const results = data.results ?? data ?? [];
      setTransactions(Array.isArray(results) ? results : []);
      setTotalCount(data.count ?? results.length);
    } catch {
      setError("Unable to load statement. Please try again.");
    } finally {
      setLoading(false);
    }
  }, [range, customFrom, customTo, category]);

  // Re-fetch whenever filters change (debounce custom dates)
  useEffect(() => {
    if (range === "custom" && (!customFrom || !customTo)) return;
    fetchStatement();
  }, [fetchStatement]);

  const handleReset = () => {
    setRange("3m");
    setCategory("all");
    setCustomFrom("");
    setCustomTo("");
  };

  const totalCredits = transactions
    .filter((t) => t.type === "credit")
    .reduce((s, t) => s + Number(t.amount), 0);
  const totalDebits = transactions
    .filter((t) => t.type === "debit")
    .reduce((s, t) => s + Number(t.amount), 0);

  const isDirty = range !== "3m" || category !== "all";

  return (
    <div className="min-h-screen bg-background p-6 md:p-10">
      <div className="max-w-6xl mx-auto space-y-6">

        {/* Header */}
        <div className="flex items-start justify-between border-b border-border pb-5">
          <div>
            <p className="text-xs font-semibold uppercase tracking-widest text-brand-primary mb-1">
              Client Portal
            </p>
            <h1
              className="text-2xl font-bold text-foreground">
              My Statement
            </h1>
            <p className="text-sm text-muted-foreground mt-0.5">
              Filter, view, and export your account transactions
            </p>
          </div>
          <div className="flex items-center gap-2">
            <Button
              variant="outline"
              size="sm"
              onClick={() => window.print()}
              className="gap-2 h-9"
            >
              <Printer className="h-4 w-4" /> Print
            </Button>
            <Button
              size="sm"
              className="bg-brand-primary hover:bg-brand-primary/90 text-white gap-2 h-9"
              onClick={() => {
                // TODO: wire to PDF export endpoint when ready
                window.print();
              }}
            >
              <FileDown className="h-4 w-4" /> Export PDF
            </Button>
          </div>
        </div>

        {/* Filters */}
        <Card className="border-border bg-card shadow-sm">
          <CardContent className="p-5">
            <div className="flex items-center justify-between mb-4">
              <p className="text-sm font-semibold text-foreground flex items-center gap-2">
                <Filter className="h-4 w-4 text-brand-primary" /> Filters
              </p>
              {isDirty && (
                <button
                  onClick={handleReset}
                  className="text-xs text-muted-foreground hover:text-foreground flex items-center gap-1"
                >
                  <X className="h-3 w-3" /> Reset
                </button>
              )}
            </div>

            {/* Range pills */}
            <div className="flex flex-wrap gap-2 mb-4">
              {RANGES.map((r) => (
                <button
                  key={r.value}
                  onClick={() => setRange(r.value)}
                  className={`px-3 py-1.5 rounded-lg text-sm font-medium border transition-all ${
                    range === r.value
                      ? "bg-brand-primary text-white border-brand-primary"
                      : "bg-card text-muted-foreground border-border hover:border-foreground/30"
                  }`}
                >
                  {r.label}
                </button>
              ))}
            </div>

            {/* Custom date inputs */}
            {range === "custom" && (
              <div className="grid grid-cols-2 gap-4 mt-3 p-4 bg-muted rounded-lg border border-border">
                <div className="space-y-1.5">
                  <Label className="text-xs font-semibold text-muted-foreground">From Date</Label>
                  <Input
                    type="date"
                    value={customFrom}
                    onChange={(e) => setCustomFrom(e.target.value)}
                    className="h-9 text-sm"
                  />
                </div>
                <div className="space-y-1.5">
                  <Label className="text-xs font-semibold text-muted-foreground">To Date</Label>
                  <Input
                    type="date"
                    value={customTo}
                    onChange={(e) => setCustomTo(e.target.value)}
                    className="h-9 text-sm"
                  />
                </div>
              </div>
            )}

            <Separator className="my-4" />

            {/* Category pills */}
            <div>
              <p className="text-xs font-semibold text-muted-foreground uppercase tracking-wide mb-2">
                Category
              </p>
              <div className="flex gap-2">
                {CATEGORIES.map((c) => (
                  <button
                    key={c}
                    onClick={() => setCategory(c)}
                    className={`px-3 py-1.5 rounded-lg text-sm font-medium border transition-all capitalize ${
                      category === c
                        ? "bg-brand-primary text-white border-brand-primary"
                        : "bg-card text-muted-foreground border-border hover:border-foreground/30"
                    }`}
                  >
                    {c}
                  </button>
                ))}
              </div>
            </div>
          </CardContent>
        </Card>

        {/* Summary row */}
        <div className="grid grid-cols-3 gap-4">
          <Card className="border-border bg-card shadow-sm">
            <CardContent className="p-5">
              <p className="text-xs text-muted-foreground uppercase tracking-wide mb-1">Total Credits</p>
              <p
                className="text-xl font-bold text-brand-primary dark:text-brand-secondary">
                + {fmt(totalCredits)}
              </p>
            </CardContent>
          </Card>
          <Card className="border-border bg-card shadow-sm">
            <CardContent className="p-5">
              <p className="text-xs text-muted-foreground uppercase tracking-wide mb-1">Total Debits</p>
              <p
                className="text-xl font-bold text-foreground">
                - {fmt(totalDebits)}
              </p>
            </CardContent>
          </Card>
          <Card className="border-border bg-card shadow-sm">
            <CardContent className="p-5">
              <p className="text-xs text-muted-foreground uppercase tracking-wide mb-1">Transactions</p>
              <p
                className="text-xl font-bold text-foreground">
                {loading ? "—" : transactions.length}
              </p>
            </CardContent>
          </Card>
        </div>

        {/* Table */}
        <Card className="border-border bg-card shadow-sm">
          <CardHeader className="pb-3 flex flex-row items-center justify-between">
            <CardTitle className="text-base font-semibold text-foreground">
              Transactions
            </CardTitle>
            {!loading && (
              <p className="text-xs text-muted-foreground">{transactions.length} records found</p>
            )}
          </CardHeader>
          <CardContent className="p-0">
            {loading ? (
              <div className="flex items-center justify-center py-16">
                <Loader2 className="h-7 w-7 animate-spin text-brand-primary" />
              </div>
            ) : error ? (
              <div className="flex flex-col items-center py-14 gap-3">
                <p className="text-sm text-muted-foreground">{error}</p>
                <Button size="sm" onClick={fetchStatement} className="bg-brand-primary text-white hover:bg-brand-primary/90">
                  Retry
                </Button>
              </div>
            ) : transactions.length === 0 ? (
              <div className="flex flex-col items-center py-16">
                <Calendar className="h-12 w-12 text-muted-foreground/40 mb-3" />
                <p className="text-sm font-medium text-muted-foreground">No transactions found</p>
                <p className="text-xs text-muted-foreground mt-1">
                  Try adjusting your date range or category filter
                </p>
              </div>
            ) : (
              <table className="w-full">
                <thead>
                  <tr className="bg-brand-primary">
                    <th className="text-left text-xs font-semibold text-white pl-6 py-3">Date</th>
                    <th className="text-left text-xs font-semibold text-white py-3">Description</th>
                    <th className="text-left text-xs font-semibold text-white py-3">Category</th>
                    <th className="text-left text-xs font-semibold text-white py-3">Reference</th>
                    <th className="text-right text-xs font-semibold text-white py-3">Amount</th>
                    <th className="text-right text-xs font-semibold text-white pr-6 py-3">Balance</th>
                  </tr>
                </thead>
                <tbody>
                  {transactions.map((tx) => (
                    <tr
                      key={tx.id}
                      className="border-b border-border hover:bg-accent/50 transition-colors"
                    >
                      <td className="pl-6 py-3.5 text-sm text-muted-foreground whitespace-nowrap">
                        {new Date(tx.date).toLocaleDateString("en-KE", {
                          day: "numeric", month: "short", year: "numeric",
                        })}
                      </td>
                      <td className="py-3.5 pr-4">
                        <div className="flex items-center gap-2.5">
                          {tx.type === "credit"
                            ? <ArrowDownRight className="h-3.5 w-3.5 flex-shrink-0 text-brand-primary dark:text-brand-secondary" />
                            : <ArrowUpRight className="h-3.5 w-3.5 flex-shrink-0 text-muted-foreground" />}
                          <span className="text-sm font-medium text-foreground truncate max-w-[200px]">
                            {tx.label}
                          </span>
                        </div>
                      </td>
                      <td className="py-3.5">
                        <Badge
                          variant="outline"
                          className={`text-xs capitalize ${CATEGORY_COLORS[tx.category] ?? CATEGORY_COLORS.other}`}
                        >
                          {tx.category}
                        </Badge>
                      </td>
                      <td className="py-3.5 font-mono text-xs text-muted-foreground">{tx.ref}</td>
                      <td
                        className={`py-3.5 text-right text-sm font-mono font-semibold whitespace-nowrap ${
                          tx.type === "credit" ? "text-brand-primary dark:text-brand-secondary" : "text-foreground"
                        }`}
                      >
                        {tx.type === "credit" ? "+" : "-"}{fmt(tx.amount)}
                      </td>
                      <td className="pr-6 py-3.5 text-right text-sm font-mono text-muted-foreground whitespace-nowrap">
                        {fmt(tx.balance)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </CardContent>
        </Card>

      </div>
    </div>
  );
}