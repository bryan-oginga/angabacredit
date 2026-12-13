import { useState, useEffect, useCallback } from "react";
import { Link } from "react-router-dom";
import ReportService from "@/services/api/ReportService";
import { useLocalization } from "@/contexts/localization/LocalizationContext";
import { useFeatures } from "@/contexts/features/FeaturesContext";
import { Card, CardContent } from "@/components/ui/card";
import { TrendingUp, TrendingDown } from "lucide-react";
import { cn } from "@/lib/utils";
import ReportLayout from "@/pages/staff/reports/ReportLayout";
import { useReportDates } from "@/pages/staff/reports/useReportDates";
import { fmtMoney, ReportLoading, StatCard, useExportLoading } from "@/pages/staff/reports/ReportUI";

function UpgradeBanner() {
  return (
    <div className="rounded-lg border border-brand-primary/20 bg-brand-primary/5 px-4 py-3">
      <p className="text-sm text-muted-foreground">
        This is a summary view. <span className="font-semibold text-brand-primary">Professional / Enterprise</span> gets
        a full itemized breakdown by category.
      </p>
    </div>
  );
}

export default function ProfitAndLoss() {
  const { currencySymbol: symbol } = useLocalization();
  const { isFeatureEnabled } = useFeatures();
  const fmt = (n) => fmtMoney(n, symbol);

  const { preset, startDate, endDate, applyPreset, setCustomStart, setCustomEnd } = useReportDates("month");
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);
  const { exporting, startExport, endExport } = useExportLoading();

  const hasFullAccess = isFeatureEnabled("accounting_advanced");

  const fetchData = useCallback(async () => {
    setLoading(true);
    try {
      const res = hasFullAccess
        ? await ReportService.getProfitAndLoss(startDate, endDate)
        : await ReportService.getProfitAndLossSummary(startDate, endDate);
      setData(res);
    } catch (e) { console.error(e); }
    finally { setLoading(false); }
  }, [startDate, endDate, hasFullAccess]);

  useEffect(() => { fetchData(); }, [fetchData]);

  const handleExport = async (format) => {
    startExport(format);
    try {
      // Itemized statement on accounting_advanced; totals-only on the summary plan.
      if (hasFullAccess) await ReportService.downloadProfitAndLoss(startDate, endDate, format);
      else await ReportService.downloadProfitAndLossSummary(startDate, endDate, format);
    }
    catch (e) { console.error(e); }
    finally { endExport(format); }
  };

  const netProfit = Number(data?.net_profit ?? 0);

  return (
    <ReportLayout
      title="Profit & Loss (Summary)"
      icon={netProfit >= 0 ? TrendingUp : TrendingDown}
      description="Interest and fees on loans lent in the period, minus approved expenses"
      startDate={startDate}
      endDate={endDate}
      preset={preset}
      onPresetChange={applyPreset}
      onStartChange={setCustomStart}
      onEndChange={setCustomEnd}
      onRefresh={fetchData}
      onExcelExport={() => handleExport("excel")}
      onPdfExport={() => handleExport("pdf")}
      excelLoading={exporting.excel}
      pdfLoading={exporting.pdf}
    >
      <p className="text-xs text-muted-foreground">
        Each loan's full interest and fees count in the period it was lent, before they're paid.
        {isFeatureEnabled("books") && (
          <> For income as it's actually collected, see the{" "}
            <Link to="/accounting/books/income-statement" className="font-medium text-brand-primary hover:underline">Income Statement</Link>.
          </>
        )}
      </p>
      {!hasFullAccess && <UpgradeBanner />}
      {loading || !data ? <ReportLoading /> : !hasFullAccess ? (
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
          <StatCard label="Total Income" value={fmt(data.total_income)} icon={TrendingUp} accent />
          <StatCard label="Total Expenses" value={fmt(data.total_expenses)} icon={TrendingDown} />
          <StatCard
            label="Net Profit"
            value={fmt(data.net_profit)}
            sub={netProfit < 0 ? "Loss for this period" : "Profit for this period"}
            icon={netProfit >= 0 ? TrendingUp : TrendingDown}
          />
        </div>
      ) : (
        <div className="space-y-4">
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <StatCard label="Total Income" value={fmt(data.income.total_income)} icon={TrendingUp} accent />
            <StatCard label="Total Expenses" value={fmt(data.total_expenses)} icon={TrendingDown} />
            <StatCard
              label="Net Profit"
              value={fmt(data.net_profit)}
              sub={netProfit < 0 ? "Loss for this period" : "Profit for this period"}
              icon={netProfit >= 0 ? TrendingUp : TrendingDown}
            />
          </div>

          <Card className="border border-border shadow-sm">
            <CardContent className="p-0">
              <table className="w-full text-sm">
                <tbody>
                  <tr className="border-b border-border bg-muted/60">
                    <td colSpan={2} className="px-5 py-2 text-[11px] font-bold uppercase tracking-wider text-muted-foreground">Income</td>
                  </tr>
                  <tr className="border-b border-border">
                    <td className="px-5 py-3 text-muted-foreground">Loan Yield (Interest)</td>
                    <td className="px-5 py-3 text-right font-semibold tabular-nums text-emerald-700">{fmt(data.income.loan_yield)}</td>
                  </tr>
                  <tr className="border-b border-border">
                    <td className="px-5 py-3 text-muted-foreground">Legal Fees</td>
                    <td className="px-5 py-3 text-right font-semibold tabular-nums text-emerald-700">{fmt(data.income.legal_fees)}</td>
                  </tr>
                  <tr className="border-b border-border">
                    <td className="px-5 py-3 text-muted-foreground">Processing Fees</td>
                    <td className="px-5 py-3 text-right font-semibold tabular-nums text-emerald-700">{fmt(data.income.processing_fees)}</td>
                  </tr>
                  <tr className="border-b border-border bg-brand-primary/5">
                    <td className="px-5 py-3 font-bold text-brand-primary uppercase text-xs tracking-wider">Total Income</td>
                    <td className="px-5 py-3 text-right font-bold tabular-nums text-brand-primary">{fmt(data.income.total_income)}</td>
                  </tr>

                  <tr className="border-b border-border bg-muted/60">
                    <td colSpan={2} className="px-5 py-2 text-[11px] font-bold uppercase tracking-wider text-muted-foreground">Expenses</td>
                  </tr>
                  {data.expenses.length === 0 ? (
                    <tr>
                      <td colSpan={2} className="px-5 py-4 text-sm text-muted-foreground">No approved expenses in this period.</td>
                    </tr>
                  ) : data.expenses.map((row) => (
                    <tr key={row.category} className="border-b border-border">
                      <td className="px-5 py-3 text-muted-foreground">{row.category || "Uncategorized"}</td>
                      <td className="px-5 py-3 text-right font-semibold tabular-nums text-red-600">{fmt(row.total)}</td>
                    </tr>
                  ))}
                  <tr className="border-b border-border bg-red-50">
                    <td className="px-5 py-3 font-bold text-red-700 uppercase text-xs tracking-wider">Total Expenses</td>
                    <td className="px-5 py-3 text-right font-bold tabular-nums text-red-700">{fmt(data.total_expenses)}</td>
                  </tr>

                  <tr className={cn(netProfit >= 0 ? "bg-emerald-50" : "bg-red-50")}>
                    <td className={cn("px-5 py-4 font-bold uppercase text-sm tracking-wider", netProfit >= 0 ? "text-emerald-700" : "text-red-700")}>
                      Net Profit
                    </td>
                    <td className={cn("px-5 py-4 text-right font-bold tabular-nums text-lg", netProfit >= 0 ? "text-emerald-700" : "text-red-700")}>
                      {fmt(data.net_profit)}
                    </td>
                  </tr>
                </tbody>
              </table>
            </CardContent>
          </Card>
        </div>
      )}
    </ReportLayout>
  );
}
