/**
 * A loan's own duration: a number, plus — on flexible-terms products — the
 * unit it's counted in (term_override + term_unit_override). Blank unit = the
 * product's own. Picking a repayment cycle moves the unit to match it
 * (cycleUnit), so "4" on a monthly cycle means 4 months, not 4 weeks.
 *
 * One box: the number on the left, the unit picker joined on the right.
 */
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { cn } from "@/lib/utils";

export const TERM_UNITS = [["days", "Days"], ["weeks", "Weeks"], ["months", "Months"], ["years", "Years"]];

const CYCLE_UNIT = {
  daily: "days", weekly: "weeks", biweekly: "weeks",
  monthly: "months", bimonthly: "months", quarterly: "months",
};

/** The term unit that suits `cycle` on `product` — "" when it's the product's own; null = leave as is. */
export function cycleUnit(product, cycle) {
  if (!product?.repayment_cycle) return null;
  const unit = CYCLE_UNIT[cycle || product.repayment_cycle];
  if (!unit) return null;   // lump sum: any unit fits
  return unit === product.term_unit ? "" : unit;
}

/** "4 months" for the review / summary lines. */
export function termText(product, term, unit) {
  const u = unit || product?.term_unit_label || product?.term_unit || "days";
  return `${term} ${Number(term) === 1 ? u.replace(/s$/, "") : u}`;
}

const RATE_PERIOD = { day: "per day", week: "per week", month: "per month", year: "per year" };

/**
 * " per week" etc. — what the product's interest rate is quoted per, so a
 * staff member overriding it knows the unit. "" for whole-loan rates.
 */
export function ratePeriodText(product) {
  const p = RATE_PERIOD[product?.interest_rate_period];
  return product?.repayment_cycle && p ? ` ${p}` : "";
}

/**
 * boxClassName styles the outer box to match the form around it
 * (e.g. "rounded-xl bg-muted"); changed fields get a brand border.
 */
export default function TermInput({ product, term, unit, onTerm, onUnit, boxClassName }) {
  const flexible = Boolean(product?.repayment_cycle);
  const effective = unit || product?.term_unit || "days";
  const changed = (term !== "" && term != null) || Boolean(unit);
  const fixedUnit = product?.term_unit_label || product?.term_unit || "days";

  return (
    <div
      className={cn(
        "flex h-10 w-full items-stretch overflow-hidden rounded-lg border border-border bg-card transition-colors",
        "focus-within:border-brand-primary/50 focus-within:ring-2 focus-within:ring-brand-primary/20",
        boxClassName,
        changed && "border-brand-primary",
      )}
    >
      <input
        type="number" step="1" min="1" inputMode="numeric"
        placeholder={`${product?.loan_duration ?? ""}`}
        value={term ?? ""}
        onChange={(e) => onTerm(e.target.value)}
        className="min-w-0 flex-1 bg-transparent px-3 text-sm text-foreground placeholder:text-muted-foreground focus:outline-none [appearance:textfield] [&::-webkit-inner-spin-button]:appearance-none [&::-webkit-outer-spin-button]:appearance-none"
      />
      {flexible ? (
        <Select value={effective} onValueChange={(v) => onUnit(v === product.term_unit ? "" : v)}>
          <SelectTrigger
            aria-label="Duration unit"
            className="h-full w-[6.5rem] shrink-0 gap-1 rounded-none border-0 border-l border-border bg-transparent px-3 text-sm font-medium shadow-none focus:ring-0 focus:ring-offset-0 hover:bg-accent/60"
          >
            <SelectValue />
          </SelectTrigger>
          <SelectContent align="end" className="min-w-[8rem] rounded-xl">
            {TERM_UNITS.map(([v, l]) => (
              <SelectItem key={v} value={v} className="text-sm">{l}</SelectItem>
            ))}
          </SelectContent>
        </Select>
      ) : (
        <span className="flex shrink-0 items-center border-l border-border px-3 text-xs font-medium text-muted-foreground">
          {fixedUnit}
        </span>
      )}
    </div>
  );
}
