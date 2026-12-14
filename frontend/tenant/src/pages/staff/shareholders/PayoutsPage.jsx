// Shareholders → Payouts: who is due their dividends by a date (each at their own frequency); prepare and pay.
import React, { useCallback, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Checkbox } from "@/components/ui/checkbox";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { ArrowLeft, Loader2, Wallet } from "lucide-react";
import ShareholderService from "@/services/api/ShareholderService";
import { usePermissions } from "@/hooks/permissions/usePermissions";
import {
  ErrorLine, Loading, PageHeader, Pill, brandButton, errText, headRow, shortDate, today, useMoney,
} from "@/components/shareholders/ShareParts";

export default function PayoutsPage() {
  const money = useMoney();
  const navigate = useNavigate();
  const { hasPermission } = usePermissions();
  const canPay = hasPermission("shareholders.pay");
  const [date, setDate] = useState(today());
  const [all, setAll] = useState(false);
  const [due, setDue] = useState(null);
  const [payouts, setPayouts] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  const loadDue = useCallback(() => { setDue(null); ShareholderService.due(date, all).then(setDue).catch((err) => setError(errText(err))); }, [date, all]);
  useEffect(() => { loadDue(); }, [loadDue]);
  useEffect(() => { ShareholderService.payouts().then(setPayouts).catch((err) => setError(errText(err))); }, []);

  const prepare = async () => {
    setBusy(true); setError(null);
    try { const p = await ShareholderService.preparePayout({ pay_date: date, include_not_due: all }); navigate(`/shareholders/payouts/${p.id}`); }
    catch (err) { setError(errText(err)); setBusy(false); }
  };
  const total = (due || []).reduce((s, r) => s + Number(r.owed), 0);

  return (
    <div className="min-h-screen bg-background p-4 sm:p-6">
      <div className="mx-auto max-w-5xl space-y-5">
        <Link to="/shareholders/dividends" className="inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-brand-primary"><ArrowLeft className="h-3.5 w-3.5" />Dividends</Link>
        <PageHeader icon={Wallet} title="Dividend payouts" subtitle="Each owner is paid what they're owed when their payout date comes round" />

        <Card className="border-border shadow-sm"><CardContent className="space-y-3 pt-5">
          <div className="flex flex-wrap items-end gap-3">
            <div className="space-y-1"><p className="text-xs font-semibold">Pay on</p>
              <Input type="date" className="h-9 w-44" value={date} onChange={(e) => setDate(e.target.value)} /></div>
            <label className="flex items-center gap-2 pb-2 text-sm"><Checkbox checked={all} onCheckedChange={(v) => setAll(!!v)} />Include everyone owed, even if not due yet</label>
          </div>
          <ErrorLine>{error}</ErrorLine>
          {!due ? <Loading /> : due.length === 0 ? (
            <p className="py-4 text-sm text-muted-foreground">Nobody is due a payout by {shortDate(date)}.</p>
          ) : (
            <>
              <div className="overflow-x-auto rounded-lg border border-border"><Table>
                <TableHeader><TableRow className={headRow}>
                  <TableHead className="text-white">Shareholder</TableHead>
                  <TableHead className="text-white">Paid</TableHead>
                  <TableHead className="text-white">Due</TableHead>
                  <TableHead className="text-white">By</TableHead>
                  <TableHead className="text-right text-white">Owed</TableHead>
                </TableRow></TableHeader>
                <TableBody>{due.map((r) => (
                  <TableRow key={r.shareholder}>
                    <TableCell><Link to={`/shareholders/${r.shareholder}`} className="font-medium hover:text-brand-primary">{r.shareholder_name}</Link>
                      <p className="text-[11px] text-muted-foreground">{r.holder_no}</p></TableCell>
                    <TableCell className="text-sm">{r.frequency_display}</TableCell>
                    <TableCell className={`text-sm ${r.next_payout_date > date ? "text-muted-foreground" : ""}`}>{shortDate(r.next_payout_date)}</TableCell>
                    <TableCell className="text-sm">{r.payment_method_display}</TableCell>
                    <TableCell className="text-right font-semibold tabular-nums">{money(r.owed)}</TableCell>
                  </TableRow>))}
                </TableBody>
              </Table></div>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="text-sm">{due.length} shareholder(s), <b>{money(total)}</b> in total.</p>
                {canPay && <Button className={brandButton} disabled={busy} onClick={prepare}>{busy && <Loader2 className="mr-1.5 h-4 w-4 animate-spin" />}Prepare payout</Button>}
              </div>
            </>
          )}
        </CardContent></Card>

        <div className="space-y-2">
          <h2 className="text-sm font-semibold">Payouts</h2>
          {!payouts ? <Loading /> : (
            <Card className="overflow-hidden border-border shadow-sm"><CardContent className="p-0">
              {payouts.length === 0 ? <p className="py-8 text-center text-sm text-muted-foreground">None yet.</p> : (
                <div className="overflow-x-auto"><Table>
                  <TableHeader><TableRow className={headRow}>
                    <TableHead className="text-white">Pay date</TableHead>
                    <TableHead className="text-right text-white">Shareholders</TableHead>
                    <TableHead className="text-white">Paid from</TableHead>
                    <TableHead className="text-right text-white">Total</TableHead>
                    <TableHead className="text-white">Status</TableHead>
                  </TableRow></TableHeader>
                  <TableBody>{payouts.map((p) => (
                    <TableRow key={p.id} className="cursor-pointer" onClick={() => navigate(`/shareholders/payouts/${p.id}`)}>
                      <TableCell className="font-medium">{shortDate(p.pay_date)}</TableCell>
                      <TableCell className="text-right tabular-nums">{p.count}</TableCell>
                      <TableCell className="text-sm">{p.method_display || "—"}{p.reference ? ` · ${p.reference}` : ""}</TableCell>
                      <TableCell className="text-right font-semibold tabular-nums">{money(p.total_amount)}</TableCell>
                      <TableCell><Pill status={p.status} label={p.status_display} /></TableCell>
                    </TableRow>))}
                  </TableBody>
                </Table></div>
              )}
            </CardContent></Card>
          )}
        </div>
      </div>
    </div>
  );
}
