// Shareholders → Dividends: declare a pool of profit, split by holdings on the record date, then approve it.
import React, { useCallback, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Coins, Plus, Wallet } from "lucide-react";
import ShareholderService from "@/services/api/ShareholderService";
import { usePermissions } from "@/hooks/permissions/usePermissions";
import {
  ErrorLine, Loading, PageHeader, Pill, brandButton, errText, headRow, shares, shortDate, today, useMoney,
} from "@/components/shareholders/ShareParts";

const monthBounds = () => {
  const d = new Date();
  const first = new Date(d.getFullYear(), d.getMonth() - 1, 1);
  const last = new Date(d.getFullYear(), d.getMonth(), 0);
  const iso = (x) => `${x.getFullYear()}-${String(x.getMonth() + 1).padStart(2, "0")}-${String(x.getDate()).padStart(2, "0")}`;
  return [iso(first), iso(last), first.toLocaleDateString("en-GB", { month: "long", year: "numeric" })];
};

export function DeclarationDialog({ declaration, onClose, onSaved }) {
  const [start, end, label] = monthBounds();
  const [form, setForm] = useState(declaration ? {
    title: declaration.title, period_start: declaration.period_start, period_end: declaration.period_end,
    record_date: declaration.record_date, total_amount: declaration.total_amount, notes: declaration.notes,
  } : { title: `Dividend for ${label}`, period_start: start, period_end: end, record_date: end, total_amount: "", notes: "" });
  const [profit, setProfit] = useState(undefined);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const money = useMoney();
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));

  useEffect(() => {
    if (!form.period_start || !form.period_end) return;
    ShareholderService.profit(form.period_start, form.period_end).then((r) => setProfit(r.net_profit)).catch(() => setProfit(null));
  }, [form.period_start, form.period_end]);

  const submit = async (e) => {
    e.preventDefault(); setBusy(true); setError(null);
    try {
      const d = declaration ? await ShareholderService.updateDeclaration(declaration.id, form) : await ShareholderService.addDeclaration(form);
      onSaved(d);
    } catch (err) { setError(errText(err)); setBusy(false); }
  };

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-w-lg">
        <DialogHeader><DialogTitle>{declaration ? "Edit dividend" : "Declare a dividend"}</DialogTitle>
          <DialogDescription>The amount is shared out by the shares each owner held on the record date. It's a draft until approved.</DialogDescription></DialogHeader>
        <form onSubmit={submit} className="space-y-3">
          <div className="space-y-1.5"><Label>Name</Label><Input value={form.title} onChange={set("title")} required maxLength={150} /></div>
          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1.5"><Label>Profits from</Label><Input type="date" value={form.period_start} onChange={set("period_start")} required /></div>
            <div className="space-y-1.5"><Label>to</Label><Input type="date" value={form.period_end} onChange={set("period_end")} required /></div>
          </div>
          {profit !== undefined && (
            <p className="rounded-md bg-muted px-3 py-2 text-sm">
              {profit === null ? "Accounting is off, so there's no profit figure to go by."
                : <>Net profit in the books for these dates: <b>{money(profit)}</b>
                  {Number(profit) > 0 && <button type="button" className="ml-2 text-xs font-semibold text-brand-primary underline"
                                                 onClick={() => setForm((f) => ({ ...f, total_amount: profit }))}>Use it</button>}</>}
            </p>
          )}
          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1.5"><Label>Amount to share out</Label><Input type="number" min="0.01" step="0.01" value={form.total_amount} onChange={set("total_amount")} required /></div>
            <div className="space-y-1.5"><Label>Record date</Label><Input type="date" value={form.record_date} onChange={set("record_date")} required max={today()} /></div>
          </div>
          <div className="space-y-1.5"><Label>Notes <span className="font-normal text-muted-foreground">(optional, e.g. board resolution)</span></Label>
            <Textarea rows={2} value={form.notes} onChange={set("notes")} /></div>
          <ErrorLine>{error}</ErrorLine>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={onClose}>Cancel</Button>
            <Button type="submit" disabled={busy} className={brandButton}>{declaration ? "Save" : "Work it out"}</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

export default function DividendsPage() {
  const money = useMoney();
  const navigate = useNavigate();
  const { hasPermission } = usePermissions();
  const canApprove = hasPermission("shareholders.approve");
  const [rows, setRows] = useState(null);
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState(null);
  const load = useCallback(() => ShareholderService.declarations().then(setRows).catch((err) => setError(errText(err))), []);
  useEffect(() => { load(); }, [load]);

  return (
    <div className="min-h-screen bg-background p-4 sm:p-6">
      <div className="mx-auto max-w-5xl space-y-5">
        <PageHeader icon={Coins} title="Dividends" subtitle="Profit shared out to the owners by their shareholding">
          <Button asChild size="sm" variant="outline" className="h-9"><Link to="/shareholders/payouts"><Wallet className="mr-1.5 h-4 w-4" />Payouts</Link></Button>
          {canApprove && <Button size="sm" className={`h-9 ${brandButton}`} onClick={() => setCreating(true)}><Plus className="mr-1.5 h-4 w-4" />Declare a dividend</Button>}
        </PageHeader>
        <p className="text-sm text-muted-foreground">
          Approving a dividend makes each owner's share owed to them. It's then paid at each owner's own pace (weekly, monthly,
          quarterly or annually) from <Link to="/shareholders/payouts" className="text-brand-primary underline">Payouts</Link>.
        </p>
        <ErrorLine>{error}</ErrorLine>
        {!rows ? <Loading /> : (
          <Card className="overflow-hidden border-border shadow-sm"><CardContent className="p-0">
            {rows.length === 0 ? <p className="py-10 text-center text-sm text-muted-foreground">No dividends declared yet.</p> : (
              <div className="overflow-x-auto"><Table>
                <TableHeader><TableRow className={headRow}>
                  <TableHead className="text-white">Dividend</TableHead>
                  <TableHead className="text-white">Profits from</TableHead>
                  <TableHead className="text-white">Record date</TableHead>
                  <TableHead className="text-right text-white">Shares</TableHead>
                  <TableHead className="text-right text-white">Amount</TableHead>
                  <TableHead className="text-white">Status</TableHead>
                </TableRow></TableHeader>
                <TableBody>{rows.map((d) => (
                  <TableRow key={d.id} className="cursor-pointer" onClick={() => navigate(`/shareholders/dividends/${d.id}`)}>
                    <TableCell className="font-medium">{d.title}</TableCell>
                    <TableCell className="whitespace-nowrap text-sm">{shortDate(d.period_start)} → {shortDate(d.period_end)}</TableCell>
                    <TableCell className="text-sm">{shortDate(d.record_date)}</TableCell>
                    <TableCell className="text-right tabular-nums">{shares(d.total_shares)}</TableCell>
                    <TableCell className="text-right font-semibold tabular-nums">{money(d.total_amount)}</TableCell>
                    <TableCell><Pill status={d.status} label={d.status_display} /></TableCell>
                  </TableRow>))}
                </TableBody>
              </Table></div>
            )}
          </CardContent></Card>
        )}
      </div>
      {creating && <DeclarationDialog onClose={() => setCreating(false)} onSaved={(d) => navigate(`/shareholders/dividends/${d.id}`)} />}
    </div>
  );
}
