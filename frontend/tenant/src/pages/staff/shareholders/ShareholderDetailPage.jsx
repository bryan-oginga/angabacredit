// One shareholder: their holding, dividends and payouts, share movements, details and portal login.
import React, { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { ArrowLeft, ArrowRightLeft, Coins, IdCard, KeyRound, Loader2, Pencil, PieChart, Printer, ScrollText } from "lucide-react";
import ShareholderService from "@/services/api/ShareholderService";
import { usePermissions } from "@/hooks/permissions/usePermissions";
import { DetailTabs, useTabParam } from "@/components/detail/DetailTabs";
import {
  ErrorLine, FREQ_HINT, Loading, PageHeader, Pill, SummaryStrip, brandButton, errText, headRow, pct, selectClass,
  shareText, shares, shortDate, today, useMoney,
} from "@/components/shareholders/ShareParts";

function Row({ label, children }) {
  return (
    <div className="flex justify-between gap-4 border-b border-border py-2 text-sm last:border-0">
      <span className="text-muted-foreground">{label}</span><span className="text-right font-medium">{children || "—"}</span>
    </div>
  );
}

function MovementDialog({ holder, onClose, onSaved }) {
  const [options, setOptions] = useState(null);
  const [form, setForm] = useState({ kind: "issue", date: today(), shares: "", price_per_share: "", method: "bank",
    to_shareholder: "", certificate_no: "", reference: "", note: "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const money = useMoney();
  useEffect(() => {
    ShareholderService.options().then((o) => { setOptions(o); setForm((f) => ({ ...f, price_per_share: o.settings.par_value })); })
      .catch((err) => setError(errText(err)));
  }, []);
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));
  const submit = async (e) => {
    e.preventDefault(); setBusy(true); setError(null);
    try { onSaved(await ShareholderService.shareMovement(holder.id, { ...form, to_shareholder: form.to_shareholder || null })); }
    catch (err) { setError(errText(err)); setBusy(false); }
  };
  const total = Number(form.shares || 0) * Number(form.price_per_share || 0);
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-w-lg">
        <DialogHeader><DialogTitle>Shares: {holder.name}</DialogTitle>
          <DialogDescription>Holds {shares(holder.statement.shares)} shares now.</DialogDescription></DialogHeader>
        {!options ? <Loading /> : (
          <form onSubmit={submit} className="space-y-3">
            <div className="grid grid-cols-3 gap-1 rounded-lg bg-muted p-1">
              {[["issue", "Issue new shares"], ["transfer", "Transfer to…"], ["buyback", "Company buys back"]].map(([k, l]) => (
                <button key={k} type="button" onClick={() => setForm((f) => ({ ...f, kind: k }))}
                        className={`rounded-md px-2 py-1.5 text-xs font-semibold ${form.kind === k ? "bg-card shadow-sm" : "text-muted-foreground"}`}>{l}</button>
              ))}
            </div>
            {form.kind === "transfer" && (
              <div className="space-y-1.5"><Label>To</Label>
                <select className={selectClass} value={form.to_shareholder} onChange={set("to_shareholder")} required>
                  <option value="">Pick a shareholder</option>
                  {options.holders.filter((h) => h.id !== holder.id && h.status === "active").map((h) => <option key={h.id} value={h.id}>{h.name} · {h.holder_no}</option>)}
                </select>
                <p className="text-[11px] text-muted-foreground">Add the new owner first if they're not on the register.</p>
              </div>
            )}
            <div className="grid grid-cols-3 gap-3">
              <div className="space-y-1.5"><Label>Date</Label><Input type="date" value={form.date} onChange={set("date")} required /></div>
              <div className="space-y-1.5"><Label>Shares</Label><Input type="number" min={form.kind === "issue" ? (options.settings.min_purchase || 1) : 1} step="1" value={form.shares} onChange={set("shares")} required />
                {form.kind === "issue" && options.settings.min_purchase > 1 && <p className="text-[11px] text-muted-foreground">At least {shares(options.settings.min_purchase)}</p>}</div>
              <div className="space-y-1.5"><Label>Price each</Label><Input type="number" min="0" step="0.01" value={form.price_per_share} onChange={set("price_per_share")} /></div>
            </div>
            {form.kind !== "transfer" && (
              <div className="space-y-1.5"><Label>{form.kind === "issue" ? "Paid into" : "Paid from"}</Label>
                <select className={selectClass} value={form.method} onChange={set("method")}>
                  {options.methods.map((m) => <option key={m.value} value={m.value}>{m.label}</option>)}
                </select></div>
            )}
            <div className="grid grid-cols-2 gap-3">
              {form.kind !== "buyback" && <div className="space-y-1.5"><Label>Certificate no. <span className="font-normal text-muted-foreground">(optional)</span></Label><Input value={form.certificate_no} onChange={set("certificate_no")} /></div>}
              <div className="space-y-1.5"><Label>Reference <span className="font-normal text-muted-foreground">(optional)</span></Label><Input value={form.reference} onChange={set("reference")} /></div>
            </div>
            <div className="space-y-1.5"><Label>Note <span className="font-normal text-muted-foreground">(optional)</span></Label><Input value={form.note} onChange={set("note")} /></div>
            {total > 0 && (
              <p className="rounded-md bg-muted px-3 py-2 text-sm">
                {form.kind === "issue" && <>The company receives <b>{money(total)}</b> (booked to Share Capital).</>}
                {form.kind === "buyback" && <>The company pays out <b>{money(total)}</b> (taken off Share Capital).</>}
                {form.kind === "transfer" && <>Price between the two owners: <b>{money(total)}</b>. The company's books don't change.</>}
              </p>
            )}
            <ErrorLine>{error}</ErrorLine>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={onClose}>Cancel</Button>
              <Button type="submit" disabled={busy} className={brandButton}>{busy && <Loader2 className="mr-1.5 h-4 w-4 animate-spin" />}Save</Button>
            </DialogFooter>
          </form>
        )}
      </DialogContent>
    </Dialog>
  );
}

function StatementTab({ h, money }) {
  const s = h.statement;
  return (
    <div className="space-y-4">
      <SummaryStrip items={[
        { label: "Shares", value: shares(s.shares), icon: PieChart, hint: `${pct(s.percent)} of ${shares(s.total_shares)}` },
        { label: "Capital paid in", value: money(s.paid_in), hint: `nominal ${money(s.nominal_value)}` },
        { label: "Dividends declared", value: money(s.total_declared), hint: `paid ${money(s.total_paid)}` },
        { label: "Owed now", value: money(s.owed), icon: Coins, tone: "brand",
          hint: `${s.payout_frequency_display.toLowerCase()} · next ${shortDate(s.next_payout_date)}` },
      ]} />
      <Card className="overflow-hidden border-border shadow-sm"><CardContent className="p-0">
        <p className="border-b border-border px-4 py-3 text-sm font-semibold">Dividends</p>
        {s.dividends.length === 0 ? <p className="py-8 text-center text-sm text-muted-foreground">No dividends yet.</p> : (
          <div className="overflow-x-auto"><Table>
            <TableHeader><TableRow className={headRow}>
              <TableHead className="text-white">Dividend</TableHead><TableHead className="text-white">Record date</TableHead>
              <TableHead className="text-right text-white">Shares</TableHead><TableHead className="text-right text-white">Share</TableHead>
              <TableHead className="text-right text-white">Amount</TableHead>
            </TableRow></TableHeader>
            <TableBody>{s.dividends.map((d) => (
              <TableRow key={d.id}>
                <TableCell className="font-medium">{d.title}</TableCell>
                <TableCell className="text-sm">{shortDate(d.record_date)}</TableCell>
                <TableCell className="text-right tabular-nums">{shares(d.shares)}</TableCell>
                <TableCell className="text-right tabular-nums">{pct(d.percent)}</TableCell>
                <TableCell className="text-right tabular-nums">{money(d.amount)}</TableCell>
              </TableRow>))}
            </TableBody>
          </Table></div>
        )}
      </CardContent></Card>
      <Card className="overflow-hidden border-border shadow-sm"><CardContent className="p-0">
        <p className="border-b border-border px-4 py-3 text-sm font-semibold">Payments received</p>
        {s.payments.length === 0 ? <p className="py-8 text-center text-sm text-muted-foreground">Nothing paid yet.</p> : (
          <ul className="divide-y divide-border">{s.payments.map((p) => (
            <li key={p.id} className="flex items-center justify-between px-4 py-2.5 text-sm">
              <span>{shortDate(p.pay_date)} <span className="text-muted-foreground">· {p.method_display}{p.reference ? ` · ${p.reference}` : ""}</span></span>
              <b className="tabular-nums">{money(p.amount)}</b>
            </li>))}
          </ul>
        )}
      </CardContent></Card>
    </div>
  );
}

function SharesTab({ h, money, canChange, onMove, onUndo }) {
  const t = h.statement.transactions;
  return (
    <div className="space-y-3">
      {canChange && h.status === "active" && (
        <div className="flex justify-end"><Button size="sm" className={`h-8 ${brandButton}`} onClick={onMove}><ArrowRightLeft className="mr-1.5 h-3.5 w-3.5" />Issue, transfer or buy back</Button></div>
      )}
      <Card className="overflow-hidden border-border shadow-sm"><CardContent className="p-0">
        {t.length === 0 ? <p className="py-10 text-center text-sm text-muted-foreground">No shares yet.</p> : (
          <div className="overflow-x-auto"><Table>
            <TableHeader><TableRow className={headRow}>
              <TableHead className="text-white">Date</TableHead><TableHead className="text-white">Movement</TableHead>
              <TableHead className="text-right text-white">Shares</TableHead><TableHead className="text-right text-white">Price</TableHead>
              <TableHead className="text-right text-white">Amount</TableHead>{canChange && <TableHead />}
            </TableRow></TableHeader>
            <TableBody>{t.map((x) => (
              <TableRow key={x.id}>
                <TableCell className="whitespace-nowrap text-sm">{shortDate(x.date)}</TableCell>
                <TableCell className="text-sm">{shareText(x)}</TableCell>
                <TableCell className={`text-right tabular-nums ${x.shares < 0 ? "text-red-600" : ""}`}>{x.shares > 0 ? "+" : ""}{shares(x.shares)}</TableCell>
                <TableCell className="text-right tabular-nums">{Number(x.price_per_share) ? money(x.price_per_share) : "—"}</TableCell>
                <TableCell className="text-right tabular-nums">{Number(x.amount) ? money(x.amount) : "—"}</TableCell>
                {canChange && <TableCell className="text-right"><Button size="sm" variant="ghost" className="h-7 px-2 text-red-600" onClick={() => onUndo(x)}>Undo</Button></TableCell>}
              </TableRow>))}
            </TableBody>
          </Table></div>
        )}
      </CardContent></Card>
    </div>
  );
}

function LoginTab({ h, canChange, onChange }) {
  const [busy, setBusy] = useState(null);
  const [msg, setMsg] = useState(null);
  const [error, setError] = useState(null);
  const act = async (action) => {
    if (action === "revoke" && !window.confirm(`Stop ${h.name} logging in?`)) return;
    setBusy(action); setError(null); setMsg(null);
    try { const r = await ShareholderService.portal(h.id, action); setMsg(r.detail); onChange(); }
    catch (err) { setError(errText(err)); }
    setBusy(null);
  };
  const host = typeof window !== "undefined" ? window.location.hostname.replace(/^[^.]+\./, "") : "";
  return (
    <Card className="border-border shadow-sm"><CardContent className="space-y-3 pt-5">
      <p className="text-sm">
        Shareholders log in at <b>shareholders.{host}</b> to see their shares, dividends and payments. They can't see anything else.
      </p>
      <Row label="Login">{h.has_login ? (h.login_active ? "Active" : "Switched off") : "None yet"}</Row>
      <Row label="Username (email)">{h.email || <span className="text-amber-700">Add an email first</span>}</Row>
      <Row label="Phone (gets the password by SMS)">{h.phone || <span className="text-amber-700">Add a phone first</span>}</Row>
      {canChange && (
        <div className="flex flex-wrap gap-2 pt-1">
          {(!h.has_login || !h.login_active) && (
            <Button size="sm" className={brandButton} disabled={!!busy || !h.email || !h.phone} onClick={() => act("give")}>
              {busy === "give" && <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" />}<KeyRound className="mr-1.5 h-3.5 w-3.5" />{h.has_login ? "Switch login back on" : "Give them a login"}
            </Button>
          )}
          {h.has_login && h.login_active && <>
            <Button size="sm" variant="outline" disabled={!!busy} onClick={() => act("reset")}>{busy === "reset" && <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" />}Send a new password</Button>
            <Button size="sm" variant="outline" className="text-red-600" disabled={!!busy} onClick={() => act("revoke")}>Switch login off</Button>
          </>}
        </div>
      )}
      {msg && <p className="text-sm text-brand-primary">{msg}</p>}
      <ErrorLine>{error}</ErrorLine>
    </CardContent></Card>
  );
}

export default function ShareholderDetailPage() {
  const { id } = useParams();
  const money = useMoney();
  const { hasPermission } = usePermissions();
  const canChange = hasPermission("shareholders.change");
  const [h, setH] = useState(null);
  const [tab, setTab] = useTabParam("statement");
  const [moving, setMoving] = useState(false);
  const [error, setError] = useState(null);
  const load = useCallback(() => ShareholderService.holder(id).then(setH).catch((err) => setError(errText(err, "Couldn't load."))), [id]);
  useEffect(() => { load(); }, [load]);

  const undo = async (x) => {
    if (!window.confirm(`Remove this entry (${shareText(x).toLowerCase()}, ${shares(Math.abs(x.shares))} shares)? A transfer is removed from both owners, and any journal is reversed.`)) return;
    try { await ShareholderService.undoTransaction(x.id); load(); } catch (err) { setError(errText(err)); }
  };
  const exit = async (undoExit) => {
    try { await ShareholderService.exitHolder(id, undoExit); load(); } catch (err) { setError(errText(err)); }
  };

  if (!h) return error ? <div className="p-6"><ErrorLine>{error}</ErrorLine></div> : <Loading />;
  return (
    <div className="min-h-screen bg-background p-4 sm:p-6">
      <div className="mx-auto max-w-5xl space-y-5">
        <Link to="/shareholders" className="inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-brand-primary print:hidden">
          <ArrowLeft className="h-3.5 w-3.5" />Shareholders
        </Link>
        <PageHeader icon={PieChart} title={h.name}
                    subtitle={[h.holder_no, h.kind_display, `paid ${h.payout_frequency_display.toLowerCase()} by ${h.payment_method_display}`].join(" · ")}>
          <Pill status={h.status} label={h.status_display} />
          <Button size="sm" variant="outline" className="h-9 print:hidden" onClick={() => window.print()}><Printer className="mr-1.5 h-3.5 w-3.5" />Print</Button>
          {canChange && <>
            <Button asChild size="sm" variant="outline" className="h-9 print:hidden"><Link to={`/shareholders/${id}/edit`}><Pencil className="mr-1.5 h-3.5 w-3.5" />Edit</Link></Button>
            {h.status === "active"
              ? <Button size="sm" variant="outline" className="h-9 print:hidden" onClick={() => exit(false)}>No longer a shareholder</Button>
              : <Button size="sm" variant="outline" className="h-9 print:hidden" onClick={() => exit(true)}>Make active again</Button>}
          </>}
        </PageHeader>
        <ErrorLine>{error}</ErrorLine>
        <div className="print:hidden">
          <DetailTabs value={tab} onChange={setTab} tabs={[
            { key: "statement", label: "Statement", icon: ScrollText },
            { key: "shares", label: "Shares", icon: ArrowRightLeft, count: h.statement.transactions.length },
            { key: "details", label: "Details", icon: IdCard },
            { key: "login", label: "Portal login", icon: KeyRound },
          ]} />
        </div>
        {tab === "statement" && <StatementTab h={h} money={money} />}
        {tab === "shares" && <SharesTab h={h} money={money} canChange={canChange} onMove={() => setMoving(true)} onUndo={undo} />}
        {tab === "details" && (
          <Card className="border-border shadow-sm"><CardContent className="pt-4">
            <Row label="Phone">{h.phone}</Row><Row label="Email">{h.email}</Row>
            {h.kind === "company" && <Row label="Contact person">{h.contact_person}</Row>}
            <Row label={h.kind === "company" ? "Registration no." : "ID / passport"}>{h.id_number}</Row>
            <Row label="TIN">{h.tin}</Row><Row label="Address">{h.address}</Row>
            <Row label="Shareholder since">{shortDate(h.joined_on)}</Row>
            <Row label="Dividends paid">{h.payout_frequency_display} ({FREQ_HINT[h.payout_frequency]}) · next {shortDate(h.next_payout_date)}</Row>
            <Row label="Pay by">{h.payment_method_display}</Row>
            {h.payment_method === "bank" && <Row label="Bank">{[h.bank_name, h.bank_branch, h.bank_account_name, h.bank_account_no].filter(Boolean).join(" · ")}</Row>}
            {["mobile_money", "airtel"].includes(h.payment_method) && <Row label="Mobile money">{h.mobile_money_phone || h.phone}</Row>}
            {h.notes && <Row label="Notes">{h.notes}</Row>}
          </CardContent></Card>
        )}
        {tab === "login" && <LoginTab h={h} canChange={canChange} onChange={load} />}
      </div>
      {moving && <MovementDialog holder={h} onClose={() => setMoving(false)} onSaved={(r) => { setMoving(false); setH(r); }} />}
    </div>
  );
}
