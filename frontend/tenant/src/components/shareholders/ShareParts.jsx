// Shared pieces for the shareholder pages (backend shareholders app).
import React from "react";
import { cn } from "@/lib/utils";

export {
  ErrorLine, Loading, PageHeader, SummaryStrip, errText, headRow, selectClass, useMoney,
} from "@/components/payroll/PayrollParts";
export { brandButton, shortDate, today } from "@/components/hrm/HrParts";

const STYLES = {
  draft:     "bg-amber-100 text-amber-800 border-amber-200",
  approved:  "bg-brand-primary/10 text-brand-primary border-brand-primary/20",
  paid:      "bg-brand-primary/10 text-brand-primary border-brand-primary/20",
  cancelled: "bg-muted text-muted-foreground border-border line-through",
  active:    "bg-brand-primary/10 text-brand-primary border-brand-primary/20",
  exited:    "bg-muted text-muted-foreground border-border",
};

export function Pill({ status, label }) {
  return (
    <span className={cn("inline-flex whitespace-nowrap rounded-full border px-2 py-0.5 text-[11px] font-semibold", STYLES[status])}>
      {label || status}
    </span>
  );
}

export const shares = (n) => Number(n || 0).toLocaleString();

export const pct = (p) => `${Number(p || 0).toFixed(2)}%`;

/** A thin bar showing someone's share of the company. */
export function ShareBar({ percent }) {
  const v = Math.max(0, Math.min(100, Number(percent) || 0));
  return (
    <div className="flex items-center gap-2">
      <div className="h-1.5 w-20 overflow-hidden rounded-full bg-border">
        <div className="h-full rounded-full bg-brand-primary dark:bg-brand-secondary" style={{ width: `${v}%` }} />
      </div>
      <span className="text-xs tabular-nums">{pct(v)}</span>
    </div>
  );
}

export const FREQ_HINT = {
  weekly: "every week", monthly: "every month", quarterly: "every 3 months", annually: "once a year",
};

/** One line about a share movement: "Issued", "Transferred to Ben", "From Amy". */
export function shareText(t) {
  if (t.kind === "transfer_out") return `Transferred to ${t.counterparty_name || t.counterparty}`;
  if (t.kind === "transfer_in") return `Transferred from ${t.counterparty_name || t.counterparty}`;
  if (t.kind === "buyback") return "Bought back by the company";
  return `Issued${t.certificate_no ? ` · certificate ${t.certificate_no}` : ""}`;
}
