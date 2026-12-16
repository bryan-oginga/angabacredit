import React, { useState, useEffect, useCallback } from "react";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Skeleton } from "@/components/ui/skeleton";
import { REPORTS, loadReportSettings } from "./ReportSchedules";
import { DetailTabs } from "@/components/detail/DetailTabs";
import AutomationsModal from "@/pages/staff/automations/AutomationsModal";
import AutomationsService from "@/services/api/AutomationsService";
import OrganizationSettingsService from "@/services/api/SettingsService";
import {
  Bell, SlidersHorizontal, CheckCircle2, AlertCircle, X,
  RefreshCw, MailWarning, Landmark, FileBarChart, CalendarClock, CalendarRange, CalendarDays,
} from "lucide-react";
import { cn } from "@/lib/utils";

// ─── Groups ───────────────────────────────────────────────────────────────────
const GROUPS = {
  notifications: { icon: Bell,     label: "Client reminders", desc: "Messages to clients about payments" },
  financial:     { icon: Landmark, label: "Loan upkeep",      desc: "Interest and penalties, overnight" },
  reports:       { icon: FileBarChart, label: "Report emails", desc: "Your numbers, emailed to you" },
};

// Friendlier names and one-line descriptions for the scheduled tasks we know.
const ABOUT = {
  loan_reminder:         { name: "Payment reminders", desc: "Before, on and after each due date" },
  loan_recalculation:    { name: "Interest update",   desc: "Daily interest on running loans" },
  penalty_recalculation: { name: "Late penalties",    desc: "Penalties on overdue installments" },
};

const scheduleIcon = (text) =>
  /^Daily/.test(text) ? CalendarClock : /^Month|1st/.test(text) ? CalendarDays : CalendarRange;

const formatSchedule = (job) => {
  const time = job.time_of_day ? job.time_of_day.slice(0, 5) : "—";
  if (job.frequency === "monthly" || job.day_of_month) return `Monthly, day ${job.day_of_month ?? 1} · ${time}`;
  if (job.frequency === "weekly" || job.day_of_week)
    return `${job.day_of_week ? job.day_of_week[0].toUpperCase() + job.day_of_week.slice(1, 3) : "Weekly"} · ${time}`;
  return `Daily · ${time}`;
};

// ─── Toast ────────────────────────────────────────────────────────────────────
const Toast = ({ toast, onDismiss }) => {
  if (!toast) return null;
  return (
    <div className="fixed top-4 right-4 z-[100]">
      <Alert className={cn(
        "flex items-center gap-3 shadow-lg border max-w-sm bg-card rounded-xl pr-3",
        toast.type === "success" ? "border-l-4 border-l-brand-primary border-border" : "border-l-4 border-l-red-500 border-border"
      )}>
        {toast.type === "success"
          ? <CheckCircle2 className="h-4 w-4 text-brand-primary shrink-0" />
          : <AlertCircle className="h-4 w-4 text-red-500 shrink-0" />}
        <AlertDescription className="text-sm text-foreground flex-1 font-medium">{toast.message}</AlertDescription>
        <button onClick={onDismiss} className="text-muted-foreground/60 hover:text-muted-foreground ml-1"><X className="h-3.5 w-3.5" /></button>
      </Alert>
    </div>
  );
};

// ─── One automation ───────────────────────────────────────────────────────────
const OnPill = ({ on }) => (
  <span className={cn(
    "inline-flex items-center gap-1.5 text-xs font-semibold shrink-0",
    on ? "text-brand-primary dark:text-brand-secondary" : "text-muted-foreground"
  )}>
    <span className="relative flex h-2 w-2">
      {on && <span className="absolute inline-flex h-full w-full rounded-full bg-brand-secondary opacity-60 animate-ping" />}
      <span className={cn("relative inline-flex h-2 w-2 rounded-full", on ? "bg-brand-secondary" : "bg-muted-foreground/40")} />
    </span>
    {on ? "Running" : "Off"}
  </span>
);

const AutomationItem = ({ name, desc, when, on }) => {
  const Icon = scheduleIcon(when || "");
  return (
    <div className="flex items-start gap-3 px-4 py-3.5">
      <Icon className="h-3.5 w-3.5 mt-0.5 shrink-0 text-muted-foreground" />
      <div className="min-w-0 flex-1">
        <div className="flex items-center justify-between gap-2">
          <p className="text-[10px] font-semibold capitalize tracking-wide text-muted-foreground truncate">{name}</p>
          <OnPill on={on} />
        </div>
        <p className={cn("text-sm font-semibold mt-0.5", on ? "text-foreground" : "text-muted-foreground")}>{when || "—"}</p>
        {desc && <p className="text-xs text-muted-foreground truncate">{desc}</p>}
      </div>
    </div>
  );
};

const ItemSkeleton = () => (
  <div className="flex gap-3 px-4 py-3.5">
    <Skeleton className="h-3.5 w-3.5 rounded" />
    <div className="flex-1 space-y-1.5">
      <Skeleton className="h-2.5 w-28 rounded" />
      <Skeleton className="h-3.5 w-24 rounded" />
      <Skeleton className="h-2.5 w-40 rounded" />
    </div>
  </div>
);

// ─── Tab panel ────────────────────────────────────────────────────────────────
const GroupPanel = ({ groupKey, items, loading, footer, children }) => {
  const g = GROUPS[groupKey];
  const on = items.filter((x) => x.on).length;
  return (
    <div className="space-y-4">
      {children}
      <Card className="border-border shadow-sm rounded-2xl overflow-hidden">
        <div className="flex items-center justify-between gap-2 px-4 py-3 border-b border-border bg-muted/70">
          <div className="flex items-center gap-2 min-w-0">
            <g.icon className="h-3.5 w-3.5 shrink-0 text-brand-primary" />
            <p className="text-xs font-bold text-muted-foreground capitalize tracking-wide truncate">{g.label}</p>
            <span className="hidden sm:inline text-xs text-muted-foreground truncate">· {g.desc}</span>
          </div>
          {!loading && <span className="text-xs font-semibold tabular-nums text-muted-foreground shrink-0">{on} of {items.length} on</span>}
        </div>
        <CardContent className="p-0 grid sm:grid-cols-2 lg:grid-cols-3 [&>*]:border-b [&>*]:border-border">
          {loading
            ? Array.from({ length: 3 }).map((_, k) => <ItemSkeleton key={k} />)
            : items.length
              ? items.map((x) => <AutomationItem key={x.key} {...x} />)
              : <p className="px-4 py-6 text-sm text-muted-foreground">Nothing scheduled here yet.</p>}
        </CardContent>
        {footer && <div className="px-4 py-3">{footer}</div>}
      </Card>
    </div>
  );
};

// ═══════════════════════════════════════════════════════════════════════════════
// PAGE
// ═══════════════════════════════════════════════════════════════════════════════
const AutomationsPage = () => {
  const [jobs,       setJobs]       = useState([]);
  const [loading,    setLoading]    = useState(true);
  const [error,      setError]      = useState(null);
  const [modal,      setModal]      = useState(false);
  const [toast,      setToast]      = useState(null);
  const [notifPrefs, setNotifPrefs] = useState(null);
  const [reportCfg,  setReportCfg]  = useState(null);
  const [tab,        setTab]        = useState("notifications");

  const showToast = (type, message) => {
    setToast({ type, message });
    setTimeout(() => setToast(null), type === "error" ? 10000 : 5000);
  };

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await AutomationsService.getSchedules();
      setJobs(Array.isArray(data) ? data : []);
    } catch (err) {
      const msg = err?.response?.data?.detail || err?.response?.data?.message || err?.message || "Couldn't load your automations";
      setError(msg);
      showToast("error", msg);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { loadData(); }, [loadData]);
  useEffect(() => { loadReportSettings().then(setReportCfg).catch(() => setReportCfg(null)); }, [modal]);

  // Org-level channel switches — reminders are silently suppressed when these are off.
  useEffect(() => {
    OrganizationSettingsService.getSettings()
      .then((data) => setNotifPrefs(data?.notifications || null))
      .catch(() => {});
  }, []);

  const emailOff = notifPrefs && !notifPrefs.email_enabled;
  const smsOff   = notifPrefs && !notifPrefs.sms_enabled;

  const toItem = (j) => ({
    key: j.job_key, on: !!j.enabled, when: formatSchedule(j),
    name: ABOUT[j.job_key]?.name || j.label, desc: ABOUT[j.job_key]?.desc || j.description || "",
  });
  const reminders = jobs.filter((j) => j.category === "notifications").map(toItem);
  const upkeep    = jobs.filter((j) => j.category === "financial").map(toItem);
  const hour      = reportCfg ? `${String(reportCfg.send_hour).padStart(2, "0")}:00` : "";
  const reports   = REPORTS.map((r) => ({
    key: r.key, name: r.label, desc: r.desc, on: !!reportCfg?.[r.key],
    when: reportCfg ? `${r.period === "daily" ? "Daily" : r.period === "weekly" ? "Mondays" : "1st of the month"} · ${hour}` : "",
  }));
  const all = [...reminders, ...upkeep, ...(reportCfg ? reports : [])];
  const running = all.filter((i) => i.on).length;

  return (
    <div className="min-h-screen bg-background p-6">
      <Toast toast={toast} onDismiss={() => setToast(null)} />

      <div className="max-w-7xl mx-auto space-y-6">

        {/* Header */}
        <div className="flex flex-col sm:flex-row sm:items-start sm:justify-between gap-4">
          <div className="space-y-1">
            <h1 className="text-3xl font-bold text-brand-primary">Automations</h1>
            <p className="text-sm text-muted-foreground">
              {loading ? "Loading…" : error ? "Couldn't load your automations"
                : `${running} of ${all.length} automations running. They run by themselves at the times below.`}
            </p>
          </div>
          <div className="flex items-center gap-2 shrink-0">
            {error && (
              <Button variant="outline" onClick={loadData} className="h-9 px-3 text-sm gap-2 rounded-lg border-border">
                <RefreshCw className="h-3.5 w-3.5" /> Retry
              </Button>
            )}
            <Button onClick={() => setModal(true)} className="bg-brand-primary text-white hover:bg-brand-accent font-semibold h-9 px-4 gap-2 text-sm">
              <SlidersHorizontal className="h-4 w-4" /> Manage Schedules
            </Button>
          </div>
        </div>

        {error && !loading && (
          <Alert className="border-red-200 bg-red-50 rounded-xl">
            <AlertCircle className="h-4 w-4 text-red-500" />
            <AlertDescription className="text-red-700 text-sm">
              <span className="font-semibold">Couldn't load your automations: </span>{error}
              <button onClick={loadData} className="ml-2 underline text-red-600 hover:text-red-800 text-xs font-medium">Try again</button>
            </AlertDescription>
          </Alert>
        )}

        {!error && (
          <>
            <div className="space-y-5">
                <DetailTabs
                  value={tab}
                  onChange={setTab}
                  tabs={[
                    { key: "notifications", label: GROUPS.notifications.label, icon: GROUPS.notifications.icon,
                      count: loading ? null : reminders.length },
                    { key: "financial", label: GROUPS.financial.label, icon: GROUPS.financial.icon,
                      count: loading ? null : upkeep.length },
                    { key: "reports", label: GROUPS.reports.label, icon: GROUPS.reports.icon,
                      count: reportCfg ? reports.length : null },
                  ]}
                />
                <div>
                  {tab === "notifications" && (
                    <GroupPanel groupKey="notifications" items={reminders} loading={loading}>
                      {(emailOff || smsOff) && (
                        <Alert className="bg-amber-50 border-amber-200 rounded-xl">
                          <MailWarning className="h-4 w-4 text-amber-500 shrink-0" />
                          <AlertDescription className="text-xs font-medium text-amber-700 ml-2">
                            {emailOff && smsOff ? "Email and SMS are off" : emailOff ? "Email is off" : "SMS is off"} in
                            Settings, so these run but those messages aren't delivered.{" "}
                            <a href="/settings" className="underline underline-offset-2 font-semibold">Turn them on</a>
                          </AlertDescription>
                        </Alert>
                      )}
                    </GroupPanel>
                  )}
                  {tab === "financial" && <GroupPanel groupKey="financial" items={upkeep} loading={loading} />}
                  {tab === "reports" && (
                    <GroupPanel groupKey="reports" items={reportCfg ? reports : []} loading={loading || !reportCfg}
                      footer={reportCfg && (reportCfg.recipients || []).length > 0 ? (
                        <p className="text-xs text-muted-foreground">Emailed to {reportCfg.recipients.join(", ")}</p>
                      ) : reportCfg ? (
                        <p className="text-xs text-muted-foreground">No recipients yet. Add them in Manage Schedules → Report emails.</p>
                      ) : null}
                    />
                  )}
                </div>
            </div>
          </>
        )}
      </div>

      {modal && (
        <AutomationsModal
          open={modal}
          onClose={() => setModal(false)}
          refresh={loadData}
          onSuccess={(msg) => showToast("success", msg)}
          onError={(msg) => showToast("error", msg)}
        />
      )}
    </div>
  );
};

export default AutomationsPage;
