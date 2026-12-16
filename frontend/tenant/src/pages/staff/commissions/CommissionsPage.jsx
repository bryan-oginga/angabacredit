// Commissions — what staff and clients have earned for bringing in new clients,
// month by month, and the payments recorded against it. Needs commissions.view;
// recording payments, voiding them and cancelling a commission need commissions.pay.
import React, { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Checkbox } from "@/components/ui/checkbox";
import { DetailTabs } from "@/components/detail/DetailTabs";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import {
  Handshake, Users, Wallet, CheckCircle2, ChevronLeft, ChevronRight, Calendar, Loader2, AlertCircle, Settings2, Coins,
} from "lucide-react";
import { Switch } from "@/components/ui/switch";
import OrganizationSettingsService from "@/services/api/SettingsService";
import CommissionService from "@/services/api/CommissionService";
import { usePermissions } from "@/hooks/permissions/usePermissions";
import { useFeatures } from "@/contexts/features/FeaturesContext";
import { useCurrency } from "@/hooks/useCurrency";
import { StatusPill, fmtDate, monthLabel, shiftMonth, thisMonth } from "@/components/commissions/CommissionParts";
import { AmountInput } from "@/components/ui/amount-input";

// A new client recorded toward a referral target: a 0 commission, nothing owed.
const counted = (c) => c.kind === "referral" && Number(c.amount) === 0;

const METHODS = [
  { value: "mpesa", label: "Mobile money" },
  { value: "payroll", label: "With salary" },
  { value: "cash", label: "Cash" },
  { value: "bank", label: "Bank transfer" },
  { value: "other", label: "Other" },
];

const errText = (err, fallback) => err?.response?.data?.detail || fallback;

// ── Interest commission (admins): the same setting as Settings → Organization → Commissions ──
function InterestCommissionCard({ onSaved }) {
  const [enabled, setEnabled] = useState(false);
  const [percent, setPercent] = useState("");
  const [saved, setSaved] = useState(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => {
    OrganizationSettingsService.getSettings()
      .then((s) => {
        const gov = s?.governance || {};
        const cur = { enabled: !!gov.interest_commission_enabled, percent: String(Number(gov.interest_commission_percent || 0)) };
        setEnabled(cur.enabled); setPercent(cur.percent === "0" ? "" : cur.percent); setSaved(cur);
      })
      .catch(() => setError("Couldn't load the interest commission setting."));
  }, []);

  const pct = Number(percent || 0);
  const invalid = enabled && (!(pct > 0) || pct > 100);
  const dirty = saved && (enabled !== saved.enabled || String(pct) !== saved.percent);

  const save = async () => {
    setSaving(true); setError(null);
    try {
      await OrganizationSettingsService.updateSettings({
        governance: { interest_commission_enabled: enabled, interest_commission_percent: String(pct) },
      });
      setSaved({ enabled, percent: String(pct) });
      onSaved?.();
    } catch (err) {
      const gov = err?.response?.data?.governance || err?.response?.data || {};
      setError([].concat(gov.interest_commission_percent || [])[0] || errText(err, "Couldn't save."));
    } finally {
      setSaving(false);
    }
  };

  if (!saved && !error) return null;
  return (
    <Card className="border-border shadow-sm">
      <CardContent className="flex flex-wrap items-center gap-3 py-3.5">
        <Coins className="h-5 w-5 shrink-0 text-brand-primary dark:text-brand-secondary" />
        <div className="min-w-0 flex-1">
          <p className="text-sm font-semibold text-foreground">Commission on interest collected</p>
          <p className="text-xs text-muted-foreground">
            On every repayment, whoever the loan is assigned to earns this % of the interest in it, credited at once.
          </p>
          {error && <p className="mt-1 text-xs text-red-600">{error}</p>}
        </div>
        <Switch checked={enabled} onCheckedChange={setEnabled} className="data-[state=checked]:bg-brand-primary"
                aria-label="Staff earn commission on interest collected" />
        {enabled && (
          <div className="relative w-24">
            <Input type="number" step="0.01" min="0" max="100" placeholder="10" value={percent}
                   onChange={(e) => setPercent(e.target.value)} className="h-8 pr-7 text-right" />
            <span className="pointer-events-none absolute right-2.5 top-1/2 -translate-y-1/2 text-[11px] font-medium text-muted-foreground">%</span>
          </div>
        )}
        <Button size="sm" className="h-8 bg-brand-primary text-white hover:bg-brand-primary/90"
                disabled={!dirty || invalid || saving} onClick={save}>
          {saving ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : "Save"}
        </Button>
      </CardContent>
    </Card>
  );
}

// ── Record a payment ─────────────────────────────────────────────────────────
function PayDialog({ row, earnerType, month, onClose, onPaid, money }) {
  const owed = Number(row?.all_time.pending || 0);
  const [amount, setAmount] = useState("");
  const [method, setMethod] = useState(earnerType === "staff" ? "payroll" : "mpesa");
  const [reference, setReference] = useState("");
  const [note, setNote] = useState("");
  const [upToMonth, setUpToMonth] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => {
    setAmount(owed ? String(owed) : ""); setReference(""); setNote(""); setUpToMonth(false); setError(null);
  }, [row, owed]);

  if (!row) return null;
  const submit = async (e) => {
    e.preventDefault();
    setSaving(true); setError(null);
    try {
      await CommissionService.pay({
        earner_type: earnerType, earner_id: row.earner.id, amount: amount || null,
        method, reference, note, period_to: upToMonth ? month : "",
      });
      onPaid();
    } catch (err) {
      setError(errText(err, "Couldn't record the payment."));
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-w-md">
        <DialogHeader>
          <DialogTitle>Record a payment</DialogTitle>
          <DialogDescription>
            To {row.earner?.name}. Owed: <strong>{money(owed)}</strong>. Pay the money first (mobile money, bank, cash or with salary), then record it here.
          </DialogDescription>
        </DialogHeader>
        <form onSubmit={submit} className="space-y-3">
          <div className="space-y-1.5">
            <Label>Amount paid</Label>
            <AmountInput step="0.01" min="0" max={owed} value={amount} onChange={(e) => setAmount(e.target.value)} />
            <p className="text-[11px] text-muted-foreground">Applied to the oldest commissions first. Less than owed leaves the rest pending.</p>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1.5">
              <Label>Method</Label>
              <select value={method} onChange={(e) => setMethod(e.target.value)}
                className="flex h-10 w-full rounded-md border border-input bg-background px-3 text-sm">
                {METHODS.map((m) => <option key={m.value} value={m.value}>{m.label}</option>)}
              </select>
            </div>
            <div className="space-y-1.5">
              <Label>Reference</Label>
              <Input value={reference} onChange={(e) => setReference(e.target.value)} placeholder="e.g. transaction code" maxLength={100} />
            </div>
          </div>
          <div className="space-y-1.5">
            <Label>Note</Label>
            <Textarea rows={2} value={note} onChange={(e) => setNote(e.target.value)} />
          </div>
          <label className="flex items-center gap-2 text-sm">
            <Checkbox checked={upToMonth} onCheckedChange={(v) => setUpToMonth(!!v)} />
            Only what was earned up to the end of {monthLabel(month)}
          </label>
          {error && <p className="flex items-center gap-1 text-xs text-red-600"><AlertCircle className="h-3.5 w-3.5" />{error}</p>}
          <DialogFooter>
            <Button type="button" variant="outline" onClick={onClose}>Cancel</Button>
            <Button type="submit" disabled={saving} className="bg-brand-primary text-white hover:bg-brand-primary/90">
              {saving && <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" />}Record payment
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

// ── One earner's commissions and payments ────────────────────────────────────
function EarnerDialog({ row, earnerType, canPay, onClose, onChanged, money }) {
  const [items, setItems] = useState(null);
  const [payouts, setPayouts] = useState([]);
  const [busy, setBusy] = useState(null);
  const [error, setError] = useState(null);

  const load = useCallback(async () => {
    if (!row) return;
    const params = { earner_type: earnerType, earner_id: row.earner.id, page_size: 200 };
    const [c, p] = await Promise.all([CommissionService.list(params), CommissionService.payouts(params)]);
    setItems(c?.results ?? c);
    setPayouts(p);
  }, [row, earnerType]);

  useEffect(() => { setItems(null); setError(null); load().catch(() => setError("Couldn't load.")); }, [load]);

  if (!row) return null;
  const act = async (key, fn, confirmText) => {
    if (!window.confirm(confirmText)) return;
    setBusy(key); setError(null);
    try { await fn(); await load(); onChanged(); } catch (err) { setError(errText(err, "That didn't work.")); } finally { setBusy(null); }
  };

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-h-[90vh] max-w-3xl overflow-y-auto">
        <DialogHeader>
          <DialogTitle>{row.earner?.name}</DialogTitle>
          <DialogDescription>
            {row.earner?.code}{row.earner?.role ? ` · ${row.earner.role}` : ""} · Earned {money(row.all_time.earned)}, paid {money(row.all_time.paid)}, owed {money(row.all_time.pending)}
          </DialogDescription>
        </DialogHeader>
        {error && <p className="text-xs text-red-600">{error}</p>}
        {!items ? (
          <div className="flex justify-center py-8"><Loader2 className="h-5 w-5 animate-spin text-brand-primary" /></div>
        ) : (
          <div className="space-y-4">
            <div className="overflow-x-auto rounded-lg border border-border">
              <Table>
                <TableHeader><TableRow className="bg-brand-primary hover:bg-brand-primary">
                  <TableHead className="text-white">Date</TableHead>
                  <TableHead className="text-white">For</TableHead>
                  <TableHead className="text-right text-white">Amount</TableHead>
                  <TableHead className="text-right text-white">Paid</TableHead>
                  <TableHead className="text-white">Status</TableHead>
                  {canPay && <TableHead />}
                </TableRow></TableHeader>
                <TableBody>
                  {items.map((c) => (
                    <TableRow key={c.id}>
                      <TableCell className="whitespace-nowrap">{fmtDate(c.created_at)}</TableCell>
                      <TableCell>
                        {c.kind === "target_bonus" ? (c.note || "Target bonus") : c.kind === "referral_target" ? (
                          <>
                            {c.note || c.kind_display}
                            {c.referred_member && <span className="ml-1 text-[11px] text-muted-foreground">(last: {c.referred_member.name})</span>}
                          </>
                        ) : (
                          <Link to={`/members/${c.referred_member?.id}/detail`} className="text-brand-primary hover:underline">
                            {c.referred_member?.name}
                          </Link>
                        )}
                        {c.kind === "loan_cleared" && <span className="ml-1 text-[11px] text-muted-foreground">· loan cleared</span>}
                        {c.kind === "interest" && <span className="ml-1 text-[11px] text-muted-foreground">· {c.note || "interest collected"}</span>}
                        {counted(c) && c.note && <span className="ml-1 text-[11px] text-muted-foreground">· {c.note.toLowerCase()}</span>}
                        {c.loan_ref && <span className="ml-1 text-[11px] text-muted-foreground">({c.loan_ref})</span>}
                      </TableCell>
                      <TableCell className="text-right tabular-nums">{money(c.amount)}</TableCell>
                      <TableCell className="text-right tabular-nums">{money(c.paid_amount)}</TableCell>
                      <TableCell>{counted(c) && c.status !== "reversed"
                        ? <StatusPill status="paid" label="Counted" />
                        : <StatusPill status={c.status} label={c.status_display} />}</TableCell>
                      {canPay && (
                        <TableCell className="text-right">
                          {(c.status === "pending" || (counted(c) && c.status === "paid")) && (
                            <Button size="sm" variant="ghost" className="h-7 text-xs text-red-600" disabled={busy === `c${c.id}`}
                              onClick={() => act(`c${c.id}`, () => CommissionService.cancel(c.id),
                                "Cancel this commission? Use this when a referral wasn't genuine. It can't be undone.")}>
                              Cancel
                            </Button>
                          )}
                        </TableCell>
                      )}
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>

            {payouts.length > 0 && (
              <div>
                <p className="mb-2 text-sm font-semibold">Payments</p>
                <div className="overflow-x-auto rounded-lg border border-border">
                  <Table>
                    <TableHeader><TableRow className="bg-brand-primary hover:bg-brand-primary">
                      <TableHead className="text-white">Date</TableHead>
                      <TableHead className="text-white">Method</TableHead>
                      <TableHead className="text-white">Reference</TableHead>
                      <TableHead className="text-white">By</TableHead>
                      <TableHead className="text-right text-white">Amount</TableHead>
                      {canPay && <TableHead />}
                    </TableRow></TableHeader>
                    <TableBody>
                      {payouts.map((p) => (
                        <TableRow key={p.id}>
                          <TableCell>{fmtDate(p.paid_at)}</TableCell>
                          <TableCell>{p.method_display}</TableCell>
                          <TableCell className="font-mono text-xs">{p.reference || "—"}</TableCell>
                          <TableCell>{p.paid_by_name || "—"}</TableCell>
                          <TableCell className="text-right tabular-nums">{money(p.amount)}</TableCell>
                          {canPay && (
                            <TableCell className="text-right">
                              <Button size="sm" variant="ghost" className="h-7 text-xs text-red-600" disabled={busy === `p${p.id}`}
                                onClick={() => act(`p${p.id}`, () => CommissionService.voidPayout(p.id),
                                  "Void this payment? What it covered becomes owed again.")}>
                                Void
                              </Button>
                            </TableCell>
                          )}
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </div>
              </div>
            )}
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}

// ── Page ─────────────────────────────────────────────────────────────────────
export default function CommissionsPage() {
  const { hasPermission } = usePermissions();
  const { isFeatureEnabled, refreshFeatures } = useFeatures();
  const { isBusinessAdmin } = usePermissions();
  const { fmt } = useCurrency();
  const money = (v) => fmt(v, { minimumFractionDigits: 0, maximumFractionDigits: 2 });
  const canPay = hasPermission("commissions.pay");
  const staffOn = isFeatureEnabled("staff_commissions");
  const clientOn = isFeatureEnabled("client_commissions");

  const [earnerType, setEarnerType] = useState(staffOn || !clientOn ? "staff" : "client");
  const [month, setMonth] = useState(thisMonth);
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [paying, setPaying] = useState(null);
  const [viewing, setViewing] = useState(null);

  const load = useCallback(async () => {
    setLoading(true); setError(null);
    try {
      setData(await CommissionService.overview({ earner_type: earnerType, period: month }));
    } catch (err) {
      setError(errText(err, "Couldn't load commissions."));
    } finally {
      setLoading(false);
    }
  }, [earnerType, month]);

  useEffect(() => { load(); }, [load]);

  const mt = data?.month_totals;
  const at = data?.all_time_totals;
  const isStaffTab = earnerType === "staff";
  const tabOn = isStaffTab ? staffOn : clientOn;

  const summary = data ? [
    { label: `Earned · ${monthLabel(month, true)}`, value: money(mt.earned), icon: Handshake,
      hint: Number(mt.bonuses) > 0 ? `incl. ${money(mt.bonuses)} bonuses` : null },
    { label: `New clients · ${monthLabel(month, true)}`, value: mt.clients, icon: Users },
    { label: "Owed now", value: money(at.pending), icon: Wallet, hint: "all months", warn: Number(at.pending) > 0 },
    { label: "Paid out", value: money(at.paid), icon: CheckCircle2, hint: "all months" },
  ] : [];

  return (
    <div className="min-h-screen bg-background p-4 sm:p-6">
      <div className="mx-auto max-w-5xl space-y-5">
        {/* Header: title left, month picker right */}
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <Handshake className="h-6 w-6 text-brand-primary dark:text-brand-secondary" />
            <div>
              <h1 className="text-xl font-bold tracking-tight text-foreground">Commissions</h1>
              <p className="text-xs text-muted-foreground">Earned for new clients, loans cleared and interest collected</p>
            </div>
          </div>
          <div className="inline-flex items-center rounded-lg border border-border bg-card">
            <Button variant="ghost" size="icon" className="h-8 w-8 rounded-r-none" aria-label="Previous month"
                    onClick={() => setMonth((m) => shiftMonth(m, -1))}>
              <ChevronLeft className="h-4 w-4" />
            </Button>
            <span className="flex min-w-[140px] items-center justify-center gap-1.5 border-x border-border px-3 text-sm font-semibold">
              <Calendar className="h-3.5 w-3.5 text-brand-primary dark:text-brand-secondary" />{monthLabel(month)}
            </span>
            <Button variant="ghost" size="icon" className="h-8 w-8 rounded-l-none" aria-label="Next month"
                    disabled={month >= thisMonth()} onClick={() => setMonth((m) => shiftMonth(m, 1))}>
              <ChevronRight className="h-4 w-4" />
            </Button>
          </div>
        </div>

        <DetailTabs
          value={earnerType}
          onChange={setEarnerType}
          tabs={[
            { key: "staff", label: "Staff", icon: Users },
            { key: "client", label: "Clients", icon: Handshake },
          ]}
        />

        {isStaffTab && isBusinessAdmin() && <InterestCommissionCard onSaved={() => { refreshFeatures?.(); load(); }} />}

        {!tabOn && (
          <div className="flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-xs text-amber-800">
            <Settings2 className="mt-0.5 h-3.5 w-3.5 shrink-0" />
            {isStaffTab ? "Staff" : "Client"} commissions are off. Turn them on in Settings → Organization → Commissions.
          </div>
        )}

        {error ? (
          <Card className="border-red-200"><CardContent className="flex items-center gap-2 pt-6 text-red-600"><AlertCircle className="h-5 w-5" />{error}</CardContent></Card>
        ) : !data ? (
          <div className="flex h-[40vh] items-center justify-center"><Loader2 className="h-7 w-7 animate-spin text-brand-primary" /></div>
        ) : (
          <>
            {/* One summary strip instead of four separate tiles */}
            <Card className="overflow-hidden border-brand-primary/15 shadow-sm">
              <div className="grid grid-cols-2 divide-brand-primary/10 bg-brand-primary/5 md:grid-cols-4 md:divide-x">
                {summary.map(({ label, value, icon: Icon, hint, warn }, i) => {
                  const lead = i === 0;
                  return (
                    <div key={label} className={lead ? "bg-brand-primary px-5 py-4 text-white" : "px-5 py-4"}>
                      <p className={`flex items-center gap-1.5 text-[11px] font-semibold capitalize tracking-wide ${lead ? "text-white/70" : "text-brand-primary/70 dark:text-brand-secondary"}`}>
                        <Icon className={`h-3.5 w-3.5 ${lead ? "text-white/80" : "text-brand-primary dark:text-brand-secondary"}`} />{label}
                      </p>
                      <p className={`mt-1.5 text-xl font-bold tabular-nums ${lead ? "text-white" : warn ? "text-amber-600" : "text-foreground"}`}>{value}</p>
                      {hint && <p className={`text-[11px] ${lead ? "text-white/70" : "text-muted-foreground"}`}>{hint}</p>}
                    </div>
                  );
                })}
              </div>
            </Card>

            <Card className="overflow-hidden border-border shadow-sm">
              <CardContent className="p-0">
                {data.earners.length === 0 ? (
                  <div className="flex flex-col items-center gap-2 py-12 text-center">
                    <Handshake className="h-7 w-7 text-brand-primary dark:text-brand-secondary" />
                    <p className="text-sm font-medium text-foreground">No commissions yet</p>
                    <p className="max-w-sm text-xs text-muted-foreground">
                      They appear once a new client {data.settings.trigger === "activation" ? "is activated" : "gets their first loan"}.
                    </p>
                  </div>
                ) : (
                  <div className="overflow-x-auto">
                    <Table>
                      <TableHeader><TableRow className="bg-brand-primary hover:bg-brand-primary">
                        <TableHead className="text-white">{isStaffTab ? "Staff member" : "Client"}</TableHead>
                        <TableHead className="text-right text-white">New clients</TableHead>
                        {isStaffTab && <TableHead className="text-right text-white">Loans cleared</TableHead>}
                        <TableHead className="text-right text-white">Earned</TableHead>
                        <TableHead className="text-right text-white">Total earned</TableHead>
                        <TableHead className="text-right text-white">Paid</TableHead>
                        <TableHead className="text-right text-white">Owed</TableHead>
                        <TableHead />
                      </TableRow></TableHeader>
                      <TableBody>
                        {data.earners.map((r) => (
                          <TableRow key={r.earner?.id}>
                            <TableCell>
                              <button type="button" className="text-left font-medium text-brand-primary hover:underline dark:text-brand-secondary" onClick={() => setViewing(r)}>
                                {r.earner?.name || "Removed"}
                              </button>
                              <p className="text-[11px] text-muted-foreground">{r.earner?.code}{r.earner?.role ? ` · ${r.earner.role}` : ""}</p>
                            </TableCell>
                            <TableCell className="text-right tabular-nums">{r.month.clients}</TableCell>
                            {isStaffTab && <TableCell className="text-right tabular-nums">{r.month.loans_cleared ?? 0}</TableCell>}
                            <TableCell className="text-right tabular-nums">
                              {money(r.month.earned)}
                              {Number(r.month.bonus) > 0 && <p className="text-[11px] text-brand-primary">incl. {money(r.month.bonus)} bonus</p>}
                            </TableCell>
                            <TableCell className="text-right tabular-nums">{money(r.all_time.earned)}</TableCell>
                            <TableCell className="text-right tabular-nums">{money(r.all_time.paid)}</TableCell>
                            <TableCell className={`text-right font-semibold tabular-nums ${Number(r.all_time.pending) > 0 ? "text-amber-600" : ""}`}>
                              {money(r.all_time.pending)}
                            </TableCell>
                            <TableCell className="text-right">
                              <div className="flex justify-end gap-1.5">
                                <Button size="sm" variant="ghost" className="h-7 text-xs" onClick={() => setViewing(r)}>Details</Button>
                                {canPay && Number(r.all_time.pending) > 0 && (
                                  <Button size="sm" className="h-7 bg-brand-primary text-xs text-white hover:bg-brand-primary/90" onClick={() => setPaying(r)}>
                                    Pay
                                  </Button>
                                )}
                              </div>
                            </TableCell>
                          </TableRow>
                        ))}
                      </TableBody>
                    </Table>
                  </div>
                )}
              </CardContent>
            </Card>
            {loading && <div className="flex justify-center"><Loader2 className="h-4 w-4 animate-spin text-brand-primary" /></div>}
          </>
        )}
      </div>

      {paying && (
        <PayDialog row={paying} earnerType={earnerType} month={month} money={money}
          onClose={() => setPaying(null)} onPaid={() => { setPaying(null); load(); }} />
      )}
      {viewing && (
        <EarnerDialog row={viewing} earnerType={earnerType} canPay={canPay} money={money}
          onClose={() => setViewing(null)} onChanged={load} />
      )}
    </div>
  );
}
