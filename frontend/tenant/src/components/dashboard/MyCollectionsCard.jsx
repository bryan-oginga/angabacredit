/**
 * The staff member's own collections on their dashboard: on their loans,
 * what is due today and this month, how much of it is paid (collection
 * rate), what they collected, and this month's target if they have one.
 */
import { useEffect, useState } from "react";
import StaffService from "@/services/api/StaffService";
import { useCurrency } from "@/hooks/useCurrency";
import { Card, CardContent } from "@/components/ui/card";
import { Target } from "lucide-react";
import { cn } from "@/lib/utils";

function Bar({ pct }) {
  const v = Math.max(0, Math.min(100, Number(pct || 0)));
  return (
    <div className="h-2 w-full rounded-full bg-muted overflow-hidden">
      <div className={cn("h-full rounded-full transition-all",
        v >= 90 ? "bg-brand-primary" : v >= 50 ? "bg-amber-500" : "bg-red-500")} style={{ width: `${v}%` }} />
    </div>
  );
}

function Period({ title, p, fmt }) {
  return (
    <div className="space-y-2">
      <div className="flex items-baseline justify-between gap-2">
        <p className="text-xs font-bold capitalize tracking-wide text-muted-foreground">{title}</p>
        <p className="text-lg font-bold tabular-nums text-brand-primary dark:text-brand-secondary">
          {Number(p.expected_rate || 0).toFixed(1)}%
        </p>
      </div>
      <Bar pct={p.expected_rate} />
      <div className="flex justify-between text-xs text-muted-foreground">
        <span>{fmt(p.expected_paid)} paid</span>
        <span>of {fmt(p.expected)} due</span>
      </div>
      <p className="text-xs text-muted-foreground">
        Collected <span className="font-semibold text-foreground">{fmt(p.collected)}</span>
        {Number(p.expected_balance || 0) > 0 && <> · {fmt(p.expected_balance)} still unpaid</>}
      </p>
    </div>
  );
}

export default function MyCollectionsCard() {
  const { fmt } = useCurrency();
  const [data, setData] = useState(null);

  useEffect(() => {
    StaffService.getMyCollections().then(setData).catch(() => setData(null));
  }, []);

  if (!data) return null;
  const m = data.month;
  const hasTarget = Number(m.target || 0) > 0;

  return (
    <Card className="border-border shadow-sm">
      <CardContent className="p-5 space-y-4">
        <div className="flex items-center justify-between gap-3">
          <p className="text-sm font-semibold text-foreground">My collections</p>
          {hasTarget && (
            <span className="flex items-center gap-1.5 text-xs text-muted-foreground">
              <Target className="h-3.5 w-3.5 text-brand-primary dark:text-brand-secondary" />
              Target {fmt(m.target)} · <span className="font-semibold text-foreground">{Number(m.target_rate || 0).toFixed(0)}% reached</span>
            </span>
          )}
        </div>
        <div className="grid gap-6 sm:grid-cols-2">
          <Period title="Today" p={data.today} fmt={fmt} />
          <Period title="This month" p={m} fmt={fmt} />
        </div>
      </CardContent>
    </Card>
  );
}
