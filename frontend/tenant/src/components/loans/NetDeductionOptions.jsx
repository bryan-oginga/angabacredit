import { CalendarClock, Info, Layers, Smartphone, StepBack, StepForward } from "lucide-react";
import { cn } from "@/lib/utils";
import { Switch } from "@/components/ui/switch";

// Net disbursement: which charges come off the payout. Lenders differ —
// some withhold every fee, some only processing, some take the interest
// upfront too. Anything not withheld is added to what the client repays.
// Shared by AddLoanProduct / UpdateLoanProduct.

export const NET_DEDUCTION_DEFAULTS = {
  deduct_processing_fee: true,
  deduct_legal_fee:      true,
  deduct_interest:       false,
  fee_placement:         "spread",
};

const FEE_PLACEMENTS = [
  { value: "spread",       icon: Layers,        title: "Spread over installments", desc: "Split evenly across every installment." },
  // Not offered for new choices; still shown on a product that already uses it.
  { value: "release_date", icon: CalendarClock, title: "Due on release date",      desc: "Its own row in the schedule, due the day the loan goes out.", legacy: true },
  { value: "first",        icon: StepBack,      title: "With the first installment", desc: "Added in full to installment 1." },
  { value: "last",         icon: StepForward,   title: "With the last installment",  desc: "Added in full to the final installment." },
  { value: "upfront",      icon: Smartphone,    title: "Paid before disbursement", desc: "Client pays it first, e.g. by mobile money. Not in the schedule." },
];

/** Where the processing fee goes when it isn't taken off the payout. Used for NET and FULL products. */
export function FeePlacementSelect({ value, onChange }) {
  const current = value.fee_placement || "spread";
  return (
    <div className="space-y-3">
      <div>
        <p className="text-sm font-semibold text-foreground">When is the processing fee paid?</p>
        <p className="text-xs text-muted-foreground">It isn&apos;t taken off the payout, so choose when the client pays it.</p>
      </div>

      <div role="radiogroup" aria-label="Processing fee" className="grid gap-2 sm:grid-cols-2">
        {FEE_PLACEMENTS.filter((o) => !o.legacy || o.value === current).map(({ value: v, icon: Icon, title, desc }) => {
          const on = current === v;
          return (
            <button key={v} type="button" role="radio" aria-checked={on}
                    onClick={() => onChange({ ...value, fee_placement: v })}
                    className={cn("flex items-start gap-3 rounded-lg border p-3 text-left transition-all",
                      on ? "border-brand-primary bg-brand-primary/5 ring-1 ring-brand-primary"
                         : "border-border bg-background hover:border-brand-primary/40")}>
              <Icon className={cn("mt-0.5 h-4 w-4 shrink-0", on ? "text-brand-primary dark:text-brand-secondary" : "text-muted-foreground")} />
              <span className="min-w-0 flex-1">
                <span className="block text-sm font-semibold text-foreground">{title}</span>
                <span className="block text-xs text-muted-foreground">{desc}</span>
              </span>
              <span className={cn("mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded-full border-2",
                on ? "border-brand-primary" : "border-muted-foreground/40")}>
                {on && <span className="h-2 w-2 rounded-full bg-brand-primary" />}
              </span>
            </button>
          );
        })}
      </div>

      {current === "upfront" && (
        <div className="flex items-start gap-2 rounded-lg border border-amber-300/60 bg-amber-50 px-3 py-2 text-xs text-amber-900 dark:border-amber-700/50 dark:bg-amber-950/30 dark:text-amber-200">
          <Info className="mt-0.5 h-3.5 w-3.5 shrink-0" />
          <span>
            Mobile money payments from a client whose loan is waiting are recorded against it. The loan
            can&apos;t be disbursed until the fee is paid, unless the officer confirms.
          </span>
        </div>
      )}
    </div>
  );
}

const EXAMPLE_PRINCIPAL = 20000;

const num = (v) => (v === "" || v == null ? null : parseFloat(v) || 0);

/**
 * The flat amount and % of principal a product's processing fee comes to,
 * mirroring LoanApplication._get_processing_fee: the product's own flat fee
 * wins; otherwise the org default applies — as a flat amount, or (when the
 * org's fee type is "percent") as a % of principal if the product has no
 * rate of its own.
 */
export function effectiveProcessingFee({ fixed, rate, orgFee, orgType }) {
  if (num(fixed) !== null) return { flat: num(fixed), rate: num(rate) ?? 0 };
  if (orgType === "percent") return { flat: 0, rate: num(rate) || (num(orgFee) ?? 0) };
  return { flat: num(orgFee) ?? 0, rate: num(rate) ?? 0 };
}

/** "KES 500", "2%", or "KES 500 + 2%" for a processing fee. */
export function formatProcessingFee({ flat, rate }, currencySymbol) {
  const parts = [];
  if (flat > 0 || !rate) parts.push(`${currencySymbol} ${flat.toLocaleString()}`);
  if (rate > 0) parts.push(`${rate}%`);
  return parts.join(" + ");
}

/**
 * Whether a product will actually charge a processing fee: the Settings →
 * Financial switch is on, and the product (or the org default it inherits
 * when its own flat fee is blank) sets a flat fee, a % or a minimum above 0.
 * A product with no processing fee shouldn't be asked how it's paid.
 */
export function chargesProcessingFee({ enabled, fixed, orgFee, rate, min }) {
  if (!enabled) return false;
  const flat = num(fixed) ?? num(orgFee) ?? 0;
  return flat > 0 || (num(rate) ?? 0) > 0 || (num(min) ?? 0) > 0;
}

/** Full disbursement: the client gets the whole principal; every charge is added to the repayment. */
export function FullDisbursementPreview({ currencySymbol, interestRate, legalFeeRate, processingFee, processingFeeRate, feesEnabled }) {
  const charges = buildCharges({ currencySymbol, interestRate, legalFeeRate, processingFee, processingFeeRate, feesEnabled });
  const added   = charges.reduce((s, c) => s + c.amount, 0);
  const parts   = charges.filter((c) => c.amount > 0).map((c) => c.label.toLowerCase());
  return (
    <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border bg-muted/40 px-3 py-2.5 text-xs">
      <span className="text-muted-foreground">
        On a {currencySymbol} {fmt(EXAMPLE_PRINCIPAL)} loan{parts.length ? `, ${parts.join(" + ")} added on top` : ""}
      </span>
      <span className="text-muted-foreground">
        Receives <strong className="text-foreground">{currencySymbol} {fmt(EXAMPLE_PRINCIPAL)}</strong>
        <span className="mx-2 text-border">|</span>
        Repays <strong className="text-foreground">{currencySymbol} {fmt(EXAMPLE_PRINCIPAL + added)}</strong>
      </span>
    </div>
  );
}

// The charges a product carries, on the example principal. A fee that's off
// in Settings → Financial (or works out to 0 on this product) isn't listed.
function buildCharges({ currencySymbol, interestRate, legalFeeRate, processingFee, processingFeeRate, feesEnabled }) {
  const rate       = parseFloat(interestRate) || 0;
  const legalRate  = legalFeeRate === "" || legalFeeRate == null ? 4 : parseFloat(legalFeeRate) || 0;
  const flat       = processingFee === "" || processingFee == null ? 500 : parseFloat(processingFee) || 0;
  const pctRate    = parseFloat(processingFeeRate) || 0;
  const processing = flat + EXAMPLE_PRINCIPAL * pctRate / 100;
  const procHint   = [flat > 0 && `${currencySymbol} ${fmt(flat)} flat`, pctRate > 0 && `${pctRate}%`].filter(Boolean).join(" + ");
  return [
    feesEnabled?.processing_fee_enabled !== false &&
      { key: "deduct_processing_fee", label: "Processing fee", hint: procHint, amount: processing },
    feesEnabled?.legal_fee_enabled !== false &&
      { key: "deduct_legal_fee",      label: "Legal / chattel fee", hint: `${legalRate}% of principal`, amount: EXAMPLE_PRINCIPAL * legalRate / 100 },
    { key: "deduct_interest",       label: "Interest", hint: `${rate}%`, amount: EXAMPLE_PRINCIPAL * rate / 100 },
  ].filter(Boolean);
}

const fmt = (n) => Math.round(n).toLocaleString();

// feesEnabled: which fees this product charges — the Settings → Financial
// switches, with processing_fee_enabled false too when the product's
// processing fee is 0 (see chargesProcessingFee). A fee it doesn't charge
// isn't offered here, and neither is the choice of when it's paid.
export default function NetDeductionOptions({ value, onChange, currencySymbol, interestRate, legalFeeRate, processingFee, processingFeeRate, feesEnabled }) {
  const charges = buildCharges({ currencySymbol, interestRate, legalFeeRate, processingFee, processingFeeRate, feesEnabled });
  const withheld = charges.filter((c) => value[c.key]).reduce((s, c) => s + c.amount, 0);
  const added    = charges.filter((c) => !value[c.key]).reduce((s, c) => s + c.amount, 0);

  return (
    <div className="rounded-xl border border-border bg-card shadow-sm">
      <div className="px-4 pt-4 pb-2">
        <p className="text-sm font-semibold text-foreground">Deduct from payout</p>
        <p className="text-xs text-muted-foreground">Anything not deducted is added to the repayment.</p>
      </div>
      <div className="divide-y divide-border px-4">
        {charges.map((c) => (
          <label key={c.key} className="flex cursor-pointer items-center justify-between gap-3 py-2.5">
            <span className="text-sm font-medium text-foreground">{c.label}</span>
            <span className="flex items-center gap-3">
              <span className="text-xs text-muted-foreground">{c.hint}</span>
              <Switch checked={!!value[c.key]} onCheckedChange={(v) => onChange({ ...value, [c.key]: v })}
                      className="data-[state=checked]:bg-brand-primary" />
            </span>
          </label>
        ))}
      </div>
      {feesEnabled?.processing_fee_enabled !== false && !value.deduct_processing_fee && (
        <div className="border-t border-border px-4 py-4">
          <FeePlacementSelect value={value} onChange={onChange} />
        </div>
      )}
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-b-xl border-t border-border bg-muted/40 px-4 py-2.5 text-xs">
        <span className="text-muted-foreground">On a {currencySymbol} {fmt(EXAMPLE_PRINCIPAL)} loan</span>
        <span className="text-muted-foreground">
          Receives <strong className="text-foreground">{currencySymbol} {fmt(Math.max(EXAMPLE_PRINCIPAL - withheld, 0))}</strong>
          <span className="mx-2 text-border">|</span>
          Repays <strong className="text-foreground">{currencySymbol} {fmt(EXAMPLE_PRINCIPAL + added)}</strong>
        </span>
      </div>
    </div>
  );
}
