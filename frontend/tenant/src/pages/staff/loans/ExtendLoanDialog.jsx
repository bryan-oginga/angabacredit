import { useEffect, useState } from "react";
import { CalendarPlus, Loader2 } from "lucide-react";
import LoanService from "@/services/api/LoanService";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";

/* Extend the loan's term on the client's request: e.g. 15 days at 15% → 30 days at 30%.
   The disbursement date stays; the due date and interest change. */
export default function ExtendLoanDialog({ loan, open, onClose, onDone, fmt, fmtDate }) {
  const product = loan?.loan_product || {};
  const [days, setDays] = useState("");
  const [rate, setRate] = useState("");
  const [preview, setPreview] = useState(null);
  const [error, setError] = useState(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!open) return;
    setDays(product.extension_days ? String(product.extension_days) : "");
    setRate(product.extension_rate != null ? String(Number(product.extension_rate)) : "");
    setPreview(null); setError(null);
  }, [open]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!open || !Number(days) || rate === "") { setPreview(null); return undefined; }
    const t = setTimeout(() => {
      LoanService.previewExtension(loan.id, { days, rate })
        .then((p) => { setPreview(p); setError(null); })
        .catch((e) => { setPreview(null); setError(e?.response?.data?.detail || "Can't extend this loan."); });
    }, 300);
    return () => clearTimeout(t);
  }, [open, days, rate, loan?.id]);

  const save = async () => {
    setSaving(true); setError(null);
    try {
      await LoanService.extendLoan(loan.id, { days, rate });
      onDone?.(); onClose();
    } catch (e) {
      setError(e?.response?.data?.detail || "Could not extend the loan.");
    } finally { setSaving(false); }
  };

  return (
    <Dialog open={open} onOpenChange={(v) => !v && !saving && onClose()}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <CalendarPlus className="h-4 w-4 text-brand-primary dark:text-brand-secondary" /> Extend term
          </DialogTitle>
          <DialogDescription>
            For a client who asks for more days. The disbursement date stays; the due date and the interest
            for the whole term change. Payments already made stay applied.
          </DialogDescription>
        </DialogHeader>
        <div className="grid grid-cols-2 gap-3">
          <label className="text-xs font-medium">New term (days)
            <Input className="mt-1" type="number" min="1" value={days} onChange={(e) => setDays(e.target.value)} />
          </label>
          <label className="text-xs font-medium">Rate for the term (%)
            <Input className="mt-1" type="number" min="0" step="0.01" value={rate} onChange={(e) => setRate(e.target.value)} />
          </label>
        </div>
        {preview && (
          <div className="rounded-lg border border-border px-3 py-2 text-sm space-y-0.5">
            <p>Due <b>{fmtDate(preview.due_date)}</b> (was {fmtDate(loan.due_date)})</p>
            <p>Interest <b>{fmt(preview.interest)}</b>, total <b>{fmt(preview.total)}</b> before payments</p>
          </div>
        )}
        {error && <p className="text-xs text-red-600">{error}</p>}
        <DialogFooter>
          <Button variant="ghost" onClick={onClose} disabled={saving}>Cancel</Button>
          <Button onClick={save} disabled={saving || !preview} className="bg-brand-primary text-white">
            {saving && <Loader2 className="h-3.5 w-3.5 animate-spin" />} Extend
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
