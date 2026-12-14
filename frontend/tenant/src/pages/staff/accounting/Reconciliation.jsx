/**
 * pages/staff/accounting/Reconciliation.jsx — /finance/reconciliation
 *
 * Sorting out money that didn't land where it should:
 *   Unmatched payments   M-Pesa payments the paybill couldn't match, and reversed
 *                        repayments → assign to a loan / a member's balance, or refund
 *   Member accounts      money held for members — their Client balance (overpayments)
 *                        and the organisation's own accounts (e.g. Repossession, paid
 *                        in as ID#REPO) → apply to any loan (e.g. a guarantor's),
 *                        transfer to another account or member, refund
 *   Repayments           take a payment off the wrong loan (it moves to Unmatched),
 *                        or move all/part of it to another of the client's loans or
 *                        into an account
 *   Requests & history   every move, and approvals when the approval rule is on
 * Backend rules: finance/services/reconciliation_service.py
 */
import { useCallback, useEffect, useState } from "react";
import ExportButtons from "@/components/common/ExportButtons";
import { exportTable } from "@/lib/exportTable";
import ReconciliationService from "@/services/api/ReconciliationService";
import MemberAccountService from "@/services/api/MemberAccountService";
import { useLocalization } from "@/contexts/localization/LocalizationContext";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Card, CardContent } from "@/components/ui/card";
import {
  Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter,
} from "@/components/ui/dialog";
import {
  AlertCircle, ArrowRightLeft, CheckCircle2, Clock, Inbox, Loader2, Search, ShieldCheck, Undo2, Wallet,
} from "lucide-react";

// Account keys for the pickers: "default" = the member's Client balance, else the account type id.
const DEFAULT_ACCOUNT = "default";
const accountKey = (t) => (t ? String(t.id) : DEFAULT_ACCOUNT);
const accountTypeId = (key) => (key === DEFAULT_ACCOUNT ? null : Number(key));
import { cn } from "@/lib/utils";
import { HEAD_ROW, TH } from "@/pages/staff/reports/ReportUI";
import { fmtMoney } from "@/pages/staff/reports/ReportUI";
import { AmountInput } from "@/components/ui/amount-input";

const errorText = (e, fallback) => e?.response?.data?.detail || fallback;
const fmtDate = (d) =>
  d ? new Date(d).toLocaleString("en-KE", { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" }) : "—";
const REFUND_METHODS = [["MPESA", "MTN Mobile Money"], ["AIRTEL", "Airtel Money"], ["BANK", "Bank"], ["CASH", "Cash"]];

function useMoney() {
  const { currencySymbol } = useLocalization();
  return (n) => fmtMoney(n, currencySymbol);
}

// M-Pesa sends some payers' numbers as a long hash; show only real (or masked) numbers
const phoneLabel = (p) => (p && /^[+\d*\s-]{9,16}$/.test(p) ? p : null);

function Pill({ tone = "muted", children }) {
  const tones = {
    muted: "border-border text-muted-foreground",
    brand: "border-brand-primary/30 text-brand-primary",
    amber: "border-brand-primary/30 text-brand-primary",
    green: "border-brand-primary/30 text-brand-primary",
    red: "border-red-200 text-red-600",
  };
  return <span className={cn("inline-flex items-center rounded-full border px-2 py-0.5 text-xs font-medium", tones[tone])}>{children}</span>;
}

function Notice({ notice }) {
  if (!notice) return null;
  const ok = notice.type === "success";
  return (
    <div className={cn("flex items-start gap-2 rounded-lg border px-4 py-3 text-sm",
      ok ? "border-brand-primary/30 text-brand-primary" : "border-red-200 text-red-600")}>
      {ok ? <CheckCircle2 className="h-4 w-4 mt-0.5 shrink-0" /> : <AlertCircle className="h-4 w-4 mt-0.5 shrink-0" />}
      <span>{notice.text}</span>
    </div>
  );
}

function SearchBox({ value, onChange, placeholder }) {
  return (
    <div className="relative w-full max-w-sm">
      <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground pointer-events-none" />
      <Input value={value} onChange={(e) => onChange(e.target.value)} placeholder={placeholder} className="pl-9" />
    </div>
  );
}

function EmptyRow({ cols, children }) {
  return (
    <tr><td colSpan={cols} className="px-4 py-12 text-center text-sm text-muted-foreground">{children}</td></tr>
  );
}

const th = TH;
const td = "px-4 py-3 text-sm";

// ─────────────────────────────────────────────────────────────────────────────
// Shared pieces for the dialogs
// ─────────────────────────────────────────────────────────────────────────────

/** Search any member; shows their open loans and available balance. */
function MemberFinder({ onPick, exclude }) {
  const money = useMoney();
  const [q, setQ] = useState("");
  const [results, setResults] = useState([]);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (q.trim().length < 2) { setResults([]); return undefined; }
    const t = setTimeout(async () => {
      setLoading(true);
      try { setResults(await ReconciliationService.findMembers(q.trim())); }
      catch { setResults([]); }
      finally { setLoading(false); }
    }, 300);
    return () => clearTimeout(t);
  }, [q]);

  return (
    <div className="space-y-2">
      <SearchBox value={q} onChange={setQ} placeholder="Search member by name, ID, phone or member no." />
      {loading && <p className="text-xs text-muted-foreground">Searching…</p>}
      <div className="max-h-56 overflow-y-auto divide-y divide-border rounded-lg border border-border empty:hidden">
        {results.filter((m) => m.id !== exclude).map((m) => (
          <button key={m.id} type="button" onClick={() => onPick(m)}
            className="w-full px-3 py-2.5 text-left hover:bg-accent transition-colors">
            <div className="flex items-center justify-between gap-3">
              <span className="text-sm font-medium text-foreground">{m.name}</span>
              <span className="text-xs text-muted-foreground">{m.membership_number}</span>
            </div>
            <p className="text-xs text-muted-foreground">
              ID {m.id_number || "—"} · {m.loans.length} open loan{m.loans.length === 1 ? "" : "s"}
              {Number(m.balance) > 0 && <> · balance {money(m.balance)}</>}
            </p>
          </button>
        ))}
      </div>
    </div>
  );
}

function LoanChoice({ member, value, onChange }) {
  const money = useMoney();
  if (!member) return null;
  if (member.loans.length === 0) {
    return <p className="text-sm text-muted-foreground">{member.name} has no open loan.</p>;
  }
  return (
    <div className="space-y-1.5">
      {member.loans.map((l) => (
        <label key={l.id} className={cn("flex cursor-pointer items-center justify-between rounded-lg border px-3 py-2 text-sm",
          value === l.id ? "border-brand-primary bg-brand-primary/5" : "border-border hover:border-brand-primary/40")}>
          <span className="flex items-center gap-2">
            <input type="radio" className="accent-brand-primary" checked={value === l.id} onChange={() => onChange(l.id)} />
            <span className="font-mono text-xs font-semibold">{l.ref}</span>
          </span>
          <span className="text-muted-foreground">{money(l.outstanding)} outstanding</span>
        </label>
      ))}
    </div>
  );
}

function Choice({ options, value, onChange }) {
  return (
    <div className="flex flex-wrap gap-2">
      {options.map(([key, label]) => (
        <button key={key} type="button" onClick={() => onChange(key)}
          className={cn("rounded-full border px-3 py-1.5 text-sm transition-colors",
            value === key ? "border-brand-primary bg-brand-primary text-white"
              : "border-border text-muted-foreground hover:border-brand-primary/40 hover:text-foreground")}>
          {label}
        </button>
      ))}
    </div>
  );
}

/** The organisation's active account types (Repossession, …), loaded once per dialog. */
function useAccountTypes() {
  const [types, setTypes] = useState(null);
  useEffect(() => {
    MemberAccountService.listTypes()
      .then((d) => setTypes((d.results || []).filter((t) => t.is_active)))
      .catch(() => setTypes([]));
  }, []);
  return types;
}

/** Pick one of a member's accounts. `exclude` hides the account the money comes from. */
function AccountChoice({ types, value, onChange, exclude, label = "Into which account" }) {
  const options = [[DEFAULT_ACCOUNT, "Client balance"], ...(types || []).map((t) => [String(t.id), `${t.name} #${t.code}`])]
    .filter(([key]) => key !== exclude);
  return (
    <div className="space-y-1.5">
      <label className="text-sm font-medium text-foreground">{label}</label>
      <Choice options={options} value={value} onChange={onChange} />
    </div>
  );
}

function ReasonField({ value, onChange }) {
  return (
    <div className="space-y-1.5">
      <label className="text-sm font-medium text-foreground">Reason <span className="text-red-500">*</span></label>
      <textarea value={value} onChange={(e) => onChange(e.target.value)} rows={2}
        placeholder="e.g. Member typed the wrong ID number — confirmed by phone"
        className="w-full rounded-md border border-input bg-background px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-brand-primary/30" />
    </div>
  );
}

function useSubmit(onDone) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const submit = async (payload) => {
    setBusy(true);
    setError(null);
    try {
      const res = await ReconciliationService.requestAction(payload);
      onDone(res.detail);
    } catch (e) {
      setError(errorText(e, "That didn't go through. Please try again."));
    } finally {
      setBusy(false);
    }
  };
  return { busy, error, submit, setError };
}

// ─────────────────────────────────────────────────────────────────────────────
// Unmatched payment → loan / balance / refund
// ─────────────────────────────────────────────────────────────────────────────

function ResolvePaymentDialog({ itemId, canCapital, onClose, onDone }) {
  const money = useMoney();
  const [item, setItem] = useState(null);
  const [mode, setMode] = useState("loan");
  const [member, setMember] = useState(null);
  const [loanId, setLoanId] = useState(null);
  const [method, setMethod] = useState("MPESA");
  const [account, setAccount] = useState(DEFAULT_ACCOUNT);
  const [reason, setReason] = useState("");
  const types = useAccountTypes();
  const { busy, error, submit } = useSubmit(onDone);

  useEffect(() => {
    if (!itemId) return;
    setItem(null); setMember(null); setLoanId(null); setReason(""); setMode("loan"); setAccount(DEFAULT_ACCOUNT);
    ReconciliationService.unmatchedDetail(itemId).then((d) => {
      setItem(d);
      // Paid as ID#REPO but the client wasn't found → it was meant for that account.
      if (d.suggested_account_type) { setMode("wallet"); setAccount(accountKey(d.suggested_account_type)); }
    }).catch(() => setItem(false));
  }, [itemId]);

  const pickMember = (m) => { setMember(m); setLoanId(m.loans[0]?.id ?? null); };
  const ready = reason.trim() && (mode === "refund" || mode === "capital" || (member && (mode === "wallet" || loanId)));

  const send = () => submit({
    reason, suspense_item: item.id,
    kind: { loan: "allocate_to_loan", wallet: "allocate_to_wallet", refund: "refund_suspense", capital: "suspense_to_capital" }[mode],
    ...(mode === "loan" && { to_loan: loanId }),
    ...(mode === "wallet" && { to_member: member.id, to_account_type: accountTypeId(account) }),
    ...(mode === "refund" && { refund_method: method }),
  });

  return (
    <Dialog open={!!itemId} onOpenChange={(o) => !o && !busy && onClose()}>
      <DialogContent className="max-w-xl max-h-[90vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>Resolve payment</DialogTitle>
          <DialogDescription>Decide where this money belongs.</DialogDescription>
        </DialogHeader>
        {item === null && <div className="flex justify-center py-10"><Loader2 className="h-5 w-5 animate-spin text-brand-primary" /></div>}
        {item === false && <Notice notice={{ type: "error", text: "Couldn't load this payment." }} />}
        {item && (
          <div className="space-y-5">
            <div className="grid grid-cols-2 gap-3 rounded-xl border border-border bg-muted/30 p-4 text-sm">
              <div><p className="text-xs text-muted-foreground">Amount</p><p className="text-lg font-bold text-foreground">{money(item.amount)}</p></div>
              <div><p className="text-xs text-muted-foreground">Received</p><p className="font-medium">{fmtDate(item.received_at)}</p></div>
              <div><p className="text-xs text-muted-foreground">Paid by</p><p className="font-medium">{item.payer_name || "—"}</p><p className="text-xs text-muted-foreground">{phoneLabel(item.payer_phone)}</p></div>
              <div><p className="text-xs text-muted-foreground">Account typed / receipt</p><p className="font-medium">{item.account_reference || "—"}</p><p className="font-mono text-xs text-muted-foreground">{item.receipt}</p>{item.paybill && <p className="text-xs text-muted-foreground">Paid into {item.paybill}</p>}</div>
              {item.source === "reversal" && item.original_member && (
                <p className="col-span-2 text-xs text-muted-foreground">Reversed off {item.original_member.name}'s loan.</p>
              )}
              {item.suggested_account_type && (
                <p className="col-span-2 text-xs text-muted-foreground">
                  Paid for the {item.suggested_account_type.name} account (#{item.suggested_account_type.code}), but no single client matched the ID.
                </p>
              )}
            </div>

            <Choice value={mode} onChange={setMode}
              options={[["loan", "Pay a loan"], ["wallet", "Add to an account"], ["refund", "Refund"],
                ...(canCapital ? [["capital", "Owner's money"]] : [])]} />

            {mode !== "refund" && mode !== "capital" && (
              <div className="space-y-3">
                {item.suggestions?.length > 0 && !member && (
                  <div className="space-y-1.5">
                    <p className="text-sm font-medium text-foreground">Likely members</p>
                    {item.suggestions.map((s) => (
                      <button key={s.member.id} type="button" onClick={() => pickMember({ ...s.member, loans: s.loans, balance: s.balance })}
                        className="flex w-full items-center justify-between rounded-lg border border-border px-3 py-2 text-left hover:border-brand-primary/40">
                        <span className="text-sm font-medium">{s.member.name}<span className="ml-2 text-xs text-muted-foreground">{s.member.membership_number}</span></span>
                        <Pill tone="brand">{s.why}</Pill>
                      </button>
                    ))}
                  </div>
                )}
                {member ? (
                  <div className="space-y-2">
                    <div className="flex items-center justify-between rounded-lg bg-brand-primary/5 px-3 py-2">
                      <span className="text-sm font-semibold text-foreground">{member.name}</span>
                      <button type="button" className="text-xs font-semibold text-brand-primary hover:underline" onClick={() => setMember(null)}>Change</button>
                    </div>
                    {mode === "loan" && <LoanChoice member={member} value={loanId} onChange={setLoanId} />}
                    {mode === "wallet" && <AccountChoice types={types} value={account} onChange={setAccount} />}
                  </div>
                ) : <MemberFinder onPick={pickMember} />}
              </div>
            )}

            {mode === "refund" && (
              <div className="space-y-2">
                <Choice value={method} onChange={setMethod} options={REFUND_METHODS} />
              </div>
            )}

            {mode === "capital" && (
              <p className="rounded-lg bg-muted/40 px-3 py-2 text-sm text-muted-foreground">
                The owner put their own money into the paybill. It's recorded as Owner's Capital, not as a client payment or income.
              </p>
            )}

            <ReasonField value={reason} onChange={setReason} />
            <Notice notice={error && { type: "error", text: error }} />
          </div>
        )}
        <DialogFooter>
          <Button variant="outline" onClick={onClose} disabled={busy}>Cancel</Button>
          <Button onClick={send} disabled={!item || !ready || busy}>
            {busy && <Loader2 className="h-4 w-4 mr-2 animate-spin" />}Confirm
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

// ─────────────────────────────────────────────────────────────────────────────
// Member balance → loan / another member / refund
// ─────────────────────────────────────────────────────────────────────────────

function UseBalanceDialog({ row, onClose, onDone }) {
  const money = useMoney();
  const types = useAccountTypes();
  const [mode, setMode] = useState("loan");
  const [target, setTarget] = useState(null);
  const [loanId, setLoanId] = useState(null);
  const [account, setAccount] = useState(DEFAULT_ACCOUNT);
  const [amount, setAmount] = useState("");
  const [method, setMethod] = useState("MPESA");
  const [reason, setReason] = useState("");
  const { busy, error, submit } = useSubmit(onDone);

  const fromKey = accountKey(row?.account_type);
  // Default transfer target: another of the same client's accounts.
  const otherAccount = () => {
    const keys = [DEFAULT_ACCOUNT, ...(types || []).map((t) => String(t.id))];
    return keys.find((k) => k !== fromKey) ?? DEFAULT_ACCOUNT;
  };

  useEffect(() => {
    if (!row) return;
    const own = { ...row.member, loans: row.loans };
    setMode("loan"); setTarget(own); setLoanId(row.loans[0]?.id ?? null);
    setAmount(row.available); setReason(""); setAccount(DEFAULT_ACCOUNT);
  }, [row]);

  if (!row) return null;
  const own = { ...row.member, loans: row.loans };
  const sameClient = target?.id === row.member.id;
  const pickTarget = (m) => { setTarget(m); setLoanId(m.loans?.[0]?.id ?? null); };
  const needsTarget = mode !== "refund";
  const sameAccount = mode === "wallet" && sameClient && account === fromKey;
  const ready = reason.trim() && Number(amount) > 0 && !sameAccount
    && (!needsTarget || (target && (mode === "wallet" || loanId)));

  const send = () => submit({
    reason, amount, from_member: row.member.id, from_account_type: row.account_type?.id ?? null,
    kind: { loan: "wallet_to_loan", wallet: "wallet_to_wallet", refund: "wallet_refund" }[mode],
    ...(mode === "loan" && { to_loan: loanId }),
    ...(mode === "wallet" && { to_member: target.id, to_account_type: accountTypeId(account) }),
    ...(mode === "refund" && { refund_method: method }),
  });

  const switchMode = (m) => {
    setMode(m);
    if (m === "wallet") { setTarget(own); setAccount(otherAccount()); }
    if (m === "loan") pickTarget(own);
  };

  return (
    <Dialog open={!!row} onOpenChange={(o) => !o && !busy && onClose()}>
      <DialogContent className="max-w-xl max-h-[90vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>Use {row.member.name}&apos;s {row.account_label}</DialogTitle>
          <DialogDescription>{money(row.available)} available</DialogDescription>
        </DialogHeader>
        <div className="space-y-5">
          <Choice value={mode} onChange={switchMode}
            options={[["loan", "Pay a loan"], ["wallet", "Transfer to an account"], ["refund", "Refund"]]} />

          {mode === "loan" && (
            <div className="space-y-2">
              {target ? (
                <>
                  <div className="flex items-center justify-between rounded-lg bg-brand-primary/5 px-3 py-2">
                    <span className="text-sm font-semibold text-foreground">
                      {target.name}{!sameClient && <span className="ml-2 text-xs font-normal text-muted-foreground">(another member&apos;s loan)</span>}
                    </span>
                    <button type="button" className="text-xs font-semibold text-brand-primary hover:underline" onClick={() => setTarget(null)}>
                      Another member&apos;s loan
                    </button>
                  </div>
                  <LoanChoice member={target} value={loanId} onChange={setLoanId} />
                </>
              ) : <MemberFinder onPick={pickTarget} />}
            </div>
          )}

          {mode === "wallet" && (
            <div className="space-y-3">
              {target ? (
                <div className="flex items-center justify-between rounded-lg bg-brand-primary/5 px-3 py-2">
                  <span className="text-sm font-semibold text-foreground">
                    To {sameClient ? `${target.name} (same client)` : target.name}
                  </span>
                  <div className="flex gap-3">
                    {!sameClient && (
                      <button type="button" className="text-xs font-semibold text-brand-primary hover:underline" onClick={() => setTarget(own)}>
                        Same client
                      </button>
                    )}
                    <button type="button" className="text-xs font-semibold text-brand-primary hover:underline" onClick={() => setTarget(null)}>
                      Another client
                    </button>
                  </div>
                </div>
              ) : <MemberFinder onPick={setTarget} />}
              {target && (
                <AccountChoice types={types} value={account} onChange={setAccount}
                  exclude={sameClient ? fromKey : undefined} />
              )}
            </div>
          )}

          {mode === "refund" && (
            <div className="space-y-2">
              <Choice value={method} onChange={setMethod} options={REFUND_METHODS} />
            </div>
          )}

          <div className="space-y-1.5">
            <label className="text-sm font-medium text-foreground">Amount</label>
            <AmountInput min="0" step="0.01" value={amount} onChange={(e) => setAmount(e.target.value)} className="max-w-[200px]" />
          </div>
          <ReasonField value={reason} onChange={setReason} />
          <Notice notice={error && { type: "error", text: error }} />
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={onClose} disabled={busy}>Cancel</Button>
          <Button onClick={send} disabled={!ready || busy}>
            {busy && <Loader2 className="h-4 w-4 mr-2 animate-spin" />}Confirm
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

/** Take all or part of a repayment off its loan and put it in an account (e.g. it was meant for Repossession). */
export function ToAccountDialog({ row, onClose, onDone }) {
  const money = useMoney();
  const types = useAccountTypes();
  const [target, setTarget] = useState(null);
  const [account, setAccount] = useState(DEFAULT_ACCOUNT);
  const [amount, setAmount] = useState("");
  const [reason, setReason] = useState("");
  const { busy, error, submit } = useSubmit(onDone);

  useEffect(() => {
    if (!row) return;
    setTarget(row.member); setAmount(String(row.amount)); setReason(""); setAccount(DEFAULT_ACCOUNT);
  }, [row]);
  // Most often it was meant for one of the organisation's own accounts — preselect the first.
  useEffect(() => {
    if (row && types?.length) setAccount(String(types[0].id));
  }, [row, types]);

  if (!row) return null;
  const total = Number(row.amount) || 0;
  const moving = Number(amount) || 0;
  const sameClient = target?.id === row.member.id;
  const valid = target && moving > 0 && moving <= total && reason.trim();

  return (
    <Dialog open={!!row} onOpenChange={(o) => !o && !busy && onClose()}>
      <DialogContent className="max-w-lg max-h-[90vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>Move repayment to an account</DialogTitle>
          <DialogDescription>
            Take all or part of this repayment off the loan and put it in an account.
          </DialogDescription>
        </DialogHeader>
        <div className="space-y-4">
          {/* From → To in one box */}
          <div className="rounded-lg border border-border text-sm divide-y divide-border">
            <div className="flex items-center justify-between gap-3 px-3 py-2">
              <span className="min-w-0 truncate">
                <span className="text-muted-foreground">From </span>
                <span className="font-semibold text-foreground">{row.member.name}</span>
                <span className="ml-1.5 font-mono text-xs text-muted-foreground">{row.loan}</span>
              </span>
              <span className="shrink-0 font-bold text-brand-primary dark:text-brand-secondary">{money(total)}</span>
            </div>
            {target ? (
              <div className="flex items-center justify-between gap-3 px-3 py-2">
                <span className="min-w-0 truncate">
                  <span className="text-muted-foreground">To </span>
                  <span className="font-semibold text-foreground">{target.name}</span>
                  {sameClient && <span className="ml-1.5 text-xs text-muted-foreground">same client</span>}
                </span>
                <button type="button" className="shrink-0 text-xs font-semibold text-brand-primary hover:underline dark:text-brand-secondary" onClick={() => setTarget(null)}>
                  Change
                </button>
              </div>
            ) : <div className="p-2"><MemberFinder onPick={setTarget} /></div>}
          </div>

          <AccountChoice types={types} value={account} onChange={setAccount} />

          <div className="space-y-1.5">
            <div className="flex items-center justify-between">
              <label className="text-sm font-medium text-foreground">Amount to move</label>
              {moving !== total && (
                <button type="button" className="text-xs font-semibold text-brand-primary hover:underline dark:text-brand-secondary"
                  onClick={() => setAmount(String(total))}>
                  Move all
                </button>
              )}
            </div>
            <AmountInput min="0.01" step="0.01" max={total} value={amount} onChange={(e) => setAmount(e.target.value)} />
            {moving > total ? (
              <p className="text-xs text-red-600">That&apos;s more than the {money(total)} paid.</p>
            ) : moving > 0 && (
              <p className="text-xs text-muted-foreground">
                <span className="font-mono">{row.loan}</span> keeps {money(total - moving)}; its installments go back to unpaid for the rest.
              </p>
            )}
          </div>

          <ReasonField value={reason} onChange={setReason} />
          <Notice notice={error && { type: "error", text: error }} />
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={onClose} disabled={busy}>Cancel</Button>
          <Button onClick={() => submit({
            kind: "repayment_to_account", ledger_entry: row.id, to_member: target.id,
            to_account_type: accountTypeId(account), amount, reason,
          })} disabled={!valid || busy} className="bg-brand-primary hover:bg-brand-primary/90 text-white">
            {busy && <Loader2 className="h-4 w-4 mr-2 animate-spin" />}Move
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

export function ReverseDialog({ row, onClose, onDone }) {
  const money = useMoney();
  const [reason, setReason] = useState("");
  const { busy, error, submit } = useSubmit(onDone);
  useEffect(() => setReason(""), [row]);
  if (!row) return null;
  return (
    <Dialog open={!!row} onOpenChange={(o) => !o && !busy && onClose()}>
      <DialogContent className="max-w-lg">
        <DialogHeader>
          <DialogTitle>Reverse this repayment?</DialogTitle>
          <DialogDescription>
            {money(row.amount)} comes off {row.member.name}'s loan {row.loan} and moves to Unmatched payments,
            where you assign it to the right loan.
          </DialogDescription>
        </DialogHeader>
        <div className="space-y-4">
          <div className="rounded-lg border border-border px-4 py-3 text-sm text-foreground">
            The loan's installments go back to unpaid for this amount. If the payment had closed the loan, it reopens.
          </div>
          <ReasonField value={reason} onChange={setReason} />
          <Notice notice={error && { type: "error", text: error }} />
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={onClose} disabled={busy}>Cancel</Button>
          <Button onClick={() => submit({ kind: "reverse_repayment", ledger_entry: row.id, reason })}
            disabled={!reason.trim() || busy} className="bg-red-600 hover:bg-red-700">
            {busy && <Loader2 className="h-4 w-4 mr-2 animate-spin" />}Reverse
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

export function MoveDialog({ row, onClose, onDone }) {
  const money = useMoney();
  const [loanId, setLoanId] = useState(null);
  const [amount, setAmount] = useState("");
  const [reason, setReason] = useState("");
  const { busy, error, submit } = useSubmit(onDone);
  useEffect(() => {
    setLoanId(row?.other_loans?.length === 1 ? row.other_loans[0].id : null);
    setAmount(row ? String(row.amount) : "");
    setReason("");
  }, [row]);
  if (!row) return null;

  const total  = Number(row.amount) || 0;
  const moving = Number(amount) || 0;
  const target = row.other_loans.find((l) => l.id === loanId);
  const valid  = target && moving > 0 && moving <= total && reason.trim();
  return (
    <Dialog open={!!row} onOpenChange={(o) => !o && !busy && onClose()}>
      <DialogContent className="max-w-lg">
        <DialogHeader>
          <DialogTitle>Move repayment to another loan</DialogTitle>
          <DialogDescription>
            {money(row.amount)} paid on {row.member.name}'s loan {row.loan}. Move all of it, or part, to another of
            their open loans — the rest stays on {row.loan}.
          </DialogDescription>
        </DialogHeader>
        <div className="space-y-4">
          <div className="space-y-1.5">
            <label className="text-sm font-medium text-foreground">Move to</label>
            <LoanChoice member={{ name: row.member.name, loans: row.other_loans }} value={loanId} onChange={setLoanId} />
          </div>
          <div className="space-y-1.5">
            <label className="text-sm font-medium text-foreground">Amount to move</label>
            <AmountInput min="0.01" step="0.01" max={total} value={amount} onChange={(e) => setAmount(e.target.value)} />
            {moving > total && <p className="text-xs text-red-600">That's more than the {money(total)} paid.</p>}
          </div>
          {target && moving > 0 && moving <= total && (
            <div className="rounded-lg border border-border px-4 py-3 text-sm text-foreground space-y-1">
              <p><span className="font-mono text-xs font-semibold">{target.ref}</span> gets {money(moving)}
                {moving > Number(target.outstanding) && <> — {money(moving - Number(target.outstanding))} more than it owes goes to the client's balance</>}.</p>
              <p><span className="font-mono text-xs font-semibold">{row.loan}</span> keeps {money(total - moving)}.</p>
            </div>
          )}
          <ReasonField value={reason} onChange={setReason} />
          <Notice notice={error && { type: "error", text: error }} />
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={onClose} disabled={busy}>Cancel</Button>
          <Button onClick={() => submit({ kind: "move_repayment", ledger_entry: row.id, to_loan: loanId, amount, reason })}
            disabled={!valid || busy} className="bg-brand-primary hover:bg-brand-primary/90 text-white">
            {busy && <Loader2 className="h-4 w-4 mr-2 animate-spin" />}Move
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function ApprovalSettingsDialog({ open, summary, onClose, onDone }) {
  const [on, setOn] = useState(false);
  const [threshold, setThreshold] = useState("0");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  useEffect(() => {
    if (open && summary) { setOn(summary.require_approval); setThreshold(summary.approval_threshold); setError(null); }
  }, [open, summary]);
  const save = async () => {
    setBusy(true);
    try {
      await ReconciliationService.updateSettings({ require_approval: on, approval_threshold: threshold || "0" });
      onDone(on ? "Approval rule switched on." : "Approval rule switched off.");
    } catch (e) {
      setError(errorText(e, "Couldn't save."));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog open={open} onOpenChange={(o) => !o && !busy && onClose()}>
      <DialogContent className="max-w-md">
        <DialogHeader>
          <DialogTitle>Approval rule</DialogTitle>
          <DialogDescription>Require a second business admin to approve money moves on this screen.</DialogDescription>
        </DialogHeader>
        <div className="space-y-4">
          <Choice value={on ? "on" : "off"} onChange={(v) => setOn(v === "on")} options={[["off", "No approval"], ["on", "Require approval"]]} />
          {on && (
            <div className="space-y-1.5">
              <label className="text-sm font-medium text-foreground">Only for amounts of at least</label>
              <AmountInput min="0" value={threshold} onChange={(e) => setThreshold(e.target.value)} className="max-w-[200px]" />
              <p className="text-xs text-muted-foreground">0 means every move needs approval.</p>
            </div>
          )}
          <Notice notice={error && { type: "error", text: error }} />
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={onClose} disabled={busy}>Cancel</Button>
          <Button onClick={save} disabled={busy}>{busy && <Loader2 className="h-4 w-4 mr-2 animate-spin" />}Save</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

// ─────────────────────────────────────────────────────────────────────────────
// Tabs
// ─────────────────────────────────────────────────────────────────────────────

// Excel / PDF of the rows a tab is showing.
function TabExport({ title, name, rows, columns }) {
  const run = (format) => exportTable(format, { title: `Reconciliation — ${title}`, name: `reconciliation-${name}`, rows: rows || [], columns });
  return <ExportButtons excel={() => run("xlsx")} pdf={() => run("pdf")} disabled={rows === null} />;
}

const dateCell = (v) => (v ? new Date(v).toLocaleString() : "");

function UnmatchedTab({ canAct, refreshKey, onResolve }) {
  const money = useMoney();
  const [state, setState] = useState("open");
  const [search, setSearch] = useState("");
  const [rows, setRows] = useState(null);

  useEffect(() => {
    setRows(null);
    const t = setTimeout(() => {
      ReconciliationService.unmatched({ state, search }).then(setRows).catch(() => setRows([]));
    }, 250);
    return () => clearTimeout(t);
  }, [state, search, refreshKey]);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <SearchBox value={search} onChange={setSearch} placeholder="Search receipt, phone, name or account" />
        <div className="flex flex-wrap items-center gap-2">
          <Choice value={state} onChange={setState} options={[["open", "To resolve"], ["resolved", "Resolved"]]} />
          <TabExport title={state === "open" ? "Unmatched payments" : "Resolved payments"} name="unmatched" rows={rows} columns={[
            { header: "Received", value: (r) => dateCell(r.received_at) },
            { header: "Paid by", value: (r) => r.payer_name },
            { header: "Phone", value: (r) => r.payer_phone },
            { header: "Account typed", value: (r) => r.account_reference },
            { header: "Receipt", value: (r) => r.receipt },
            { header: "Amount", value: (r) => Number(r.amount), numeric: true },
            { header: "Status", value: (r) => r.status },
            { header: "Assigned to", value: (r) => [r.allocated_member?.name, r.allocated_loan].filter(Boolean).join(" · ") },
          ]} />
        </div>
      </div>
      <div className="overflow-x-auto rounded-xl border border-border">
        <table className="w-full">
          <thead>
            <tr className={HEAD_ROW}><th className={th}>Received</th><th className={th}>Paid by</th><th className={th}>Account typed</th>
              <th className={th}>Receipt</th><th className={cn(th, "text-right")}>Amount</th><th className={th}>Status</th><th className={th} /></tr>
          </thead>
          <tbody className="divide-y divide-border">
            {rows === null && <EmptyRow cols={7}><Loader2 className="h-5 w-5 animate-spin inline text-brand-primary" /></EmptyRow>}
            {rows?.length === 0 && <EmptyRow cols={7}>{state === "open" ? "Nothing to resolve — every payment is matched." : "No resolved payments yet."}</EmptyRow>}
            {rows?.map((r) => (
              <tr key={r.id} className="hover:bg-accent/50">
                <td className={cn(td, "whitespace-nowrap text-muted-foreground")}>{fmtDate(r.received_at)}</td>
                <td className={td}>
                  <p className="font-medium text-foreground">{r.payer_name || "—"}</p>
                  <p className="text-xs text-muted-foreground">{phoneLabel(r.payer_phone)}</p>
                </td>
                <td className={td}>{r.account_reference || "—"}</td>
                <td className={cn(td, "font-mono text-xs")}>
                  {r.receipt || "—"}
                  {r.source === "reversal" && <span className="ml-2"><Pill tone="amber">Reversed</Pill></span>}
                  {r.paybill && <p className="font-sans text-xs text-muted-foreground">Paid into {r.paybill}</p>}
                </td>
                <td className={cn(td, "text-right font-semibold tabular-nums")}>{money(r.amount)}</td>
                <td className={td}>
                  {r.status === "open" && <Pill tone="amber">To resolve</Pill>}
                  {r.status === "pending" && <Pill tone="brand">Awaiting approval</Pill>}
                  {r.status === "allocated" && (
                    <span className="text-xs text-muted-foreground">
                      <Pill tone="green">Assigned</Pill><br />{r.allocated_member?.name}{r.allocated_loan && ` · ${r.allocated_loan}`}
                    </span>
                  )}
                  {r.status === "refunded" && <Pill tone="muted">Refunded</Pill>}
                  {r.status === "capital" && <Pill tone="muted">Owner's capital</Pill>}
                </td>
                <td className={cn(td, "text-right")}>
                  {canAct && r.status === "open" && <Button size="sm" onClick={() => onResolve(r.id)}>Resolve</Button>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function BalancesTab({ canAct, refreshKey, onUse }) {
  const money = useMoney();
  const types = useAccountTypes();
  const [search, setSearch] = useState("");
  const [accountFilter, setAccountFilter] = useState("all");
  const [rows, setRows] = useState(null);

  useEffect(() => {
    setRows(null);
    const params = { search, ...(accountFilter !== "all" && { account_type: accountFilter }) };
    const t = setTimeout(() => {
      ReconciliationService.balances(params).then(setRows).catch(() => setRows([]));
    }, 250);
    return () => clearTimeout(t);
  }, [search, accountFilter, refreshKey]);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <SearchBox value={search} onChange={setSearch} placeholder="Search member" />
        <div className="flex flex-wrap items-center gap-2">
          {types?.length > 0 && (
            <Choice value={accountFilter} onChange={setAccountFilter}
              options={[["all", "All accounts"], [DEFAULT_ACCOUNT, "Client balance"], ...types.map((t) => [String(t.id), t.name])]} />
          )}
          <TabExport title="Client balances" name="balances" rows={rows} columns={[
            { header: "Client", value: (r) => r.member.name },
            { header: "Client No.", value: (r) => r.member.membership_number },
            { header: "Phone", value: (r) => r.member.phone },
            { header: "Account", value: (r) => r.account_label },
            { header: "Open loans", value: (r) => r.loans.map((l) => l.ref).join(", ") },
            { header: "Balance", value: (r) => Number(r.balance), numeric: true },
            { header: "Available", value: (r) => Number(r.available), numeric: true },
          ]} />
        </div>
      </div>
      <div className="overflow-x-auto rounded-xl border border-border">
        <table className="w-full">
          <thead>
            <tr className={HEAD_ROW}><th className={th}>Client</th><th className={th}>Account</th><th className={th}>Open loans</th>
              <th className={cn(th, "text-right")}>Balance</th><th className={cn(th, "text-right")}>Available</th><th className={th} /></tr>
          </thead>
          <tbody className="divide-y divide-border">
            {rows === null && <EmptyRow cols={6}><Loader2 className="h-5 w-5 animate-spin inline text-brand-primary" /></EmptyRow>}
            {rows?.length === 0 && <EmptyRow cols={6}>No member is holding money in an account.</EmptyRow>}
            {rows?.map((r) => (
              <tr key={r.id} className="hover:bg-accent/50">
                <td className={td}>
                  <p className="font-medium text-foreground">{r.member.name}</p>
                  <p className="text-xs text-muted-foreground">{r.member.membership_number} · {r.member.phone}</p>
                </td>
                <td className={td}>
                  <p className="font-medium text-foreground">{r.account_label}</p>
                  {r.account_type && <p className="font-mono text-xs text-muted-foreground">#{r.account_type.code}</p>}
                </td>
                <td className={cn(td, "text-muted-foreground")}>{r.loans.map((l) => l.ref).join(", ") || "None"}</td>
                <td className={cn(td, "text-right tabular-nums")}>{money(r.balance)}</td>
                <td className={cn(td, "text-right font-semibold tabular-nums")}>
                  {money(r.available)}
                  {r.available !== r.balance && <p className="text-xs font-normal text-muted-foreground">rest awaiting approval</p>}
                </td>
                <td className={cn(td, "text-right")}>
                  {canAct && Number(r.available) > 0 && <Button size="sm" onClick={() => onUse(r)}>Use</Button>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function ReverseTab({ canAct, refreshKey, onReverse, onMove, onToAccount }) {
  const money = useMoney();
  const [search, setSearch] = useState("");
  const [rows, setRows] = useState(null);

  useEffect(() => {
    setRows(null);
    const t = setTimeout(() => {
      ReconciliationService.repayments({ search }).then(setRows).catch(() => setRows([]));
    }, 250);
    return () => clearTimeout(t);
  }, [search, refreshKey]);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <SearchBox value={search} onChange={setSearch} placeholder="Search receipt, loan ref or member" />
        <TabExport title="Repayments" name="repayments" rows={rows} columns={[
          { header: "Date", value: (r) => dateCell(r.date) },
          { header: "Client", value: (r) => r.member.name },
          { header: "Loan", value: (r) => r.loan },
          { header: "Receipt", value: (r) => r.receipt },
          { header: "Amount", value: (r) => Number(r.amount), numeric: true },
          { header: "Status", value: (r) => ({ ok: "Posted", reversed: "Reversed", pending: "Awaiting approval" }[r.state] || r.state) },
        ]} />
      </div>
      <div className="overflow-x-auto rounded-xl border border-border">
        <table className="w-full">
          <thead>
            <tr className={HEAD_ROW}><th className={th}>Date</th><th className={th}>Client</th><th className={th}>Loan</th><th className={th}>Receipt</th>
              <th className={cn(th, "text-right")}>Amount</th><th className={th} /></tr>
          </thead>
          <tbody className="divide-y divide-border">
            {rows === null && <EmptyRow cols={6}><Loader2 className="h-5 w-5 animate-spin inline text-brand-primary" /></EmptyRow>}
            {rows?.length === 0 && <EmptyRow cols={6}>No repayments found.</EmptyRow>}
            {rows?.map((r) => (
              <tr key={r.id} className="hover:bg-accent/50">
                <td className={cn(td, "whitespace-nowrap text-muted-foreground")}>{fmtDate(r.date)}</td>
                <td className={td}>{r.member.name}</td>
                <td className={cn(td, "font-mono text-xs")}>{r.loan}</td>
                <td className={cn(td, "font-mono text-xs")}>{r.receipt || "—"}</td>
                <td className={cn(td, "text-right font-semibold tabular-nums")}>{money(r.amount)}</td>
                <td className={cn(td, "text-right")}>
                  {r.state === "reversed" && <Pill tone="muted">Reversed</Pill>}
                  {r.state === "pending" && <Pill tone="brand">Awaiting approval</Pill>}
                  {r.state === "ok" && canAct && (
                    <div className="inline-flex gap-2">
                      {r.other_loans?.length > 0 && (
                        <Button size="sm" variant="outline" onClick={() => onMove(r)}>
                          <ArrowRightLeft className="h-3.5 w-3.5 mr-1.5" />Move
                        </Button>
                      )}
                      <Button size="sm" variant="outline" onClick={() => onToAccount(r)}>
                        <Wallet className="h-3.5 w-3.5 mr-1.5" />To account
                      </Button>
                      <Button size="sm" variant="outline" onClick={() => onReverse(r)}>
                        <Undo2 className="h-3.5 w-3.5 mr-1.5" />Reverse
                      </Button>
                    </div>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

const STATUS_PILL = {
  pending: ["brand", "Awaiting approval"], done: ["green", "Done"], rejected: ["muted", "Turned down"], failed: ["red", "Failed"],
};

function HistoryTab({ summary, refreshKey, onChanged }) {
  const money = useMoney();
  const [rows, setRows] = useState(null);
  const [busyId, setBusyId] = useState(null);
  const [error, setError] = useState(null);

  const load = useCallback(() => {
    ReconciliationService.actions().then(setRows).catch(() => setRows([]));
  }, []);
  useEffect(() => { setRows(null); load(); }, [load, refreshKey]);

  const decide = async (a, decision) => {
    const note = decision === "reject" ? window.prompt("Why are you turning this down? (optional)") ?? null : "";
    if (note === null) return;
    setBusyId(a.id);
    setError(null);
    try {
      const res = await ReconciliationService.decide(a.id, decision, note);
      onChanged(res.detail);
    } catch (e) {
      setError(errorText(e, "That didn't go through."));
      load();
    } finally {
      setBusyId(null);
    }
  };

  return (
    <div className="space-y-4">
      <Notice notice={error && { type: "error", text: error }} />
      <div className="flex justify-end">
        <TabExport title="History" name="history" rows={rows} columns={[
          { header: "Requested", value: (a) => dateCell(a.requested_at) },
          { header: "Requested by", value: (a) => a.requested_by },
          { header: "What", value: (a) => a.kind_label },
          { header: "Details", value: (a) => [a.from_member && `from ${a.from_member.name}${a.from_account ? ` (${a.from_account})` : ""}`,
            a.to_member && `to ${a.to_member.name}${a.to_account ? ` (${a.to_account})` : ""}`,
            a.to_loan && `loan ${a.to_loan}`, a.receipt && `ref ${a.receipt}`].filter(Boolean).join(" · ") },
          { header: "Amount", value: (a) => Number(a.amount), numeric: true },
          { header: "Reason", value: (a) => a.reason },
          { header: "Status", value: (a) => (STATUS_PILL[a.status] || [null, a.status])[1] },
          { header: "Decided by", value: (a) => a.decided_by },
        ]} />
      </div>
      <div className="overflow-x-auto rounded-xl border border-border">
        <table className="w-full">
          <thead>
            <tr className={HEAD_ROW}><th className={th}>Requested</th><th className={th}>What</th><th className={cn(th, "text-right")}>Amount</th>
              <th className={th}>Reason</th><th className={th}>Status</th><th className={th} /></tr>
          </thead>
          <tbody className="divide-y divide-border">
            {rows === null && <EmptyRow cols={6}><Loader2 className="h-5 w-5 animate-spin inline text-brand-primary" /></EmptyRow>}
            {rows?.length === 0 && <EmptyRow cols={6}>Nothing has been reconciled yet.</EmptyRow>}
            {rows?.map((a) => {
              const [tone, label] = STATUS_PILL[a.status] || ["muted", a.status];
              const canDecide = a.status === "pending" && summary?.can_approve && a.requested_by_id !== summary?.me;
              const canWithdraw = a.status === "pending" && a.requested_by_id === summary?.me;
              return (
                <tr key={a.id} className="align-top hover:bg-accent/50">
                  <td className={cn(td, "whitespace-nowrap")}>
                    <p className="text-muted-foreground">{fmtDate(a.requested_at)}</p>
                    <p className="text-xs text-muted-foreground">by {a.requested_by || "—"}</p>
                  </td>
                  <td className={td}>
                    <p className="font-medium text-foreground">{a.kind_label}</p>
                    <p className="text-xs text-muted-foreground">
                      {[a.from_member && `from ${a.from_member.name}${a.from_account ? ` (${a.from_account})` : ""}`,
                        a.to_member && `to ${a.to_member.name}${a.to_account ? ` (${a.to_account})` : ""}`,
                        a.to_loan && `loan ${a.to_loan}`, a.receipt && `ref ${a.receipt}`,
                        a.refund_method && `by ${a.refund_method.toLowerCase()}`].filter(Boolean).join(" · ")}
                    </p>
                    {a.result && a.status !== "done" && <p className="mt-1 text-xs text-red-600">{a.result}</p>}
                  </td>
                  <td className={cn(td, "text-right font-semibold tabular-nums")}>{money(a.amount)}</td>
                  <td className={cn(td, "max-w-[260px] text-muted-foreground")}>{a.reason}</td>
                  <td className={td}>
                    <Pill tone={tone}>{label}</Pill>
                    {a.decided_by && a.status !== "pending" && (
                      <p className="mt-1 text-xs text-muted-foreground">
                        {a.status === "done" && a.decided_by === a.requested_by ? "" : `by ${a.decided_by}`}
                        {a.decision_note && ` — ${a.decision_note}`}
                      </p>
                    )}
                  </td>
                  <td className={cn(td, "text-right whitespace-nowrap")}>
                    {canDecide && (
                      <div className="flex justify-end gap-2">
                        <Button size="sm" variant="outline" disabled={busyId === a.id} onClick={() => decide(a, "reject")}>Turn down</Button>
                        <Button size="sm" disabled={busyId === a.id} onClick={() => decide(a, "approve")}>
                          {busyId === a.id && <Loader2 className="h-3.5 w-3.5 mr-1.5 animate-spin" />}Approve
                        </Button>
                      </div>
                    )}
                    {!canDecide && canWithdraw && (
                      <Button size="sm" variant="outline" disabled={busyId === a.id} onClick={() => decide(a, "reject")}>Withdraw</Button>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}

// ─────────────────────────────────────────────────────────────────────────────
// Page
// ─────────────────────────────────────────────────────────────────────────────

function SummaryTile({ icon: Icon, label, value, hint, onClick, active }) {
  return (
    <button type="button" onClick={onClick}
      className={cn("rounded-xl border bg-card p-4 text-left transition-all",
        active ? "border-brand-primary shadow-sm ring-1 ring-brand-primary/30" : "border-border hover:border-brand-primary/40")}>
      <div className="flex items-center gap-2 text-muted-foreground">
        <Icon className="h-4 w-4 text-brand-primary" />
        <span className="text-xs font-medium uppercase tracking-wider">{label}</span>
      </div>
      <p className="mt-2 text-2xl font-bold text-foreground tabular-nums">{value}</p>
      <p className="text-xs text-muted-foreground">{hint}</p>
    </button>
  );
}

const TABS = [
  ["unmatched", "Unmatched payments"],
  ["balances", "Member accounts"],
  ["reverse", "Reverse or move a repayment"],
  ["history", "Requests & history"],
];

export default function Reconciliation() {
  const money = useMoney();
  const [tab, setTab] = useState("unmatched");
  const [summary, setSummary] = useState(null);
  const [refreshKey, setRefreshKey] = useState(0);
  const [notice, setNotice] = useState(null);
  const [resolveId, setResolveId] = useState(null);
  const [balanceRow, setBalanceRow] = useState(null);
  const [reverseRow, setReverseRow] = useState(null);
  const [moveRow, setMoveRow] = useState(null);
  const [toAccountRow, setToAccountRow] = useState(null);
  const [settingsOpen, setSettingsOpen] = useState(false);

  useEffect(() => {
    ReconciliationService.summary().then(setSummary).catch(() => setSummary(false));
  }, [refreshKey]);

  const done = (text) => {
    setResolveId(null); setBalanceRow(null); setReverseRow(null); setMoveRow(null); setToAccountRow(null);
    setSettingsOpen(false);
    setNotice({ type: "success", text });
    setRefreshKey((k) => k + 1);
  };

  const canAct = !!summary?.can_act;

  return (
    <div className="min-h-screen bg-background py-6 px-4 sm:px-6 lg:px-16 xl:px-28">
      <div className="max-w-7xl mx-auto space-y-6">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
          <h1 className="text-2xl font-bold text-brand-primary flex items-center gap-2.5">
            Reconciliation
          </h1>
          {summary && (
            <button type="button" disabled={!summary.can_approve} onClick={() => setSettingsOpen(true)}
              className={cn("inline-flex items-center gap-2 rounded-full border border-border px-3 py-1.5 text-sm",
                summary.can_approve ? "hover:border-brand-primary/40" : "cursor-default")}>
              <ShieldCheck className={cn("h-4 w-4", summary.require_approval ? "text-brand-primary" : "text-muted-foreground")} />
              {summary.require_approval
                ? `Approval on${Number(summary.approval_threshold) > 0 ? ` from ${money(summary.approval_threshold)}` : ""}`
                : "No approval needed"}
            </button>
          )}
        </div>

        {summary === false && <Notice notice={{ type: "error", text: "Couldn't load reconciliation. Please refresh." }} />}

        <div className="grid gap-3 sm:grid-cols-3">
          <SummaryTile icon={Inbox} label="Unmatched payments" active={tab === "unmatched"} onClick={() => setTab("unmatched")}
            value={summary ? summary.unmatched_count : "—"} hint={summary ? `${money(summary.unmatched_total)} waiting` : " "} />
          <SummaryTile icon={Wallet} label="Member accounts" active={tab === "balances"} onClick={() => setTab("balances")}
            value={summary ? summary.balances_count : "—"} hint={summary ? `${money(summary.balances_total)} held in member accounts` : " "} />
          <SummaryTile icon={Clock} label="Awaiting approval" active={tab === "history"} onClick={() => setTab("history")}
            value={summary ? summary.pending_count : "—"} hint="requests" />
        </div>

        <Notice notice={notice} />

        <Card className="border border-border shadow-sm">
          <div className="flex gap-1 overflow-x-auto border-b border-border px-4">
            {TABS.map(([key, label]) => (
              <button key={key} type="button" onClick={() => setTab(key)}
                className={cn("whitespace-nowrap border-b-2 -mb-px px-3 py-3 text-sm font-medium transition-colors",
                  tab === key ? "border-brand-primary text-brand-primary" : "border-transparent text-muted-foreground hover:text-foreground")}>
                {label}
                {key === "unmatched" && summary?.unmatched_count > 0 && <span className="ml-1.5"><Pill tone="amber">{summary.unmatched_count}</Pill></span>}
                {key === "history" && summary?.pending_count > 0 && <span className="ml-1.5"><Pill tone="brand">{summary.pending_count}</Pill></span>}
              </button>
            ))}
          </div>
          <CardContent className="p-4 md:p-6">
            {tab === "unmatched" && <UnmatchedTab canAct={canAct} refreshKey={refreshKey} onResolve={setResolveId} />}
            {tab === "balances" && <BalancesTab canAct={canAct} refreshKey={refreshKey} onUse={setBalanceRow} />}
            {tab === "reverse" && <ReverseTab canAct={canAct} refreshKey={refreshKey} onReverse={setReverseRow} onMove={setMoveRow} onToAccount={setToAccountRow} />}
            {tab === "history" && <HistoryTab summary={summary} refreshKey={refreshKey} onChanged={done} />}
          </CardContent>
        </Card>
      </div>

      <ResolvePaymentDialog itemId={resolveId} canCapital={!!summary?.can_record_capital} onClose={() => setResolveId(null)} onDone={done} />
      <UseBalanceDialog row={balanceRow} onClose={() => setBalanceRow(null)} onDone={done} />
      <ReverseDialog row={reverseRow} onClose={() => setReverseRow(null)} onDone={done} />
      <MoveDialog row={moveRow} onClose={() => setMoveRow(null)} onDone={done} />
      <ToAccountDialog row={toAccountRow} onClose={() => setToAccountRow(null)} onDone={done} />
      <ApprovalSettingsDialog open={settingsOpen} summary={summary || null} onClose={() => setSettingsOpen(false)} onDone={done} />
    </div>
  );
}
