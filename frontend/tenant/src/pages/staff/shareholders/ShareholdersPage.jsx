// Shareholders → Register: who owns the company, how much, and what they're owed.
import React, { useCallback, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Coins, History, Landmark, PieChart, Plus, Settings, Users } from "lucide-react";
import ShareholderService from "@/services/api/ShareholderService";
import { usePermissions } from "@/hooks/permissions/usePermissions";
import { DetailTabs, useTabParam } from "@/components/detail/DetailTabs";
import {
  ErrorLine, Loading, PageHeader, Pill, ShareBar, SummaryStrip, brandButton, errText, headRow, selectClass, shareText,
  shares, shortDate, useMoney,
} from "@/components/shareholders/ShareParts";

function SettingsDialog({ onClose, onSaved }) {
  const [form, setForm] = useState(null);
  const [options, setOptions] = useState(null);
  const [error, setError] = useState(null);
  useEffect(() => { ShareholderService.options().then((o) => { setOptions(o); setForm(o.settings); }).catch((err) => setError(errText(err))); }, []);
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));
  const save = async (e) => {
    e.preventDefault();
    try { await ShareholderService.saveSettings({ ...form, authorised_shares: form.authorised_shares || null }); onSaved(); }
    catch (err) { setError(errText(err)); }
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-w-md">
        <DialogHeader><DialogTitle>Share settings</DialogTitle><DialogDescription>Used for new shareholders and statements.</DialogDescription></DialogHeader>
        {!form ? <Loading /> : (
          <form onSubmit={save} className="space-y-3">
            <div className="grid grid-cols-2 gap-3">
              <div className="space-y-1.5"><Label>Total shares</Label>
                <Input type="number" min="0" step="1" value={form.authorised_shares ?? ""} onChange={set("authorised_shares")} placeholder="No limit" /></div>
              <div className="space-y-1.5"><Label>Minimum purchase</Label>
                <Input type="number" min="0" step="1" value={form.min_purchase} onChange={set("min_purchase")} required /></div>
            </div>
            <div className="space-y-1.5"><Label>Price per share</Label><Input type="number" step="0.01" min="0" value={form.par_value} onChange={set("par_value")} required /></div>
            <p className="text-[11px] text-muted-foreground">
              Shares can't be issued past the total, or fewer than the minimum at a time (0: no minimum). The price is the default for new issues.
            </p>
            <div className="space-y-1.5"><Label>New shareholders are paid</Label>
              <select className={selectClass} value={form.default_frequency} onChange={set("default_frequency")}>
                {options.frequencies.map((f) => <option key={f.value} value={f.value}>{f.label}</option>)}
              </select></div>
            <div className="space-y-1.5"><Label>Note on statements <span className="font-normal text-muted-foreground">(optional)</span></Label>
              <Input value={form.statement_note} onChange={set("statement_note")} maxLength={255} /></div>
            <ErrorLine>{error}</ErrorLine>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={onClose}>Cancel</Button>
              <Button type="submit" className={brandButton}>Save</Button>
            </DialogFooter>
          </form>
        )}
      </DialogContent>
    </Dialog>
  );
}

function Register({ money }) {
  const navigate = useNavigate();
  const [rows, setRows] = useState(null);
  const [status, setStatus] = useState("active");
  const [q, setQ] = useState("");
  const [error, setError] = useState(null);
  useEffect(() => {
    const t = setTimeout(() => ShareholderService.holders({ status: status || undefined, q: q || undefined })
      .then(setRows).catch((err) => setError(errText(err))), 250);
    return () => clearTimeout(t);
  }, [status, q]);

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap gap-2">
        <Input className="h-9 max-w-xs" placeholder="Search name, number, phone…" value={q} onChange={(e) => setQ(e.target.value)} />
        <select className={`${selectClass} h-9 w-48`} value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="active">Current shareholders</option><option value="exited">Former shareholders</option><option value="">Everyone</option>
        </select>
      </div>
      <ErrorLine>{error}</ErrorLine>
      {!rows ? <Loading /> : (
        <Card className="overflow-hidden border-border shadow-sm"><CardContent className="p-0">
          {rows.length === 0 ? <p className="py-10 text-center text-sm text-muted-foreground">No shareholders yet.</p> : (
            <div className="overflow-x-auto">
              <Table>
                <TableHeader><TableRow className={headRow}>
                  <TableHead className="text-white">Shareholder</TableHead>
                  <TableHead className="text-right text-white">Shares</TableHead>
                  <TableHead className="text-white">Ownership</TableHead>
                  <TableHead className="text-white">Paid</TableHead>
                  <TableHead className="text-right text-white">Owed</TableHead>
                </TableRow></TableHeader>
                <TableBody>
                  {rows.map((h) => (
                    <TableRow key={h.id} className="cursor-pointer" onClick={() => navigate(`/shareholders/${h.id}`)}>
                      <TableCell>
                        <p className="font-medium">{h.name}</p>
                        <p className="text-[11px] text-muted-foreground">{h.holder_no} · {h.kind_display}{h.status !== "active" ? " · former" : ""}</p>
                      </TableCell>
                      <TableCell className="text-right tabular-nums">{shares(h.shares)}</TableCell>
                      <TableCell><ShareBar percent={h.percent} /></TableCell>
                      <TableCell className="text-sm">
                        {h.payout_frequency_display}
                        <p className="text-[11px] text-muted-foreground">next {shortDate(h.next_payout_date)}</p>
                      </TableCell>
                      <TableCell className="text-right tabular-nums">{Number(h.owed) > 0 ? money(h.owed) : "—"}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          )}
        </CardContent></Card>
      )}
    </div>
  );
}

function HistoryTab({ money, canChange }) {
  const [rows, setRows] = useState(null);
  const [error, setError] = useState(null);
  const load = useCallback(() => ShareholderService.transactions().then(setRows).catch((err) => setError(errText(err))), []);
  useEffect(() => { load(); }, [load]);
  const undo = async (t) => {
    if (!window.confirm(`Remove this entry (${t.kind_display.toLowerCase()}, ${shares(Math.abs(t.shares))} shares for ${t.shareholder_name})? Its journal is reversed.`)) return;
    try { await ShareholderService.undoTransaction(t.id); load(); } catch (err) { setError(errText(err)); }
  };
  return (
    <div className="space-y-3">
      <ErrorLine>{error}</ErrorLine>
      {!rows ? <Loading /> : (
        <Card className="overflow-hidden border-border shadow-sm"><CardContent className="p-0">
          {rows.length === 0 ? <p className="py-10 text-center text-sm text-muted-foreground">No share movements yet.</p> : (
            <div className="overflow-x-auto">
              <Table>
                <TableHeader><TableRow className={headRow}>
                  <TableHead className="text-white">Date</TableHead>
                  <TableHead className="text-white">Shareholder</TableHead>
                  <TableHead className="text-white">Movement</TableHead>
                  <TableHead className="text-right text-white">Shares</TableHead>
                  <TableHead className="text-right text-white">Amount</TableHead>
                  {canChange && <TableHead />}
                </TableRow></TableHeader>
                <TableBody>
                  {rows.map((t) => (
                    <TableRow key={t.id}>
                      <TableCell className="whitespace-nowrap text-sm">{shortDate(t.date)}</TableCell>
                      <TableCell><Link to={`/shareholders/${t.shareholder}?tab=shares`} className="font-medium hover:text-brand-primary">{t.shareholder_name}</Link></TableCell>
                      <TableCell className="text-sm">{shareText(t)}</TableCell>
                      <TableCell className={`text-right tabular-nums ${t.shares < 0 ? "text-red-600" : ""}`}>{t.shares > 0 ? "+" : ""}{shares(t.shares)}</TableCell>
                      <TableCell className="text-right tabular-nums">{Number(t.amount) ? money(t.amount) : "—"}</TableCell>
                      {canChange && <TableCell className="text-right">
                        {t.kind !== "transfer_in" && <Button size="sm" variant="ghost" className="h-7 px-2 text-red-600" onClick={() => undo(t)}>Undo</Button>}
                      </TableCell>}
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          )}
        </CardContent></Card>
      )}
    </div>
  );
}

export default function ShareholdersPage() {
  const money = useMoney();
  const { hasPermission } = usePermissions();
  const canChange = hasPermission("shareholders.change");
  const [tab, setTab] = useTabParam("register");
  const [summary, setSummary] = useState(null);
  const [settings, setSettings] = useState(false);
  const [error, setError] = useState(null);
  const load = useCallback(() => ShareholderService.summary().then(setSummary).catch((err) => setError(errText(err))), []);
  useEffect(() => { load(); }, [load]);

  return (
    <div className="min-h-screen bg-background p-4 sm:p-6">
      <div className="mx-auto max-w-6xl space-y-5">
        <PageHeader icon={PieChart} title="Shareholders" subtitle="The owners of the business: share register, dividends and payouts">
          {canChange && <Button size="sm" variant="outline" className="h-9" onClick={() => setSettings(true)}><Settings className="mr-1.5 h-4 w-4" />Settings</Button>}
          <Button asChild size="sm" variant="outline" className="h-9"><Link to="/shareholders/dividends">Dividends</Link></Button>
          {canChange && <Button asChild size="sm" className={`h-9 ${brandButton}`}><Link to="/shareholders/add"><Plus className="mr-1.5 h-4 w-4" />Add shareholder</Link></Button>}
        </PageHeader>
        <ErrorLine>{error}</ErrorLine>
        {summary && (
          <SummaryStrip items={[
            { label: "Shareholders", value: summary.holders, icon: Users },
            { label: "Shares issued", value: shares(summary.total_shares), icon: PieChart,
              hint: (summary.authorised_shares ? `of ${shares(summary.authorised_shares)} · ${shares(Math.max(summary.authorised_shares - summary.total_shares, 0))} left · ` : "")
                + `${money(summary.par_value)} each` },
            { label: "Capital paid in", value: money(summary.paid_in_capital), icon: Landmark },
            { label: "Dividends owed", value: money(summary.owed_total), icon: Coins, tone: "brand",
              hint: summary.due_now.count ? `${summary.due_now.count} due now: ${money(summary.due_now.amount)}` : "nothing due now" },
          ]} />
        )}
        {summary?.due_now.count > 0 && (
          <p className="rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900">
            {summary.due_now.count} shareholder(s) are due a payout of {money(summary.due_now.amount)} in total.{" "}
            <Link to="/shareholders/payouts" className="font-semibold underline">Prepare the payout</Link>
          </p>
        )}
        <DetailTabs value={tab} onChange={setTab} tabs={[
          { key: "register", label: "Register", icon: Users },
          { key: "history", label: "Share movements", icon: History },
        ]} />
        {tab === "register" && <Register money={money} />}
        {tab === "history" && <HistoryTab money={money} canChange={canChange} />}
      </div>
      {settings && <SettingsDialog onClose={() => setSettings(false)} onSaved={() => { setSettings(false); load(); }} />}
    </div>
  );
}
