import { useEffect, useState } from "react";
import LoanService from "@/services/api/LoanService";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";
import ConfirmDialog from "@/components/common/ConfirmDialog";
import { AlertTriangle, CheckCircle2, Gavel, Handshake, Loader2, Tag } from "lucide-react";
import { cn } from "@/lib/utils";
import { AmountInput } from "@/components/ui/amount-input";

/* Collateral after default: repossess (with today's market value), sell (checked
   against that value), or let the client buy it back. */

const FAIR_SHARE = 0.85;   // same as loans.services.collateral_sale.FAIR_SHARE

const errText = (e, fallback) => {
  const d = e?.response?.data;
  return d?.detail || (d && typeof d === "object" ? Object.values(d).flat().join(" ") : fallback);
};
const today = () => new Date().toISOString().slice(0, 10);
const num = (v) => (v === "" || v == null ? null : Number(v));

/* Side-by-side figures: what it's worth vs what's being paid. */
function PriceCheck({ rows, verdict }) {
  return (
    <div className="rounded-xl border border-border overflow-hidden">
      <div className="grid grid-cols-3 divide-x divide-border">
        {rows.map(([label, value, strong]) => (
          <div key={label} className="px-3 py-2.5">
            <p className="text-[10px] font-semibold capitalize tracking-wide text-muted-foreground">{label}</p>
            <p className={cn("text-sm tabular-nums mt-0.5", strong ? "font-bold text-foreground" : "font-semibold text-foreground/80")}>{value}</p>
          </div>
        ))}
      </div>
      {verdict && (
        <div className={cn("flex items-start gap-2 border-t px-3 py-2 text-xs",
          verdict.ok ? "border-border bg-brand-primary/5 text-brand-primary dark:text-brand-secondary"
            : "border-amber-200 bg-amber-50 text-amber-800 dark:bg-amber-950/30 dark:text-amber-300")}>
          {verdict.ok ? <CheckCircle2 className="h-3.5 w-3.5 mt-px shrink-0" /> : <AlertTriangle className="h-3.5 w-3.5 mt-px shrink-0" />}
          <span>{verdict.text}</span>
        </div>
      )}
    </div>
  );
}

/* The three after-default actions, as one tidy bar under the item. */
export function CollateralActionBar({ item, canSell, onRepossess, onSell, onBuyBack }) {
  const busy = (item.buybacks || []).some((b) => ["pending", "approved"].includes(b.status));
  const repossessed = item.custody === "repossessed";
  return (
    <div className="flex flex-wrap items-center gap-2 rounded-xl border border-border bg-muted/40 px-3 py-2.5">
      <span className="mr-auto text-[11px] font-semibold capitalize tracking-wide text-muted-foreground">
        {repossessed ? "Repossessed — next step" : "Client in default"}
      </span>
      {!repossessed && (
        <Button type="button" size="sm" variant="outline" className="h-8 gap-1.5 text-xs" onClick={onRepossess}>
          <Gavel className="h-3.5 w-3.5 text-brand-primary dark:text-brand-secondary" /> Repossess
        </Button>
      )}
      {!busy && (
        <Button type="button" size="sm" variant="outline" className="h-8 gap-1.5 text-xs" onClick={onBuyBack}>
          <Handshake className="h-3.5 w-3.5 text-brand-primary dark:text-brand-secondary" /> Client buys back
        </Button>
      )}
      {canSell && !busy && (
        <Button type="button" size="sm" className="h-8 gap-1.5 text-xs bg-brand-primary text-white hover:bg-brand-primary/90" onClick={onSell}>
          <Tag className="h-3.5 w-3.5" /> Record sale
        </Button>
      )}
    </div>
  );
}

/* Repossess: what the item would sell for today, and how that was established. */
export function RepossessDialog({ open, onClose, loanId, item, fmt, onDone }) {
  const [f, setF] = useState({ on: today(), market_value: "", market_value_source: "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  useEffect(() => {
    if (open) {
      setF({ on: today(), market_value: item?.market_value ?? "", market_value_source: item?.market_value_source || "" });
      setError(null);
    }
  }, [open, item]);

  const save = async () => {
    setBusy(true); setError(null);
    try { await LoanService.repossessCollateral(loanId, item.id, f); onDone(); onClose(); }
    catch (e) { setError(errText(e, "Couldn't repossess the item.")); }
    finally { setBusy(false); }
  };

  return (
    <Dialog open={open} onOpenChange={(v) => !v && !busy && onClose()}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2"><Gavel className="h-4 w-4 text-brand-primary dark:text-brand-secondary" /> Repossess {item?.name}</DialogTitle>
          <DialogDescription>
            The item is held for sale. Record what it would sell for today: any sale or buy-back is checked against it.
          </DialogDescription>
        </DialogHeader>
        <div className="grid gap-3 sm:grid-cols-2">
          <label className="text-xs font-medium">Repossessed on<Input className="mt-1" type="date" value={f.on} onChange={(e) => setF({ ...f, on: e.target.value })} /></label>
          <label className="text-xs font-medium">Market value today *
            <AmountInput className="mt-1" min="0" value={f.market_value} onChange={(e) => setF({ ...f, market_value: e.target.value })} />
          </label>
          <label className="text-xs font-medium sm:col-span-2">How was it valued?
            <Input className="mt-1" value={f.market_value_source} onChange={(e) => setF({ ...f, market_value_source: e.target.value })}
              placeholder="e.g. Valuer report, dealer quote, 3 online listings" />
          </label>
        </div>
        {item?.valuation != null && (
          <p className="text-xs text-muted-foreground">Valued at {fmt(item.valuation)} when the loan was given.</p>
        )}
        {error && <p className="text-sm text-destructive">{error}</p>}
        <DialogFooter>
          <Button variant="ghost" onClick={onClose} disabled={busy}>Cancel</Button>
          <Button onClick={save} disabled={busy || !(Number(f.market_value) > 0)} className="bg-brand-primary text-white hover:bg-brand-primary/90">
            {busy && <Loader2 className="mr-1.5 h-4 w-4 animate-spin" />}Repossess
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

/* Record the sale: checked against the market value; far below it needs a reason and an admin. */
export function SellDialog({ open, onClose, loanId, item, canWriteOff, isAdmin, fmt, onDone }) {
  const [f, setF] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  useEffect(() => {
    if (open) {
      setF({ sold_on: today(), sale_price: "", sale_costs: "", buyer_name: "", buyer_phone: "", reference: "",
             market_value: item?.market_value ?? "", market_value_source: item?.market_value_source || "",
             below_market_reason: "", apply_to_loan: true, write_off_shortfall: false });
      setError(null);
    }
  }, [open, item]);
  if (!f) return null;
  const set = (k) => (e) => setF({ ...f, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value });

  const price = num(f.sale_price) || 0;
  const market = num(f.market_value);
  const floor = market ? market * FAIR_SHARE : null;
  const below = floor != null && price > 0 && price < floor;
  const net = price - (num(f.sale_costs) || 0);
  const pct = market && price ? Math.round((price / market) * 100) : null;

  const save = async () => {
    setBusy(true); setError(null);
    try { await LoanService.sellCollateral(loanId, item.id, f); onDone(); onClose(); }
    catch (e) { setError(errText(e, "Couldn't record the sale.")); }
    finally { setBusy(false); }
  };

  return (
    <Dialog open={open} onOpenChange={(v) => !v && !busy && onClose()}>
      <DialogContent className="sm:max-w-lg max-h-[92vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2"><Tag className="h-4 w-4 text-brand-primary dark:text-brand-secondary" /> Record sale: {item?.name}</DialogTitle>
          <DialogDescription>The item is listed as sold. The net (price less costs) is applied to the loan.</DialogDescription>
        </DialogHeader>

        <div className="grid gap-3 sm:grid-cols-2">
          <label className="text-xs font-medium">Market value *<AmountInput className="mt-1" min="0" value={f.market_value} onChange={set("market_value")} /></label>
          <label className="text-xs font-medium">Sale price *<AmountInput className="mt-1" min="0" value={f.sale_price} onChange={set("sale_price")} /></label>
        </div>
        <PriceCheck
          rows={[
            ["Valued at loan", item?.valuation != null ? fmt(item.valuation) : "—"],
            ["Market value", market ? fmt(market) : "—"],
            ["Sale price", price ? fmt(price) : "—", true],
          ]}
          verdict={!market || !price ? null : below
            ? { ok: false, text: `${pct}% of market value, below the ${Math.round(FAIR_SHARE * 100)}% floor (${fmt(floor)}). A reason is needed${isAdmin ? "" : " and only an admin can record it"}.` }
            : { ok: true, text: `${pct}% of market value. Fair price.` }}
        />
        {below && (
          <label className="text-xs font-medium block">Why sell this low? *
            <Textarea className="mt-1" rows={2} value={f.below_market_reason} onChange={set("below_market_reason")}
              placeholder="e.g. Engine fault found by the auctioneer; best of three bids" />
          </label>
        )}

        <div className="grid gap-3 sm:grid-cols-2">
          <label className="text-xs font-medium">Sold on<Input className="mt-1" type="date" value={f.sold_on} onChange={set("sold_on")} /></label>
          <label className="text-xs font-medium">Costs (auctioneer, storage…)<AmountInput className="mt-1" min="0" value={f.sale_costs} onChange={set("sale_costs")} /></label>
          <label className="text-xs font-medium">Buyer<Input className="mt-1" value={f.buyer_name} onChange={set("buyer_name")} /></label>
          <label className="text-xs font-medium">Buyer phone<Input className="mt-1" value={f.buyer_phone} onChange={set("buyer_phone")} /></label>
          <label className="text-xs font-medium sm:col-span-2">Receipt / reference<Input className="mt-1" value={f.reference} onChange={set("reference")} /></label>
        </div>
        <div className="space-y-2 text-sm">
          <label className="flex items-center gap-2">
            <input type="checkbox" className="h-4 w-4 accent-brand-primary" checked={f.apply_to_loan} onChange={set("apply_to_loan")} />
            Apply {net > 0 ? fmt(net) : "the net"} to the loan
          </label>
          {canWriteOff && f.apply_to_loan && (
            <label className="flex items-center gap-2">
              <input type="checkbox" className="h-4 w-4 accent-brand-primary" checked={f.write_off_shortfall} onChange={set("write_off_shortfall")} />
              Write off whatever is still owed after the sale
            </label>
          )}
          <p className="text-xs text-muted-foreground">Anything above the loan balance is recorded as owed to the client.</p>
        </div>
        {error && <p className="text-sm text-destructive">{error}</p>}
        <DialogFooter>
          <Button variant="ghost" onClick={onClose} disabled={busy}>Cancel</Button>
          <Button onClick={save} className="bg-brand-primary text-white hover:bg-brand-primary/90"
            disabled={busy || !(price > 0) || !(market > 0) || (below && (!f.below_market_reason.trim() || !isAdmin))}>
            {busy && <Loader2 className="mr-1.5 h-4 w-4 animate-spin" />}Record sale
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

/* Client buys back: balance to date, optional waiver; compared with what the item would sell for. */
export function BuyBackDialog({ open, onClose, loanId, item, isAdmin, fmt, onDone }) {
  const [quote, setQuote] = useState(null);
  const [f, setF] = useState({ waiver_type: "none", waiver_value: "", reason: "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => {
    if (!open) return;
    setQuote(null); setError(null); setF({ waiver_type: "none", waiver_value: "", reason: "" });
    LoanService.buyBackQuote(loanId, item.id).then(setQuote).catch((e) => setError(errText(e, "Couldn't get the balance.")));
  }, [open, loanId, item]);

  const total = Number(quote?.total || 0);
  const waiver = f.waiver_type === "amount" ? Number(f.waiver_value) || 0
    : f.waiver_type === "percent" ? Math.round(total * (Number(f.waiver_value) || 0)) / 100 : 0;
  const pay = Math.max(total - waiver, 0);
  const market = num(quote?.market_value);
  const floor = num(quote?.fair_floor);
  const belowMarket = waiver > 0 && floor != null && pay < floor;
  const needsApproval = waiver > 0 && (!isAdmin || belowMarket);

  const save = async () => {
    setBusy(true); setError(null);
    try { await LoanService.requestBuyBack(loanId, item.id, f); onDone(); onClose(); }
    catch (e) { setError(errText(e, "Couldn't save the buy-back.")); }
    finally { setBusy(false); }
  };

  return (
    <Dialog open={open} onOpenChange={(v) => !v && !busy && onClose()}>
      <DialogContent className="sm:max-w-lg max-h-[92vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2"><Handshake className="h-4 w-4 text-brand-primary dark:text-brand-secondary" /> Buy back: {item?.name}</DialogTitle>
          <DialogDescription>The client pays the loan balance to today. The item is released when the loan is paid.</DialogDescription>
        </DialogHeader>
        {!quote ? (
          error ? null : <div className="flex justify-center py-6"><Loader2 className="h-5 w-5 animate-spin text-brand-primary" /></div>
        ) : (
          <div className="space-y-3 text-sm">
            <dl className="grid grid-cols-2 gap-x-4 gap-y-1 rounded-lg bg-muted/50 px-3 py-2.5">
              {[["Principal", quote.principal], ["Interest", quote.interest], ["Fees", quote.fees], ["Penalties", quote.penalties]].map(([k, v]) => (
                <div key={k} className="contents"><dt className="text-muted-foreground">{k}</dt><dd className="text-right tabular-nums">{fmt(v)}</dd></div>
              ))}
              <dt className="font-semibold">Balance today</dt><dd className="text-right font-semibold tabular-nums">{fmt(quote.total)}</dd>
            </dl>
            <div className="grid gap-3 sm:grid-cols-2">
              <label className="text-xs font-medium">Waiver
                <select className="mt-1 w-full rounded-md border border-input bg-background px-2 py-2 text-sm" value={f.waiver_type}
                  onChange={(e) => setF({ ...f, waiver_type: e.target.value })}>
                  <option value="none">No waiver</option>
                  <option value="amount">Amount</option>
                  <option value="percent">% of the balance</option>
                </select>
              </label>
              {f.waiver_type !== "none" && (
                <label className="text-xs font-medium">{f.waiver_type === "amount" ? "Amount" : "Percent"}
                  <AmountInput className="mt-1" min="0" value={f.waiver_value} onChange={(e) => setF({ ...f, waiver_value: e.target.value })} />
                </label>
              )}
            </div>
            {f.waiver_type !== "none" && (
              <>
                <p className="text-xs text-muted-foreground">Up to {fmt(quote.waivable)} (interest, fees and penalties). To forgive principal, write the loan off.</p>
                <label className="text-xs font-medium block">Reason *
                  <Textarea className="mt-1" rows={2} value={f.reason} onChange={(e) => setF({ ...f, reason: e.target.value })} />
                </label>
              </>
            )}
            <PriceCheck
              rows={[
                ["Valued at loan", quote.valuation ? fmt(quote.valuation) : "—"],
                ["Market value", market ? fmt(market) : "Not recorded"],
                ["Client pays", fmt(pay), true],
              ]}
              verdict={!market ? { ok: false, text: "No market value recorded. Repossess the item first to set one." }
                : belowMarket
                  ? { ok: false, text: `The client would pay less than ${Math.round(FAIR_SHARE * 100)}% of what the item would sell for (${fmt(floor)}). An admin has to approve this waiver.` }
                  : { ok: true, text: pay >= market ? "The client pays at least what the item would sell for." : "Within the fair range of the market value." }}
            />
            {needsApproval && !belowMarket && <p className="text-xs text-amber-700">The waiver goes to an admin for approval first.</p>}
          </div>
        )}
        {error && <p className="text-sm text-destructive">{error}</p>}
        <DialogFooter>
          <Button variant="ghost" onClick={onClose} disabled={busy}>Cancel</Button>
          <Button onClick={save} disabled={busy || !quote} className="bg-brand-primary text-white hover:bg-brand-primary/90">
            {busy && <Loader2 className="mr-1.5 h-4 w-4 animate-spin" />}{needsApproval ? "Send for approval" : "Confirm buy-back"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

/* What happened to the item after default: sale details, buy-backs (with admin decisions). */
export function CollateralOutcome({ item, isAdmin, canEdit, fmt, fmtDate, onChanged }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [confirm, setConfirm] = useState(null);   // { bb, action }
  const [note, setNote] = useState("");

  const run = async () => {
    const { bb, action } = confirm;
    setBusy(true); setError(null);
    try { await LoanService.decideBuyBack(bb.id, action, note.trim()); setConfirm(null); onChanged(); }
    catch (e) { setError(errText(e, "Couldn't update the buy-back.")); setConfirm(null); }
    finally { setBusy(false); }
  };
  const ask = (bb, action) => { setNote(""); setConfirm({ bb, action }); };

  const open = (item.buybacks || []).filter((b) => ["pending", "approved"].includes(b.status));
  const sold = item.custody === "sold";
  const market = num(item.market_value);
  if (!sold && !open.length && !(item.custody === "repossessed" && market)) return null;

  const copy = {
    approve: { title: "Approve this buy-back?", label: "Approve", tone: "primary",
      text: (bb) => `The client pays ${fmt(bb.amount_to_pay)} (balance ${fmt(bb.balance)}, waiver ${fmt(bb.waiver_amount)}). The item is released when the loan is paid.` },
    reject: { title: "Reject this buy-back?", label: "Reject", tone: "danger",
      text: () => "The item stays repossessed and can be sold." },
    cancel: { title: "Cancel this buy-back?", label: "Cancel buy-back", tone: "danger",
      text: () => "The loan's original schedule comes back and the item stays repossessed." },
  };

  return (
    <div className="space-y-2">
      {item.custody === "repossessed" && market && (
        <p className="text-xs text-muted-foreground">
          Market value {fmt(market)}{item.market_value_on && ` on ${fmtDate(item.market_value_on)}`}
          {item.market_value_source && ` · ${item.market_value_source}`}
        </p>
      )}
      {sold && (
        <div className="rounded-xl border border-border px-3 py-2.5 text-xs space-y-1">
          <p className="flex items-center gap-1.5 font-semibold text-foreground">
            <Tag className="h-3.5 w-3.5 text-brand-primary dark:text-brand-secondary" />
            Sold {item.sold_on && fmtDate(item.sold_on)} for {fmt(item.sale_price)}
            {item.buyer_name && <span className="font-normal text-muted-foreground">to {item.buyer_name}</span>}
          </p>
          <p className="text-muted-foreground">
            {market ? <>Market value {fmt(market)} ({Math.round((Number(item.sale_price) / market) * 100)}%) · </> : null}
            {Number(item.sale_costs) > 0 && <>Costs {fmt(item.sale_costs)} · </>}
            Applied to loan {fmt(item.sale_applied || 0)}
            {Number(item.sale_surplus) > 0 && <> · <b className="text-amber-700">Surplus owed to client {fmt(item.sale_surplus)}</b></>}
            {Number(item.sale_shortfall_written_off) > 0 && <> · Shortfall written off {fmt(item.sale_shortfall_written_off)}</>}
          </p>
          {item.sale_below_market_reason && <p className="text-amber-700">Below market: {item.sale_below_market_reason}</p>}
        </div>
      )}
      {open.map((b) => (
        <div key={b.id} className="rounded-xl border border-brand-primary/30 px-3 py-2.5 text-xs space-y-1.5">
          <p className="flex items-center gap-1.5 font-semibold text-foreground">
            <Handshake className="h-3.5 w-3.5 text-brand-primary dark:text-brand-secondary" />
            Buy-back: client pays {fmt(b.amount_to_pay)}
            <span className="font-normal text-muted-foreground">· {b.status_display}</span>
          </p>
          {Number(b.waiver_amount) > 0 && (
            <p className="text-muted-foreground">Balance {fmt(b.balance)}, waiver {fmt(b.waiver_amount)}: {b.reason} (asked by {b.requested_by})</p>
          )}
          <div className="flex flex-wrap gap-1.5">
            {b.status === "pending" && isAdmin && (
              <>
                <Button size="sm" className="h-7 text-[11px] bg-brand-primary text-white hover:bg-brand-primary/90" disabled={busy} onClick={() => ask(b, "approve")}>Approve</Button>
                <Button size="sm" variant="outline" className="h-7 text-[11px]" disabled={busy} onClick={() => ask(b, "reject")}>Reject</Button>
              </>
            )}
            {canEdit && (
              <Button size="sm" variant="ghost" className="h-7 text-[11px] text-destructive" disabled={busy} onClick={() => ask(b, "cancel")}>
                Cancel buy-back
              </Button>
            )}
          </div>
        </div>
      ))}
      {error && <p className="text-xs text-destructive">{error}</p>}
      {confirm && (
        <ConfirmDialog
          open onOpenChange={(v) => !v && setConfirm(null)} loading={busy} onConfirm={run}
          title={copy[confirm.action].title} description={copy[confirm.action].text(confirm.bb)}
          confirmLabel={copy[confirm.action].label} tone={copy[confirm.action].tone}
        >
          {confirm.action !== "cancel" && (
            <label className="text-xs font-medium block">Note {confirm.action === "reject" ? "(optional)" : "(optional)"}
              <Textarea className="mt-1" rows={2} value={note} onChange={(e) => setNote(e.target.value)} />
            </label>
          )}
        </ConfirmDialog>
      )}
    </div>
  );
}
