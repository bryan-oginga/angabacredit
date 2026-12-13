import { useEffect, useState } from "react";
import LoanService from "@/services/api/LoanService";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter,
} from "@/components/ui/dialog";
import { AlertCircle, CalendarCheck, Loader2, Printer } from "lucide-react";

/* Early settlement: quote for a date, print it, apply it. */

export const SETTLEMENT_MODES = [
  ["prorata", "Pro-rata to the settlement date"],
  ["next", "Up to the next installment date"],
  ["last", "Up to the last installment date"],
  ["all", "Everything remaining (no rebate)"],
];

const todayISO = () => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
};

function printQuote(loan, q, fmt, fmtDate) {
  const w = window.open("", "_blank");
  if (!w) return;
  const row = (label, value, bold) => `<tr><td>${label}</td><td style="text-align:right;${bold ? "font-weight:700" : ""}">${value}</td></tr>`;
  w.document.write(`<!doctype html><html><head><title>Settlement quote ${loan.application_ref}</title>
    <style>body{font-family:Arial,sans-serif;padding:32px;color:#111}table{border-collapse:collapse;width:100%;max-width:520px}
    td{padding:6px 4px;border-bottom:1px solid #ddd}h1{font-size:18px}p{font-size:13px;color:#444}</style></head><body>
    <h1>Early settlement quote — loan ${loan.application_ref}</h1>
    <p>${loan.applicant?.full_name || ""}<br/>Valid for payment on or before ${fmtDate(q.settle_on)}.</p>
    <table>
      ${row("Principal", fmt(q.principal))}${row("Interest", fmt(q.interest))}${row("Fees", fmt(q.fees))}
      ${Number(q.penalties) ? row("Penalties", fmt(q.penalties)) : ""}
      ${row("Total to pay", fmt(q.total), true)}
      ${row("Interest not charged", fmt(q.interest_waived))}${row("Fees not charged", fmt(q.fees_waived))}
    </table>
    <p>Printed ${new Date().toLocaleString()}.</p>
    <script>window.print()</script></body></html>`);
  w.document.close();
}

export default function SettlementDialog({ loan, open, onClose, onApplied, fmt, fmtDate }) {
  const [date, setDate] = useState(todayISO());
  const [interest, setInterest] = useState("");
  const [fees, setFees] = useState("");
  const [quote, setQuote] = useState(null);
  const [busy, setBusy] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    if (!open) return;
    setDate(todayISO()); setInterest(""); setFees(""); setQuote(null); setError(null);
  }, [open]);

  useEffect(() => {
    if (!open || !date) return;
    setBusy("quote"); setError(null);
    LoanService.getSettlementQuote(loan.id, { date, interest, fees })
      .then((q) => { setQuote(q); if (!interest) setInterest(q.interest_mode); if (!fees) setFees(q.fee_mode); })
      .catch((err) => { setQuote(null); setError(err?.response?.data?.detail || "Could not work out the quote."); })
      .finally(() => setBusy(null));
  }, [open, date, interest, fees, loan.id]);

  const apply = async () => {
    if (!window.confirm(`Apply this settlement? The schedule will be replaced by one payment of ${fmt(quote.total)} due ${fmtDate(quote.settle_on)}. You can cancel it until the client starts paying.`)) return;
    setBusy("apply"); setError(null);
    try {
      await LoanService.applySettlement(loan.id, { date, interest_mode: interest, fee_mode: fees });
      onApplied?.();
      onClose();
    } catch (err) {
      setError(err?.response?.data?.detail || "Could not apply the settlement.");
    } finally { setBusy(null); }
  };

  const select = "mt-1 w-full rounded-md border border-input bg-background px-2 py-2 text-sm";

  return (
    <Dialog open={open} onOpenChange={(v) => !v && !busy && onClose()}>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2"><CalendarCheck className="h-4 w-4" /> Settle early — {loan.application_ref}</DialogTitle>
          <DialogDescription>What the client pays to close the loan on a given date.</DialogDescription>
        </DialogHeader>
        <div className="space-y-3">
          <label className="block text-xs font-medium">Settlement date
            <Input type="date" className="mt-1" value={date} onChange={(e) => setDate(e.target.value)} />
          </label>
          <div className="grid gap-3 sm:grid-cols-2">
            <label className="text-xs font-medium">Interest
              <select className={select} value={interest} onChange={(e) => setInterest(e.target.value)}>
                {SETTLEMENT_MODES.map(([k, v]) => <option key={k} value={k}>{v}</option>)}
              </select>
            </label>
            <label className="text-xs font-medium">Fees
              <select className={select} value={fees} onChange={(e) => setFees(e.target.value)}>
                {SETTLEMENT_MODES.map(([k, v]) => <option key={k} value={k}>{v}</option>)}
              </select>
            </label>
          </div>

          {error && (
            <div className="flex items-center gap-2 rounded-md border border-destructive/20 bg-destructive/10 px-3 py-2 text-sm text-destructive">
              <AlertCircle className="h-4 w-4 shrink-0" />{error}
            </div>
          )}

          {quote && (
            <div className="rounded-lg border">
              <table className="w-full text-sm">
                <tbody>
                  {[["Principal", quote.principal], ["Interest", quote.interest], ["Fees", quote.fees],
                    ...(Number(quote.penalties) ? [["Penalties", quote.penalties]] : [])].map(([l, v]) => (
                    <tr key={l} className="border-b"><td className="px-3 py-1.5">{l}</td><td className="px-3 py-1.5 text-right tabular-nums">{fmt(v)}</td></tr>
                  ))}
                  <tr className="border-b bg-brand-primary/5 font-bold">
                    <td className="px-3 py-2">Total to pay</td><td className="px-3 py-2 text-right tabular-nums">{fmt(quote.total)}</td>
                  </tr>
                  <tr><td className="px-3 py-1.5 text-xs text-muted-foreground">Not charged</td>
                    <td className="px-3 py-1.5 text-right text-xs text-emerald-600">
                      interest {fmt(quote.interest_waived)} · fees {fmt(quote.fees_waived)}
                    </td></tr>
                </tbody>
              </table>
              <p className="px-3 py-2 text-[11px] text-muted-foreground">Balance today: {fmt(quote.outstanding_now)}</p>
            </div>
          )}
        </div>
        <DialogFooter className="gap-2">
          <Button variant="ghost" onClick={onClose} disabled={!!busy}>Close</Button>
          <Button variant="outline" className="gap-1.5" disabled={!quote || !!busy} onClick={() => printQuote(loan, quote, fmt, fmtDate)}>
            <Printer className="h-3.5 w-3.5" /> Print quote
          </Button>
          <Button onClick={apply} disabled={!quote || !!busy}>
            {(busy === "apply" || busy === "quote") && <Loader2 className="mr-1.5 h-4 w-4 animate-spin" />}Apply settlement
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
