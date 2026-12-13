// Shared pieces for the payroll pages.
import React from "react";
import { AlertCircle, Check, Loader2 } from "lucide-react";
import { cn } from "@/lib/utils";
import { useCurrency } from "@/hooks/useCurrency";
import { useLocalization } from "@/contexts/localization/LocalizationContext";

export { monthLabel, shiftMonth, thisMonth, fmtDate } from "@/components/commissions/CommissionParts";

export const RUN_STATUS_STYLES = {
  draft:     "bg-amber-100 text-amber-700 border-amber-200",
  approved:  "bg-blue-100 text-blue-700 border-blue-200",
  paid:      "bg-brand-primary/10 text-brand-primary border-brand-primary/20",
  cancelled: "bg-muted text-muted-foreground border-border line-through",
  active:    "bg-brand-primary/10 text-brand-primary border-brand-primary/20",
  exited:    "bg-muted text-muted-foreground border-border",
};

export function Pill({ status, label }) {
  return (
    <span className={cn("inline-flex whitespace-nowrap rounded-full border px-2 py-0.5 text-[11px] font-semibold", RUN_STATUS_STYLES[status])}>
      {label || status}
    </span>
  );
}

/* Kenya gets PAYE / NSSF / SHIF / housing levy, P9s and KRA returns; everywhere else
   the organisation's own statutory deductions (Payroll → Settings). */
export function useKenyaPayroll() {
  const { countryCode, countryName } = useLocalization() || {};
  return { kenya: (countryCode || "KE") === "KE", countryName: countryName || "your country" };
}

export function useMoney() {
  const { fmt } = useCurrency();
  return (v) => fmt(v, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

export const errText = (err, fallback = "That didn't work.") => {
  const d = err?.response?.data;
  if (!d) return fallback;
  if (typeof d === "string") return fallback;
  if (d.detail) return d.detail;
  const first = Object.entries(d)[0];
  if (!first) return fallback;
  const [field, msg] = first;
  const text = Array.isArray(msg) ? msg[0] : String(msg);
  return field === "non_field_errors" ? text : `${field.replace(/_/g, " ")}: ${text}`;
};

export function PageHeader({ icon: Icon, title, subtitle, children }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-3">
      <div className="flex items-center gap-2.5">
        {Icon && <Icon className="h-6 w-6 text-brand-primary dark:text-brand-secondary" />}
        <div>
          <h1 className="text-xl font-bold tracking-tight text-foreground">{title}</h1>
          {subtitle && <p className="text-xs text-muted-foreground">{subtitle}</p>}
        </div>
      </div>
      {children && <div className="flex flex-wrap items-center gap-2">{children}</div>}
    </div>
  );
}

export const Loading = () => (
  <div className="flex h-[40vh] items-center justify-center"><Loader2 className="h-7 w-7 animate-spin text-brand-primary" /></div>
);

export const ErrorLine = ({ children }) => children ? (
  <p className="flex items-center gap-1.5 text-xs text-red-600"><AlertCircle className="h-3.5 w-3.5 shrink-0" />{children}</p>
) : null;

// One summary strip instead of separate tiles.
export function SummaryStrip({ items }) {
  return (
    <div className="overflow-hidden rounded-xl border border-border bg-card shadow-sm">
      <div className={cn("grid grid-cols-2 divide-border", items.length >= 4 && "md:grid-cols-4 md:divide-x")}>
        {items.map(({ label, value, icon: Icon, hint, tone }) => (
          <div key={label} className="px-5 py-4">
            <p className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">
              {Icon && <Icon className="h-3.5 w-3.5 text-brand-primary dark:text-brand-secondary" />}{label}
            </p>
            <p className={cn("mt-1.5 text-lg font-bold tabular-nums", tone === "brand" ? "text-brand-primary dark:text-brand-secondary" : "text-foreground")}>{value}</p>
            {hint && <p className="text-[11px] text-muted-foreground">{hint}</p>}
          </div>
        ))}
      </div>
    </div>
  );
}

// ── Where a payroll is in its life: Prepare → Approve → Pay ─────────────────
const STAGE = { draft: 0, approved: 1, paid: 2 };
export const STATUS_TEXT = {
  draft: "Being prepared", approved: "Approved, not yet paid", paid: "Paid", cancelled: "Cancelled",
};

/** Compact: three segments + a plain label (tables). */
export function RunProgress({ status }) {
  const stage = STAGE[status] ?? -1;
  return (
    <div className="flex items-center gap-2">
      <div className="flex gap-0.5" aria-hidden>
        {[0, 1, 2].map((i) => (
          <span key={i} className={cn("h-1.5 w-4 rounded-full",
            status === "cancelled" ? "bg-border" : i <= stage ? "bg-brand-primary dark:bg-brand-secondary" : "bg-border")} />
        ))}
      </div>
      <span className={cn("whitespace-nowrap text-xs", status === "cancelled" ? "text-muted-foreground line-through" :
        status === "paid" ? "font-medium text-brand-primary dark:text-brand-secondary" : "text-foreground")}>
        {STATUS_TEXT[status] || status}
      </span>
    </div>
  );
}

const shortDate = (dt) => dt ? new Date(dt.length === 10 ? `${dt}T00:00:00` : dt)
  .toLocaleDateString("en-GB", { day: "numeric", month: "short" }) : "";

/** Full: numbered steps with who/when under each (detail page). */
export function RunStepper({ run }) {
  const stage = STAGE[run.status] ?? -1;
  const steps = [
    { title: "Prepare", done: `Started ${shortDate(run.created_at)}${run.created_by_name ? ` by ${run.created_by_name}` : ""}`,
      todo: "Check every payslip, recalculate after changes" },
    { title: "Approve", done: `${shortDate(run.approved_at)}${run.approved_by_name ? ` by ${run.approved_by_name}` : ""}`,
      todo: "Freezes the figures" },
    { title: "Pay", done: `${shortDate(run.pay_date)} from ${run.paid_from_display || "—"}${run.payment_reference ? ` · ${run.payment_reference}` : ""}`,
      todo: "Pay salaries, then mark paid" },
  ];
  return (
    <ol className="grid grid-cols-3">
      {steps.map((s, i) => {
        const complete = run.status !== "cancelled" && (i < stage || run.status === "paid");
        const current = run.status !== "cancelled" && i === stage && run.status !== "paid";
        return (
          <li key={s.title} className="relative flex gap-3 pr-3">
            {i < 2 && (
              <span aria-hidden className={cn("absolute left-8 right-0 top-3.5 h-px",
                complete ? "bg-brand-primary dark:bg-brand-secondary" : "bg-border")} />
            )}
            <span className={cn("relative z-10 flex h-7 w-7 shrink-0 items-center justify-center rounded-full border-2 bg-card text-xs font-bold",
              complete ? "border-brand-primary bg-brand-primary text-white dark:border-brand-secondary dark:bg-brand-secondary dark:text-black"
                : current ? "border-brand-primary text-brand-primary dark:border-brand-secondary dark:text-brand-secondary"
                  : "border-border text-muted-foreground")}>
              {complete ? <Check className="h-3.5 w-3.5" strokeWidth={3} /> : i + 1}
            </span>
            <div className="relative z-10 min-w-0 bg-card pr-2">
              <p className={cn("text-sm font-semibold", !complete && !current && "text-muted-foreground")}>{s.title}</p>
              <p className="truncate text-[11px] text-muted-foreground">{complete ? s.done : current ? s.todo : " "}</p>
            </div>
          </li>
        );
      })}
    </ol>
  );
}

export const selectClass = "flex h-10 w-full rounded-md border border-input bg-background px-3 text-sm";
export const headRow = "bg-brand-primary hover:bg-brand-primary";
