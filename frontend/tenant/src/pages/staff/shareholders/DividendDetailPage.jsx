// One dividend: how it splits between the owners; approve or cancel it.
import React, { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { ArrowLeft, CheckCircle2, Coins, Pencil, Printer } from "lucide-react";
import ShareholderService from "@/services/api/ShareholderService";
import { usePermissions } from "@/hooks/permissions/usePermissions";
import { DeclarationDialog } from "@/pages/staff/shareholders/DividendsPage";
import {
  ErrorLine, Loading, PageHeader, Pill, SummaryStrip, brandButton, errText, headRow, pct, shares, shortDate, useMoney,
} from "@/components/shareholders/ShareParts";

export default function DividendDetailPage() {
  const { id } = useParams();
  const money = useMoney();
  const { hasPermission } = usePermissions();
  const canApprove = hasPermission("shareholders.approve");
  const [d, setD] = useState(null);
  const [editing, setEditing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const load = useCallback(() => ShareholderService.declaration(id).then(setD).catch((err) => setError(errText(err))), [id]);
  useEffect(() => { load(); }, [load]);

  const act = async (action) => {
    const q = action === "approve"
      ? `Approve "${d.title}"? ${money(d.total_amount)} becomes owed to ${d.allocations.length} shareholder(s) and is posted to the books.`
      : `Cancel "${d.title}"?`;
    if (!window.confirm(q)) return;
    setBusy(true); setError(null);
    try { setD(await ShareholderService.declarationAction(id, action)); } catch (err) { setError(errText(err)); }
    setBusy(false);
  };

  if (!d) return error ? <div className="p-6"><ErrorLine>{error}</ErrorLine></div> : <Loading />;
  return (
    <div className="min-h-screen bg-background p-4 sm:p-6">
      <div className="mx-auto max-w-5xl space-y-5">
        <Link to="/shareholders/dividends" className="inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-brand-primary print:hidden"><ArrowLeft className="h-3.5 w-3.5" />Dividends</Link>
        <PageHeader icon={Coins} title={d.title} subtitle={`Profits ${shortDate(d.period_start)} → ${shortDate(d.period_end)} · holdings on ${shortDate(d.record_date)}`}>
          <Pill status={d.status} label={d.status_display} />
          <Button size="sm" variant="outline" className="h-9 print:hidden" onClick={() => window.print()}><Printer className="mr-1.5 h-3.5 w-3.5" />Print</Button>
          {canApprove && d.status === "draft" && <>
            <Button size="sm" variant="outline" className="h-9 print:hidden" onClick={() => setEditing(true)}><Pencil className="mr-1.5 h-3.5 w-3.5" />Edit</Button>
            <Button size="sm" variant="outline" className="h-9 print:hidden" disabled={busy} onClick={() => act("cancel")}>Cancel</Button>
            <Button size="sm" className={`h-9 print:hidden ${brandButton}`} disabled={busy || !d.allocations.length} onClick={() => act("approve")}><CheckCircle2 className="mr-1.5 h-4 w-4" />Approve</Button>
          </>}
          {canApprove && d.status === "approved" && (
            <Button size="sm" variant="outline" className="h-9 text-red-600 print:hidden" disabled={busy} onClick={() => act("cancel")}>Cancel dividend</Button>
          )}
        </PageHeader>
        <ErrorLine>{error}</ErrorLine>
        <SummaryStrip items={[
          { label: "Shared out", value: money(d.total_amount), tone: "brand" },
          { label: "Shares counted", value: shares(d.total_shares) },
          { label: "Per share", value: money(d.per_share) },
          { label: "Shareholders", value: d.allocations.length },
        ]} />
        {d.status === "draft" && (
          <p className="text-sm text-muted-foreground">A draft: holdings and amounts are worked out again whenever it's edited, and frozen when it's approved.</p>
        )}
        {d.approved_at && <p className="text-xs text-muted-foreground">Approved {shortDate(d.approved_at)}{d.approved_by_name ? ` by ${d.approved_by_name}` : ""}.</p>}
        {d.notes && <p className="whitespace-pre-line rounded-md bg-muted px-3 py-2 text-sm">{d.notes}</p>}
        <Card className="overflow-hidden border-border shadow-sm"><CardContent className="p-0">
          {d.allocations.length === 0 ? <p className="py-10 text-center text-sm text-muted-foreground">Nobody held shares on {shortDate(d.record_date)}.</p> : (
            <div className="overflow-x-auto"><Table>
              <TableHeader><TableRow className={headRow}>
                <TableHead className="text-white">Shareholder</TableHead>
                <TableHead className="text-right text-white">Shares</TableHead>
                <TableHead className="text-right text-white">Share</TableHead>
                <TableHead className="text-white">Paid</TableHead>
                <TableHead className="text-right text-white">Amount</TableHead>
              </TableRow></TableHeader>
              <TableBody>{d.allocations.map((a) => (
                <TableRow key={a.id}>
                  <TableCell><Link to={`/shareholders/${a.shareholder}`} className="font-medium hover:text-brand-primary">{a.shareholder_name}</Link>
                    <p className="text-[11px] text-muted-foreground">{a.holder_no}</p></TableCell>
                  <TableCell className="text-right tabular-nums">{shares(a.shares)}</TableCell>
                  <TableCell className="text-right tabular-nums">{pct(a.percent)}</TableCell>
                  <TableCell className="text-sm">{a.payout_frequency}</TableCell>
                  <TableCell className="text-right font-semibold tabular-nums">{money(a.amount)}</TableCell>
                </TableRow>))}
              </TableBody>
            </Table></div>
          )}
        </CardContent></Card>
      </div>
      {editing && <DeclarationDialog declaration={d} onClose={() => setEditing(false)} onSaved={(x) => { setEditing(false); setD(x); }} />}
    </div>
  );
}
