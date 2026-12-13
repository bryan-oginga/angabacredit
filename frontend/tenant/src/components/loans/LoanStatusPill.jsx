import { cn } from "@/lib/utils";
import { subStatusStyle } from "./subStatus";

const normalizeStatus = (s) => (s === "Disbursed" ? "Active" : s);

// Soft pill + dot: closed grey, pending cream, active green, overdue red.
const STATUS_STYLES = {
  Pending:             { pill: "bg-amber-50 text-amber-800 ring-amber-200 dark:bg-amber-500/10 dark:text-amber-300 dark:ring-amber-500/30", dot: "bg-amber-400" },
  Approved:            { pill: "bg-brand-secondary/15 text-brand-accent ring-brand-secondary/40 dark:text-brand-secondary", dot: "bg-brand-secondary" },
  Active:              { pill: "bg-brand-primary/10 text-brand-primary ring-brand-primary/25 dark:bg-brand-primary/30 dark:text-white", dot: "bg-brand-primary dark:bg-brand-secondary" },
  Closed:              { pill: "bg-muted text-muted-foreground ring-border", dot: "bg-muted-foreground/50" },
  Rejected:            { pill: "bg-red-50 text-red-700 ring-red-200 dark:bg-red-500/10 dark:text-red-300 dark:ring-red-500/30", dot: "bg-red-400" },
  Due_Today:           { pill: "bg-amber-50 text-amber-800 ring-amber-300 dark:bg-amber-500/10 dark:text-amber-300 dark:ring-amber-500/30", dot: "bg-amber-500" },
  Overdue:             { pill: "bg-red-50 text-red-700 ring-red-200 dark:bg-red-500/10 dark:text-red-300 dark:ring-red-500/30", dot: "bg-red-500" },
  Disbursement_Failed: { pill: "bg-orange-50 text-orange-700 ring-orange-200 dark:bg-orange-500/10 dark:text-orange-300 dark:ring-orange-500/30", dot: "bg-orange-500" },
  Written_Off:         { pill: "bg-muted text-foreground/70 ring-border", dot: "bg-foreground/40" },
};
const FALLBACK_STYLE = STATUS_STYLES.Closed;

/* subStatus: the organisation's own sub-status ({name, colour}), shown after the status. */
export default function LoanStatusPill({ status, subStatus }) {
  const label = normalizeStatus(status);
  const st = STATUS_STYLES[label?.replace(/ /g, "_")] ?? STATUS_STYLES[label] ?? FALLBACK_STYLE;
  const pill = (
    <span className={cn("inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-2.5 py-1 text-xs font-semibold ring-1 ring-inset", st.pill)}>
      <span className={cn("h-1.5 w-1.5 rounded-full", st.dot)} />
      {label?.replace(/_/g, " ")}
    </span>
  );
  if (!subStatus) return pill;
  const sub = subStatusStyle(subStatus.colour);
  return (
    <span className="inline-flex flex-wrap items-center gap-1">
      {pill}
      <span className={cn("inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-2.5 py-1 text-xs font-semibold ring-1 ring-inset", sub.pill)}
            title="Sub-status">
        <span className={cn("h-1.5 w-1.5 rounded-full", sub.dot)} />
        {subStatus.name}
      </span>
    </span>
  );
}
