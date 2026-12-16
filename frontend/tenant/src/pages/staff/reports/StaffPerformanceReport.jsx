import { apiErrorMessage } from "@/utils/apiError";
import { useState, useEffect, useCallback } from "react";
import { useCurrency } from "@/hooks/useCurrency";
import ReportService from "@/services/api/ReportService";
import StaffService from "@/services/api/StaffService";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  Target, TrendingUp, Loader2, ChevronLeft, ChevronRight, Calendar,
  Users, Pencil,
} from "lucide-react";
import { cn } from "@/lib/utils";
import ExportButtons from "@/components/common/ExportButtons";
import { EmptyState, ReportLoading, fmtMoney, HEAD_ROW } from "./ReportUI";
import OfficerTargetDialog from "@/components/staff/OfficerTargetDialog";
import ConfirmDialog from "@/components/common/ConfirmDialog";
import { usePermissions } from "@/hooks/permissions/usePermissions";
import { AmountInput } from "@/components/ui/amount-input";

function shiftMonth(monthStr, delta) {
  const [y, m] = monthStr.split("-").map(Number);
  const d = new Date(y, m - 1 + delta, 1);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
}

function currentMonth() {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
}

export default function StaffPerformanceReport() {
  const { sym } = useCurrency();
  const [month, setMonth] = useState(currentMonth());
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [exporting, setExporting] = useState({ excel: false, pdf: false });
  const [targetEditing, setTargetEditing] = useState(false);
  const [targetInput, setTargetInput] = useState("");
  const [targetSaving, setTargetSaving] = useState(false);
  const [editing, setEditing] = useState(null);   // { id, name } of the officer whose targets are open
  const [switchTo, setSwitchTo] = useState(null);   // target method awaiting confirmation
  const [methodSaving, setMethodSaving] = useState(false);
  const { hasPermission } = usePermissions();
  const canSetTargets = hasPermission("targets.change");

  const fetchData = useCallback(async () => {
    setLoading(true);
    try {
      const result = await ReportService.getStaffPerformanceReport(month);
      setData(result);
    } catch (e) {
      console.error("Staff performance report fetch failed", e);
    } finally {
      setLoading(false);
    }
  }, [month]);

  useEffect(() => { fetchData(); }, [fetchData]);

  const handleExport = async (format) => {
    setExporting(prev => ({ ...prev, [format]: true }));
    try {
      await ReportService.downloadStaffPerformanceReport(month, format);
    } catch (e) {
      console.error("Export failed", e);
    } finally {
      setExporting(prev => ({ ...prev, [format]: false }));
    }
  };

  const startEditingTarget = () => {
    setTargetInput(String(data?.org_target_amount ?? ""));
    setTargetEditing(true);
  };

  const handleSaveTarget = async () => {
    setTargetSaving(true);
    try {
      await StaffService.setCollectionTarget({ month, target_amount: targetInput });
      setTargetEditing(false);
      await fetchData();
    } catch (e) {
      console.error("Failed to save target", e);
      alert(apiErrorMessage(e, "Failed to save the collection target. Please try again."));
    } finally {
      setTargetSaving(false);
    }
  };

  const handleSwitchMethod = async () => {
    setMethodSaving(true);
    try {
      await StaffService.setTargetMethod(switchTo);
      setSwitchTo(null);
      setTargetEditing(false);
      await fetchData();
    } catch (e) {
      console.error("Failed to change target method", e);
      alert(apiErrorMessage(e, "Could not change how targets are set. Please try again."));
    } finally {
      setMethodSaving(false);
    }
  };

  const portfolio = data?.target_method === "portfolio";
  const isCurrentMonth = month === currentMonth();
  const monthLabel = new Date(`${month}-01T00:00:00`).toLocaleDateString("en-US", { month: "long", year: "numeric" });
  const rows = data?.rows ?? [];
  const weekly = data?.weekly_breakdown ?? [];
  const maxWeekly = Math.max(1, ...weekly.map(w => Number(w.collected_amount)));

  return (
    <div className="min-h-screen bg-background py-6 px-4 sm:px-6 lg:px-16 xl:px-28">
      <div className="space-y-5">

        {/* Header */}
        <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
          <div className="space-y-1">
            <h1 className="text-2xl font-bold text-brand-primary flex items-center gap-2.5">
              Targets
            </h1>
            <p className="text-sm text-muted-foreground">
              {portfolio
                ? `Each officer's target is what falls due on their loans, ${monthLabel}`
                : `Set the organisation target, give any officer their own, and track progress, ${monthLabel}`}
            </p>
          </div>
        </div>

        {/* Month picker */}
        <Card className="border border-border shadow-sm">
          <CardContent className="pt-3 pb-3 flex flex-wrap items-center gap-3">
            <div className="flex items-center gap-2">
            <Button variant="outline" size="icon" className="h-8 w-8" onClick={() => setMonth(m => shiftMonth(m, -1))}>
              <ChevronLeft className="h-4 w-4" />
            </Button>
            <span className="text-sm font-semibold text-foreground min-w-[150px] text-center flex items-center justify-center gap-1.5">
              <Calendar className="h-3.5 w-3.5 text-muted-foreground" />{monthLabel}
            </span>
            <Button variant="outline" size="icon" className="h-8 w-8" onClick={() => setMonth(m => shiftMonth(m, 1))}>
              <ChevronRight className="h-4 w-4" />
            </Button>
            {!isCurrentMonth && (
              <Button variant="ghost" size="sm" className="h-8 text-xs ml-1" onClick={() => setMonth(currentMonth())}>
                Today
              </Button>
            )}
            </div>
            <div className="flex">
              {data && (
                <div className="inline-flex rounded-lg border border-border p-0.5 text-xs font-semibold" title="How targets are set">
                  {[["fixed", "Fixed amount"], ["portfolio", "Loan portfolio"]].map(([value, label]) => {
                    const active = (data.target_method || "fixed") === value;
                    return (
                      <button
                        key={value} type="button"
                        disabled={!canSetTargets || active}
                        onClick={() => setSwitchTo(value)}
                        className={cn(
                          "px-3 py-1.5 rounded-md transition-colors",
                          active ? "bg-brand-primary text-white" : "text-muted-foreground hover:text-foreground",
                          !canSetTargets && !active && "opacity-50 cursor-not-allowed",
                        )}
                      >
                        {label}
                      </button>
                    );
                  })}
                </div>
              )}
            </div>
            <ExportButtons
              excel={() => handleExport("excel")}
              pdf={() => handleExport("pdf")}
              busy={exporting}
            />
          </CardContent>
        </Card>

        {loading ? <ReportLoading /> : (
          <>
            {/* Org summary strip */}
            <div className="grid gap-4 grid-cols-2 md:grid-cols-4">
              <Card className="border shadow-sm bg-brand-primary border-brand-primary">
                <CardContent className="pt-4 pb-3.5">
                  <div className="flex items-center justify-between mb-2">
                    <p className="text-xs font-semibold capitalize tracking-wide text-white/60">Org Target</p>
                    {!targetEditing && !portfolio && canSetTargets && (
                      <button onClick={startEditingTarget} className="text-white/60 hover:text-white transition-colors" title="Edit target">
                        <Pencil className="h-3 w-3" />
                      </button>
                    )}
                  </div>
                  {targetEditing ? (
                    <div className="flex items-center gap-1.5">
                      <AmountInput
                        min="0" step="1" autoFocus
                        value={targetInput}
                        onChange={(e) => setTargetInput(e.target.value)}
                        className="h-8 text-sm bg-white/10 border-white/20 text-white placeholder:text-white/40"
                      />
                      <Button size="sm" onClick={handleSaveTarget} disabled={targetSaving}
                        className="h-8 px-2.5 bg-white text-brand-primary hover:bg-white/90 shrink-0">
                        {targetSaving ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : "Save"}
                      </Button>
                    </div>
                  ) : (
                    <p className="text-2xl font-bold tabular-nums text-white">{fmtMoney(data?.org_target_amount, sym)}</p>
                  )}
                  {portfolio && (
                    <p className="text-[11px] text-white/60 mt-1">Due this month on officers' loans</p>
                  )}
                  {!portfolio && Number(data?.personal_total ?? 0) > 0 && (
                    <p className="text-[11px] text-white/60 mt-1">
                      {fmtMoney(data.personal_total, sym)} set per officer · rest {fmtMoney(data.individual_target_amount, sym)} each
                    </p>
                  )}
                </CardContent>
              </Card>

              {[
                { label: "Active Loan Officers", value: data?.active_loan_officer_count ?? 0 },
                { label: "Total Collected", value: fmtMoney(data?.totals?.collected_amount, sym) },
                { label: "Org Collection Rate", value: `${Number(data?.totals?.collection_rate ?? 0).toFixed(0)}%` },
              ].map((s) => (
                <Card key={s.label} className="border shadow-sm border-border">
                  <CardContent className="pt-4 pb-3.5">
                    <p className="text-xs font-semibold capitalize tracking-wide mb-2 text-muted-foreground">{s.label}</p>
                    <p className="text-2xl font-bold tabular-nums text-brand-primary">{s.value}</p>
                  </CardContent>
                </Card>
              ))}
            </div>

            {portfolio && (
              <div className="rounded-xl border border-border bg-muted/40 px-4 py-3 text-sm text-muted-foreground">
                Targets come from the loans each officer is assigned: the instalments falling due this month
                (principal, interest and fees, plus penalties). Balances cleared by a rollover aren't counted again.
              </div>
            )}

            {data?.over_allocated && (
              <div className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">
                Officers' own targets add up to more than the organisation target, so officers without one have a target of 0.
                Raise the organisation target or lower some officers' targets.
              </div>
            )}

            {/* 6-month org-wide trend — stable reference view, always ends at the real current month */}
            {(data?.trend ?? []).length > 0 && (
              <Card className="border-border shadow-sm">
                <CardHeader className="pb-3">
                  <CardTitle className="text-base font-semibold flex items-center gap-2">
                    <TrendingUp className="h-4.5 w-4.5 text-brand-primary" />
                    6-Month Org Trend
                  </CardTitle>
                </CardHeader>
                <CardContent className="pt-2">
                  <div className="grid grid-cols-3 sm:grid-cols-6 gap-3">
                    {data.trend.map((t) => {
                      const rate = Number(t.collection_rate ?? 0);
                      const barColor = rate >= 100 ? "bg-brand-primary" : rate >= 50 ? "bg-amber-500" : rate > 0 ? "bg-red-500" : "bg-border";
                      const label = new Date(`${t.month}-01T00:00:00`).toLocaleDateString("en-US", { month: "short", year: "2-digit" });
                      return (
                        <div key={t.month} className="text-center">
                          <div className="h-24 w-full rounded-lg bg-muted overflow-hidden flex items-end mb-1.5">
                            <div className={cn("w-full rounded-t-md transition-all", barColor)} style={{ height: `${Math.max(Math.min(rate, 100), 4)}%` }} />
                          </div>
                          <p className="text-[10px] font-semibold text-muted-foreground">{label}</p>
                          <p className="text-xs font-bold text-foreground">{rate.toFixed(0)}%</p>
                          <p className="text-[10px] text-muted-foreground tabular-nums">{fmtMoney(t.collected_amount, sym)}</p>
                        </div>
                      );
                    })}
                  </div>
                </CardContent>
              </Card>
            )}

            {/* Weekly trend */}
            <Card className="border-border shadow-sm">
              <CardHeader className="pb-3">
                <CardTitle className="text-base font-semibold flex items-center gap-2">
                  <TrendingUp className="h-4.5 w-4.5 text-brand-primary" />
                  Weekly Collection Trend
                </CardTitle>
              </CardHeader>
              <CardContent className="pt-2">
                {weekly.every(w => Number(w.collected_amount) === 0) ? (
                  <p className="text-sm text-muted-foreground text-center py-4">No collections recorded yet this month.</p>
                ) : (
                  <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
                    {weekly.map((w) => (
                      <div key={w.label} className="rounded-xl border border-border p-3.5">
                        <p className="text-xs font-bold text-muted-foreground capitalize tracking-wide">{w.label}</p>
                        <p className="text-[10px] text-muted-foreground mb-2">
                          {new Date(w.start_date).toLocaleDateString("en-US", { month: "short", day: "numeric" })}
                          {" – "}
                          {new Date(w.end_date).toLocaleDateString("en-US", { month: "short", day: "numeric" })}
                        </p>
                        <div className="h-2 w-full rounded-full bg-muted overflow-hidden mb-1.5">
                          <div className="h-full rounded-full bg-brand-primary/70" style={{ width: `${(Number(w.collected_amount) / maxWeekly) * 100}%` }} />
                        </div>
                        <p className="text-sm font-bold text-foreground tabular-nums">{fmtMoney(w.collected_amount, sym)}</p>
                      </div>
                    ))}
                  </div>
                )}
              </CardContent>
            </Card>

            {/* Per-officer table */}
            <Card className="border-border shadow-sm overflow-hidden">
              <CardHeader className="pb-3">
                <CardTitle className="text-base font-semibold flex items-center gap-2">
                  <Users className="h-4.5 w-4.5 text-brand-primary" />
                  Loan Officers ({rows.length})
                </CardTitle>
              </CardHeader>
              <CardContent className="p-0">
                {rows.length === 0 ? (
                  <EmptyState message="No active loan officers." />
                ) : (
                  <div className="overflow-x-auto">
                    <table className="w-full text-sm">
                      <thead>
                        <tr className={HEAD_ROW}>
                          <th className="px-4 py-3 text-left text-xs font-semibold text-muted-foreground capitalize tracking-wide">Employee ID</th>
                          <th className="px-4 py-3 text-left text-xs font-semibold text-muted-foreground capitalize tracking-wide">Full Name</th>
                          <th className="px-4 py-3 text-right text-xs font-semibold text-muted-foreground capitalize tracking-wide">Target</th>
                          <th className="px-4 py-3 text-right text-xs font-semibold text-muted-foreground capitalize tracking-wide">Collected</th>
                          <th className="px-4 py-3 text-right text-xs font-semibold text-muted-foreground capitalize tracking-wide">Pending</th>
                          <th className="px-4 py-3 text-right text-xs font-semibold text-muted-foreground capitalize tracking-wide">Collection Rate</th>
                          <th className="px-4 py-3 text-right text-xs font-semibold text-muted-foreground capitalize tracking-wide">New Clients</th>
                          {canSetTargets && <th className="px-4 py-3" />}
                        </tr>
                      </thead>
                      <tbody>
                        {rows.map((r, i) => {
                          const rate = Number(r.collection_rate);
                          return (
                            <tr key={r.employee_id ?? i} className="border-b border-border hover:bg-accent">
                              <td className="px-4 py-3 font-mono text-xs text-muted-foreground">{r.employee_id}</td>
                              <td className="px-4 py-3 font-medium text-foreground">{r.full_name}</td>
                              <td className="px-4 py-3 text-right tabular-nums">
                                {fmtMoney(r.target_amount, sym)}
                                <span className={cn("block text-[10px] font-semibold",
                                  r.target_source === "personal" ? "text-brand-primary dark:text-brand-secondary" : "text-muted-foreground")}>
                                  {{ personal: "Own target", portfolio: "From loans" }[r.target_source] ?? "Org split"}
                                </span>
                              </td>
                              <td className="px-4 py-3 text-right tabular-nums font-semibold text-brand-primary">{fmtMoney(r.collected_amount, sym)}</td>
                              <td className="px-4 py-3 text-right tabular-nums text-amber-600">{fmtMoney(r.pending_amount, sym)}</td>
                              <td className="px-4 py-3 text-right">
                                <span className={cn(
                                  "text-xs font-bold px-2 py-0.5 rounded-full",
                                  rate >= 100 ? "bg-brand-primary/15 text-brand-primary" : rate >= 50 ? "bg-amber-100 text-amber-700" : "bg-red-100 text-red-700",
                                )}>
                                  {rate.toFixed(0)}%
                                </span>
                              </td>
                              <td className="px-4 py-3 text-right tabular-nums">
                                {r.new_clients ?? 0}
                                {r.new_clients_target != null && <span className="text-muted-foreground"> / {r.new_clients_target}</span>}
                              </td>
                              {canSetTargets && (
                                <td className="px-4 py-3 text-right">
                                  <Button variant="ghost" size="sm" className="h-7 gap-1 text-xs"
                                          onClick={() => setEditing({ id: r.officer_id, name: r.full_name })}>
                                    <Pencil className="h-3 w-3" /> Set target
                                  </Button>
                                </td>
                              )}
                            </tr>
                          );
                        })}
                        <tr className="bg-brand-primary/5 border-t-2 border-brand-primary/20 font-bold">
                          <td colSpan={2} className="px-4 py-3 text-brand-primary capitalize tracking-wide text-xs">TOTALS</td>
                          <td className="px-4 py-3 text-right tabular-nums">{fmtMoney(data?.totals?.target_amount, sym)}</td>
                          <td className="px-4 py-3 text-right tabular-nums text-brand-primary">{fmtMoney(data?.totals?.collected_amount, sym)}</td>
                          <td className="px-4 py-3 text-right tabular-nums text-amber-600">{fmtMoney(data?.totals?.pending_amount, sym)}</td>
                          <td className="px-4 py-3 text-right tabular-nums">{Number(data?.totals?.collection_rate ?? 0).toFixed(0)}%</td>
                          <td className="px-4 py-3 text-right tabular-nums">{data?.totals?.new_clients ?? 0}</td>
                          {canSetTargets && <td />}
                        </tr>
                      </tbody>
                    </table>
                  </div>
                )}
              </CardContent>
            </Card>
          </>
        )}
      </div>

      <OfficerTargetDialog
        open={Boolean(editing)}
        onOpenChange={(o) => { if (!o) setEditing(null); }}
        officerId={editing?.id}
        officerName={editing?.name}
        month={month}
        portfolio={portfolio}
        onSaved={fetchData}
      />

      <ConfirmDialog
        open={Boolean(switchTo)}
        onOpenChange={(o) => { if (!o) setSwitchTo(null); }}
        title={switchTo === "portfolio" ? "Set targets from loans?" : "Switch to fixed targets?"}
        description={switchTo === "portfolio"
          ? "Each officer's target becomes what falls due this month on the loans assigned to them. The organisation target and officers' own amounts stop applying, but they're kept and come back if you switch back."
          : "Targets go back to the amounts you set: the organisation target shared among officers, and any officer's own target."}
        confirmLabel="Switch"
        loading={methodSaving}
        onConfirm={handleSwitchMethod}
      />
    </div>
  );
}
