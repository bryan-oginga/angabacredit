/**
 * pages/staff/audits/ComplianceReport.jsx
 *
 * Route: /audit/compliance-report
 * Downloads the System Audit & Compliance Report (PDF) for a period — what an
 * institution hands CBK, its external auditors or its board.
 */
import { useState } from "react";
import apiClient from "@/services/api/apiClient";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { AlertCircle, Download, FileCheck2, Loader2 } from "lucide-react";
import { DATE_PRESETS, useReportDates } from "@/pages/staff/reports/useReportDates";
import { presetPillClass } from "@/components/common/presetPill";
import { useFeatures } from "@/contexts/features/FeaturesContext";

const SECTIONS = [
  ["Platform security controls", "Data segregation, encryption, two-step login, session expiry, lockouts, permissions and the audit trail."],
  ["User access review", "Every staff account with role, branch, status, two-step login and last login."],
  ["Login activity", "Successful and failed logins, lockouts, permission denials and data exports in the period."],
  ["Sensitive loan actions", "Approvals, disbursements, repayments recorded, waivers, rollovers and write-offs, by staff member."],
  ["Configuration changes", "Changes to staff, permissions, branches, products, settings and integrations."],
  ["Portfolio classification", "Open loans by CBK class (Normal to Loss) with required provisions."],
];

export default function ComplianceReport() {
  const dates = useReportDates("last_month");
  const { isFeatureEnabled } = useFeatures();
  const cbk = isFeatureEnabled("cbk_reports");
  const sections = cbk ? SECTIONS : SECTIONS.filter(([t]) => t !== "Portfolio classification");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const download = async () => {
    setBusy(true); setError("");
    try {
      const res = await apiClient.get("audits/compliance-report/", {
        params: { start_date: dates.startDate, end_date: dates.endDate },
        responseType: "blob", timeout: 300000,
      });
      const url = window.URL.createObjectURL(new Blob([res.data], { type: "application/pdf" }));
      const link = document.createElement("a");
      link.href = url;
      link.setAttribute("download", `system-audit-report-${dates.startDate}-to-${dates.endDate}.pdf`);
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.URL.revokeObjectURL(url);
    } catch {
      setError("Couldn't generate the report. Please try again.");
    } finally { setBusy(false); }
  };

  const input = "h-9 rounded-md border border-input bg-background px-2 text-sm";

  return (
    <div className="py-6 px-4 sm:px-6 lg:px-8 w-full max-w-6xl mx-auto space-y-5">
      <div className="flex items-start gap-3">
        <FileCheck2 className="h-6 w-6 mt-0.5 shrink-0 text-brand-primary dark:text-brand-secondary" />
        <div>
          <h1 className="text-xl font-bold text-foreground">System Audit Report</h1>
          <p className="text-sm text-muted-foreground">
            A signed-off PDF of your system's controls and activity for a period, ready to share with CBK,
            your external auditors or your board. Generated from your live records.
          </p>
        </div>
      </div>

      <Card className="border border-border shadow-sm">
        <CardContent className="p-4 space-y-3">
          {/* Presets, dates and the button on one line; wraps only on small screens. */}
          <div className="flex flex-wrap items-center gap-2 lg:flex-nowrap">
            {DATE_PRESETS.filter((p) => p.key !== "today").map((p) => (
              <button
                key={p.key} type="button" onClick={() => dates.applyPreset(p.key)}
                className={presetPillClass(dates.preset === p.key)}
              >{p.label}</button>
            ))}
            <div className="flex items-center gap-1.5 lg:ml-auto">
              <input type="date" aria-label="From" className={input} value={dates.startDate} onChange={(e) => dates.setCustomStart(e.target.value)} />
              <span className="text-xs text-muted-foreground">to</span>
              <input type="date" aria-label="To" className={input} value={dates.endDate} onChange={(e) => dates.setCustomEnd(e.target.value)} />
            </div>
            <Button className="h-9 shrink-0 gap-1.5" onClick={download} disabled={busy || !dates.startDate || !dates.endDate}>
              {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <Download className="h-4 w-4" />}
              {busy ? "Generating…" : "Download PDF"}
            </Button>
          </div>
          {error && (
            <p className="flex items-center gap-1.5 text-sm text-destructive"><AlertCircle className="h-4 w-4" />{error}</p>
          )}
        </CardContent>
      </Card>

      <Card className="border border-border shadow-sm">
        <CardContent className="p-5">
          <p className="text-sm font-semibold text-foreground mb-3">What's in the report</p>
          <ol className="space-y-2.5">
            {sections.map(([title, body], i) => (
              <li key={title} className="flex gap-3 text-sm">
                <span className="font-bold text-brand-primary dark:text-brand-secondary tabular-nums">{i + 1}.</span>
                <span><span className="font-medium text-foreground">{title}</span>
                  <span className="text-muted-foreground"> {body}</span></span>
              </li>
            ))}
          </ol>
          {cbk && (
            <p className="mt-4 text-xs text-muted-foreground">
              For CBK returns, also see Reports → CBK Loan Classification, CBK Loan Register and CBK Return Summary
              (Excel and PDF).
            </p>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
