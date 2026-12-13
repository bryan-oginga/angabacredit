import { useEffect, useState } from "react";
import { Check, Loader2, Scale } from "lucide-react";
import LoanService from "@/services/api/LoanService";
import { useLocalization } from "@/contexts/localization/LocalizationContext";
import { cn } from "@/lib/utils";

/* The in duplum cap on what a loan can build up in interest, fees and
   penalties (backend: loans.services.in_duplum). On a new product it's a
   draft (value/onChange); on an existing one it saves as soon as it changes. */

export const IN_DUPLUM_MODES = [
  {
    value: "statutory",
    title: "Statutory (s.44A)",
    desc: "After 90+ days in arrears, new charges stop at the principal owed.",
  },
  {
    value: "strict",
    title: "Strict",
    desc: "Total charges never exceed the principal.",
  },
  {
    value: "off",
    title: "Off",
    desc: "No cap.",
  },
];

export default function InDuplumSection(props) {
  // Kenyan law (Banking Act s.44A): the section only shows in Kenyan workspaces.
  const { countryCode } = useLocalization();
  return countryCode === "KE" ? <InDuplumPicker {...props} /> : null;
}

function InDuplumPicker({ productId, value, onChange }) {
  const selfSaving = productId != null;
  const [mode, setMode] = useState(selfSaving ? null : value || "statutory");
  const [state, setState] = useState(null);   // "saving" | "saved" | {error}

  useEffect(() => {
    if (!selfSaving) return;
    LoanService.getLoanProduct(productId)
      .then((p) => setMode(p.in_duplum || "statutory"))
      .catch(() => setMode(false));
  }, [productId, selfSaving]);

  useEffect(() => { if (!selfSaving && value) setMode(value); }, [value, selfSaving]);

  if (mode === false) return null;

  const pick = async (v) => {
    if (v === mode) return;
    const prev = mode;
    setMode(v);
    if (!selfSaving) { onChange?.(v); return; }
    setState("saving");
    try {
      await LoanService.updateLoanProduct(productId, { in_duplum: v });
      setState("saved");
    } catch {
      setMode(prev);
      setState({ error: "Couldn't save. Try again." });
    }
  };

  return (
    <div className="rounded-xl border border-border bg-card p-5 shadow-sm space-y-4">
      <div className="flex items-start justify-between gap-3">
        <div className="flex items-start gap-2.5">
          <Scale className="mt-0.5 h-5 w-5 shrink-0 text-brand-primary dark:text-brand-secondary" />
          <div>
            <p className="text-sm font-semibold text-foreground">In duplum cap</p>
            <p className="text-xs text-muted-foreground">
              Limits interest, fees and penalties on bad loans.
            </p>
          </div>
        </div>
        {state === "saving" && <Loader2 className="h-4 w-4 animate-spin text-muted-foreground" />}
        {state === "saved" && <span className="flex items-center gap-1 text-xs text-brand-primary"><Check className="h-3.5 w-3.5" /> Saved</span>}
      </div>

      {mode === null ? (
        <div className="h-24 animate-pulse rounded-lg bg-muted" />
      ) : (
        <div role="radiogroup" aria-label="In duplum cap" className="grid gap-2 md:grid-cols-3">
          {IN_DUPLUM_MODES.map((m) => {
            const on = mode === m.value;
            return (
              <button key={m.value} type="button" role="radio" aria-checked={on} onClick={() => pick(m.value)}
                      disabled={state === "saving"}
                      className={cn("flex items-start gap-3 rounded-lg border p-3 text-left transition-all",
                        on ? "border-brand-primary bg-brand-primary/5 ring-1 ring-brand-primary"
                           : "border-border bg-background hover:border-brand-primary/40")}>
                <span className="min-w-0 flex-1">
                  <span className="block text-sm font-semibold text-foreground">{m.title}</span>
                  <span className="block text-xs text-muted-foreground">{m.desc}</span>
                </span>
                <span className={cn("mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded-full border-2",
                  on ? "border-brand-primary" : "border-muted-foreground/40")}>
                  {on && <span className="h-2 w-2 rounded-full bg-brand-primary" />}
                </span>
              </button>
            );
          })}
        </div>
      )}

      {mode === "off" && (
        <p className="rounded-lg border border-amber-300/60 bg-amber-50 px-3 py-2 text-xs text-amber-900 dark:border-amber-700/50 dark:bg-amber-950/30 dark:text-amber-200">
          Not compliant for Kenyan lenders.
        </p>
      )}
      {state?.error && <p className="text-xs text-red-600">{state.error}</p>}
    </div>
  );
}
