import { cn } from "@/lib/utils";

const STYLES = {
  queued:    "bg-slate-100 text-slate-700 dark:bg-slate-500/15 dark:text-slate-300",
  sending:   "bg-amber-100 text-amber-800 dark:bg-amber-500/15 dark:text-amber-300",
  completed: "bg-emerald-100 text-emerald-800 dark:bg-emerald-500/15 dark:text-emerald-300",
  cancelled: "bg-red-100 text-red-700 dark:bg-red-500/15 dark:text-red-300",
  // recipient statuses
  pending:   "bg-slate-100 text-slate-700 dark:bg-slate-500/15 dark:text-slate-300",
  sent:      "bg-emerald-100 text-emerald-800 dark:bg-emerald-500/15 dark:text-emerald-300",
  failed:    "bg-red-100 text-red-700 dark:bg-red-500/15 dark:text-red-300",
};

export function CampaignStatusPill({ status }) {
  return (
    <span className={cn("inline-flex rounded-full px-2 py-0.5 text-[11px] font-semibold capitalize whitespace-nowrap",
      STYLES[status] || STYLES.queued)}>
      {status}
    </span>
  );
}
