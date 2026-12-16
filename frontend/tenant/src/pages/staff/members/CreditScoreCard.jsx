import { useEffect, useState } from "react";
import ReactSpeedometer from "react-d3-speedometer";
import MemberService from "@/services/api/MemberService";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { ArrowDownRight, ArrowUpRight, Ban, Loader2, TrendingUp } from "lucide-react";

// dot/text: the status marker · btn*: the apply button for actions that change the limit
const ACTIONS = {
  increase: {
    label: "Increase", dot: "bg-emerald-500", text: "text-emerald-700 dark:text-emerald-400",
    btnLabel: "Apply", btnIcon: ArrowUpRight,
    btn: "bg-brand-primary text-white hover:bg-brand-primary/90",
  },
  keep: {
    label: "Keep limit", dot: "bg-brand-primary", text: "text-brand-primary",
  },
  reduce: {
    label: "Reduce", dot: "bg-amber-500", text: "text-amber-700 dark:text-amber-400",
    btnLabel: "Reduce to", btnIcon: ArrowDownRight,
    btn: "bg-amber-600 text-white hover:bg-amber-600/90",
  },
  hold: {
    label: "Hold", dot: "bg-red-500", text: "text-red-700 dark:text-red-400",
    btnLabel: "Pause lending", btnIcon: Ban,
    btn: "bg-red-600 text-white hover:bg-red-600/90",
  },
  no_history: {
    label: "No history yet", dot: "bg-muted-foreground", text: "text-muted-foreground",
  },
};

/* Credit score gauge + repayment track record with this lender, with the
   current/suggested loan limit along the bottom. Suggest-only: staff apply
   the suggested limit with one click. */
export default function CreditScoreCard({ member, canEdit, onApplied }) {
  const [review, setReview] = useState(null);
  const [loading, setLoading] = useState(true);
  const [applying, setApplying] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => {
    setLoading(true);
    MemberService.getLimitReview(member.id)
      .then(setReview)
      .catch(() => setError("Could not load the repayment track record."))
      .finally(() => setLoading(false));
  }, [member.id]);

  const apply = async () => {
    setApplying(true); setError(null);
    try {
      const result = await MemberService.applyLimitReview(member.id);
      if (result?.pending_approval) return;
      setReview(result);
      onApplied?.();
    } catch (err) {
      setError(err?.response?.data?.detail || "Could not apply the limit.");
    } finally { setApplying(false); }
  };

  const money = (v) => `${member.currency_symbol} ${Number(v || 0).toLocaleString()}`;
  const score = member.credit_score || 0;
  const tr = review?.track_record;
  const meta = ACTIONS[review?.action] || ACTIONS.keep;
  const changes = review && review.suggested_limit !== review.current_limit;
  const delta = review ? review.suggested_limit - review.current_limit : 0;

  return (
    <Card className="border-border shadow-sm rounded-2xl overflow-hidden">
      <div className="flex items-center gap-2 px-4 py-3 border-b border-border bg-muted/70">
        <TrendingUp className="h-3.5 w-3.5 text-brand-primary" />
        <p className="text-xs font-bold text-muted-foreground capitalize tracking-wide">Credit Score & Track Record</p>
      </div>

      <CardContent className="p-0">
        <div className="flex flex-col md:flex-row md:items-center gap-4 p-4">
          {/* Gauge */}
          <div className="shrink-0 flex flex-col items-center">
            <ReactSpeedometer
              maxValue={100}
              minValue={0}
              value={score}
              needleColor="var(--brand-primary)"
              startColor="#DC2626"
              segments={5}
              endColor="#16A34A"
              needleTransitionDuration={2500}
              needleTransition="easeElastic"
              currentValueText={`${score}`}
              customSegmentLabels={[
                { text: "Poor",   position: "INSIDE", color: "#fff", fontSize: "9px" },
                { text: "Fair",   position: "INSIDE", color: "#fff", fontSize: "9px" },
                { text: "Good",   position: "INSIDE", color: "#fff", fontSize: "9px" },
                { text: "V.Good", position: "INSIDE", color: "#fff", fontSize: "9px" },
                { text: "Excl.",  position: "INSIDE", color: "#fff", fontSize: "9px" },
              ]}
              ringWidth={36}
              width={220}
              height={140}
              textColor="var(--brand-primary)"
            />
            <p className="text-[11px] text-muted-foreground">
              CRB status: <span className="font-semibold text-foreground">{member.CRB_status || "N/A"}</span>
            </p>
          </div>

          {/* Track record */}
          <div className="flex-1 min-w-0 md:border-l md:border-border md:pl-5">
            {loading ? (
              <div className="flex justify-center py-6"><Loader2 className="h-4 w-4 animate-spin text-muted-foreground" /></div>
            ) : tr?.installments_due > 0 ? (
              <div className="grid grid-cols-2 gap-x-4 gap-y-3">
                {[
                  ["Loans repaid", tr.loans_repaid, tr.loans_rolled_over ? `${tr.loans_rolled_over} rolled over` : null],
                  ["On-time instalments", `${Math.round(review.on_time_rate * 100)}%`, `${tr.installments_on_time} of ${tr.installments_due}`],
                  ["Most days late", tr.max_days_late],
                  ["Penalties charged", money(tr.penalties_charged)],
                  ["Largest loan repaid", money(tr.largest_repaid)],
                  ["Active loans", tr.loans_active],
                ].map(([label, value, note]) => (
                  <div key={label}>
                    <p className="text-[10px] font-semibold text-muted-foreground capitalize tracking-wide">{label}</p>
                    <p className="text-sm font-semibold text-foreground">
                      {value}
                      {note && <span className="ml-1.5 text-[11px] font-normal text-muted-foreground">{note}</span>}
                    </p>
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-xs text-muted-foreground py-4">
                {review?.reason || error || "No repayment history yet."}
              </p>
            )}
          </div>
        </div>

        {/* Limits */}
        {/* Same two columns as above: current limit under the gauge,
            suggestion under the track record. */}
        <div className="flex flex-col md:flex-row md:items-center gap-3 md:gap-4 border-t border-border bg-muted/40 px-4 py-3">
          <div className="md:w-[220px] shrink-0 flex items-baseline md:justify-center gap-1.5 whitespace-nowrap">
            <span className="text-[10px] font-semibold text-muted-foreground capitalize tracking-wide">Current limit</span>
            <span className="text-sm font-bold text-foreground">{money(member.loan_limit)}</span>
          </div>

          {review && review.action !== "no_history" && (
            <div className="flex-1 min-w-0 flex flex-wrap md:flex-nowrap items-center gap-x-4 gap-y-2 md:border-l md:border-border md:pl-5">
              <div className="shrink-0 flex items-baseline gap-1.5 whitespace-nowrap">
                <span className="text-[10px] font-semibold text-muted-foreground capitalize tracking-wide">Suggested limit</span>
                <span className="text-sm font-bold text-foreground">{money(review.suggested_limit)}</span>
                {changes && (
                  <span className={cn("text-[11px] font-semibold tabular-nums", meta.text)}>
                    {delta > 0 ? "+" : "−"}{money(Math.abs(delta)).trim()}
                  </span>
                )}
              </div>
              <div className="flex-1 min-w-0 flex items-center gap-2">
                <span className={cn("inline-flex items-center gap-1.5 text-[11px] font-semibold shrink-0", meta.text)}>
                  <span className={cn("h-1.5 w-1.5 rounded-full", meta.dot)} />
                  {meta.label}
                </span>
                <span className="h-3 w-px bg-border shrink-0" />
                <p className="text-xs text-muted-foreground truncate" title={review.reason}>{review.reason}</p>
              </div>
              {canEdit && changes && meta.btnLabel && (
                <Button onClick={apply} disabled={applying}
                  className={cn(
                    "group h-8 shrink-0 gap-2 rounded-full pl-1 pr-3.5 text-xs font-semibold shadow-sm",
                    "transition-all hover:shadow-md active:scale-[0.98]",
                    meta.btn,
                  )}>
                  <span className="grid h-6 w-6 place-items-center rounded-full bg-white/20 transition-transform group-hover:scale-110">
                    {applying ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <meta.btnIcon className="h-3.5 w-3.5" />}
                  </span>
                  {review.action === "hold" ? meta.btnLabel : `${meta.btnLabel} ${money(review.suggested_limit)}`}
                </Button>
              )}
              {error && <p className="basis-full text-xs text-destructive">{error}</p>}
            </div>
          )}
        </div>
      </CardContent>
    </Card>
  );
}
