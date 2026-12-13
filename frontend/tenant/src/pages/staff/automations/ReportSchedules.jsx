import { useState } from "react";
import apiClient from "@/services/api/apiClient";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import { FileBarChart, Loader2, Send } from "lucide-react";

/* Report emails: daily, weekly and monthly, to the same recipients at the same hour.
   Used as the "Reports" step of Manage Schedules and as a card on the Automations page. */

export const REPORTS = [
  { key: "enabled", period: "daily", label: "Daily report", desc: "Yesterday's numbers, every morning", last: "last_sent_on" },
  { key: "weekly_enabled", period: "weekly", label: "Weekly report", desc: "Last Monday–Sunday, every Monday", last: "last_weekly_sent_on" },
  { key: "monthly_enabled", period: "monthly", label: "Monthly report", desc: "Last month, on the 1st", last: "last_monthly_sent_on" },
];
const HOURS = Array.from({ length: 24 }, (_, h) => [h, `${String(h).padStart(2, "0")}:00`]);

export const loadReportSettings = () => apiClient.get("settings/daily-summary/").then((r) => r.data);
export const saveReportSettings = (form) => apiClient.patch("settings/daily-summary/", form).then((r) => r.data);

export const toForm = (cfg) => ({
  enabled: !!cfg.enabled, weekly_enabled: !!cfg.weekly_enabled, monthly_enabled: !!cfg.monthly_enabled,
  recipients: (cfg.recipients || []).join("\n"), send_hour: cfg.send_hour ?? 7,
});

/* Editable form (Manage Schedules step). `form`/`setForm` live in the modal. */
export function ReportScheduleFields({ form, setForm, saved }) {
  const [busy, setBusy] = useState(null);
  const [msg, setMsg] = useState(null);
  const sendNow = async (period) => {
    setBusy(period); setMsg(null);
    try {
      const r = await apiClient.post("settings/daily-summary/send/", { period });
      setMsg({ text: r.data.detail });
    } catch (e) {
      setMsg({ error: true, text: e?.response?.data?.detail || "Couldn't send." });
    } finally { setBusy(null); }
  };
  const canSendNow = (saved?.recipients || []).length > 0;

  return (
    <div className="space-y-3">
      <div className="grid gap-2.5">
        {REPORTS.map((r) => (
          <div key={r.key} className="flex items-center justify-between gap-3 rounded-xl border border-border px-3 py-2.5">
            <div className="min-w-0">
              <p className="text-sm font-semibold text-foreground">{r.label}</p>
              <p className="text-[11px] text-muted-foreground">{r.desc}{saved?.[r.last] ? ` · last sent ${saved[r.last]}` : ""}</p>
            </div>
            <div className="flex items-center gap-2 shrink-0">
              <Button type="button" variant="ghost" size="sm" className="h-7 px-2 text-[11px] text-muted-foreground"
                disabled={!canSendNow || busy !== null} onClick={() => sendNow(r.period)} title="Send the last one now">
                {busy === r.period ? <Loader2 className="h-3 w-3 animate-spin" /> : <Send className="h-3 w-3" />}
                <span className="ml-1">Send now</span>
              </Button>
              <Switch checked={form[r.key]} onCheckedChange={(v) => setForm((f) => ({ ...f, [r.key]: v }))} />
            </div>
          </div>
        ))}
      </div>
      <div className="grid gap-3 sm:grid-cols-3">
        <label className="text-xs font-medium sm:col-span-2">Send to (one email per line)
          <Textarea className="mt-1 font-mono text-sm" rows={3} value={form.recipients}
            onChange={(e) => setForm((f) => ({ ...f, recipients: e.target.value }))} placeholder="owner@example.com" />
        </label>
        <label className="text-xs font-medium">Send at
          <select className="mt-1 w-full rounded-md border border-input bg-background px-2 py-2 text-sm"
            value={form.send_hour} onChange={(e) => setForm((f) => ({ ...f, send_hour: Number(e.target.value) }))}>
            {HOURS.map(([h, l]) => <option key={h} value={h}>{l}</option>)}
          </select>
        </label>
      </div>
      <p className="text-[11px] text-muted-foreground">
        Each email has the period's collections, disbursements, new clients, portfolio and arrears, with an Excel file attached.
        "Send now" uses the saved recipients.
      </p>
      {msg && <p className={msg.error ? "text-xs text-destructive" : "text-xs text-brand-primary dark:text-brand-secondary"}>{msg.text}</p>}
    </div>
  );
}

/* Read-only summary for the Automations page. */
export function ReportScheduleSummary({ cfg, loading }) {
  return (
    <div className="space-y-2">
      {REPORTS.map((r) => {
        const on = !!cfg?.[r.key];
        return (
          <div key={r.key} className="flex items-center justify-between gap-3 py-2 border-b border-border last:border-0">
            <div className="flex items-center gap-2 min-w-0">
              <FileBarChart className="h-4 w-4 shrink-0 text-brand-primary dark:text-brand-secondary" />
              <div className="min-w-0">
                <p className="text-sm font-medium text-foreground">{r.label}</p>
                <p className="text-[11px] text-muted-foreground truncate">{r.desc}</p>
              </div>
            </div>
            <span className={on ? "text-[11px] font-semibold text-brand-primary dark:text-brand-secondary" : "text-[11px] text-muted-foreground"}>
              {loading ? "…" : on ? "On" : "Off"}
            </span>
          </div>
        );
      })}
      {cfg && (cfg.recipients || []).length > 0 && (
        <p className="text-[11px] text-muted-foreground pt-1">To {cfg.recipients.join(", ")} at {String(cfg.send_hour).padStart(2, "0")}:00</p>
      )}
    </div>
  );
}
