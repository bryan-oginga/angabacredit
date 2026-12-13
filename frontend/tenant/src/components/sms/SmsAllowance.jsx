/**
 * SMS allowance on LendPoint's own SMS account (backend:
 * clients/services/platform_sms.py). Organisations with their own SMS
 * gateway get { on_platform: false } and see nothing here.
 */
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { AlertTriangle, X } from "lucide-react";
import apiClient from "@/services/api/apiClient";
import { useAuth } from "@/hooks/auth/useAuth";
import { cn } from "@/lib/utils";

export const fetchSmsAllowance = async () => (await apiClient.get("notifications/sms-allowance/")).data;

const WARN_AT = 0.8;

/** Inline card: used / limit with a bar, and what to do about it. */
export function SmsAllowanceCard({ allowance, needed = 0 }) {
  if (!allowance?.on_platform) return null;
  const { used, limit, remaining, trial, billed, rate } = allowance;
  if (limit == null) {   // no cap: they pay per SMS under their own sender ID
    return (
      <div className="rounded-lg border border-border px-3 py-2.5 text-xs space-y-2 text-muted-foreground">
        <div className="flex items-baseline justify-between gap-2">
          <span className="font-semibold">LendPoint SMS this month</span>
          <span className="tabular-nums">{used.toLocaleString()} sent</span>
        </div>
        {billed && <p>SMS are KES {rate} each, added to your LendPoint invoice.</p>}
      </div>
    );
  }
  const pct = limit ? Math.min(100, Math.round((used / limit) * 100)) : 100;
  const out = remaining <= 0;
  const short = needed > remaining;
  const tone = out || short ? "red" : pct >= WARN_AT * 100 ? "amber" : "muted";
  return (
    <div className={cn("rounded-lg border px-3 py-2.5 text-xs space-y-2",
      tone === "red" && "border-red-200 bg-red-50 text-red-900 dark:bg-red-500/10 dark:text-red-200 dark:border-red-500/30",
      tone === "amber" && "border-amber-300 bg-amber-50 text-amber-900 dark:bg-amber-500/10 dark:text-amber-200 dark:border-amber-500/30",
      tone === "muted" && "border-border text-muted-foreground")}>
      <div className="flex items-baseline justify-between gap-2">
        <span className="font-semibold">{trial ? "Free trial SMS" : "LendPoint SMS this month"}</span>
        <span className="tabular-nums">{used.toLocaleString()} / {limit.toLocaleString()} used</span>
      </div>
      <div className="h-1.5 overflow-hidden rounded-full bg-black/10 dark:bg-white/10">
        <div className={cn("h-full", tone === "red" ? "bg-red-500" : tone === "amber" ? "bg-amber-500" : "bg-brand-primary")}
             style={{ width: `${pct}%` }} />
      </div>
      <p>
        {out ? "Used up — client SMS are paused. "
          : short ? `This send needs ${needed.toLocaleString()} SMS but only ${remaining.toLocaleString()} are left. `
          : `${remaining.toLocaleString()} left. `}
        {billed && `SMS are KES ${rate} each, added to your LendPoint invoice. `}
        {billed && (out || short) && "Contact LendPoint to raise your limit. "}
        <Link to="/integrations" className="font-semibold underline">Add your own SMS account</Link> to send under your own name with no limit.
      </p>
    </div>
  );
}

/** Top-of-portal banner for admins once 80% of the allowance is used. */
export function SmsAllowanceBanner() {
  const { user } = useAuth();
  const [allowance, setAllowance] = useState(null);
  const [hidden, setHidden] = useState(() => {
    try { return sessionStorage.getItem("smsAllowanceBannerHidden") === "1"; } catch { return false; }
  });
  const isAdmin = user?.role === "business_admin";

  useEffect(() => {
    if (!isAdmin || hidden) return;
    fetchSmsAllowance().then(setAllowance).catch(() => {});
  }, [isAdmin, hidden]);

  if (!isAdmin || hidden || !allowance?.on_platform) return null;
  const { used, limit, remaining, trial } = allowance;
  if (!limit || used < limit * WARN_AT) return null;
  const out = remaining <= 0;

  const dismiss = () => {
    setHidden(true);
    try { sessionStorage.setItem("smsAllowanceBannerHidden", "1"); } catch { /* ignore */ }
  };

  return (
    <div className={cn("flex items-start gap-2 border-b px-4 py-2 text-sm",
      out ? "border-red-200 bg-red-50 text-red-900 dark:bg-red-500/10 dark:text-red-200 dark:border-red-500/30"
          : "border-amber-300 bg-amber-50 text-amber-900 dark:bg-amber-500/10 dark:text-amber-200 dark:border-amber-500/30")}>
      <AlertTriangle className="h-4 w-4 mt-0.5 shrink-0" />
      <p className="flex-1">
        {out
          ? `You've used all ${limit.toLocaleString()} ${trial ? "free trial" : "monthly"} SMS on LendPoint's SMS account — reminders, receipts and other client SMS are paused. Sign-in codes still work. `
          : `You've used ${used.toLocaleString()} of ${limit.toLocaleString()} ${trial ? "free trial" : "monthly"} SMS on LendPoint's SMS account. `}
        <Link to="/integrations" className="font-semibold underline">Add your own SMS account and sender ID</Link> to keep sending with no limit.
      </p>
      <button type="button" onClick={dismiss} aria-label="Dismiss" className="shrink-0 opacity-70 hover:opacity-100">
        <X className="h-4 w-4" />
      </button>
    </div>
  );
}
