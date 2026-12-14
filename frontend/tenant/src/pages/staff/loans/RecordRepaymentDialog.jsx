import { useState } from "react";
import { Loader2 } from "lucide-react";
import LoanService from "@/services/api/LoanService";
import { useLocalization } from "@/contexts/localization/LocalizationContext";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { AmountInput } from "@/components/ui/amount-input";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";

const todayISO = () => new Date().toLocaleDateString("en-CA");
const field = "mt-1 w-full rounded-md border border-input bg-background px-2 py-2 text-sm";

/* Record a repayment from a list of loans. Mount it only while open, so it starts blank.
   loan: { id, ref, client, outstanding }. onDone(message) after it posts. */
export default function RecordRepaymentDialog({ loan, fmt, onClose, onDone }) {
  const { countryCode } = useLocalization();
  const [form, setForm] = useState({ amount: "", payment_date: todayISO(), payment_method: "mpesa", reference: "" });
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(null);
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));
  const over = Number(form.amount) > Number(loan.outstanding || 0);

  const save = async () => {
    setSaving(true); setError(null);
    try {
      const r = await LoanService.recordRepayment(loan.id, form);
      onDone(r.pending_approval
        ? `Repayment for ${loan.client} recorded. It posts once approved.`
        : r.is_closed ? `Repayment recorded. ${loan.ref} is fully paid.`
        : `Repayment recorded. ${loan.client} now owes ${fmt(Number(r.outstanding_balance))}.`);
    } catch (e) {
      const d = e?.response?.data;
      setError(d?.detail || (d && typeof d === "object" ? Object.values(d).flat().join(" ") : "Could not record the repayment."));
      setSaving(false);
    }
  };

  return (
    <Dialog open onOpenChange={(v) => !v && !saving && onClose()}>
      <DialogContent className="max-w-md">
        <DialogHeader>
          <DialogTitle>Record repayment</DialogTitle>
          <DialogDescription>{loan.client} · {loan.ref} · owes {fmt(Number(loan.outstanding || 0))}</DialogDescription>
        </DialogHeader>
        <div className="space-y-3">
          <label className="block text-xs font-medium">Amount
            <AmountInput className="mt-1" step="0.01" min="0.01" value={form.amount} onChange={set("amount")} />
          </label>
          {over && <p className="text-xs text-amber-700">More than is owed. The extra is credited to the client.</p>}
          <div className="grid grid-cols-2 gap-3">
            <label className="block text-xs font-medium">Paid by
              <select className={field} value={form.payment_method} onChange={set("payment_method")}>
                <option value="mpesa">{countryCode === "KE" ? "M-Pesa / mobile money" : "MTN Mobile Money"}</option>
                <option value="airtel">Airtel Money</option>
                <option value="bank">Bank</option>
                <option value="cash">Cash</option>
              </select>
            </label>
            <label className="block text-xs font-medium">Payment date
              <Input className="mt-1" type="date" max={todayISO()} value={form.payment_date} onChange={set("payment_date")} />
            </label>
          </div>
          <label className="block text-xs font-medium">{form.payment_method === "mpesa" ? "Transaction code" : "Reference"}
            <Input className="mt-1" value={form.reference} onChange={set("reference")} />
          </label>
          {error && <p className="text-sm text-destructive">{error}</p>}
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={onClose} disabled={saving}>Cancel</Button>
          <Button onClick={save} disabled={saving || !(Number(form.amount) > 0) || !form.payment_date}>
            {saving && <Loader2 className="mr-1 h-4 w-4 animate-spin" />}Record repayment
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
