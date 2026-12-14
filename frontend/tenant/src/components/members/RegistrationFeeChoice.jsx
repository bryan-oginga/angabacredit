/**
 * Registration fee on the Add Client form: paid now (recorded as income with
 * its method and receipt), not yet paid, or taken through the client's first
 * loan — which options show follows Settings → Financial → "How can clients
 * pay the registration fee?" (members.services.registration_fee).
 *
 * value: { choice: "paid" | "unpaid" | "loan", method: "MPESA" | "BANK" | "CASH", receipt }
 */
import { cn } from "@/lib/utils";

export const REG_FEE_INITIAL = { choice: "unpaid", method: "MPESA", receipt: "" };

const input = "w-full h-9 rounded-lg border border-border bg-card px-2.5 text-sm text-foreground focus:outline-none focus:ring-2 focus:ring-brand-primary/20 focus:border-brand-primary/40";

// laterNote: the fee can't be taken on this form (taken only after KYC, or by
// whoever receives fees) — "Paid now" is hidden and the note says why.
export default function RegistrationFeeChoice({ amount, sym, collection = "upfront", value, onChange, memberLabel = "Client", laterNote = "" }) {
  const set = (patch) => onChange({ ...value, ...patch });
  const fee = `${sym} ${Number(amount || 0).toLocaleString()}`;

  if (collection === "loan") {
    return (
      <div className="rounded-xl border border-border p-4 space-y-1">
        <p className="text-sm font-semibold text-foreground">
          Registration fee · {fee}
        </p>
        <p className="text-xs text-muted-foreground">
          Taken through this {memberLabel.toLowerCase()}'s first loan. They can be activated now.
        </p>
      </div>
    );
  }

  const options = [
    ...(laterNote ? [] : [{ key: "paid", label: "Paid now", hint: "Recorded as income" }]),
    { key: "unpaid", label: "Not yet paid", hint: "Blocks activation until paid" },
    ...(collection === "either" ? [{ key: "loan", label: "Add to first loan", hint: "Activate now, pay with the loan" }] : []),
  ];

  return (
    <div className="rounded-xl border border-border p-4 space-y-3">
      <div className="flex items-center justify-between gap-3">
        <p className="text-sm font-semibold text-foreground">
          Registration / Acquisition Fee
        </p>
        <span className="text-sm font-semibold text-foreground">{fee}</span>
      </div>

      {laterNote && <p className="text-xs text-muted-foreground">{laterNote}</p>}

      <div className={cn("grid gap-2", options.length === 3 ? "sm:grid-cols-3" : options.length === 2 ? "sm:grid-cols-2" : "")}>
        {options.map((o) => (
          <button key={o.key} type="button" onClick={() => set({ choice: o.key })}
            className={cn("rounded-lg border px-3 py-2 text-left transition-colors",
              value.choice === o.key ? "border-brand-primary bg-brand-primary/5" : "border-border hover:bg-accent")}>
            <span className={cn("block text-sm font-semibold", value.choice === o.key ? "text-brand-primary" : "text-foreground")}>
              {o.label}
            </span>
            <span className="block text-[11px] text-muted-foreground">{o.hint}</span>
          </button>
        ))}
      </div>

      {value.choice === "paid" && (
        <div className="grid gap-3 sm:grid-cols-2">
          <div className="space-y-1">
            <label className="text-xs font-semibold text-muted-foreground">Paid by</label>
            <select className={input} value={value.method} onChange={(e) => set({ method: e.target.value })}>
              <option value="MPESA">MTN Mobile Money</option>
              <option value="AIRTEL">Airtel Money</option>
              <option value="CASH">Cash</option>
              <option value="BANK">Bank</option>
            </select>
          </div>
          <div className="space-y-1">
            <label className="text-xs font-semibold text-muted-foreground">
              {value.method === "CASH" ? "Receipt no. (optional)" : "Transaction code"}
            </label>
            <input className={input} maxLength={100} value={value.receipt}
              onChange={(e) => set({ receipt: e.target.value.toUpperCase() })} />
          </div>
        </div>
      )}
    </div>
  );
}
