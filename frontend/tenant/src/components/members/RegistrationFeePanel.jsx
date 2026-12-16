/**
 * A client's registration fee: where it stands (paid / unpaid / with their
 * first loan), the payments recorded, and a form to record one — each payment
 * is booked as income (members.services.registration_fee). When Settings →
 * Financial allows "Either", staff can switch the client between paying
 * upfront and through their first loan.
 *
 * canReceive (members.registration_fee) gates recording a payment; canEdit
 * (members.change) gates switching how the client pays. Settings can hold
 * the fee until KYC is verified, and make the payment activate the client.
 */
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Loader2, Printer, ReceiptText } from "lucide-react";
import { cn } from "@/lib/utils";
import { useLocalization } from "@/contexts/localization/LocalizationContext";
import MemberService from "@/services/api/MemberService";

const input = "w-full h-9 rounded-lg border border-border bg-card px-2.5 text-sm text-foreground focus:outline-none focus:ring-2 focus:ring-brand-primary/20 focus:border-brand-primary/40";
const METHOD = { MPESA: "Mobile money", BANK: "Bank", CASH: "Cash" };
const today = () => new Date().toISOString().slice(0, 10);

const STATE = {
  paid:       { label: "Paid",            cls: "text-brand-primary" },
  unpaid:     { label: "Not paid",        cls: "text-red-600" },
  owing_loan: { label: "With first loan", cls: "text-foreground" },
  in_loan:    { label: "On a loan",       cls: "text-foreground" },
};

export default function RegistrationFeePanel({ memberId, sym: symProp, canEdit = true, canReceive = canEdit, onChanged }) {
  const { currencySymbol } = useLocalization();
  const sym = symProp || currencySymbol;
  const [fee, setFee] = useState(null);
  const [loading, setLoading] = useState(true);
  const [form, setForm] = useState(null);       // null = closed
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let live = true;
    MemberService.getRegistrationFee(memberId)
      .then((d) => live && setFee(d))
      .catch(() => live && setFee(null))
      .finally(() => live && setLoading(false));
    return () => { live = false; };
  }, [memberId]);

  const done = (data) => { setFee(data); setForm(null); setError(""); onChanged?.(data); };
  const fail = (e) => setError(e?.response?.data?.detail || "Couldn't save. Try again.");

  const submit = async () => {
    setSaving(true); setError("");
    try {
      done(await MemberService.recordRegistrationFee(memberId, {
        amount: form.amount, method: form.method, receipt: form.receipt.trim(),
        received_on: form.received_on || null,
      }));
    } catch (e) { fail(e); } finally { setSaving(false); }
  };

  const setMode = async (mode) => {
    setSaving(true); setError("");
    try { done(await MemberService.recordRegistrationFee(memberId, { mode })); }
    catch (e) { fail(e); } finally { setSaving(false); }
  };

  if (loading) return <div className="flex items-center gap-2 p-4 text-sm text-muted-foreground"><Loader2 className="h-4 w-4 animate-spin" /> Loading registration fee…</div>;
  if (!fee) return null;   // no registration fee in Settings

  const money = (v) => `${sym} ${Number(v || 0).toLocaleString()}`;
  const st = STATE[fee.state] || STATE.unpaid;
  const canPayNow = fee.state === "unpaid" || (fee.state === "owing_loan" && fee.collection === "either");
  const canPay = canPayNow && canReceive && !fee.waiting_for_kyc;
  const canSwitch = canEdit && fee.collection === "either" && fee.state === "unpaid" && !Number(fee.received);

  return (
    <div className="rounded-2xl border border-border bg-card shadow-sm overflow-hidden">
      <div className="flex h-11 items-center justify-between gap-2 px-4 border-b border-border bg-muted/70">
        <p className="flex items-center gap-2 text-xs font-bold text-muted-foreground capitalize tracking-wide">
          <ReceiptText className="h-3.5 w-3.5 text-brand-primary dark:text-brand-secondary" />
          Registration fee
        </p>
        <span className={cn("text-xs font-semibold", st.cls)}>{st.label}</span>
      </div>
      <div className="p-4 space-y-3">
      <p className="text-sm font-semibold text-foreground">{money(fee.amount)}</p>

      {/* Where it stands — only when there's no payment line to show */}
      <p className="-mt-2 text-xs text-muted-foreground empty:hidden">
        {fee.state === "paid" && !fee.payments.length && (fee.loan ? `Collected through loan ${fee.loan.ref}.` : "Marked as paid.")}
        {fee.state === "unpaid" && Number(fee.received) > 0 && `${money(fee.outstanding)} still owed.`}
        {fee.state === "owing_loan" && "Taken with their first loan."}
        {fee.state === "in_loan" && fee.loan && (
          <>On loan <Link to={`/loan-applications/${fee.loan.id}`} className="font-semibold text-brand-primary hover:underline">{fee.loan.ref}</Link>
            {fee.loan.deducted ? " — deducted from the payout." : fee.loan.placement === "spread"
              ? " — spread across the installments." : " — with the first installment."}</>
        )}
      </p>

      {/* Payments */}
      {fee.payments.length > 0 && (
        <div className="-mt-2 space-y-0.5 text-xs text-muted-foreground">
          {fee.payments.map((p) => (
            <p key={p.id} className="flex items-center gap-2">
              <span className="truncate">
                {fee.payments.length > 1 && <span className="font-medium text-foreground">{money(p.amount)} · </span>}
                {METHOD[p.method] || p.method}{p.receipt ? ` · ${p.receipt}` : ""} · {p.received_on}
                {p.recorded_by ? ` · ${p.recorded_by}` : ""}
              </span>
              <Link to={`/members/${memberId}/registration-fee/${p.id}/receipt`} title="Print receipt"
                    className="inline-flex shrink-0 items-center gap-1 font-semibold text-brand-primary hover:underline dark:text-brand-secondary">
                <Printer className="h-3.5 w-3.5" /> Receipt
              </Link>
            </p>
          ))}
        </div>
      )}

      {/* Actions */}
      {fee.waiting_for_kyc && (
        <p className="text-xs text-muted-foreground">Verify KYC first — the fee is taken only after KYC.</p>
      )}
      {!form && (canPay || canSwitch) && (
        <div className="flex flex-wrap gap-2">
          {canPay && (
            <button type="button" disabled={saving}
              onClick={() => setForm({ amount: "", method: "MPESA", receipt: "", received_on: today() })}
              className="h-8 rounded-lg bg-brand-primary px-3 text-xs font-semibold text-white hover:bg-brand-primary/90 disabled:opacity-60">
              Record payment
            </button>
          )}
          {canSwitch && (
            <button type="button" disabled={saving} onClick={() => setMode("loan")}
              className="h-8 rounded-lg border border-border px-3 text-xs font-semibold text-foreground hover:bg-accent disabled:opacity-60">
              Take it with the first loan instead
            </button>
          )}
        </div>
      )}

      {form && (
        <div className="rounded-lg border border-border p-3 space-y-3">
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="space-y-1">
              <label className="text-xs font-semibold text-muted-foreground">Amount ({sym})</label>
              <input className={input} type="number" min="0" step="0.01" value={form.amount}
                placeholder="Make payment"
                onChange={(e) => setForm({ ...form, amount: e.target.value })} />
            </div>
            <div className="space-y-1">
              <label className="text-xs font-semibold text-muted-foreground">Date received</label>
              <input className={input} type="date" max={today()} value={form.received_on}
                onChange={(e) => setForm({ ...form, received_on: e.target.value })} />
            </div>
            <div className="space-y-1">
              <label className="text-xs font-semibold text-muted-foreground">Paid by</label>
              <select className={input} value={form.method} onChange={(e) => setForm({ ...form, method: e.target.value })}>
                <option value="MPESA">MTN Mobile Money</option>
                <option value="AIRTEL">Airtel Money</option>
                <option value="CASH">Cash</option>
                <option value="BANK">Bank</option>
              </select>
            </div>
            <div className="space-y-1">
              <label className="text-xs font-semibold text-muted-foreground">
                {form.method === "CASH" ? "Receipt no. (optional)" : "Transaction code"}
              </label>
              <input className={input} maxLength={100} value={form.receipt}
                onChange={(e) => setForm({ ...form, receipt: e.target.value.toUpperCase() })} />
            </div>
          </div>
          {fee.activates && (
            <p className="text-xs text-muted-foreground">Paying the full fee activates the client and sends their login.</p>
          )}
          <div className="flex justify-end gap-2">
            <button type="button" onClick={() => { setForm(null); setError(""); }} disabled={saving}
              className="h-8 rounded-lg px-3 text-xs font-semibold text-muted-foreground hover:text-foreground">Cancel</button>
            <button type="button" onClick={submit} disabled={saving || !(Number(form.amount) > 0)}
              className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-brand-primary px-3 text-xs font-semibold text-white hover:bg-brand-primary/90 disabled:opacity-60">
              {saving && <Loader2 className="h-3.5 w-3.5 animate-spin" />} Save payment
            </button>
          </div>
        </div>
      )}

      {canEdit && fee.state === "owing_loan" && fee.collection === "either" && !form && (
        <button type="button" disabled={saving} onClick={() => setMode("upfront")}
          className="text-xs font-semibold text-muted-foreground hover:text-foreground">
          Switch back to paying upfront
        </button>
      )}

      {error && <p className="text-xs font-semibold text-red-600">{error}</p>}
      </div>
    </div>
  );
}
