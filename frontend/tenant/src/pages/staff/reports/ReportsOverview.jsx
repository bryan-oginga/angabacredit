/**
 * pages/staff/reports/ReportsOverview.jsx
 *
 * Route: /reports
 * The landing page for reports — summary stats, PAR analysis,
 * and quick navigation links to each detailed report.
 */

import { useState, useEffect, useCallback } from "react";
import { useNavigate } from "react-router-dom";
import ReportService from "@/services/api/ReportService";
import { useLocalization } from "@/contexts/localization/LocalizationContext";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import {
  BarChart3, Wallet, CheckCircle, CheckCircle2, TrendingUp, AlertCircle, ReceiptText, ArrowRight,
  CalendarClock, Coins,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { useReportDates, DATE_PRESETS } from "./useReportDates";
import { fmtMoney, useExportLoading } from "./ReportUI";
import ReportLayout from "./ReportLayout";
import { OfficerFilterSelect } from "@/components/reports/OfficerFilterSelect";

// ── Big stat card ─────────────────────────────────────────────────────────────
function BigStat({ label, value, sub, icon: Icon, accent, onClick, linkLabel }) {
  return (
    <Card
      className={cn(
        "border shadow-sm hover:shadow-md transition-all",
        accent ? "bg-brand-primary border-brand-primary" : "bg-card border-border",
        onClick && "cursor-pointer hover:-translate-y-0.5"
      )}
      onClick={onClick}
    >
      <CardContent className="pt-4 pb-3.5">
        <div className="flex items-start justify-between gap-3 mb-2.5">
          <Icon className={cn("h-4 w-4 shrink-0", accent ? "text-white/75" : "text-brand-primary")} />
          {linkLabel && (
            <span className={cn(
              "inline-flex items-center gap-1 text-[10px] font-bold uppercase tracking-wider cursor-pointer",
              accent ? "text-white/45" : "text-muted-foreground"
            )}>
              {linkLabel} <ArrowRight className="h-2.5 w-2.5" />
            </span>
          )}
        </div>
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

// ── PAR card ──────────────────────────────────────────────────────────────────
function PARCard({ label, value, symbol, desc }) {
  return (
    <div className="rounded-xl border border-border bg-card px-4 py-3">
      <p className="text-[10px] font-bold uppercase tracking-wider text-muted-foreground mb-1">{label}</p>
      <p className="text-xl font-bold text-foreground">{fmtMoney(value, symbol)}</p>
      <p className="text-xs text-muted-foreground mt-0.5">{desc}</p>
    </div>
  );
}

// ── Report link card ───────────────────────────────────────────────────────────
function ReportLink({ title, desc, icon: Icon, path }) {
  const navigate = useNavigate();
  return (
    <button
      onClick={() => navigate(path)}
      className="w-full text-left rounded-2xl bg-card border border-border p-4 hover:border-brand-primary/30 hover:shadow-md transition-all group"
    >
      <Icon className="h-5 w-5 text-brand-primary mb-2.5" />
      <p className="text-sm font-bold text-foreground">{title}</p>
      <p className="text-xs text-muted-foreground mt-1 leading-relaxed">{desc}</p>
      <span className="inline-flex items-center gap-1 text-[11px] font-bold text-brand-primary mt-2 opacity-0 group-hover:opacity-100 transition-opacity">
        View Report <ArrowRight className="h-3 w-3" />
      </span>
    </button>
  );
}

// ══════════════════════════════════════════════════════════════════════════════
export default function ReportsOverview() {
  const navigate = useNavigate();
  const { currencySymbol: symbol } = useLocalization();
  const { preset, startDate, endDate, applyPreset, setCustomStart, setCustomEnd } = useReportDates("month");

  const [summary, setSummary] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error,   setError  ] = useState(null);
  const [officerId, setOfficerId] = useState("");
  const { exporting, startExport, endExport } = useExportLoading();
  const extra = officerId ? { officer_id: officerId } : {};

  // ── KEY FIX: always pass startDate + endDate as query params ──────────────
  // Both dates are ISO strings (YYYY-MM-DD). The backend must filter on these.
  const fetchSummary = useCallback(async () => {
    if (!startDate || !endDate) return;
    setLoading(true);
    setError(null);
    try {
      // Pass date range explicitly — never rely on backend defaults
      const data = await ReportService.getSummary(startDate, endDate, officerId ? { officer_id: officerId } : {});
      setSummary(data);
    } catch (e) {
      setError("Failed to load summary. Please try again.");
      console.error("ReportsOverview fetch error:", e);
    } finally {
      setLoading(false);
    }
  }, [startDate, endDate, officerId]);   // re-fetch whenever dates/officer change

  useEffect(() => {
    fetchSummary();
  }, [fetchSummary]);

  // Collection rate = paid ÷ what fell due in the period (instalments + penalties).
  const collectionRate = Number(summary?.collection_rate ?? 0);

  const handleExport = async (format) => {
    startExport(format);
    try { await ReportService.downloadSummary(startDate, endDate, format, extra); }
    catch (e) { console.error(e); setError("Export failed. Please try again."); }
    finally { endExport(format); }
  };

  return (
    <ReportLayout
      title="Portfolio Overview"
      icon={BarChart3}
      description="Financial overview and analytics for the selected period"
      startDate={startDate}
      endDate={endDate}
      preset={preset}
      onPresetChange={applyPreset}
      onStartChange={setCustomStart}
      onEndChange={setCustomEnd}
      onRefresh={fetchSummary}
      filters={<OfficerFilterSelect value={officerId} onChange={(e) => setOfficerId(e.target.value)} />}
      onExcelExport={() => handleExport("excel")}
      onPdfExport={() => handleExport("pdf")}
      excelLoading={exporting.excel}
      pdfLoading={exporting.pdf}
    >

      {/* ── Summary stats ── */}
      {loading ? (
        <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-5 gap-3">
          {[...Array(5)].map((_, i) => (
            <Card key={i} className="border border-border">
              <CardContent className="pt-4 pb-3.5">
                <div className="h-16 bg-muted animate-pulse rounded-lg" />
              </CardContent>
            </Card>
          ))}
        </div>
      ) : error ? (
        <div className="flex items-center gap-2 rounded-xl border border-red-200 bg-red-50 px-4 py-3">
          <AlertCircle className="h-4 w-4 text-red-500 shrink-0" />
          <p className="text-sm text-red-600">{error}</p>
          <Button variant="ghost" size="sm" onClick={fetchSummary} className="ml-auto text-xs">Retry</Button>
        </div>
      ) : summary ? (
        <>
          {/* ── 5 stat cards ── */}
          <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-5 gap-3">
            <BigStat
              label="Total Disbursed"
              value={fmtMoney(summary.total_disbursed, symbol)}
              sub={`${summary.total_loans_count ?? 0} loans`}
              icon={Wallet}
              accent
              onClick={() => navigate("/reports/loan-book")}
              linkLabel="View"
            />
            <BigStat
              label="Total Collected"
              value={fmtMoney(summary.total_repaid, symbol)}
              sub="All repayments received"
              icon={CheckCircle}
              onClick={() => navigate("/reports/collections")}
              linkLabel="View"
            />
            <BigStat
              label="Outstanding"
              value={fmtMoney(summary.total_outstanding, symbol)}
              icon={TrendingUp}
            />
            <BigStat
              label="Margin"
              value={fmtMoney(summary.total_margin, symbol)}
              sub="Interest + fees"
              icon={BarChart3}
            />
            <BigStat
              label="Overdue"
              value={fmtMoney(summary.overdue_amount, symbol)}
              sub={`${summary.overdue_count ?? 0} loans`}
              icon={AlertCircle}
              onClick={() => navigate("/reports/arrears")}
              linkLabel="View"
            />
          </div>

          {/* ── Expected vs actually collected ── */}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <BigStat
              label="Expected Collections"
              value={fmtMoney(summary.expected, symbol)}
              sub={`Instalments due in the period · ${summary.expected_loans ?? 0} loans`}
              icon={CalendarClock}
              onClick={() => navigate("/reports/collections?view=expected")}
              linkLabel="View"
            />
            <BigStat
              label="Actually Collected"
              value={fmtMoney(summary.expected_paid, symbol)}
              sub={`${fmtMoney(summary.expected_balance, symbol)} still unpaid · ${collectionRate.toFixed(1)}% collected`}
              icon={Coins}
              onClick={() => navigate("/reports/collections")}
              linkLabel="View"
            />
          </div>

          {/* ── Collection rate bar ── */}
          <Card className="border border-border shadow-sm">
            <CardContent className="pt-4 pb-4">
              <div className="flex items-center justify-between mb-2.5">
                <p className="text-sm font-bold text-foreground">Collection Rate</p>
                <span className="text-lg font-bold text-brand-primary">
                  {collectionRate.toFixed(1)}%
                </span>
              </div>
              <div className="h-3 rounded-full bg-muted overflow-hidden">
                <div
                  className="h-full rounded-full bg-brand-primary transition-all duration-700"
                  style={{ width: `${Math.min(100, collectionRate)}%` }}
                />
              </div>
              <div className="flex items-center justify-between mt-2">
                <span className="text-[11px] text-muted-foreground">
                  {fmtMoney(summary.expected_paid, symbol)} collected
                </span>
                <span className="text-[11px] text-muted-foreground">
                  of {fmtMoney(summary.expected, symbol)} expected
                </span>
              </div>
            </CardContent>
          </Card>

          {/* ── PAR strip ── */}
          <div>
            <h2 className="text-xs font-bold uppercase tracking-wider text-muted-foreground mb-3">
              Portfolio at Risk (PAR)
            </h2>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <PARCard
                label="PAR 30 · 1–30 days overdue"
                value={summary.par_30}
                symbol={symbol}
                desc="Early stage — monitor closely"
              />
              <PARCard
                label="PAR 60 · 31–60 days overdue"
                value={summary.par_60}
                symbol={symbol}
                desc="Mid stage — active recovery needed"
              />
              <PARCard
                label="PAR 90 · 60+ days overdue"
                value={summary.par_90}
                symbol={symbol}
                desc="Critical — legal / write-off risk"
              />
            </div>
          </div>
        </>
      ) : null}

      {/* ── Quick links to detailed reports ── */}
      <div>
        <h2 className="text-xs font-bold uppercase tracking-wider text-muted-foreground mb-3">
          Detailed Reports
        </h2>
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
          <ReportLink
            title="Loan Book"
            desc="Full portfolio — every loan with principal, interest, fees, balance, profit, and status."
            icon={Wallet}
            path="/reports/loan-book"
          />
          <ReportLink
            title="Closed Loans"
            desc="Loans no longer active — closed, rejected, or failed disbursement."
            icon={CheckCircle2}
            path="/reports/closed-loans"
          />
          <ReportLink
            title="Collections Report"
            desc="All repayments received in the period. Reconcile against your mobile money and bank statements."
            icon={ReceiptText}
            path="/reports/collections"
          />
          <ReportLink
            title="Arrears"
            desc="All currently overdue loans sorted by days overdue, with PAR bucket classification."
            icon={AlertCircle}
            path="/reports/arrears"
          />
        </div>
      </div>

    </ReportLayout>
  );
}