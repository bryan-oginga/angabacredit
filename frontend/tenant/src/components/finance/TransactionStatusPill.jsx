import { CheckCircle2, XCircle, Clock, Circle } from "lucide-react";
import { cn } from "@/lib/utils";

// Payment status as a rounded pill: green border + green tint for completed,
// red for failed, amber for pending.
const STYLES = {
  completed: { icon: CheckCircle2, label: "Completed", cls: "border-emerald-300 bg-emerald-50 text-emerald-700 dark:border-emerald-700 dark:bg-emerald-950/40 dark:text-emerald-400" },
  failed:    { icon: XCircle,      label: "Failed",    cls: "border-red-300 bg-red-50 text-red-700 dark:border-red-800 dark:bg-red-950/40 dark:text-red-400" },
  pending:   { icon: Clock,        label: "Pending",   cls: "border-amber-300 bg-amber-50 text-amber-700 dark:border-amber-700 dark:bg-amber-950/40 dark:text-amber-400" },
};

export default function TransactionStatusPill({ status, className }) {
  const key = (status || "").toLowerCase();
  const style = STYLES[key] || {
    icon: Circle, label: status || "—", cls: "border-border bg-muted text-muted-foreground",
  };
  const Icon = style.icon;
  return (
    <span className={cn(
      "inline-flex items-center gap-1 whitespace-nowrap rounded-full border px-2.5 py-0.5 text-xs font-semibold",
      style.cls, className,
    )}>
      <Icon className="h-3.5 w-3.5 flex-shrink-0" strokeWidth={2.25} />
      {style.label}
    </span>
  );
}
