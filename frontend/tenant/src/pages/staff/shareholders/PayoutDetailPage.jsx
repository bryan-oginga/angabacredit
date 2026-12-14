// One dividend payout: who gets what and where; download the list, then mark it paid.
import React, { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { ArrowLeft, CheckCircle2, Download, Loader2, Wallet, X } from "lucide-react";
import ShareholderService from "@/services/api/ShareholderService";
import { usePermissions } from "@/hooks/permissions/usePermissions";
import {
  ErrorLine, Loading, PageHeader, Pill, brandButton, errText, headRow, selectClass, shortDate, useMoney,
} from "@/components/shareholders/ShareParts";

function PayDialog({ payout, onClose, onDone }) {
  const [options, setOptions] = useState(null);
  const [form, setForm] = useState({ method: "bank", pay_date: payout.pay_date, reference: "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const money = useMoney();
  useEffect(() => { ShareholderService.options().then(setOptions).catch(() => {}); }, []);
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));
  const submit = async (e) => {
    e.preventDefault(); setBusy(true); setError(null);
    try { onDone(await ShareholderService.payoutAction(payout.id, "pay", form)); } catch (err) { setError(errText(err)); setBusy(false); }
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-w-md">
        <DialogHeader><DialogTitle>Mark paid</DialogTitle>
          <DialogDescription>Only once the money has actually gone out: {money(payout.total_amount)} to {payout.payments.length} shareholder(s).</DialogDescription></DialogHeader>
        <form onSubmit={submit} className="space-y-3">
          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1.5"><Label>Paid on</Label><Input type="date" value={form.pay_date} onChange={set("pay_date")} required /></div>
            <div className="space-y-1.5"><Label>Paid from</Label>
              <select className={selectClass} value={form.method} onChange={set("method")}>
                {(options?.methods || [{ value: "bank", label: "Bank transfer" }]).map((m) => <option key={m.value} value={m.value}>{m.label}</option>)}
              </select></div>
          </div>
          <div className="space-y-1.5"><Label>Reference <span className="font-normal text-muted-foreground">(optional)</span></Label><Input value={form.reference} onChange={set("reference")} /></div>
          <p className="text-[11px] text-muted-foreground">Each shareholder's next payout date moves on by their frequency.</p>
          <ErrorLine>{error}</ErrorLine>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={onClose}>Cancel</Button>
            <Button type="submit" disabled={busy} className={brandButton}>{busy && <Loader2 className="mr-1.5 h-4 w-4 animate-spin" />}Mark paid</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

export default function PayoutDetailPage() {
  const { id } = useParams();
  const money = useMoney();
  const { hasPermission } = usePermissions();
  const canPay = hasPermission("shareholders.pay");
  const [p, setP] = useState(null);
  const [paying, setPaying] = useState(false);
  const [error, setError] = useState(null);
  const load = useCallback(() => ShareholderService.payout(id).then(setP).catch((err) => setError(errText(err))), [id]);
  useEffect(() => { load(); }, [load]);

  const remove = async (x) => {
    if (!window.confirm(`Take ${x.shareholder_name} off this payout? They stay owed ${money(x.amount)}.`)) return;
    try { setP(await ShareholderService.removePayment(x.id)); } catch (err) { setError(errText(err)); }
  };
  const cancel = async () => {
    if (!window.confirm("Cancel this payout? Nobody's balance changes.")) return;
    try { setP(await ShareholderService.payoutAction(id, "cancel")); } catch (err) { setError(errText(err)); }
  };

  if (!p) return error ? <div className="p-6"><ErrorLine>{error}</ErrorLine></div> : <Loading />;
  const draft = p.status === "draft";
  return (
    <div className="min-h-screen bg-background p-4 sm:p-6">
      <div className="mx-auto max-w-5xl space-y-5">
        <Link to="/shareholders/payouts" className="inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-brand-primary"><ArrowLeft className="h-3.5 w-3.5" />Payouts</Link>
        <PageHeader icon={Wallet} title={`Dividend payout · ${shortDate(p.pay_date)}`}
                    subtitle={`${p.payments.length} shareholder(s) · ${money(p.total_amount)}${p.paid_at ? ` · paid from ${p.method_display}${p.reference ? ` (${p.reference})` : ""}` : ""}`}>
          <Pill status={p.status} label={p.status_display} />
          <Button size="sm" variant="outline" className="h-9" onClick={() => ShareholderService.exportPayout(id, `dividend-payout-${p.pay_date}.csv`)}>
            <Download className="mr-1.5 h-3.5 w-3.5" />Payment list (CSV)
          </Button>
          {canPay && draft && <>
            <Button size="sm" variant="outline" className="h-9" onClick={cancel}>Cancel</Button>
            <Button size="sm" className={`h-9 ${brandButton}`} disabled={!p.payments.length} onClick={() => setPaying(true)}><CheckCircle2 className="mr-1.5 h-4 w-4" />Mark paid</Button>
          </>}
        </PageHeader>
        <ErrorLine>{error}</ErrorLine>
        {draft && <p className="text-sm text-muted-foreground">Pay each person below by the method shown, then mark the payout paid.</p>}
        <Card className="overflow-hidden border-border shadow-sm"><CardContent className="p-0">
          {p.payments.length === 0 ? <p className="py-10 text-center text-sm text-muted-foreground">Nobody on this payout.</p> : (
            <div className="overflow-x-auto"><Table>
              <TableHeader><TableRow className={headRow}>
                <TableHead className="text-white">Shareholder</TableHead>
                <TableHead className="text-white">Paid</TableHead>
                <TableHead className="text-white">Pay to</TableHead>
                <TableHead className="text-right text-white">Amount</TableHead>
                {canPay && draft && <TableHead />}
              </TableRow></TableHeader>
              <TableBody>{p.payments.map((x) => (
                <TableRow key={x.id}>
                  <TableCell><Link to={`/shareholders/${x.shareholder}`} className="font-medium hover:text-brand-primary">{x.shareholder_name}</Link>
                    <p className="text-[11px] text-muted-foreground">{x.holder_no}</p></TableCell>
                  <TableCell className="text-sm">{x.frequency_display}<p className="text-[11px] text-muted-foreground">due {shortDate(x.due_date)}</p></TableCell>
                  <TableCell className="text-sm">{x.payment_method_display}<p className="text-[11px] text-muted-foreground">{x.pay_to}</p></TableCell>
                  <TableCell className="text-right font-semibold tabular-nums">{money(x.amount)}</TableCell>
                  {canPay && draft && <TableCell className="text-right">
                    <Button size="sm" variant="ghost" className="h-7 px-2 text-red-600" aria-label="Take off this payout" onClick={() => remove(x)}><X className="h-3.5 w-3.5" /></Button>
                  </TableCell>}
                </TableRow>))}
              </TableBody>
            </Table></div>
          )}
        </CardContent></Card>
      </div>
      {paying && <PayDialog payout={p} onClose={() => setPaying(false)} onDone={(x) => { setPaying(false); setP(x); }} />}
    </div>
  );
}
