import React, { useEffect, useState, useCallback } from "react";
import { useCurrency } from "@/hooks/useCurrency";
import { useNavigate } from "react-router-dom";
import StaffService from "@/services/api/StaffService";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import {
  Table, TableBody, TableCell, TableHead, TableHeader, TableRow,
} from "@/components/ui/table";
import {
  Target, TrendingUp, Wallet, Briefcase, Loader2, Users, Activity,
  ChevronLeft, ChevronRight, Calendar, AlertCircle, AlertTriangle, CalendarRange, Coins,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { DetailTabs, useTabParam } from "@/components/detail/DetailTabs";
import LoanStatusPill from "@/components/loans/LoanStatusPill";

function formatMoney(amount, sym = "USh") {
  if (amount === null || amount === undefined) return "—";
  const n = Number(amount);
  if (Number.isNaN(n)) return "—";
  return `${sym} ${n.toLocaleString("en-US", { minimumFractionDigits: 0, maximumFractionDigits: 0 })}`;
}

function fmtDate(dt, opts) {
  if (!dt) return "—";
  try {
    // Bare YYYY-MM-DD parses as UTC midnight — pin to local so the day doesn't shift.
    const d = /^\d{4}-\d{2}-\d{2}$/.test(dt) ? new Date(`${dt}T00:00:00`) : new Date(dt);
    return d.toLocaleDateString("en-US", opts || { month: "short", day: "numeric" });
  } catch {
    return "—";
  }
}

function shiftMonth(monthStr, delta) {
  const [y, m] = monthStr.split("-").map(Number);
  const d = new Date(y, m - 1 + delta, 1);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
}

function StatTile({ label, value, icon: Icon, tone = "default" }) {
  const toneClass = {
    default: "text-foreground",
    brand: "text-brand-primary dark:text-brand-secondary",
    danger: "text-red-600",
    amber: "text-amber-600",
  }[tone];
  return (
    <div className="rounded-xl border border-border bg-card px-4 py-3.5">
      <div className="flex items-center gap-2 mb-1.5">
        <Icon className="h-3.5 w-3.5 text-brand-primary dark:text-brand-secondary" />
        <p className="text-[11px] font-bold capitalize tracking-wide text-muted-foreground">{label}</p>
      </div>
      <p className={cn("text-xl font-bold tabular-nums", toneClass)}>{value}</p>
    </div>
  );
}

function EmptyState({ icon: Icon, text }) {
  return (
    <div className="flex flex-col items-center justify-center py-10 text-center">
      <Icon className="h-7 w-7 text-brand-primary dark:text-brand-secondary mb-2" />
      <p className="text-sm text-muted-foreground">{text}</p>
    </div>
  );
}

const HEAD = "text-white text-xs px-3 py-2";

export default function MyPerformancePage() {
  const { sym } = useCurrency();
  const fmtMoney = (amount) => formatMoney(amount, sym);
  const navigate = useNavigate();
  const [tab, setTab] = useTabParam("overview");
  const [month, setMonth] = useState(() => {
    const d = new Date();
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
  });
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const load = useCallback(async (m) => {
    setLoading(true);
    setError(null);
    try {
      const result = await StaffService.getMyPerformance({ month: m });
      setData(result);
    } catch (err) {
      setError(
        err.response?.status === 403
          ? "Performance tracking is only available for loan officers."
          : "Failed to load your performance report."
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(month); }, [month, load]);

  const isCurrentMonth = month === `${new Date().getFullYear()}-${String(new Date().getMonth() + 1).padStart(2, "0")}`;

  if (loading && !data) {
    return (
      <div className="flex h-[60vh] flex-col items-center justify-center">
        <Loader2 className="h-8 w-8 animate-spin text-brand-primary mb-3" />
        <span className="text-sm text-muted-foreground">Loading your performance…</span>
      </div>
    );
  }

  if (error) {
    return (
      <div className="p-6 max-w-3xl mx-auto">
        <Card className="border-red-200 shadow-sm">
          <CardContent className="pt-6 flex items-center gap-2 text-red-600">
            <AlertCircle className="h-5 w-5" />
            <span>{error}</span>
          </CardContent>
        </Card>
      </div>
    );
  }

  const rate = Number(data?.collection_rate ?? 0);
  const pct = Math.min(rate, 100);
  const barColor = rate >= 100 ? "bg-brand-primary" : rate >= 50 ? "bg-amber-500" : "bg-red-500";
  const monthLabel = new Date(`${month}-01T00:00:00`).toLocaleDateString("en-US", { month: "long", year: "numeric" });
  const maxDaily = Math.max(1, ...(data?.daily_collections ?? []).map(d => Number(d.amount)));
  const weekly = data?.weekly_breakdown ?? [];
  const maxWeekly = Math.max(1, ...weekly.map(w => Number(w.collected_amount)));
  const stats = data?.stats ?? {};
  const loans = data?.loans ?? [];
  const clients = data?.clients ?? [];
  const clientsCount = data?.clients_count ?? clients.length;

  return (
    <div className="min-h-screen bg-background p-4 sm:p-6">
      <div className="max-w-5xl mx-auto space-y-5">

        {/* Header */}
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <Target className="h-6 w-6 text-brand-primary dark:text-brand-secondary" />
            <div>
              <h1 className="text-2xl font-bold text-foreground tracking-tight">My Performance</h1>
              <p className="text-sm text-muted-foreground mt-0.5">Your target, collections, loans and clients</p>
            </div>
          </div>
          <div className="flex items-center gap-1.5">
            <Button variant="outline" size="icon" className="h-8 w-8" onClick={() => setMonth(m => shiftMonth(m, -1))}>
              <ChevronLeft className="h-4 w-4" />
            </Button>
            <span className="text-sm font-semibold text-foreground min-w-[130px] text-center flex items-center justify-center gap-1.5">
              <Calendar className="h-3.5 w-3.5 text-muted-foreground" />{monthLabel}
            </span>
            <Button variant="outline" size="icon" className="h-8 w-8" disabled={isCurrentMonth} onClick={() => setMonth(m => shiftMonth(m, 1))}>
              <ChevronRight className="h-4 w-4" />
            </Button>
            {loading && <Loader2 className="h-4 w-4 animate-spin text-brand-primary ml-1" />}
          </div>
        </div>

        <DetailTabs
          value={tab}
          onChange={setTab}
          tabs={[
            { key: "overview", label: "Overview", icon: Target },
            { key: "loans", label: "My Loans", icon: Briefcase, count: stats.total_assigned },
            { key: "clients", label: "My Clients", icon: Users, count: clientsCount },
          ]}
        />

        {tab === "overview" && (
          <div className="space-y-5">
            {/* Target progress */}
            <Card className="border-brand-primary/20 shadow-sm overflow-hidden">
              <div className="bg-brand-primary/5 px-5 py-4 flex items-center justify-between">
                <p className="text-sm font-semibold text-foreground">Collection Target — {monthLabel}</p>
                <span className={cn(
                  "text-xs font-bold px-2.5 py-1 rounded-full",
                  rate >= 100 ? "bg-brand-primary/15 text-brand-primary" : rate >= 50 ? "bg-amber-100 text-amber-700" : "bg-red-100 text-red-700",
                )}>
                  Score {rate.toFixed(0)}%
                </span>
              </div>
              <div className="px-5 py-4 space-y-2">
                <div className="h-3 w-full rounded-full bg-muted overflow-hidden">
                  <div className={cn("h-full rounded-full transition-all", barColor)} style={{ width: `${pct}%` }} />
                </div>
                <div className="flex items-center justify-between text-xs text-muted-foreground">
                  <span>{fmtMoney(data?.collected_amount)} collected</span>
                  <span>{fmtMoney(data?.target_amount)} target</span>
                </div>
              </div>
              <p className="px-5 py-2.5 text-[11px] text-muted-foreground bg-muted/40 border-t border-border">
                {data?.target_source === "personal"
                  ? "Your own target, set by your admin."
                  : `Your share of the org target ${fmtMoney(data?.org_target_amount)}, split across officers without their own target.`}
                {data?.new_clients_target != null && ` New clients this month: ${data?.new_clients ?? 0} of ${data.new_clients_target}.`}
              </p>
            </Card>

            {/* This month's collection numbers */}
            <div className="grid gap-3 grid-cols-2 md:grid-cols-4">
              <StatTile label="Target" value={fmtMoney(data?.target_amount)} icon={Target} tone="brand" />
              <StatTile label="Collected" value={fmtMoney(data?.collected_amount)} icon={TrendingUp} />
              <StatTile label="Pending" value={fmtMoney(data?.pending_amount)} icon={Wallet} tone="amber" />
              <StatTile label="Clients" value={clientsCount} icon={Users} />
            </div>

            {/* Portfolio (all-time, same as the admin's Performance tab) */}
            <div className="grid gap-3 grid-cols-2 md:grid-cols-4">
              <StatTile label="Total Assigned" value={stats.total_assigned ?? 0} icon={Briefcase} />
              <StatTile label="Active" value={stats.active ?? 0} icon={Activity} />
              <StatTile label="Overdue" value={stats.overdue ?? 0} icon={AlertTriangle} tone={stats.overdue ? "danger" : "default"} />
              <StatTile label="Outstanding" value={fmtMoney(stats.total_outstanding)} icon={Coins} />
            </div>

            {/* 6-month trend — stable reference view, always ends at the real current month */}
            {data?.trend?.length > 0 && (
              <Card className="border-border shadow-sm">
                <CardHeader className="pb-3">
                  <CardTitle className="text-base font-semibold flex items-center gap-2">
                    <TrendingUp className="h-4.5 w-4.5 text-brand-primary dark:text-brand-secondary" />
                    6-Month Trend
                  </CardTitle>
                </CardHeader>
                <CardContent className="pt-2">
                  <div className="grid grid-cols-3 sm:grid-cols-6 gap-2.5">
                    {data.trend.map((t) => {
                      const r = Number(t.collection_rate ?? 0);
                      const c = r >= 100 ? "bg-brand-primary" : r >= 50 ? "bg-amber-500" : r > 0 ? "bg-red-500" : "bg-border";
                      const label = new Date(`${t.month}-01T00:00:00`).toLocaleDateString("en-US", { month: "short" });
                      return (
                        <div key={t.month} className="text-center">
                          <div className="h-20 w-full rounded-lg bg-muted overflow-hidden flex items-end mb-1.5">
                            <div className={cn("w-full rounded-t-md transition-all", c)} style={{ height: `${Math.max(Math.min(r, 100), 4)}%` }} />
                          </div>
                          <p className="text-[10px] font-semibold text-muted-foreground capitalize">{label}</p>
                          <p className="text-xs font-bold text-foreground">{r.toFixed(0)}%</p>
                          {t.collected_amount != null && (
                            <p className="text-[10px] text-muted-foreground tabular-nums">{fmtMoney(t.collected_amount)}</p>
                          )}
                        </div>
                      );
                    })}
                  </div>
                </CardContent>
              </Card>
            )}

            {/* Weekly collection trend for the selected month */}
            <Card className="border-border shadow-sm">
              <CardHeader className="pb-3">
                <CardTitle className="text-base font-semibold flex items-center gap-2">
                  <CalendarRange className="h-4.5 w-4.5 text-brand-primary dark:text-brand-secondary" />
                  Weekly Collection Trend
                </CardTitle>
              </CardHeader>
              <CardContent className="pt-2">
                <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
                  {weekly.map((w) => (
                    <div key={w.label} className="rounded-xl border border-border px-3 py-3">
                      <p className="text-[11px] font-bold capitalize text-muted-foreground">{w.label}</p>
                      <p className="text-[11px] text-muted-foreground mb-2">{fmtDate(w.start_date)} – {fmtDate(w.end_date)}</p>
                      <div className="h-1.5 w-full rounded-full bg-muted overflow-hidden mb-2">
                        <div className="h-full rounded-full bg-brand-primary/70" style={{ width: `${(Number(w.collected_amount) / maxWeekly) * 100}%` }} />
                      </div>
                      <p className="text-sm font-bold tabular-nums">{fmtMoney(w.collected_amount)}</p>
                    </div>
                  ))}
                </div>
              </CardContent>
            </Card>

            {/* Daily report */}
            <Card className="border-border shadow-sm">
              <CardHeader className="pb-3">
                <CardTitle className="text-base font-semibold flex items-center gap-2">
                  <Calendar className="h-4.5 w-4.5 text-brand-primary dark:text-brand-secondary" />
                  Daily Collections Report
                </CardTitle>
              </CardHeader>
              <CardContent className="pt-2">
                {!data?.daily_collections?.length ? (
                  <EmptyState icon={Calendar} text="No repayments collected in this month." />
                ) : (
                  <div className="space-y-2">
                    {data.daily_collections.map((row) => (
                      <div key={row.date} className="flex items-center gap-3">
                        <span className="text-xs text-muted-foreground w-16 shrink-0">{fmtDate(row.date)}</span>
                        <div className="flex-1 h-5 rounded-md bg-muted overflow-hidden">
                          <div
                            className="h-full rounded-md bg-brand-primary/70"
                            style={{ width: `${(Number(row.amount) / maxDaily) * 100}%` }}
                          />
                        </div>
                        <span className="text-xs font-semibold text-foreground w-24 text-right shrink-0 tabular-nums">{fmtMoney(row.amount)}</span>
                      </div>
                    ))}
                  </div>
                )}
              </CardContent>
            </Card>
          </div>
        )}

        {tab === "loans" && (
          <Card className="overflow-hidden border-border shadow-sm">
            {!loans.length ? (
              <EmptyState icon={Briefcase} text="No loans assigned to you yet." />
            ) : (
              <>
                <div className="overflow-x-auto">
                  <Table>
                    <TableHeader>
                      <TableRow className="bg-brand-primary hover:bg-brand-primary">
                        <TableHead className={HEAD}>Ref</TableHead>
                        <TableHead className={HEAD}>Client</TableHead>
                        <TableHead className={HEAD}>Status</TableHead>
                        <TableHead className={cn(HEAD, "text-right")}>Principal</TableHead>
                        <TableHead className={cn(HEAD, "text-right")}>Outstanding</TableHead>
                        <TableHead className={HEAD}>Applied</TableHead>
                        <TableHead className={HEAD}>Due</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {loans.map((loan) => (
                        <TableRow key={loan.id} className="hover:bg-accent cursor-pointer" onClick={() => navigate(`/loan-applications/${loan.id}`)}>
                          <TableCell className="px-3 py-2 font-mono text-xs text-brand-primary dark:text-brand-secondary">{loan.application_ref || loan.id}</TableCell>
                          <TableCell className="px-3 py-2 text-sm">{loan.applicant_name || "—"}</TableCell>
                          <TableCell className="px-3 py-2">
                            <LoanStatusPill status={loan.is_overdue ? "Overdue" : loan.loan_status} />
                          </TableCell>
                          <TableCell className="px-3 py-2 text-right text-sm tabular-nums">{fmtMoney(loan.principal_amount)}</TableCell>
                          <TableCell className="px-3 py-2 text-right text-sm tabular-nums">{fmtMoney(loan.outstanding_balance)}</TableCell>
                          <TableCell className="px-3 py-2 text-xs text-muted-foreground">{fmtDate(loan.application_date, { month: "short", day: "numeric", year: "numeric" })}</TableCell>
                          <TableCell className="px-3 py-2 text-xs text-muted-foreground">{fmtDate(loan.due_date, { month: "short", day: "numeric", year: "numeric" })}</TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </div>
                {(stats.total_assigned ?? 0) > loans.length && (
                  <p className="border-t border-border px-4 py-2.5 text-xs text-muted-foreground">
                    Showing the latest {loans.length} of {stats.total_assigned} loans.
                  </p>
                )}
              </>
            )}
          </Card>
        )}

        {tab === "clients" && (
          <Card className="overflow-hidden border-border shadow-sm">
            {!clients.length ? (
              <EmptyState icon={Users} text="No clients assigned to you yet." />
            ) : (
              <>
                <div className="overflow-x-auto">
                  <Table>
                    <TableHeader>
                      <TableRow className="bg-brand-primary hover:bg-brand-primary">
                        <TableHead className={HEAD}>Client</TableHead>
                        <TableHead className={HEAD}>Phone</TableHead>
                        <TableHead className={HEAD}>Branch</TableHead>
                        <TableHead className={HEAD}>Status</TableHead>
                        <TableHead className={HEAD}>Joined</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {clients.map((m) => (
                        <TableRow key={m.id} className="cursor-pointer hover:bg-accent" onClick={() => navigate(`/members/${m.id}/detail`)}>
                          <TableCell className="px-3 py-2">
                            <p className="font-medium text-brand-primary dark:text-brand-secondary">{m.full_name || "—"}</p>
                            {m.membership_number && <p className="font-mono text-[11px] text-muted-foreground">{m.membership_number}</p>}
                          </TableCell>
                          <TableCell className="px-3 py-2 text-sm">{m.phone_number || "—"}</TableCell>
                          <TableCell className="px-3 py-2 text-sm">{m.branch_name || "—"}</TableCell>
                          <TableCell className="px-3 py-2">
                            <span className={cn("text-xs font-medium", m.is_activated ? "text-brand-primary dark:text-brand-secondary" : "text-muted-foreground")}>
                              {m.is_activated ? "Active" : "Not activated"}
                            </span>
                          </TableCell>
                          <TableCell className="px-3 py-2 text-xs text-muted-foreground">{fmtDate(m.created_at, { month: "short", day: "numeric", year: "numeric" })}</TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </div>
                {clientsCount > clients.length && (
                  <p className="border-t border-border px-4 py-2.5 text-xs text-muted-foreground">
                    Showing the latest {clients.length} of {clientsCount} clients.
                  </p>
                )}
              </>
            )}
          </Card>
        )}
      </div>
    </div>
  );
}
