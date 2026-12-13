/**
 * ReportLayout.jsx
 *
 * Shared wrapper for all report pages.
 * Provides:
 *   - Page header with title, icon, and export buttons
 *   - Date range presets + custom date inputs
 *   - Consistent bg-background layout matching the rest of the app
 *
 * Usage:
 *   <ReportLayout
 *     title="Loan Book"
 *     icon={Wallet}
 *     description="All loans in the selected period"
 *     startDate={startDate}
 *     endDate={endDate}
 *     preset={preset}
 *     onPresetChange={applyPreset}
 *     onStartChange={setCustomStart}
 *     onEndChange={setCustomEnd}
 *     onExcelExport={() => handleExport("excel")}
 *     onPdfExport={() => handleExport("pdf")}
 *     excelLoading={exporting.excel}
 *     pdfLoading={exporting.pdf}
 *   >
 *     <YourTableHere />
 *   </ReportLayout>
 */

import { Input }  from "@/components/ui/input";
import { Card, CardContent } from "@/components/ui/card";
import { Calendar } from "lucide-react";
import ExportButtons from "@/components/common/ExportButtons";
import { DATE_PRESETS } from "./useReportDates";
import { presetPillClass } from "@/components/common/presetPill";

// ── Main layout ───────────────────────────────────────────────────────────────
export default function ReportLayout({
  title,
  // eslint-disable-next-line no-unused-vars
  icon,               // legacy: page titles no longer show an icon
  description,
  // date props
  startDate,
  endDate,
  preset,
  onPresetChange,
  onStartChange,
  onEndChange,
  onRefresh,
  showDates = true,   // false for as-at-today snapshot reports
  filters,            // extra filter controls (officer, status…) shown in the filter bar
  // export props
  onExcelExport,
  onPdfExport,
  excelLoading = false,
  pdfLoading   = false,
  // content
  children,
  // eslint-disable-next-line no-unused-vars
  wide,               // legacy: every report now uses the full content width
}) {
  const hasFilterBar = showDates || !!filters;
  const actions = (
    <ExportButtons
      excel={onExcelExport}
      pdf={onPdfExport}
      busy={{ excel: excelLoading, pdf: pdfLoading }}
      onRefresh={onRefresh}
    />
  );

  return (
    <div className="min-h-screen bg-background py-6 px-4 sm:px-6 lg:px-16 xl:px-28">
      <div className="space-y-5">

        {/* ── Page header ── */}
        <div className="flex flex-col sm:flex-row sm:items-start sm:justify-between gap-4">
          <div className="space-y-1">
            <h1 className="text-xl sm:text-2xl font-bold text-brand-primary flex items-center gap-2.5">
              {title}
            </h1>
            {description && (
              <p className="text-sm text-muted-foreground">{description}</p>
            )}
          </div>

          {!hasFilterBar && actions}
        </div>

        {/* ── Filter bar: date range + the page's own filters ── */}
        {hasFilterBar && (
        <Card className="border border-border shadow-sm">
          <CardContent className="pt-3 pb-3">
            <div className="flex flex-wrap items-center gap-3">

              {filters && <div className="flex flex-wrap items-center gap-2">{filters}</div>}

              {showDates && (<>
              {/* Preset pills */}
              <div className="flex flex-wrap gap-1.5">
                {DATE_PRESETS.map(p => (
                  <button
                    key={p.key}
                    onClick={() => onPresetChange(p.key)}
                    type="button"
                    className={presetPillClass(preset === p.key)}
                  >
                    {p.label}
                  </button>
                ))}
              </div>

              {/* Custom date inputs */}
              <div className="flex flex-wrap items-center gap-2">
                <Calendar className="h-3.5 w-3.5 text-muted-foreground shrink-0" />
                <Input
                  type="date"
                  value={startDate}
                  onChange={e => onStartChange(e.target.value)}
                  className="h-8 w-36 text-xs focus:ring-brand-primary/20 focus:border-brand-primary"
                />
                <span className="text-muted-foreground text-xs font-medium">to</span>
                <Input
                  type="date"
                  value={endDate}
                  onChange={e => onEndChange(e.target.value)}
                  className="h-8 w-36 text-xs focus:ring-brand-primary/20 focus:border-brand-primary"
                />
              </div>
              </>)}

              {actions}
            </div>
          </CardContent>
        </Card>
        )}

        {/* ── Page content ── */}
        {children}

      </div>
    </div>
  );
}