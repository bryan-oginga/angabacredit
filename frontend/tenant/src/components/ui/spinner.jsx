import { Loader2 } from "lucide-react";
import { cn } from "@/lib/utils";

/**
 * Full-page circular loading spinner. Use for any page-level fetch
 * that blocks the whole view (`if (loading) return <PageSpinner />`).
 */
export function PageSpinner({ label = "Loading…", className }) {
  return (
    <div className={cn("flex flex-col items-center justify-center gap-3 py-24 min-h-[50vh]", className)}>
      <Loader2 className="h-7 w-7 animate-spin text-brand-primary" />
      {label && <span className="text-sm text-muted-foreground">{label}</span>}
    </div>
  );
}

/** Inline circular spinner for use inside a card/section rather than a full page. */
export function InlineSpinner({ label, className, iconClassName }) {
  return (
    <div className={cn("flex flex-col items-center justify-center gap-2 py-10", className)}>
      <Loader2 className={cn("h-5 w-5 animate-spin text-brand-primary", iconClassName)} />
      {label && <span className="text-xs text-muted-foreground">{label}</span>}
    </div>
  );
}
