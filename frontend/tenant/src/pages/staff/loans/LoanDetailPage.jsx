import { apiErrorMessage } from "@/utils/apiError";
import { useEffect, useState } from "react";
import { Link, useParams, useNavigate } from "react-router-dom";
import LoanService from "@/services/api/LoanService";
import StaffService from "@/services/api/StaffService";
import OrganizationSettingsService from "@/services/api/SettingsService";
import BankingService from "@/services/api/BankingService";
import KopoKopoService from "@/services/api/KopoKopoService";
import { useLocalization } from "@/contexts/localization/LocalizationContext";
import { formatDate } from "@/utils/localization";
import { useAuth } from "@/hooks/auth/useAuth";
import { useFeatures } from "@/contexts/features/FeaturesContext";
import {
  Loader2, ArrowLeft, CheckCircle, CircleCheck, BadgeCheck, Send, AlertCircle, X, Mail, Phone, Calendar, FileText, Clock, ReceiptText, Users, Heart, RefreshCw, Smartphone, HandCoins, AlertTriangle, Percent, Timer, Building2, Wallet, TrendingDown, ScrollText, FileSignature, UserCog, Download, Printer, User as UserIcon, MoreHorizontal, LayoutGrid, MessageSquare, FolderOpen, ShieldCheck, Tags, FileSearch, CalendarPlus, CalendarClock, PlusCircle, Undo2, Pencil } from "lucide-react";
import {
  DropdownMenu, DropdownMenuTrigger, DropdownMenuContent, DropdownMenuItem, DropdownMenuSeparator,
} from "@/components/ui/dropdown-menu";
import { cn } from "@/lib/utils";
import { DetailTabs, useTabParam } from "@/components/detail/DetailTabs";
import { viewDocument, printDocument, downloadDocument } from "@/utils/documentViewer";
import { usePermissions } from '@/hooks/permissions/usePermissions';
import { OtpInput } from "@/components/auth/authUi";
import LoanMaturityCard from "./LoanMaturityCard";
import ExtendLoanDialog from "./ExtendLoanDialog";
import RestructureLoanDialog from "./RestructureLoanDialog";
import { CollateralCard, DocumentsCard, ImportedFromCard, LoanDetailsCard, NotesCard, PenaltiesCard } from "./LoanRecordsSections";
import ApprovalCollateral from "./ApprovalCollateral";
import SettlementDialog from "./SettlementDialog";
import CreditCheckCard from "./CreditCheckCard";
import { groupForStatus, subStatusStyle } from "@/components/loans/subStatus";
import { AmountInput } from "@/components/ui/amount-input";

/* ─────────────────────────────── utils ─────────────────────────────── */
const useCurrency = () => {
  try { return useLocalization().currencySymbol; } catch { return "UGX"; }
};

// Local calendar date, NOT toISOString() (which is always UTC) — using UTC
// here silently defaulted manual disburse/repayment date pickers to the
// wrong day whenever the browser's local date and UTC disagree (any time
// near local midnight, in either direction depending on the machine's
// timezone), backdating or forward-dating real ledger entries.
const todayISO = () => {
  const d = new Date();
  const y   = d.getFullYear();
  const m   = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
};

const fmtMoney = (n, symbol) =>
  `${symbol} ${Number(n || 0).toLocaleString("en-UG", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

// Both helpers below trust the backend's own persisted fee values
// (loan.legal_fee / loan.processing_fee) whenever they're present, rather
// than recomputing. These are set once at approval time by
// LoanApplication._calculate_loan_details(), which already resolves the
// correct priority (org FinancialSettings toggle → loan product override →
// org default). A stored 0 is a legitimate "fee disabled/waived" value, not
// "not yet set" — the previous `> 0` check treated 0 as falsy and silently
// substituted a stale loan-product/hardcoded-500 fallback in its place, so
// a loan whose org-level processing/legal fee toggle was OFF (fee correctly
// computed and stored as 0.00 at approval) still showed the old fee amount
// here, sometimes driving the displayed disbursement negative. The
// product/org-default fallback is kept only for the genuine case of a loan
// that hasn't been approved yet (legal_fee/processing_fee still null),
// where this is shown as a pre-approval estimate.
const resolvedFees = (loan) => {
  const principal    = Number(loan?.principal_amount || 0);
  const storedLegal  = loan?.legal_fee;
  const storedProc   = loan?.processing_fee;
  const legalFee     = storedLegal != null
    ? Number(storedLegal)
    : principal * (Number(loan?.loan_product?.legal_fee_rate ?? 4) / 100);
  const processingFee = storedProc != null
    ? Number(storedProc)
    : Number(loan?.loan_product?.processing_fee_fixed ?? 500);
  return { principal, legalFee, processingFee };
};

// What the client is paid and which charges came off it. The product decides
// which charges are withheld (loan.withholds — FULL withholds none); the rest
// are in total_repayment. Once approved, the backend's disbursement_amount is
// authoritative; before that this is an estimate.
const payoutBreakdown = (loan) => {
  const { principal, legalFee, processingFee } = resolvedFees(loan);
  const w = loan?.withholds ?? { processing_fee: true, legal_fee: true, interest: false };
  const calculated = loan?.processing_fee != null && loan?.disbursement_amount != null;
  const interest = calculated
    ? Number(loan?.interest_withheld || 0)
    : principal * Number(loan?.interest_rate || 0) / 100;
  const deductions = [
    w.legal_fee      && legalFee > 0      && { key: "legal",      amount: legalFee },
    w.processing_fee && processingFee > 0 && { key: "processing", amount: processingFee },
    w.interest       && interest > 0      && { key: "interest",   amount: interest },
    // This loan's own additional charges taken off the payout.
    ...(loan?.extra_fees || []).filter((f) => f.deduct && Number(f.amount) > 0)
      .map((f, i) => ({ key: `extra${i}`, name: f.name, amount: Number(f.amount) })),
    // A top-up: the loan it replaces is paid off out of this payout.
    loan?.topup && Number(loan.topup.payoff) > 0
      && { key: "topup", name: `Clears ${loan.topup.application_ref}`, amount: Number(loan.topup.payoff) },
  ].filter(Boolean);
  const raw = principal - deductions.reduce((s, d) => s + d.amount, 0);
  return {
    principal, deductions,
    net: calculated ? Number(loan.disbursement_amount) : Math.max(raw, 0),
    feesExceedPrincipal: raw < 0,
  };
};

/* ── Classify errors ── */
const isTimeoutOrNetworkError = (e) => {
  if (!e) return false;
  const code = e.code || "";
  const msg  = (e.message || "").toLowerCase();
  return (
    code === "ECONNABORTED" ||
    code === "ERR_NETWORK"  ||
    msg.includes("timeout") ||
    msg.includes("network error") ||
    msg.includes("failed to fetch") ||
    e.response === undefined        // axios: no response received at all
  );
};

/* ── status pill ── */
/* "Disbursed" is shown as "Active" — it's a legacy status from before the status rename */
const normalizeStatus = (s) => s === "Disbursed" ? "Active" : s;

const STATUS_DOT = {
  Approved:            "bg-emerald-400",
  Pending:             "bg-amber-400",
  Rejected:            "bg-red-500",
  Active:              "bg-brand-secondary",
  Closed:              "bg-white/50",
  Disbursement_Failed: "bg-red-500",
  Written_Off:         "bg-zinc-400",
  Due_Today:           "bg-amber-400",
  Overdue:             "bg-red-500",
};

/* Sits on the dark hero panel: plain white text, status shown by the dot. */
const StatusPill = ({ status }) => {
  const display = normalizeStatus(status);
  return (
    <span className="inline-flex items-center gap-1.5 text-[11px] font-bold capitalize text-white">
      <span className={`h-1.5 w-1.5 rounded-full ${STATUS_DOT[display] ?? "bg-white/50"}`} />
      {display?.replace(/_/g, " ")}
    </span>
  );
};

/* ══════════════════════════ SHARED PRIMITIVES ══════════════════════════ */

function Btn({ children, variant = "primary", size = "sm", disabled, onClick, className = "" }) {
  const sizes = { sm: "px-3 h-8 text-xs gap-1.5", lg: "px-4 h-9 text-[13px] gap-2" };
  const base = `inline-flex items-center justify-center whitespace-nowrap rounded-lg font-semibold transition-all duration-150 disabled:opacity-60 disabled:cursor-not-allowed active:scale-[.97] ${sizes[size] || sizes.sm}`;
  const v = {
    primary:  "bg-brand-primary text-white hover:bg-brand-accent",
    ghost:    "bg-muted text-muted-foreground hover:bg-accent",
    outline:  "bg-card border border-border text-muted-foreground hover:border-brand-primary/40 hover:text-brand-primary",
    rollover: "bg-brand-accent text-white hover:bg-brand-primary",
    earlyPay: "bg-brand-primary text-white hover:bg-brand-primary/90",
    manual:   "bg-brand-primary/85 text-white hover:bg-brand-primary",
    auto:     "bg-brand-primary text-white hover:bg-brand-accent",
    repay:    "bg-brand-primary text-white hover:bg-brand-primary/90",
    danger:   "bg-red-600 text-white hover:bg-red-700",
  };
  return (
    <button disabled={disabled} onClick={onClick} className={`${base} ${v[variant]} ${className}`}>
      {children}
    </button>
  );
}

const DAY_MS = 86_400_000;

/* Applied → disbursed → due as a timeline, with how far through the term
   the loan is — instead of three bare label/value rows. */
function KeyDatesCard({ loan, fmtDate, applied, due, paidTo }) {
  const disbursed = loan?.disbursement_date;
  const closed = ["closed", "fully_paid", "paid", "written_off", "rejected"].includes(String(loan?.loan_status || "").toLowerCase());
  let progress = null;
  if (disbursed && due && !closed) {
    const start = new Date(disbursed).getTime();
    const end = new Date(due).getTime();
    const now = Date.now();
    const total = Math.max(1, Math.round((end - start) / DAY_MS));
    // Calendar days in Nairobi time, not hours since midnight UTC. Past due, the server's count
    // follows the organisation's rule (the due date may count as day 1).
    const dayOf = (t) => Math.floor((t + 3 * 3600 * 1000) / DAY_MS);
    const daysLeft = loan?.days_past_due > 0 ? -loan.days_past_due : dayOf(end) - dayOf(now);
    progress = { pct: Math.min(100, Math.max(0, ((now - start) / (end - start)) * 100)), total, daysLeft };
  }
  const steps = [
    { label: "Applied", date: applied, done: !!applied },
    { label: "Disbursed", date: disbursed, done: !!disbursed },
    { label: "Due", date: due, done: closed },
  ];
  return (
    <InfoCard title="Key Dates" icon={Calendar}>
      <div className="px-4 py-4 space-y-4">
        <ol className="relative grid grid-cols-3">
          <span className="absolute left-[16.6%] right-[16.6%] top-[5px] h-px bg-border" aria-hidden />
          {steps.map((st) => (
            <li key={st.label} className="relative flex flex-col items-center text-center">
              <span className={cn("h-[11px] w-[11px] rounded-full border-2",
                st.done ? "border-brand-primary bg-brand-primary" : "border-brand-primary/40 bg-card")} />
              <span className="mt-2 text-[10px] font-bold capitalize text-muted-foreground">{st.label}</span>
              <span className="mt-0.5 text-xs font-semibold text-foreground">{st.date ? fmtDate(st.date) : "Not yet"}</span>
            </li>
          ))}
        </ol>
        {progress && (
          <div>
            <div className="h-1.5 rounded-full bg-brand-primary/10 overflow-hidden">
              <div className={cn("h-full rounded-full", progress.daysLeft < 0 ? "bg-red-500" : "bg-brand-primary")}
                style={{ width: `${progress.pct}%` }} />
            </div>
            <p className={cn("mt-1.5 text-xs", progress.daysLeft < 0 ? "font-semibold text-red-600" : "text-muted-foreground")}>
              {progress.daysLeft < 0
                ? `${-progress.daysLeft} day${progress.daysLeft === -1 ? "" : "s"} past due`
                : `${progress.daysLeft} day${progress.daysLeft === 1 ? "" : "s"} left of a ${progress.total}-day term`}
            </p>
          </div>
        )}
      </div>
      {paidTo && <InfoRow label="Paid to" value={paidTo} highlight />}
      {loan?.branch && <InfoRow label="Branch" value={loan.branch.name} last />}
    </InfoCard>
  );
}

function InfoCard({ title, icon: Icon, children, action, className = "" }) {
  return (
    <div className={`rounded-2xl bg-card border border-border overflow-hidden shadow-sm ${className}`}>
      <div className="flex items-center justify-between px-4 py-3 border-b border-border bg-muted/70">
        <div className="flex items-center gap-2">
          {Icon && <Icon className="h-3.5 w-3.5 text-brand-primary/50" />}
          <p className="text-[11px] font-bold capitalize text-muted-foreground">{title}</p>
        </div>
        {action}
      </div>
      {children}
    </div>
  );
}

function InfoRow({ label, value, mono = false, last = false, accent = false, highlight = false }) {
  return (
    <div className={`flex items-start gap-3 px-4 py-2.5 ${!last ? "border-b border-border" : ""} ${highlight ? "bg-brand-primary/5" : ""}`}>
      <div className="flex-1 min-w-0">
        <p className="text-[10px] font-bold capitalize text-muted-foreground">{label}</p>
        <p className={`text-sm font-semibold mt-0.5 ${accent ? "text-brand-primary" : "text-foreground"} ${mono ? "font-mono text-brand-primary text-xs" : ""}`}>
          {value || <span className="text-muted-foreground font-normal italic text-xs">Not set</span>}
        </p>
      </div>
    </div>
  );
}

// Bare brand-coloured icon in the header — no filled box behind it.
// (iconBg is accepted but ignored so older call sites keep working.)
function ModalShell({ open, onClose, loading, iconBg: _iconBg, iconColor = "text-brand-primary dark:text-brand-secondary", Icon, title, subtitle, children, footer }) {
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
      <div className="absolute inset-0 bg-brand-accent/50 backdrop-blur-sm" onClick={!loading ? onClose : undefined} />
      <div className="relative z-10 w-full max-w-md rounded-2xl bg-card shadow-2xl border border-border overflow-hidden">
        <div className="flex items-center justify-between px-5 py-4 border-b border-border">
          <div className="flex items-center gap-2.5">
            {Icon && <Icon className={`h-5 w-5 shrink-0 ${iconColor}`} />}
            <div>
              <h2 className="text-sm font-bold text-foreground">{title}</h2>
              {subtitle && <p className="text-xs text-muted-foreground mt-0.5">{subtitle}</p>}
            </div>
          </div>
          {!loading && (
            <button onClick={onClose} className="h-7 w-7 flex items-center justify-center rounded-lg text-muted-foreground hover:text-foreground hover:bg-accent transition-colors">
              <X className="h-4 w-4" />
            </button>
          )}
        </div>
        <div className="px-5 py-5 space-y-4 max-h-[70vh] overflow-y-auto">{children}</div>
        {footer && (
          <div className="flex items-center justify-end gap-2.5 px-5 py-3.5 border-t border-border">
            {footer}
          </div>
        )}
      </div>
    </div>
  );
}

function DisbursementAmountBox({ loan, fmt }) {
  // Floored at 0 — a loan whose withheld charges exceed a small principal
  // is paid 0, never a negative amount.
  const { principal, deductions, net, feesExceedPrincipal } = payoutBreakdown(loan);
  const label = {
    legal:      loan?.rolled_over_from ? "− Rollover fee" : "− Chattel fee",
    processing: "− Processing",
    interest:   "− Interest",
  };
  // Plain rows: what the client gets, then principal less each withheld
  // charge — no dark banner.
  return (
    <div className="rounded-xl border border-border">
      <div className="flex items-baseline justify-between px-4 py-3">
        <p className="text-xs font-semibold text-muted-foreground">Client receives</p>
        <p className="text-xl font-bold text-brand-primary dark:text-brand-secondary tabular-nums">{fmt(net)}</p>
      </div>
      {deductions.length > 0 && (
        <div className="border-t border-border px-4 py-2.5 space-y-1 text-xs tabular-nums">
          <div className="flex justify-between text-muted-foreground">
            <span>Principal</span><span className="text-foreground">{fmt(principal)}</span>
          </div>
          {deductions.map((d) => (
            <div key={d.key || d.name} className="flex justify-between text-muted-foreground">
              <span>{label[d.key] || `− ${d.name}`}</span><span>−{fmt(d.amount)}</span>
            </div>
          ))}
        </div>
      )}
      {feesExceedPrincipal && (
        <p className="border-t border-border px-4 py-2 text-xs text-red-600">
          Charges exceed the principal. Check the product's fees.
        </p>
      )}
    </div>
  );
}

/* ══════════════════════════ MODALS ══════════════════════════ */

// Where an automatic disbursement goes: M-Pesa B2C (the default), Kopo Kopo
// (Integrations → Kopo Kopo — the borrower's M-Pesa, or a school/supplier
// paybill or till), or a bank connected under Integrations → Bank, to the
// borrower's M-Pesa or a bank account.
const k2PaysPayee = (loan) => ["paybill", "till"].includes(loan?.payee_channel);

// Processing fee the client pays BEFORE the loan is disbursed (product fee
// placement "upfront"): what's due, what's in, and recording a payment that
// came in at the office or with a wrong paybill reference.
function UpfrontFeeCard({ fee, waiting, canRecord, onRecord, fmt }) {
  const [form, setForm] = useState({ amount: "", receipt: "", method: "MPESA" });
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState("");
  if (!fee) return null;
  const submit = async () => {
    setSaving(true); setErr("");
    try { await onRecord(form); setForm({ amount: "", receipt: "", method: "MPESA" }); }
    catch (e) { setErr(e.response?.data?.detail || e.response?.data?.amount?.[0] || "Could not record the payment."); }
    finally { setSaving(false); }
  };
  return (
    <div className={`rounded-xl border px-4 py-3 ${fee.paid ? "border-border bg-card" : "border-amber-300 bg-amber-50 dark:border-amber-700/60 dark:bg-amber-950/30"}`}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <ReceiptText className="h-4 w-4 text-brand-primary dark:text-brand-secondary" />
          <p className="text-sm font-semibold text-foreground">Processing fee (paid before disbursement)</p>
        </div>
        <p className="text-sm">
          <span className="font-bold">{fmt(fee.received)}</span>
          <span className="text-muted-foreground"> of {fmt(fee.due)} received</span>
          {fee.paid
            ? <span className="ml-2 text-xs font-semibold text-emerald-600">Paid</span>
            : <span className="ml-2 text-xs font-semibold text-amber-600">{fmt(fee.outstanding)} to pay</span>}
        </p>
      </div>
      {fee.payments?.length > 0 && (
        <ul className="mt-2 space-y-0.5 text-xs text-muted-foreground">
          {fee.payments.map((p) => (
            <li key={p.id}>
              {fmt(p.amount)} · {p.method}{p.receipt ? ` ${p.receipt}` : ""} · {new Date(p.received_at).toLocaleDateString()}
              {p.source === "paybill" ? " · matched from the paybill" : ""}{p.settled ? " · booked as fee income" : ""}
            </li>
          ))}
        </ul>
      )}
      {waiting && canRecord && !fee.paid && (
        <div className="mt-3 flex flex-wrap items-end gap-2">
          <AmountInput unstyled min="0" step="0.01" placeholder="Amount" value={form.amount}
                 onChange={(e) => setForm({ ...form, amount: e.target.value })}
                 className="h-9 w-28 rounded-md border border-input bg-background px-2 text-sm" />
          <input placeholder="Transaction code / reference" value={form.receipt}
                 onChange={(e) => setForm({ ...form, receipt: e.target.value })}
                 className="h-9 w-48 rounded-md border border-input bg-background px-2 text-sm" />
          <select value={form.method} onChange={(e) => setForm({ ...form, method: e.target.value })}
                  className="h-9 rounded-md border border-input bg-background px-2 text-sm">
            <option value="MPESA">MTN Mobile Money</option><option value="AIRTEL">Airtel Money</option><option value="CASH">Cash</option><option value="BANK">Bank</option>
          </select>
          <Btn onClick={submit} disabled={saving || !form.amount}>{saving ? "Saving…" : "Record fee payment"}</Btn>
          {err && <p className="w-full text-xs text-red-600">{err}</p>}
        </div>
      )}
    </div>
  );
}

function AutoDisburseModal({ open, onClose, onConfirm, loan, applicant, loading, fmt, bankOptions, k2Options }) {
  const thirdParty = loan?.payee_type === "third_party";
  const banks = bankOptions?.connections || [];
  const k2 = k2Options?.available && (!thirdParty || k2PaysPayee(loan));
  const [via, setVia] = useState("mpesa");
  const [dest, setDest] = useState({ channel: "mobile", phone: "", bank_code: "", account_number: "", name: "" });

  useEffect(() => {
    if (!open) return;
    const firstBank = banks.find((b) => (thirdParty ? b.can_send_bank : true));
    const preferK2 = k2 && k2Options?.prefer_from_amount != null
      && Number(loan?.disbursement_amount ?? loan?.principal_amount) >= Number(k2Options.prefer_from_amount);
    setVia(thirdParty ? (k2 ? "kopokopo" : firstBank ? String(firstBank.id) : "") : (preferK2 ? "kopokopo" : "mpesa"));
    setDest({
      channel: thirdParty ? "bank" : "mobile",
      phone: applicant?.phone_number || "",
      bank_code: "",
      account_number: thirdParty ? (loan?.payee_account || "") : "",
      name: thirdParty ? (loan?.payee_name || "") : (applicant?.full_name || ""),
    });
  }, [open]);  // eslint-disable-line react-hooks/exhaustive-deps

  const bank = banks.find((b) => String(b.id) === via);
  const viaK2 = via === "kopokopo";
  const setD = (k, v) => setDest((d) => ({ ...d, [k]: v }));
  const destOk = viaK2 ? (thirdParty || !!dest.phone.trim())
    : !bank || (dest.channel === "mobile" ? !!dest.phone.trim()
    : !!(dest.bank_code && dest.account_number.trim() && dest.name.trim()));

  const borrower = applicant?.full_name || "Borrower";
  const confirm = () => onConfirm(viaK2
    ? { disbursement_method: "kopokopo", destination: thirdParty ? {} : { phone: dest.phone } }
    : bank
    ? { disbursement_method: "bank", bank_connection: bank.id, destination: dest }
    : { disbursement_method: "auto" }, {
    // What the code step shows back to the staff member.
    to: viaK2
      ? (thirdParty ? payeeLine(loan) : `${borrower} · ${dest.phone}`)
      : bank
      ? (dest.channel === "mobile" ? `${dest.name || borrower} · ${dest.phone}` : `${dest.name} · account ${dest.account_number}`)
      : `${borrower} · ${applicant?.phone_number || "—"}`,
    via: viaK2 ? "Kopo Kopo" : bank ? `${bank.name} ${bank.account_number}` : "Mobile money",
  });

  const inputCls = "w-full rounded-lg border border-border bg-background px-3 py-2 text-xs text-foreground focus:outline-none focus:ring-1 focus:ring-brand-primary";
  const radio = (checked) => cn("h-3.5 w-3.5 rounded-full border-2 shrink-0", checked ? "border-brand-primary bg-brand-primary" : "border-muted-foreground/40");

  return (
    <ModalShell
      open={open} onClose={onClose} loading={loading}
      Icon={Send} title="Send disbursement"
      subtitle={viaK2 ? "Via Kopo Kopo" : bank ? `From ${bank.name} ${bank.account_number}` : "Via mobile money"}
      footer={<>
        <Btn variant="ghost" size="lg" onClick={onClose} disabled={loading}>Cancel</Btn>
        <Btn variant="auto" size="lg" onClick={confirm} disabled={loading || !via || !destOk}>
          {loading ? <><Loader2 className="h-4 w-4 animate-spin" />Sending…</> : <><Send className="h-4 w-4" />Send {fmt(payoutBreakdown(loan).net)}</>}
        </Btn>
      </>}
    >
      {(banks.length > 0 || k2 || thirdParty) && (
        <div className="space-y-1.5">
          <p className="text-[10px] font-bold capitalize text-muted-foreground">Send via</p>
          <div role="radiogroup" className="grid gap-2">
            {!thirdParty && (
              <button type="button" role="radio" aria-checked={via === "mpesa"} onClick={() => setVia("mpesa")}
                      className={cn("flex items-center gap-2 rounded-lg border px-3 py-2 text-left text-xs",
                        via === "mpesa" ? "border-brand-primary" : "border-border")}>
                <span className={radio(via === "mpesa")} />
                <span className="font-semibold text-foreground">Mobile money</span>
                <span className="text-muted-foreground">to {applicant?.phone_number || "the borrower"}</span>
              </button>
            )}
            {k2 && (
              <button type="button" role="radio" aria-checked={viaK2} onClick={() => setVia("kopokopo")}
                      className={cn("flex items-center gap-2 rounded-lg border px-3 py-2 text-left text-xs",
                        viaK2 ? "border-brand-primary" : "border-border")}>
                <span className={radio(viaK2)} />
                <span className="font-semibold text-foreground">Kopo Kopo</span>
                <span className="text-muted-foreground">
                  to {thirdParty ? payeeLine(loan) : applicant?.phone_number || "the borrower"}
                </span>
              </button>
            )}
            {banks.filter((b) => (thirdParty ? b.can_send_bank : true)).map((b) => (
              <button key={b.id} type="button" role="radio" aria-checked={via === String(b.id)}
                      onClick={() => { setVia(String(b.id)); if (!b.can_send_mobile) setD("channel", "bank"); }}
                      className={cn("flex items-center gap-2 rounded-lg border px-3 py-2 text-left text-xs",
                        via === String(b.id) ? "border-brand-primary" : "border-border")}>
                <span className={radio(via === String(b.id))} />
                <span className="font-semibold text-foreground">{b.name}</span>
                <span className="text-muted-foreground font-mono">{b.account_number}</span>
              </button>
            ))}
            {thirdParty && !k2 && !banks.some((b) => b.can_send_bank) && (
              <p className="text-xs text-muted-foreground">
                This loan is paid to {loan?.payee_name || "a third party"}. Connect a bank under Integrations to send it automatically, or record a manual disbursement.
              </p>
            )}
          </div>
        </div>
      )}

      {viaK2 ? (
        thirdParty ? (
          <div className="rounded-xl border border-border px-4 py-3 text-xs text-foreground">
            <p className="text-[10px] font-bold capitalize text-muted-foreground mb-1">Paid to</p>
            {payeeLine(loan)}
          </div>
        ) : (
          <div className="rounded-xl border border-border p-3 space-y-1">
            <label className="text-[10px] font-bold capitalize text-muted-foreground">Mobile money number</label>
            <input value={dest.phone} onChange={(e) => setD("phone", e.target.value)} className={cn(inputCls, "font-mono")} />
          </div>
        )
      ) : bank ? (
        <div className="rounded-xl border border-border p-3 space-y-3">
          {!thirdParty && bank.can_send_mobile && bank.can_send_bank && (
            <div className="flex gap-4 text-xs">
              {[["mobile", "Borrower's mobile money"], ["bank", "Bank account"]].map(([v, l]) => (
                <label key={v} className="flex items-center gap-1.5 cursor-pointer">
                  <input type="radio" name="dest-channel" checked={dest.channel === v} onChange={() => setD("channel", v)} />
                  {l}
                </label>
              ))}
            </div>
          )}
          {dest.channel === "mobile" ? (
            <div className="space-y-1">
              <label className="text-[10px] font-bold capitalize text-muted-foreground">Mobile money number</label>
              <input value={dest.phone} onChange={(e) => setD("phone", e.target.value)} className={cn(inputCls, "font-mono")} />
            </div>
          ) : (
            <div className="grid gap-2 sm:grid-cols-2">
              <div className="space-y-1 sm:col-span-2">
                <label className="text-[10px] font-bold capitalize text-muted-foreground">Bank</label>
                <select value={dest.bank_code} onChange={(e) => setD("bank_code", e.target.value)} className={inputCls}>
                  <option value="">Choose the receiving bank…</option>
                  {(bankOptions?.banks || []).map((x) => <option key={x.code} value={x.code}>{x.name}</option>)}
                </select>
              </div>
              <div className="space-y-1">
                <label className="text-[10px] font-bold capitalize text-muted-foreground">Account number</label>
                <input value={dest.account_number} onChange={(e) => setD("account_number", e.target.value)} className={cn(inputCls, "font-mono")} />
              </div>
              <div className="space-y-1">
                <label className="text-[10px] font-bold capitalize text-muted-foreground">Account name</label>
                <input value={dest.name} onChange={(e) => setD("name", e.target.value)} className={inputCls} placeholder="As the bank has it" />
              </div>
            </div>
          )}
        </div>
      ) : !thirdParty && (
        <div className="rounded-xl border border-border divide-y divide-border">
          {[
            ["Recipient", applicant?.full_name    || "—", false],
            ["Mobile money", applicant?.phone_number || "—", true ],
          ].map(([lbl, val, mono]) => (
            <div key={lbl} className="flex items-center justify-between px-4 py-2.5">
              <span className="text-xs text-muted-foreground">{lbl}</span>
              <span className={`text-xs font-semibold text-foreground ${mono ? "tabular-nums" : ""}`}>{val}</span>
            </div>
          ))}
        </div>
      )}
      <DisbursementAmountBox loan={loan} fmt={fmt} />
      <p className="text-xs text-muted-foreground">Payouts can't be reversed. Check the recipient first.</p>
    </ModalShell>
  );
}

const PAYEE_KIND_LABEL = { supplier: "supplier", individual: "another person" };
const payeeLine = (loan) => {
  const how = { mtn: "MTN MoMo", airtel: "Airtel Money", cash: "Cash", paybill: "Paybill", till: "Till", bank: "Bank", other: "" }[loan?.payee_channel] || "";
  return [loan?.payee_name, [how, loan?.payee_account, loan?.payee_bank].filter(Boolean).join(" "),
          loan?.payee_reference && `acc ${loan.payee_reference}`].filter(Boolean).join(" · ");
};

function ManualDisburseModal({ open, onClose, onConfirm, loan, loading, fmt, disburseDate, setDisburseDate, reference, setReference,
  method, setMethod, account, setAccount, correcting = false, reason = "", setReason }) {
  const input = "w-full rounded-xl border border-border bg-muted px-3 py-2.5 text-sm text-foreground focus:outline-none focus:ring-2 focus:ring-brand-primary/25 focus:border-brand-primary/40 transition-all";
  const missing = correcting ? !reason.trim() : (!method || (loan?.payee_type === "third_party" && !reference?.trim()));
  return (
    <ModalShell
      open={open} onClose={onClose} loading={loading}
      title={correcting ? "Correct disbursement" : "Record disbursement"}
      subtitle={correcting ? "Fix how this payout was recorded" : "Funds already paid out by cash, mobile money or bank"}
      footer={<>
        <Btn variant="ghost" size="lg" onClick={onClose} disabled={loading}>Cancel</Btn>
        <Btn variant="primary" size="lg" onClick={onConfirm} disabled={loading || !disburseDate || missing}>
          {loading ? <><Loader2 className="h-4 w-4 animate-spin" />Recording…</> : <><CircleCheck className="h-4 w-4" />{correcting ? "Save correction" : "Record disbursement"}</>}
        </Btn>
      </>}
    >
      <DisbursementAmountBox loan={loan} fmt={fmt} />
      {loan?.payee_type === "third_party" && (
        <div className="rounded-xl bg-brand-primary/5 border border-brand-primary/20 px-4 py-3 text-xs">
          <p className="font-bold text-brand-primary">Paid to: {loan.payee_name}{PAYEE_KIND_LABEL[loan.payee_kind] ? ` (${PAYEE_KIND_LABEL[loan.payee_kind]})` : ""}</p>
          <p className="text-muted-foreground mt-0.5">{payeeLine(loan)}</p>
        </div>
      )}
      <div className="grid grid-cols-2 gap-3">
        <div className="space-y-1.5">
          <label className="text-[10px] font-bold capitalize text-muted-foreground">Sent by {!correcting && "*"}</label>
          <select value={method} onChange={(e) => setMethod(e.target.value)} className={input}>
            <option value="">{correcting ? "Leave as it is" : "Choose…"}</option>
            <option value="mpesa">MTN Mobile Money</option>
            <option value="airtel">Airtel Money</option>
            <option value="bank">Bank</option>
            <option value="cash">Cash</option>
          </select>
        </div>
        <div className="space-y-1.5">
          <label className="text-[10px] font-bold capitalize text-muted-foreground">From account</label>
          <input value={account} onChange={(e) => setAccount(e.target.value)} maxLength={60} placeholder="Account or merchant code"
            disabled={!method} className={`${input} disabled:opacity-50`} />
        </div>
      </div>
      <div className="space-y-1.5">
        <label className="text-[10px] font-bold capitalize text-muted-foreground">
          Payment reference {loan?.payee_type === "third_party" && <span className="text-red-500">*</span>}
        </label>
        <input
          value={reference} onChange={(e) => setReference(e.target.value)} placeholder="Mobile money or bank transaction code"
          className="w-full rounded-xl border border-border bg-muted px-3 py-2.5 text-sm text-foreground focus:outline-none focus:ring-2 focus:ring-brand-primary/25 focus:border-brand-primary/40 transition-all"
        />
      </div>
      <div className="space-y-1.5">
        <label className="text-[10px] font-bold capitalize text-muted-foreground">
          Disbursement date
        </label>
        <input
          type="date" value={disburseDate} max={todayISO()}
          onChange={(e) => setDisburseDate(e.target.value)}
          className="w-full rounded-xl border border-border bg-muted px-3 py-2.5 text-sm text-foreground focus:outline-none focus:ring-2 focus:ring-brand-primary/25 focus:border-brand-primary/40 transition-all"
        />
        <p className="text-[11px] text-muted-foreground">
          The due date counts from this date.{correcting && " It can't change once payments or penalties are on the loan."}
        </p>
      </div>
      {correcting && (
        <div className="space-y-1.5">
          <label className="text-[10px] font-bold capitalize text-muted-foreground">Reason *</label>
          <input value={reason} onChange={(e) => setReason(e.target.value)} className={input} />
        </div>
      )}
    </ModalShell>
  );
}

/* Staff sends a payment prompt; the borrower enters their PIN on their phone.
   With a mobile money API set up for prompts (Integrations → Bank → MTN MoMo)
   it goes through that (banking request-to-pay), otherwise M-Pesa STK. Nothing
   is posted until the provider confirms the payment. */
function SendStkPromptModal({ open, onClose, loanId, phone, fmt, outstanding_balance, onPaid }) {
  const [momo, setMomo]       = useState(null);     // { id, name, wallet_name } when prompts go via a mobile money API
  const [amount, setAmount]   = useState("");
  const [toOther, setToOther] = useState(false);
  const [other, setOther]     = useState("");
  const [stage, setStage]     = useState("form");   // form | sending | waiting | done
  const [result, setResult]   = useState(null);     // { status, title, message, phone_hint }
  const [error, setError]     = useState("");

  const outstanding = Math.floor(parseFloat(outstanding_balance) || 0);
  const amountNum   = parseInt(amount, 10) || 0;
  const isValid     = amountNum >= 1 && amountNum <= Math.ceil(parseFloat(outstanding_balance) || 0)
                      && (!toOther || other.trim().length >= 9);

  useEffect(() => {
    if (open) { setAmount(outstanding ? String(outstanding) : ""); setToOther(!phone); setOther(""); setStage("form"); setResult(null); setError(""); }
    if (open) {
      BankingService.getRequestOptions()
        .then((r) => setMomo(r?.connections?.[0] || null))
        .catch(() => setMomo(null));   // no bank integrations in the plan, or none set up: M-Pesa
    }
  }, [open]); // eslint-disable-line react-hooks/exhaustive-deps

  // Poll every 3s while the prompt is on the borrower's phone.
  useEffect(() => {
    if (stage !== "waiting" || !result?.id) return undefined;
    let stopped = false;
    const tick = async () => {
      try {
        const s = momo ? await BankingService.getPaymentRequest(result.id) : await LoanService.getStkPushStatus(result.id);
        if (stopped) return;
        if (s.status !== "processing") {
          setResult((r) => ({ ...r, ...s }));
          setStage("done");
          if (s.status === "completed") onPaid?.();
        }
      } catch { /* keep polling — a blip shouldn't end the wait */ }
    };
    const timer = setInterval(tick, 3000);
    return () => { stopped = true; clearInterval(timer); };
  }, [stage, result?.id, momo]); // eslint-disable-line react-hooks/exhaustive-deps

  const send = async () => {
    setStage("sending"); setError("");
    try {
      const to = toOther ? other.trim() : "";
      const res = momo
        ? await BankingService.sendPaymentRequest({ loan: loanId, amount: amountNum, phone: to, connection: momo.id })
        : await LoanService.sendStkPush(loanId, { amount: amountNum, phone: to });
      setResult(res);
      setStage("waiting");
    } catch (e) {
      setError(e.response?.data?.detail || e.response?.data?.message || "Couldn't send the payment prompt.");
      setStage("form");
    }
  };

  const busy = stage === "sending";
  const close = () => { if (!busy) onClose(); };
  const done  = stage === "done";
  const paid  = done && result?.status === "completed";

  return (
    <ModalShell
      open={open} onClose={close} loading={busy}
      Icon={Smartphone} title={momo ? `Send ${momo.wallet_name} prompt` : "Send payment prompt"}
      subtitle={`Outstanding: ${fmt(outstanding_balance)}`}
      iconBg="" iconColor="text-brand-primary dark:text-brand-secondary"
      footer={stage === "form" || stage === "sending" ? <>
        <Btn variant="ghost" onClick={close} disabled={busy}>Cancel</Btn>
        <Btn variant="repay" onClick={send} disabled={busy || !isValid}>
          {busy ? <><Loader2 className="h-3 w-3 animate-spin" />Sending…</> : <><Smartphone className="h-3 w-3" />Send Prompt</>}
        </Btn>
      </> : <Btn variant={done ? "primary" : "ghost"} onClick={close}>{done ? "Close" : "Close (keep waiting in background)"}</Btn>}
    >
      {(stage === "form" || stage === "sending") && <>
        <div className="space-y-1.5">
          <label className="text-[10px] font-bold capitalize text-muted-foreground">Amount *</label>
          <AmountInput unstyled decimals={0}
            step="1" min="1" value={amount} onChange={(e) => setAmount(e.target.value.replace(/\D/g, ""))}
            className="w-full rounded-xl border border-border bg-muted px-3 py-2.5 text-sm text-foreground focus:outline-none focus:ring-2 focus:ring-brand-primary/25 focus:border-brand-primary/40 transition-all"
          />
          <p className="text-[10px] text-muted-foreground">Whole shillings only. Up to the outstanding balance.</p>
        </div>
        <div className="space-y-2">
          <label className="text-[10px] font-bold capitalize text-muted-foreground">Send to</label>
          {phone && (
            <label className="flex items-center gap-2 text-xs text-foreground cursor-pointer">
              <input type="radio" checked={!toOther} onChange={() => setToOther(false)} className="accent-brand-primary" />
              Client's phone <span className="font-mono font-bold">{phone}</span>
            </label>
          )}
          <label className="flex items-center gap-2 text-xs text-foreground cursor-pointer">
            <input type="radio" checked={toOther} onChange={() => setToOther(true)} className="accent-brand-primary" />
            Another number (someone paying for the client)
          </label>
          {toOther && (
            <input
              value={other} onChange={(e) => setOther(e.target.value)} placeholder="07XX XXX XXX" inputMode="tel"
              className="w-full rounded-xl border border-border bg-muted px-3 py-2.5 text-sm font-mono text-foreground focus:outline-none focus:ring-2 focus:ring-brand-primary/25 focus:border-brand-primary/40 transition-all"
            />
          )}
        </div>
        {error && (
          <p className="text-xs text-red-600 flex items-start gap-1.5"><AlertCircle className="h-3.5 w-3.5 shrink-0 mt-0.5" />{error}</p>
        )}
        <p className="text-[11px] text-muted-foreground leading-relaxed">
          The phone will show a prompt to pay you. The repayment is recorded automatically
          once the client enters their PIN.
        </p>
      </>}

      {stage === "waiting" && (
        <div className="flex flex-col items-center text-center gap-3 py-4">
          <Loader2 className="h-8 w-8 animate-spin text-brand-primary dark:text-brand-secondary" />
          <p className="text-sm font-bold text-foreground">Waiting for the client to enter their PIN…</p>
          <p className="text-xs text-muted-foreground">Prompt sent to {result?.phone_hint || "the phone"}. It expires in {momo ? "a few minutes" : "about a minute"}.</p>
        </div>
      )}

      {done && (
        <div className="flex flex-col items-center text-center gap-2 py-4">
          {paid
            ? <CheckCircle className="h-9 w-9 text-brand-primary dark:text-brand-secondary" />
            : <AlertCircle className="h-9 w-9 text-amber-500" />}
          <p className="text-sm font-bold text-foreground">{paid ? "Payment received" : (result?.title || "Not paid")}</p>
          <p className="text-xs text-muted-foreground">
            {paid ? `${fmt(result?.amount)} has been received. ${momo ? (result?.message || "") : "It was applied to this loan."}` : (result?.message || "The client didn't complete the payment.")}
          </p>
        </div>
      )}
    </ModalShell>
  );
}

function RecordRepaymentModal({ open, onClose, onConfirm, loading, fmt, outstanding_balance }) {
  const [amount,        setAmount]        = useState("");
  const [paymentDate,   setPaymentDate]   = useState(todayISO());
  const [paymentMethod, setPaymentMethod] = useState("cash");
  const [reference,     setReference]     = useState("");

  const reset = () => { setAmount(""); setPaymentDate(todayISO()); setPaymentMethod("cash"); setReference(""); };
  const handleClose   = () => { reset(); onClose(); };
  const handleConfirm = () => onConfirm({ amount, payment_date: paymentDate, payment_method: paymentMethod, reference });

  const amountNum   = parseFloat(amount) || 0;
  const outstanding = parseFloat(outstanding_balance) || 0;
  const isOverpay   = amountNum > outstanding && amountNum > 0;
  const isValid     = amountNum > 0 && paymentDate;

  const methods = [
    { value: "mpesa", label: "MTN MoMo", Icon: Smartphone  },
    { value: "airtel", label: "Airtel Money", Icon: Smartphone },
    { value: "bank",  label: "Bank",   Icon: Building2   },
    { value: "cash",  label: "Cash",   Icon: Wallet      },
  ];

  return (
    <ModalShell
      open={open} onClose={handleClose} loading={loading}
      Icon={ReceiptText} title="Record repayment"
      iconBg="" iconColor="text-brand-primary dark:text-brand-secondary"
      footer={<>
        <Btn variant="ghost" onClick={handleClose} disabled={loading}>Cancel</Btn>
        <Btn variant="repay" onClick={handleConfirm} disabled={loading || !isValid}>
          {loading ? <><Loader2 className="h-3 w-3 animate-spin" />Recording…</> : <><ReceiptText className="h-3 w-3" />Record Repayment</>}
        </Btn>
      </>}
    >
      <div className="flex items-center justify-between rounded-xl border border-border bg-muted/60 px-4 py-3">
        <div>
          <p className="text-[10px] font-bold capitalize text-muted-foreground">Outstanding balance</p>
          <p className="mt-0.5 text-xl font-bold tabular-nums text-brand-primary dark:text-brand-secondary">{fmt(outstanding_balance)}</p>
        </div>
        {outstanding > 0 && (
          <button type="button" onClick={() => setAmount(String(outstanding))}
                  className="text-xs font-semibold text-brand-primary dark:text-brand-secondary hover:underline">
            Pay in full
          </button>
        )}
      </div>
      <div className="space-y-1.5">
        <label className="text-[10px] font-bold capitalize text-muted-foreground">Amount *</label>
        <AmountInput unstyled
          step="0.01" min="0.01" value={amount}
          onChange={(e) => setAmount(e.target.value)}
          placeholder="e.g. 5,000.00"
          className="w-full rounded-xl border border-border bg-muted px-3 py-2.5 text-sm text-foreground placeholder:text-muted-foreground/60 focus:outline-none focus:ring-2 focus:ring-brand-primary/25 focus:border-brand-primary/40 transition-all"
        />
        {isOverpay && (
          <p className="text-[10px] text-amber-600 font-semibold flex items-center gap-1">
            <AlertTriangle className="h-3 w-3" /> Exceeds outstanding — excess will be credited to member's wallet.
          </p>
        )}
      </div>
      <div className="space-y-1.5">
        <label className="text-[10px] font-bold capitalize text-muted-foreground flex items-center gap-1">
          <Calendar className="h-3 w-3" /> Payment date *
        </label>
        <input
          type="date" value={paymentDate} max={todayISO()}
          onChange={(e) => setPaymentDate(e.target.value)}
          className="w-full rounded-xl border border-border bg-muted px-3 py-2.5 text-sm text-foreground focus:outline-none focus:ring-2 focus:ring-brand-primary/25 focus:border-brand-primary/40 transition-all"
        />
      </div>
      <div className="space-y-1.5">
        <label className="text-[10px] font-bold capitalize text-muted-foreground">Payment method *</label>
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
          {methods.map(({ value, label, Icon }) => (
            <button
              key={value} type="button"
              onClick={() => setPaymentMethod(value)}
              className={`flex flex-col items-center gap-1.5 rounded-xl py-3 border text-[11px] font-bold transition-all ${
                paymentMethod === value
                  ? "bg-brand-primary text-white border-brand-primary shadow-sm"
                  : "bg-card text-muted-foreground border-border hover:border-brand-primary/30 hover:text-brand-primary"
              }`}
            >
              <Icon className="h-4 w-4" />
              {label}
            </button>
          ))}
        </div>
      </div>
      <div className="space-y-1.5">
        <label className="text-[10px] font-bold capitalize text-muted-foreground">Reference no.</label>
        <input
          type="text" value={reference}
          onChange={(e) => setReference(e.target.value)}
          placeholder={paymentMethod === "mpesa" ? "e.g. QWE123ABC" : "e.g. Bank ref / receipt no."}
          className="w-full rounded-xl border border-border bg-muted px-3 py-2.5 text-sm text-foreground placeholder:text-muted-foreground/60 focus:outline-none focus:ring-2 focus:ring-brand-primary/25 focus:border-brand-primary/40 transition-all"
        />
      </div>
    </ModalShell>
  );
}

function RolloverModal({
  open, onClose, onConfirm, loading, loadingStage,
  outstanding_balance, loan_product, interest_rate,
  fmt,
  customRate, setCustomRate,
  rolloverFee, setRolloverFee,
  durationDays, setDurationDays,
}) {
  const DEFAULT_ROLLOVER_FEE = 500;
  const presets       = [10, 14, 30];
  const isPreset      = presets.includes(Number(durationDays));
  const principal     = Number(outstanding_balance || 0);
  const rate          = Number(customRate || loan_product?.interest_rate || 0);
  const yieldAmt      = (principal * rate) / 100;
  const flatFee       = Number(rolloverFee !== "" ? rolloverFee : DEFAULT_ROLLOVER_FEE);
  const totalRepay    = principal + yieldAmt + flatFee;

  const preview = [
    ["New principal",           fmt(outstanding_balance)],
    ["Cumulative Interest",     customRate ? `${customRate}%` : `${loan_product?.interest_rate ?? "—"}% (default)`],
    ["Interest amount",         fmt(yieldAmt)],
    ["Rollover processing fee", fmt(flatFee)],
    ["Total repayment",         fmt(totalRepay)],
    ["Duration",                durationDays ? `${durationDays} days` : "Product default"],
  ];

  /* ── Loading stage messages ── */
  const stageLabel = {
    submitting: "Submitting rollover…",
    processing: "Processing on server — this can take a minute…",
    refetching: "Refreshing loan details…",
  }[loadingStage] || "Processing…";

  return (
    <ModalShell
      open={open} onClose={onClose} loading={loading}
      Icon={RefreshCw} title="Roll over loan"
      subtitle="Restructure outstanding balance into a new active loan"
      iconBg="bg-brand-accent/10" iconColor="text-brand-accent"
      footer={<>
        <Btn variant="ghost" onClick={onClose} disabled={loading}>Cancel</Btn>
        <Btn variant="rollover" onClick={onConfirm} disabled={loading}>
          {loading
            ? <><Loader2 className="h-3 w-3 animate-spin" />{stageLabel}</>
            : <><RefreshCw className="h-3 w-3" />Confirm Rollover</>}
        </Btn>
      </>}
    >
      {/* Processing banner shown while waiting */}
      {loading && loadingStage === "processing" && (
        <div className="rounded-xl bg-amber-50 border border-amber-200 px-4 py-3 flex items-start gap-3">
          <Loader2 className="h-4 w-4 text-amber-500 shrink-0 mt-0.5 animate-spin" />
          <div>
            <p className="text-xs font-bold text-amber-700">Processing rollover on the server</p>
            <p className="text-[11px] text-amber-600 mt-0.5 leading-relaxed">
              This can take up to 2 minutes. Please do not close this window. If it times out,
              check the loan list — the rollover may have succeeded.
            </p>
          </div>
        </div>
      )}

      <div className="rounded-xl bg-brand-primary/5 border border-brand-primary/15 px-4 py-3 flex items-center justify-between">
        <span className="text-xs text-brand-primary/70 font-semibold">Balance being rolled over</span>
        <span className="font-mono text-sm font-bold text-brand-primary">{fmt(outstanding_balance)}</span>
      </div>

      <div className="grid grid-cols-2 gap-3">
        {/* Cumulative Interest rate override */}
        <div className="space-y-1.5">
          <label className="text-[10px] font-bold capitalize text-muted-foreground flex items-center gap-1">
            <Percent className="h-2.5 w-2.5" /> Cumulative Interest (%)
          </label>
          <div className="relative">
            <input
              type="number" step="0.01" min="0" value={customRate}
              onChange={(e) => setCustomRate(e.target.value)}
              placeholder={`Default: ${loan_product?.interest_rate ?? "—"}%`}
              disabled={loading}
              className="w-full rounded-xl border border-border bg-muted px-3 py-2.5 text-sm text-foreground placeholder:text-muted-foreground/60 focus:outline-none focus:ring-2 focus:ring-brand-primary/25 transition-all pr-7 disabled:opacity-50"
            />
            {customRate && !loading && (
              <button onClick={() => setCustomRate("")} className="absolute right-2.5 top-1/2 -translate-y-1/2 text-muted-foreground/50 hover:text-foreground">
                <X className="h-3 w-3" />
              </button>
            )}
          </div>
        </div>
        {/* Rollover processing fee — flat amount, default 500 */}
        <div className="space-y-1.5">
          <label className="text-[10px] font-bold capitalize text-muted-foreground flex items-center gap-1">
            <HandCoins className="h-2.5 w-2.5" /> Rollover Processing Fee
          </label>
          <div className="relative">
            <AmountInput unstyled
              step="1" min="0" value={rolloverFee}
              onChange={(e) => setRolloverFee(e.target.value)}
              placeholder="Default: 500"
              disabled={loading}
              className="w-full rounded-xl border border-border bg-muted px-3 py-2.5 text-sm text-foreground placeholder:text-muted-foreground/60 focus:outline-none focus:ring-2 focus:ring-brand-primary/25 transition-all pr-7 disabled:opacity-50"
            />
            {rolloverFee && !loading && (
              <button onClick={() => setRolloverFee("")} className="absolute right-2.5 top-1/2 -translate-y-1/2 text-muted-foreground/50 hover:text-foreground">
                <X className="h-3 w-3" />
              </button>
            )}
          </div>
        </div>
      </div>

      <div className="space-y-1.5">
        <label className="text-[10px] font-bold capitalize text-muted-foreground flex items-center gap-1">
          <Timer className="h-2.5 w-2.5" /> Duration
        </label>
        <div className="flex gap-2">
          {presets.map((d) => (
            <button
              key={d} type="button"
              disabled={loading}
              onClick={() => setDurationDays(String(d))}
              className={`flex-1 rounded-xl py-2.5 text-[11px] font-bold capitalize border transition-all disabled:opacity-50 ${
                durationDays === String(d)
                  ? "bg-brand-primary text-white border-brand-primary"
                  : "bg-card text-muted-foreground border-border hover:border-brand-primary/30 hover:text-brand-primary"
              }`}
            >{d}d</button>
          ))}
          <input
            type="number" min="1"
            disabled={loading}
            value={isPreset ? "" : durationDays}
            onChange={(e) => setDurationDays(e.target.value)}
            placeholder="Custom"
            className={`flex-1 rounded-xl border px-2 py-2.5 text-sm text-center placeholder:text-muted-foreground/60 focus:outline-none focus:ring-2 focus:ring-brand-primary/25 transition-all disabled:opacity-50 ${
              !isPreset && durationDays ? "border-brand-primary/40 bg-brand-primary/5 text-brand-primary font-bold" : "border-border bg-muted text-foreground"
            }`}
          />
        </div>
      </div>

      <div className="rounded-xl bg-brand-primary/5 border border-brand-primary/15 overflow-hidden">
        <div className="px-4 py-2.5 border-b border-brand-primary/10">
          <p className="text-[10px] font-bold capitalize text-brand-primary/50">Rollover preview</p>
        </div>
        <div className="px-4 py-3 space-y-2">
          {preview.map(([label, value]) => (
            <div key={label} className="flex items-center justify-between text-xs">
              <span className="text-brand-primary/60">{label}</span>
              <span className={`font-bold ${label === "Total repayment" ? "text-brand-primary text-sm" : "text-brand-primary/80"}`}>{value}</span>
            </div>
          ))}
        </div>
      </div>
    </ModalShell>
  );
}

function DisbursementFailureBanner({ loan, fmt, onRetry, retryLoading }) {
  if (loan?.loan_status !== "Disbursement_Failed") return null;

  return (
    <div className="rounded-2xl border border-red-200 bg-red-50 px-5 py-4 flex items-start gap-3">
      <AlertCircle className="shrink-0 mt-0.5 h-4 w-4 text-red-500" />
      <div className="flex-1 min-w-0">
        <p className="text-sm font-bold text-red-700">Disbursement Failed</p>
        {loan.disbursement_error_message && (
          <p className="text-xs text-red-600 mt-1 leading-relaxed">
            {loan.disbursement_error_message}
          </p>
        )}
        {loan.disbursement_failed_at && (
          <p className="text-[10px] text-red-400 mt-1 flex items-center gap-1">
            <Clock className="h-3 w-3" /> Failed at {new Date(loan.disbursement_failed_at).toLocaleString("en-UG")}
          </p>
        )}
      </div>
      {loan.can_retry_disbursement && (
        <button
          onClick={onRetry}
          disabled={retryLoading}
          className="inline-flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-[11px] font-bold capitalize bg-red-600 text-white hover:bg-red-700 disabled:opacity-40 disabled:cursor-not-allowed shrink-0 transition-all active:scale-[.97]"
        >
          {retryLoading
            ? <><Loader2 className="h-3 w-3 animate-spin" />Retrying…</>
            : <><RefreshCw className="h-3 w-3" />Retry Disbursement</>}
        </button>
      )}
    </div>
  );
}

function RetryDisbursementModal({ open, onClose, onConfirm, loan, loading, fmt }) {
  const amount = fmt(loan?.principal_amount);
  const phone  = loan?.applicant?.phone_number || "—";
  return (
    <ModalShell
      open={open} onClose={onClose} loading={loading}
      Icon={RefreshCw} title="Retry disbursement"
      subtitle="Queue a new mobile money payment"
      iconBg="bg-red-50" iconColor="text-red-600"
      footer={<>
        <Btn variant="ghost" onClick={onClose} disabled={loading}>Cancel</Btn>
        <Btn variant="danger" onClick={onConfirm} disabled={loading}>
          {loading ? <><Loader2 className="h-3 w-3 animate-spin" />Sending…</> : <><RefreshCw className="h-3 w-3" />Confirm Retry</>}
        </Btn>
      </>}
    >
      <p className="text-sm text-muted-foreground leading-relaxed">
        Retry disbursement of <span className="font-bold text-foreground">{amount}</span> to phone{" "}
        <span className="font-mono font-bold text-foreground">{phone}</span>?
        This will send a new mobile money payment.
      </p>
      {loan?.disbursement_error_message && (
        <div className="rounded-xl bg-red-50 border border-red-200 px-4 py-3">
          <p className="text-[10px] font-bold capitalize text-red-400 mb-1">Previous failure reason</p>
          <p className="text-xs text-red-600">{loan.disbursement_error_message}</p>
        </div>
      )}
      <div className="rounded-xl bg-amber-50 border border-amber-200 px-4 py-3 flex items-start gap-3">
        <AlertTriangle className="h-4 w-4 text-amber-500 shrink-0 mt-0.5" />
        <p className="text-xs text-amber-700 leading-relaxed">
          Before retrying, verify that the previous disbursement was NOT received by the client.
          Double-check the mobile money transaction history.
        </p>
      </div>
    </ModalShell>
  );
}

/* Step 2 of every payout that moves money (M-Pesa B2C, bank, Kopo Kopo, retry):
   the code texted to the staff member's own phone. The backend refuses the
   payout without it (loans.services.disbursement_otp), so a stolen session alone
   can't send money. */
const mmss = (s) => `${Math.floor(Math.max(s, 0) / 60)}:${String(Math.max(s, 0) % 60).padStart(2, "0")}`;

function PayoutCodeModal({ otp, onClose, onBack, onSubmit, onResend }) {
  const [code, setCode] = useState("");
  const [now, setNow] = useState(Date.now());
  const [busy, setBusy] = useState(null);           // "verify" | "resend" | null
  const [error, setError] = useState(null);         // { message, dead }

  const challenge = otp?.challenge;
  useEffect(() => { setCode(""); setError(null); }, [challenge?.otp_ref]);
  useEffect(() => {
    if (!otp) return undefined;
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, [otp]);

  if (!otp) return null;
  const elapsed = Math.floor((now - otp.issuedAt) / 1000);
  const resendIn = Math.max((challenge.resend_in ?? 30) - elapsed, 0);
  const expiresIn = Math.max((challenge.expires_in ?? 600) - elapsed, 0);
  const expired = expiresIn === 0;
  const dead = expired || error?.dead;

  const submit = async (value = code) => {
    if (value.length !== 6 || busy || dead) return;
    setBusy("verify"); setError(null);
    const res = await onSubmit(value);
    setBusy(null);
    if (res?.error) { setError(res.error); setCode(""); }
  };
  const resend = async () => {
    setBusy("resend"); setError(null);
    const res = await onResend();
    setBusy(null);
    if (res?.error) setError(res.error);
  };
  const onCode = (v) => { setCode(v); if (error && !error.dead) setError(null); if (v.length === 6) submit(v); };

  return (
    <ModalShell
      open onClose={onClose} loading={!!busy}
      Icon={ShieldCheck} title="Confirm payout"
      subtitle="Step 2 of 2 · enter the code we just sent you"
      footer={<>
        <Btn variant="ghost" size="lg" onClick={onBack} disabled={!!busy}>
          <ArrowLeft className="h-4 w-4" />Back
        </Btn>
        <Btn variant="auto" size="lg" onClick={() => submit()} disabled={!!busy || code.length !== 6 || dead}>
          {busy === "verify"
            ? <><Loader2 className="h-4 w-4 animate-spin" />Sending…</>
            : <><Send className="h-4 w-4" />Confirm and send {otp.summary.amount}</>}
        </Btn>
      </>}
    >
      <div className="rounded-xl border border-border divide-y divide-border">
        <div className="flex items-baseline justify-between px-4 py-3">
          <span className="text-xs font-semibold text-muted-foreground">Sending</span>
          <span className="text-lg font-bold tabular-nums text-foreground">{otp.summary.amount}</span>
        </div>
        {[["To", otp.summary.to], ["Via", otp.summary.via]].filter(([, v]) => v).map(([lbl, val]) => (
          <div key={lbl} className="flex items-center justify-between gap-4 px-4 py-2.5">
            <span className="text-xs text-muted-foreground">{lbl}</span>
            <span className="text-xs font-semibold text-foreground text-right">{val}</span>
          </div>
        ))}
      </div>

      <div className="space-y-3">
        <div className="flex items-start gap-2">
          <Smartphone className="h-4 w-4 shrink-0 mt-0.5 text-brand-primary dark:text-brand-secondary" />
          <p className="text-xs text-muted-foreground leading-relaxed">
            We sent a 6-digit code to <span className="font-semibold text-foreground">{challenge.sent_to}</span>.
            The message names this amount and recipient. Check they match before you enter it.
          </p>
        </div>
        <OtpInput value={code} onChange={onCode} autoFocus disabled={busy === "verify" || dead} />
        {error && (
          <p role="alert" className="flex items-center gap-1.5 text-xs font-medium text-red-600 dark:text-red-400">
            <AlertCircle className="h-3.5 w-3.5 shrink-0" />{error.message}
          </p>
        )}
        <div className="flex items-center justify-between text-xs">
          <span className={cn("tabular-nums", expired ? "text-red-600 dark:text-red-400" : "text-muted-foreground")}>
            {expired ? "Code expired" : `Expires in ${mmss(expiresIn)}`}
          </span>
          {dead ? (
            <Btn variant="outline" onClick={resend} disabled={busy === "resend"}>
              {busy === "resend" ? <Loader2 className="h-3 w-3 animate-spin" /> : <RefreshCw className="h-3 w-3" />}
              Send a new code
            </Btn>
          ) : (
            <button
              type="button" onClick={resend} disabled={resendIn > 0 || !!busy}
              className="font-medium text-brand-primary dark:text-brand-secondary hover:underline disabled:no-underline disabled:text-muted-foreground disabled:cursor-not-allowed tabular-nums"
            >
              {busy === "resend" ? "Sending…" : resendIn > 0 ? `Resend in ${mmss(resendIn)}` : "Resend code"}
            </button>
          )}
        </div>
      </div>

      <p className="text-[11px] leading-relaxed text-muted-foreground">
        Didn't start this payout? Don't enter the code. Change your password and tell your administrator.
      </p>
    </ModalShell>
  );
}

function ConfirmModal({ open, onClose, onConfirm, title, description, confirmLabel, confirmVariant = "primary", confirmIcon: ConfirmIcon = CircleCheck, Icon = BadgeCheck, loading, children }) {
  return (
    <ModalShell
      open={open} onClose={onClose} loading={loading}
      Icon={Icon} title={title}
      footer={<>
        <Btn variant="ghost" size="lg" onClick={onClose} disabled={loading}>Cancel</Btn>
        <Btn variant={confirmVariant} size="lg" onClick={onConfirm} disabled={loading}>
          {loading ? <><Loader2 className="h-4 w-4 animate-spin" />Processing…</> : <><ConfirmIcon className="h-4 w-4" />{confirmLabel}</>}
        </Btn>
      </>}
    >
      <p className="text-sm text-muted-foreground leading-relaxed">{description}</p>
      {children}
    </ModalShell>
  );
}

/* ══════════════════════════ PAGE ══════════════════════════ */

export default function LoanApplicationDetailPage() {
  const [tab, setTab] = useTabParam("overview");
  const { id }         = useParams();
  const navigate       = useNavigate();
  const localization    = useLocalization();
  const currencySymbol = useCurrency();
  const fmt = (n) => fmtMoney(n, currencySymbol);
  const fmtDate = (d, opts) => formatDate(d, localization, opts);

  // Role-based permission gates
  const { user: authUser } = useAuth();
  const { hasPermission } = usePermissions();
  const { isFeatureEnabled, label } = useFeatures();
  const memberLabel = label('member', 'Member');

  const [loan,          setLoan]          = useState(null);
  const [loading,       setLoading]       = useState(true);
  const [error,         setError]         = useState(null);
  const [toast,         setToast]         = useState(null);
  const [actionLoading, setActionLoading] = useState(false);

  /* ── Rollover state ── */
  // Settings → Financial → Loan Rollover; off means the lender doesn't roll loans over by hand.
  const [rolloverAllowed,   setRolloverAllowed]   = useState(false);
  useEffect(() => {
    OrganizationSettingsService.getSettings()
      .then((s) => setRolloverAllowed(Boolean(s?.financial?.rollover_enabled)))
      .catch(() => {});
  }, []);
  const [rolloverOpen,      setRolloverOpen]      = useState(false);
  const [rolloverLoading,   setRolloverLoading]   = useState(false);
  const [rolloverStage,     setRolloverStage]      = useState(""); // "submitting" | "processing" | "refetching"
  const [rolloverRate,      setRolloverRate]      = useState("");
  const [rolloverFee,       setRolloverFee]       = useState(""); // flat amount, defaults to 500 in modal
  const [rolloverDays,      setRolloverDays]      = useState("");

  const [approveOpen,    setApproveOpen]    = useState(false);
  const [approvedOpen,   setApprovedOpen]   = useState(false);   // "Loan approved" summary after approving
  const [stkOpen,        setStkOpen]        = useState(false);

  const [earlyPayOpen,    setEarlyPayOpen]    = useState(false);
  const [settleOpen,      setSettleOpen]      = useState(false);
  const [settlements,     setSettlements]     = useState([]);
  const [earlyPayLoading, setEarlyPayLoading] = useState(false);

  const [autoDisburseOpen,    setAutoDisburseOpen]    = useState(false);
  const [autoDisburseLoading, setAutoDisburseLoading] = useState(false);

  const [manualDisburseOpen,    setManualDisburseOpen]    = useState(false);
  const [manualDisburseLoading, setManualDisburseLoading] = useState(false);
  const [manualDisburseDate,    setManualDisburseDate]    = useState(todayISO());

  const [repayOpen,    setRepayOpen]    = useState(false);
  const [repayLoading, setRepayLoading] = useState(false);

  const [retryDisburseOpen,    setRetryDisburseOpen]    = useState(false);
  const [retryDisburseLoading, setRetryDisburseLoading] = useState(false);

  const [rejectOpen,    setRejectOpen]    = useState(false);
  const [rejectLoading, setRejectLoading] = useState(false);
  const [rejectReason,  setRejectReason]  = useState("");
  const [correctOpen,    setCorrectOpen]    = useState(false);
  const [correctLoading, setCorrectLoading] = useState(false);
  const [correctReason,  setCorrectReason]  = useState("");
  const [writeOffOpen,    setWriteOffOpen]    = useState(false);
  const [writeOffLoading, setWriteOffLoading] = useState(false);
  const [writeOffReason,  setWriteOffReason]  = useState("");
  const [writeOffSub,     setWriteOffSub]     = useState("");
  // The organisation's own sub-statuses (Legal, Collateral Sold...); empty for most organisations.
  const [subStatuses,  setSubStatuses]  = useState([]);
  const [subOpen,      setSubOpen]      = useState(false);
  const [extendOpen,   setExtendOpen]   = useState(false);
  const [restructureOpen, setRestructureOpen] = useState(false);
  const [subChoice,    setSubChoice]    = useState("");
  const [subNote,      setSubNote]      = useState("");
  const [subLoading,   setSubLoading]   = useState(false);

  const [reviewOpen,    setReviewOpen]    = useState(false);
  const [reviewLoading, setReviewLoading] = useState(false);
  const [reviewReason,  setReviewReason]  = useState("");

  const [assignOfficerOpen,    setAssignOfficerOpen]    = useState(false);
  const [assignOfficerLoading, setAssignOfficerLoading] = useState(false);
  const [officers,             setOfficers]              = useState([]);
  const [selectedOfficerId,    setSelectedOfficerId]    = useState("");

  const showToast = (type, message) => {
    setToast({ type, message });
    setTimeout(() => setToast(null), type === "error" ? 10000 : 4500);
  };

  const resetRolloverForm = () => {
    setRolloverRate(""); setRolloverFee(""); setRolloverDays("");
  };

  const fetchLoan = async () => {
    setLoading(true); setError(null);
    try { setLoan(await LoanService.getLoanApplication(id)); }
    catch (e) { setError(e.message || "Failed to load loan details"); }
    finally { setLoading(false); }
  };

  // Quiet refresh after an action. The approve/disburse/reject endpoints
  // return only a few fields (status, dates), so setting the loan to their
  // response blanked the page (no applicant, KSh 0.00). Fetch the full loan
  // instead, without the page-level spinner.
  const reloadLoan = async () => {
    try { setLoan(await LoanService.getLoanApplication(id)); }
    catch { fetchLoan(); }
  };

  useEffect(() => { if (id) fetchLoan(); }, [id]);
  useEffect(() => {
    LoanService.listSubStatuses().then((d) => setSubStatuses(d?.results || [])).catch(() => setSubStatuses([]));
  }, []);
  const loadSettlements = () => LoanService.listSettlements(id).then(setSettlements).catch(() => setSettlements([]));
  useEffect(() => { if (id) loadSettlements(); }, [id]); // eslint-disable-line react-hooks/exhaustive-deps
  const [pendingRepayments, setPendingRepayments] = useState([]);
  // Everything on this loan waiting for a second person: repayments and other actions.
  const loadPendingRepayments = () => Promise.all([
    LoanService.listRepaymentApprovals({ loan: id, status: "pending" }).catch(() => []),
    LoanService.listActionApprovals({ loan: id, status: "pending" }).catch(() => []),
  ]).then(([reps, acts]) => setPendingRepayments([
    ...(Array.isArray(reps) ? reps : []).map((p) => ({
      id: `r${p.id}`, text: `Repayment of ${fmtMoney(p.amount, currencySymbol)} on ${p.payment_date}`, by: p.submitted_by_label })),
    ...(Array.isArray(acts) ? acts : []).map((a) => ({ id: `a${a.id}`, text: a.summary || a.kind_label, by: a.submitted_by_label })),
  ]));
  useEffect(() => { if (id) loadPendingRepayments(); }, [id]); // eslint-disable-line react-hooks/exhaustive-deps

  const handleApproveLoan = async () => {
    setActionLoading(true);
    try {
      await LoanService.approveLoan(id, approvalDate === todayISO() ? undefined : approvalDate); await reloadLoan();
      setApproveOpen(false);
      setApprovedOpen(true);
    }
    catch (err) { showToast("error", apiErrorMessage(err, "Failed to approve loan.")); }
    finally { setActionLoading(false); }
  };

  const [manualReference, setManualReference] = useState("");
  const [manualMethod, setManualMethod] = useState("");
  const [manualAccount, setManualAccount] = useState("");
  const [approvalDate, setApprovalDate] = useState(todayISO());
  // Fixing a payout recorded by hand (business admin): null | { date, reference, method, account, reason }
  const [correction, setCorrection] = useState(null);
  const [correctionSaving, setCorrectionSaving] = useState(false);
  const correct = (key) => (v) => setCorrection((c) => ({ ...c, [key]: v }));
  const openCorrection = () => {
    const code = loan?.disbursement_reference || "";
    setCorrection({
      date: loan?.disbursement_date ? new Date(loan.disbursement_date).toLocaleDateString("en-CA") : todayISO(),
      reference: code.startsWith("manual-") ? "" : code, method: "", account: "", reason: "",
    });
  };
  const saveCorrection = async () => {
    setCorrectionSaving(true);
    try {
      await LoanService.correctDisbursement(id, {
        date: correction.date, payment_reference: correction.reference, reason: correction.reason,
        ...(correction.method ? { payment_method: correction.method, payment_account: correction.account } : {}),
      });
      setCorrection(null);
      await reloadLoan();
      showToast("success", "Disbursement corrected.");
    } catch (e) {
      showToast("error", apiErrorMessage(e, "Couldn't correct the disbursement."));
    } finally { setCorrectionSaving(false); }
  };
  // A payout recorded by mistake: back to Approved, as if never paid out (business admin).
  const undoDisbursement = async () => {
    const reason = window.prompt(
      "Undo this disbursement? The loan goes back to Approved and the payout is removed from the books and reports. "
      + "Only possible while no payment has been recorded on it.\n\nWhy is it being undone?");
    if (reason === null) return;
    if (!reason.trim()) { showToast("error", "Give a reason to undo the disbursement."); return; }
    setActionLoading(true);
    try {
      await LoanService.undoDisbursement(id, reason.trim());
      await reloadLoan();
      showToast("success", "Disbursement undone. The loan is back to Approved.");
    } catch (e) {
      showToast("error", apiErrorMessage(e, "Couldn't undo the disbursement."));
    } finally { setActionLoading(false); }
  };
  // Processing fee not yet paid on an "upfront" product: the officer may still disburse, deliberately.
  const [unpaidFee, setUnpaidFee] = useState(null);   // { message, retry }
  const disburseWithoutFee = async () => {
    const pending = unpaidFee; setUnpaidFee(null); setActionLoading(true);
    try {
      const updated = await pending.retry();
      if (!updated?.pending_approval) await reloadLoan();
      showToast("success", "Loan disbursed without the processing fee.");
    } catch (e) {
      if (pending.otp && isOtpChallenge(e)) {
        openPayoutOtp(pending.otp.kind, pending.otp.payload, pending.otp.summary, e.response.data);
        return;
      }
      showToast("error", e.response?.data?.detail || "Failed to disburse.");
    } finally { setActionLoading(false); }
  };
  const recordUpfrontFee = async (form) => {
    await LoanService.recordUpfrontFee(id, form);
    await fetchLoan();
    showToast("success", "Processing fee payment recorded.");
  };
  const handleManualDisburse = async () => {
    setManualDisburseLoading(true);
    try {
      const updated = await LoanService.disburseLoan(id, { disbursement_method: "manual", disbursement_date: manualDisburseDate, payment_reference: manualReference, payment_method: manualMethod, payment_account: manualAccount });
      if (updated?.pending_approval) { setManualDisburseOpen(false); loadPendingRepayments(); return; }
      await reloadLoan();
      showToast("success", "Loan recorded as manually disbursed. Due date updated.");
      setManualDisburseOpen(false);
      setManualDisburseDate(todayISO());
    } catch (e) {
      if (e.response?.data?.code === "upfront_fee_unpaid") {
        setUnpaidFee({ message: e.response.data.detail, retry: () => LoanService.disburseLoan(id, { disbursement_method: "manual", disbursement_date: manualDisburseDate, payment_reference: manualReference, payment_method: manualMethod, payment_account: manualAccount, allow_unpaid_fee: true }) });
        setManualDisburseOpen(false);
        return;
      }
      showToast("error", e.response?.data?.detail || e.response?.data?.message || "Failed to record manual disbursement.");
    } finally { setManualDisburseLoading(false); }
  };

  const [bankOptions, setBankOptions] = useState(null);
  useEffect(() => {
    if (!isFeatureEnabled("bank_integrations") || !hasPermission("loans.disburse")) return;
    BankingService.getPayoutOptions().then(setBankOptions).catch(() => setBankOptions(null));
  }, []);  // eslint-disable-line react-hooks/exhaustive-deps
  const canBankToThirdParty = !!bankOptions?.connections?.some((b) => b.can_send_bank);
  const [k2Options, setK2Options] = useState(null);
  useEffect(() => {
    if (!hasPermission("loans.disburse")) return;
    KopoKopoService.getPayoutOptions().then(setK2Options).catch(() => setK2Options(null));
  }, []);  // eslint-disable-line react-hooks/exhaustive-deps
  const canK2ToThirdParty = !!k2Options?.available && k2PaysPayee(loan);

  /* ── Payout confirmation code ────────────────────────────────────────
   * Sends that move money answer 428 { code: "otp_required", otp_ref, … }
   * until the same request comes back with otp_ref + otp_code. */
  const [payoutOtp, setPayoutOtp] = useState(null);   // { kind, payload, summary, challenge, issuedAt }
  const sendPayout = (kind, payload) => kind === "retry"
    ? LoanService.retryDisbursement(id, payload)
    : LoanService.disburseLoan(id, payload);
  const isOtpChallenge = (e) => e?.response?.status === 428 && e.response.data?.code === "otp_required";
  const openPayoutOtp = (kind, payload, summary, challenge) =>
    setPayoutOtp({ kind, payload, summary: { amount: fmt(payoutBreakdown(loan).net), ...summary }, challenge, issuedAt: Date.now() });
  const payoutSentMessage = (kind, payload) => kind === "retry"
    ? "Disbursement queued successfully. Awaiting the provider's response."
    : payload?.disbursement_method === "bank"
    ? "Sent to the bank. The loan goes active when the bank confirms."
    : payload?.disbursement_method === "kopokopo"
    ? "Sent to Kopo Kopo. The loan goes active when Kopo Kopo confirms."
    : "Loan disbursed. Funds are on their way.";

  const submitPayoutCode = async (code) => {
    const { kind, payload } = payoutOtp;
    try {
      await sendPayout(kind, { ...payload, otp_ref: payoutOtp.challenge.otp_ref, otp_code: code });
      setPayoutOtp(null);
      showToast("success", payoutSentMessage(kind, payload));
      await reloadLoan();
      return null;
    } catch (e) {
      const d = e.response?.data || {};
      if (isOtpChallenge(e)) {   // the details changed and a fresh code went out
        setPayoutOtp((p) => p && { ...p, challenge: d, issuedAt: Date.now() });
        return { error: { message: d.detail } };
      }
      const dead = ["otp_expired", "otp_locked"].includes(d.code);
      return { error: { message: d.detail || "Couldn't send the payout. Try again.", dead } };
    }
  };

  const resendPayoutCode = async () => {
    const { kind, payload } = payoutOtp;
    try {
      await sendPayout(kind, { ...payload, otp_resend: true });
      return { error: { message: "Couldn't send a new code. Try again." } };
    } catch (e) {
      const d = e.response?.data || {};
      if (isOtpChallenge(e)) {
        setPayoutOtp((p) => p && { ...p, challenge: d, issuedAt: Date.now() });
        if (d.resent) showToast("success", `New code sent to ${d.sent_to}.`);
        return null;
      }
      return { error: { message: d.detail || "Couldn't send a new code. Try again." } };
    }
  };

  const handleAutoDisburse = async (payload, summary) => {
    payload = payload || { disbursement_method: "auto" };
    setAutoDisburseLoading(true);
    try {
      await sendPayout("disburse", payload); await reloadLoan();
      showToast("success", payoutSentMessage("disburse", payload));
      setAutoDisburseOpen(false);
    } catch (e) {
      if (isOtpChallenge(e)) {
        openPayoutOtp("disburse", payload, summary, e.response.data);
        setAutoDisburseOpen(false);
        return;
      }
      if (e.response?.data?.code === "upfront_fee_unpaid") {
        const withoutFee = { ...payload, allow_unpaid_fee: true };
        setUnpaidFee({ message: e.response.data.detail, retry: () => sendPayout("disburse", withoutFee),
                       otp: { kind: "disburse", payload: withoutFee, summary } });
        setAutoDisburseOpen(false);
        return;
      }
      showToast("error", e.response?.data?.detail || e.response?.data?.message || "Failed to auto-disburse loan.");
    } finally { setAutoDisburseLoading(false); }
  };

  const handleRetryDisbursement = async () => {
    setRetryDisburseLoading(true);
    try {
      await sendPayout("retry", {});
      showToast("success", payoutSentMessage("retry"));
      setRetryDisburseOpen(false);
      setLoan(await LoanService.getLoanApplication(id));
    } catch (e) {
      if (isOtpChallenge(e)) {
        const a = loan?.applicant;
        openPayoutOtp("retry", {}, {
          to: loan?.payee_type === "third_party" ? payeeLine(loan) : `${a?.full_name || "Borrower"} · ${a?.phone_number || "—"}`,
          via: "Same channel as the failed attempt",
        }, e.response.data);
        setRetryDisburseOpen(false);
      } else if (e.response?.status === 409) {
        showToast("error", "A disbursement is already being processed for this loan.");
      } else {
        showToast("error", e.response?.data?.detail || e.response?.data?.message || "Failed to retry disbursement.");
      }
    } finally { setRetryDisburseLoading(false); }
  };

  /* ─────────────────────────────────────────────────────────────────────
   * handleRollover
   *
   * Problem: the backend can take >60 s to process a rollover (creates a
   * new loan record, closes the old one, recalculates fees, etc.).  The
   * HTTP client's default timeout fires first, the frontend shows an
   * error, and the modal gets stuck — but the server actually finished
   * and the rollover IS created.
   *
   * Fix:
   *   1. Pass a long timeout (120 s) directly on this call via axios config.
   *   2. If we still get a timeout / network error (no HTTP response),
   *      treat it as a possible success: close the modal, show an info
   *      toast, wait 2 s, then refetch.
   *   3. If the refetch shows the loan is now Closed / has a rollover,
   *      confirm success.  Otherwise surface a "check manually" warning.
   *   4. Any genuine 4xx/5xx from the server is still shown as an error.
   *   5. `finally` always resets loading state so the modal never stays
   *      stuck.
   * ───────────────────────────────────────────────────────────────────── */
  const handleRollover = async () => {
    setRolloverLoading(true);
    setRolloverStage("submitting");

    // Flat rollover processing fee — default 500 if not overridden
    const flatFee = rolloverFee !== "" ? Number(rolloverFee) : 500;

    const payload = {
      loan_id: id,
      ...(rolloverRate  && { interest_rate: rolloverRate }),
      legal_fee:          flatFee,
      ...(rolloverDays  && { duration_days: Number(rolloverDays) }),
    };

    try {
      // ── Stage 1: submit the rollover with a generous timeout ──────────
      setRolloverStage("processing");
      const result = await LoanService.rolloverLoan(payload, { timeout: 120_000 });
      if (result?.pending_approval) {
        // Held for a second person — the global notice explains it.
        setRolloverOpen(false);
        resetRolloverForm();
        loadPendingRepayments();
        return;
      }

      // ── Stage 2: confirmed success — refetch and close ────────────────
      setRolloverStage("refetching");
      showToast("success", "Loan rolled over. A new active loan has been created.");
      setRolloverOpen(false);
      resetRolloverForm();
      setLoan(await LoanService.getLoanApplication(id));

    } catch (e) {
      if (isTimeoutOrNetworkError(e)) {
        // ── The request timed out or the connection dropped, but the
        //    backend may have finished.  Close the modal immediately so
        //    it cannot stay stuck, then verify by refetching. ─────────────
        setRolloverStage("refetching");
        setRolloverOpen(false);
        resetRolloverForm();

        showToast("success", "Rollover is processing — refreshing loan details…");

        // Small pause to give the server time to commit
        await new Promise((r) => setTimeout(r, 2500));

        try {
          const refreshed = await LoanService.getLoanApplication(id);
          setLoan(refreshed);

          // Detect whether the rollover actually landed
          const didRollover =
            refreshed?.loan_status === "Closed" ||
            refreshed?.has_rollover === true    ||
            refreshed?.rolled_over_from != null;

          if (didRollover) {
            showToast("success", "Rollover confirmed. The new active loan has been created.");
          } else {
            showToast("error",
              "The rollover request timed out. Please check the loan list to confirm whether a new loan was created before trying again."
            );
          }
        } catch {
          // Even the refetch failed — just warn the user
          showToast("error",
            "Could not refresh loan details. Check the loan list to see if the rollover succeeded."
          );
        }

      } else {
        // ── Genuine server error (4xx / 5xx) — surface it ──────────────
        const detail =
          e.response?.data?.detail  ||
          e.response?.data?.message ||
          "Failed to roll over loan.";
        showToast("error", detail);
      }
    } finally {
      // Always reset — modal can never stay stuck in a loading state
      setRolloverLoading(false);
      setRolloverStage("");
    }
  };

  const handleRejectLoan = async () => {
    if (!rejectReason.trim()) return;
    setRejectLoading(true);
    try {
      await LoanService.rejectLoan(id, rejectReason); await reloadLoan();
      showToast("success", `Loan rejected. ${memberLabel} has been notified via SMS/email.`);
      setRejectOpen(false);
      setRejectReason("");
    } catch (e) {
      showToast("error", e.response?.data?.detail || "Failed to reject loan.");
    } finally { setRejectLoading(false); }
  };

  const handleReturnForCorrection = async () => {
    if (!correctReason.trim()) return;
    setCorrectLoading(true);
    try {
      await LoanService.returnForCorrection(id, correctReason);
      navigate(`/loan-applications/${id}/edit`);
    } catch (e) {
      showToast("error", e.response?.data?.detail || "Could not return the loan for correction.");
      setCorrectLoading(false);
    }
  };

  const openAssignOfficer = async () => {
    setSelectedOfficerId(loan?.assigned_officer?.id ? String(loan.assigned_officer.id) : "");
    setAssignOfficerOpen(true);
    try {
      const data = await StaffService.getLoanOfficers();
      setOfficers(data?.results ?? data ?? []);
    } catch (e) {
      showToast("error", apiErrorMessage(e, "Could not load loan officers."));
    }
  };

  const handleAssignOfficer = async () => {
    setAssignOfficerLoading(true);
    try {
      const result = await LoanService.assignOfficer(id, selectedOfficerId || null);
      showToast("success", result.message || "Officer assignment updated.");
      setAssignOfficerOpen(false);
      setLoan(await LoanService.getLoanApplication(id));
    } catch (e) {
      showToast("error", e.response?.data?.detail || "Failed to assign officer.");
    } finally { setAssignOfficerLoading(false); }
  };

  const handleWriteOff = async () => {
    if (!writeOffReason.trim()) return;
    setWriteOffLoading(true);
    try {
      const result = await LoanService.writeOffLoan(id, writeOffReason, writeOffSub || null);
      if (result?.pending_approval) { setWriteOffOpen(false); setWriteOffReason(""); setWriteOffSub(""); loadPendingRepayments(); return; }
      showToast("success", `Loan written off${result.sub_status ? ` as ${result.sub_status.name}` : ""} (${fmt(result.written_off_amount)}). Later payments count as recoveries.`);
      setWriteOffOpen(false);
      setWriteOffReason("");
      setWriteOffSub("");
      setLoan(await LoanService.getLoanApplication(id));
    } catch (e) {
      showToast("error", e.response?.data?.detail || "Failed to write off the loan.");
    } finally { setWriteOffLoading(false); }
  };

  const openSubStatus = () => {
    setSubChoice(loan?.sub_status ? String(loan.sub_status.id) : "");
    setSubNote("");
    setSubOpen(true);
  };
  const handleSubStatus = async () => {
    setSubLoading(true);
    try {
      const result = await LoanService.setLoanSubStatus(id, subChoice ? Number(subChoice) : null, subNote);
      showToast("success", result.sub_status ? `Sub-status set to ${result.sub_status.name}.` : "Sub-status removed.");
      setSubOpen(false);
      setLoan(await LoanService.getLoanApplication(id));
    } catch (e) {
      showToast("error", e.response?.data?.detail || "Couldn't change the sub-status.");
    } finally { setSubLoading(false); }
  };

  const handleFlagReview = async () => {
    if (!reviewReason.trim()) return;
    setReviewLoading(true);
    try {
      await LoanService.flagLoanForReview(id, reviewReason); await reloadLoan();
      showToast("success", `Loan flagged for review. ${memberLabel} has been notified.`);
      setReviewOpen(false);
      setReviewReason("");
    } catch (e) {
      showToast("error", e.response?.data?.detail || "Failed to flag loan for review.");
    } finally { setReviewLoading(false); }
  };

  const handleEarlyRepaymentDiscount = async () => {
    setEarlyPayLoading(true);
    try {
      const result = await LoanService.applyEarlyRepaymentDiscount(id);
      showToast("success",
        result.discount_applied
          ? `Early repayment discount applied. New balance: ${fmt(result.outstanding_balance)}`
          : "Client is not eligible for an early repayment discount at this time."
      );
      setEarlyPayOpen(false);
      setLoan(await LoanService.getLoanApplication(id));
    } catch (e) {
      showToast("error", e.response?.data?.detail || e.response?.data?.message || "Failed to apply discount.");
    } finally { setEarlyPayLoading(false); }
  };

  const handleRecordRepayment = async (formData) => {
    setRepayLoading(true);
    try {
      const result = await LoanService.recordRepayment(id, formData);
      if (result.pending_approval) {
        setRepayOpen(false);
        loadPendingRepayments();
        return;
      }
      showToast("success",
        result.is_closed
          ? "Repayment recorded. Loan is now fully paid and closed."
          : `Repayment recorded. Outstanding: ${fmt(result.outstanding_balance)}`
      );
      setRepayOpen(false);
      setLoan(await LoanService.getLoanApplication(id));
    } catch (e) {
      showToast("error", e.response?.data?.detail || e.response?.data?.message || "Failed to record repayment.");
    } finally { setRepayLoading(false); }
  };

  const userRole = authUser?.role ?? null;
  const _canApproveRole = hasPermission("loans.approve");
  const _canDisburseRole = hasPermission("loans.disburse");
  const _canRejectRole   = hasPermission("loans.reject");

  const canAssignOfficer = isFeatureEnabled("officer_assignment")
    && ["business_admin", "credit_admin", "branch_manager"].includes(userRole);

  const canApprove         = loan?.loan_status === "Pending"   && _canApproveRole;
  const canReject          = loan?.loan_status === "Pending" && _canRejectRole;
  const canFlagReview      = loan?.loan_status === "Pending" && _canRejectRole;
  const canDisburse        = loan?.loan_status === "Approved"  && _canDisburseRole;
  // Admins, before payout: back to Pending to fix it, then approve again.
  const canCorrect         = loan?.loan_status === "Approved" && userRole === "business_admin" && hasPermission("loans.correct_approved");
  const isDisbursementFailed = loan?.loan_status === "Disbursement_Failed";
  const canRetryDisburse   = isDisbursementFailed && loan?.can_retry_disbursement === true && _canDisburseRole;
  // Written-off loans still take payments — recorded as recoveries.
  const canRepay    = ["Active", "Disbursed", "Written_Off"].includes(loan?.loan_status) && hasPermission("loans.repay");
  // STK goes to the paybill — loans that still owe; written-off recoveries included.
  const canStkPush  = canRepay && Number(loan?.outstanding_balance || 0) >= 1;
  const canWriteOff = ["Active", "Disbursed"].includes(loan?.loan_status) && hasPermission("loans.write_off");
  const defaultedSubs = subStatuses.filter((s) => s.group === "written_off" && s.is_active);
  const loanGroup     = groupForStatus(loan?.loan_status);
  const subOptions    = subStatuses.filter((s) => s.group === loanGroup && (s.is_active || s.id === loan?.sub_status?.id));
  const canChangeSub  = !!loanGroup && subOptions.length > 0 && hasPermission("loans.change_sub_status");
  const canEarlyPay = ["Active", "Disbursed"].includes(loan?.loan_status) && loan?.loan_product?.early_repayment_discount_enabled && hasPermission("loans.change");
  const pendingSettlement = settlements.find((s) => s.status === "applied");
  const canSettle = ["Active", "Disbursed"].includes(loan?.loan_status) && !pendingSettlement && hasPermission("loans.change");
  const cancelSettlement = async () => {
    if (!window.confirm("Cancel this settlement and restore the original schedule?")) return;
    try {
      await LoanService.cancelSettlement(loan.id);
      setLoan(await LoanService.getLoanApplication(loan.id));
      loadSettlements();
    } catch (err) {
      showToast("error", err?.response?.data?.detail || "Could not cancel the settlement.");
    }
  };

  const loanRolloverEligible   = ["Active", "Disbursed"].includes(loan?.loan_status);
  const memberRolloverEligible = loan?.applicant?.rollover_eligible !== false;
  const canRollover            = rolloverAllowed && loanRolloverEligible && memberRolloverEligible && hasPermission("loans.rollover");
  // Top-up: a new application that clears this loan out of its payout (one in progress at a time).
  const topupInProgress = ["Pending", "Approved", "Disbursing", "Disbursement_Failed"].includes(loan?.topped_up_by?.loan_status);
  const canTopUp        = loanRolloverEligible && !topupInProgress && hasPermission("loans.add") && hasPermission("loans.topup");
  const startTopUp = () => navigate("/loan-applications/add", { state: { topup: {
    loanId: loan.id, loanRef: loan.application_ref, options: loan.topup_options, balance: loan.outstanding_balance,
    productId: loan.loan_product?.id, member: loan.applicant,
    // Same terms as this loan unless staff change them.
    // A migrated loan's rate is the old system's whole-loan figure: use the product's instead.
    interestRate: loan.imported_from ? null : loan.interest_rate, termOverride: loan.term_override, cycleOverride: loan.cycle_override, termUnitOverride: loan.term_unit_override,
    // …and the same charges, which staff can change or waive.
    legalFeeRate: loan.legal_fee_rate, extraFees: loan.extra_fees || [],
  } } });

  if (loading) return (
    <div className="min-h-screen bg-background flex items-center justify-center">
      <Loader2 className="h-5 w-5 animate-spin text-brand-primary" />
    </div>
  );

  if (error) return (
    <div className="min-h-screen bg-background flex flex-col items-center justify-center gap-4">
      <div className="flex items-center gap-2 text-red-600 text-sm"><AlertCircle className="h-4 w-4" />{error}</div>
      <div className="flex gap-2">
        <Btn onClick={fetchLoan}>Retry</Btn>
        <Btn variant="ghost" onClick={() => navigate(-1)}>Back</Btn>
      </div>
    </div>
  );

  if (!loan) return null;

  const {
    applicant = {}, loan_product, application_ref,
    principal_amount, interest_rate, outstanding_balance,
    loan_status, application_date, due_date,
    loan_yield, legal_fee, processing_fee, total_repayment,
    has_rollover, rolled_over_from, topup, topped_up_by,
    guarantors = [], next_of_kin,
  } = loan;

  const fullName = applicant.full_name || "—";
  const initials = (applicant.full_name || "").trim().split(/\s+/).filter(Boolean)
    .slice(0, 2).map((w) => w[0].toUpperCase()).join("");

  return (
    <div className="min-h-screen bg-background pb-10">
      <style>{`
        @import url('https://fonts.googleapis.com/css2?family=Instrument+Sans:wght@400;500;600;700&family=DM+Mono:wght@400;500&display=swap');
        .font-dm-mono       { font-family: 'DM Mono', monospace; }
      `}</style>

      {/* ── Toast ── */}
      {toast && (
        <div className="fixed top-5 right-5 z-[100] max-w-sm">
          <div className={`flex items-center gap-3 rounded-2xl border px-4 py-3 text-xs font-semibold shadow-xl bg-card ${
            toast.type === "success" ? "border-brand-secondary/50 text-brand-primary" : "border-red-200 text-red-600"
          }`}>
            {toast.type === "success"
              ? <CheckCircle className="h-3.5 w-3.5 shrink-0 text-brand-secondary" />
              : <AlertCircle className="h-3.5 w-3.5 shrink-0" />}
            <span className="flex-1">{toast.message}</span>
            <button onClick={() => setToast(null)} className="opacity-40 hover:opacity-80 ml-2"><X className="h-3 w-3" /></button>
          </div>
        </div>
      )}

      {/* ── Modals ── */}
      <RetryDisbursementModal
        open={retryDisburseOpen} onClose={() => setRetryDisburseOpen(false)}
        onConfirm={handleRetryDisbursement} loan={loan}
        loading={retryDisburseLoading} fmt={fmt}
      />
      <PayoutCodeModal
        otp={payoutOtp}
        onClose={() => setPayoutOtp(null)}
        onBack={() => {
          const kind = payoutOtp?.kind;
          setPayoutOtp(null);
          if (kind === "retry") setRetryDisburseOpen(true); else setAutoDisburseOpen(true);
        }}
        onSubmit={submitPayoutCode} onResend={resendPayoutCode}
      />
      <AutoDisburseModal
        open={autoDisburseOpen} onClose={() => setAutoDisburseOpen(false)}
        onConfirm={handleAutoDisburse} loan={loan} applicant={applicant}
        loading={autoDisburseLoading} fmt={fmt} bankOptions={bankOptions} k2Options={k2Options}
      />
      <ManualDisburseModal
        open={manualDisburseOpen}
        onClose={() => { setManualDisburseOpen(false); setManualDisburseDate(todayISO()); }}
        onConfirm={handleManualDisburse} loan={loan} loading={manualDisburseLoading}
        reference={manualReference} setReference={setManualReference}
        fmt={fmt} disburseDate={manualDisburseDate} setDisburseDate={setManualDisburseDate}
        method={manualMethod} setMethod={setManualMethod} account={manualAccount} setAccount={setManualAccount}
      />
      {correction && (
        <ManualDisburseModal
          open correcting onClose={() => setCorrection(null)} onConfirm={saveCorrection}
          loan={loan} loading={correctionSaving} fmt={fmt}
          disburseDate={correction.date} setDisburseDate={correct("date")}
          reference={correction.reference} setReference={correct("reference")}
          method={correction.method} setMethod={correct("method")}
          account={correction.account} setAccount={correct("account")}
          reason={correction.reason} setReason={correct("reason")}
        />
      )}
      <SendStkPromptModal
        open={stkOpen} onClose={() => setStkOpen(false)} loanId={id}
        phone={applicant?.phone_number} fmt={fmt} outstanding_balance={outstanding_balance}
        onPaid={fetchLoan}
      />
      <RecordRepaymentModal
        open={repayOpen} onClose={() => setRepayOpen(false)}
        onConfirm={handleRecordRepayment} loading={repayLoading}
        fmt={fmt} outstanding_balance={outstanding_balance}
      />
      <RolloverModal
        open={rolloverOpen}
        onClose={() => { if (!rolloverLoading) { setRolloverOpen(false); resetRolloverForm(); } }}
        onConfirm={handleRollover} loading={rolloverLoading} loadingStage={rolloverStage}
        outstanding_balance={outstanding_balance} loan_product={loan_product}
        interest_rate={interest_rate} fmt={fmt}
        customRate={rolloverRate}   setCustomRate={setRolloverRate}
        rolloverFee={rolloverFee}  setRolloverFee={setRolloverFee}
        durationDays={rolloverDays} setDurationDays={setRolloverDays}
      />
      {/* Write-off modal */}
      <ModalShell
        open={writeOffOpen} onClose={() => { if (!writeOffLoading) { setWriteOffOpen(false); setWriteOffReason(""); setWriteOffSub(""); } }}
        loading={writeOffLoading}
        Icon={AlertCircle} title={defaultedSubs.length ? "Mark this loan as Defaulted" : "Write off this loan"}
        subtitle={`Outstanding ${fmt(outstanding_balance)} leaves the open portfolio as a bad debt`}
        iconBg="bg-red-50" iconColor="text-red-600"
        footer={<>
          <Btn variant="ghost" onClick={() => { setWriteOffOpen(false); setWriteOffReason(""); setWriteOffSub(""); }} disabled={writeOffLoading}>Cancel</Btn>
          <Btn variant="danger" onClick={handleWriteOff} disabled={writeOffLoading || !writeOffReason.trim()}>
            {writeOffLoading ? <><Loader2 className="h-3 w-3 animate-spin" />Writing off…</> : <>Confirm Write-Off</>}
          </Btn>
        </>}
      >
        <div className="space-y-1.5">
          {defaultedSubs.length > 0 && (
            <>
              <label className="text-[10px] font-bold capitalize text-muted-foreground">Sub-status</label>
              <select value={writeOffSub} onChange={(e) => setWriteOffSub(e.target.value)} disabled={writeOffLoading}
                      className="w-full rounded-xl border border-border bg-muted px-3 py-2.5 text-sm text-foreground focus:outline-none focus:ring-2 focus:ring-red-300 disabled:opacity-50">
                <option value="">None</option>
                {defaultedSubs.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
              </select>
            </>
          )}
          <label className="text-[10px] font-bold capitalize text-muted-foreground">Reason *</label>
          <textarea
            value={writeOffReason}
            onChange={(e) => setWriteOffReason(e.target.value)}
            placeholder="e.g. Borrower deceased, untraceable for 180+ days, court ruling…"
            rows={3}
            disabled={writeOffLoading}
            className="w-full rounded-xl border border-border bg-muted px-3 py-2.5 text-sm text-foreground placeholder:text-muted-foreground/60 focus:outline-none focus:ring-2 focus:ring-red-300 transition-all resize-none disabled:opacity-50"
          />
          <p className="text-[10px] text-muted-foreground">
            Stops arrears, penalties and reminders for this loan. The borrower is not notified. Money received later can still be
            recorded with Record Repayment as a recovery.
          </p>
        </div>
      </ModalShell>
      {/* Change sub-status modal */}
      <ModalShell
        open={subOpen} onClose={() => { if (!subLoading) setSubOpen(false); }}
        loading={subLoading}
        Icon={Tags} title="Change sub-status"
        subtitle="A label under the loan's status. It doesn't change the balance, penalties or reminders."
        iconBg="bg-transparent" iconColor="text-brand-primary"
        footer={<>
          <Btn variant="ghost" onClick={() => setSubOpen(false)} disabled={subLoading}>Cancel</Btn>
          <Btn onClick={handleSubStatus} disabled={subLoading || subChoice === (loan?.sub_status ? String(loan.sub_status.id) : "")}>
            {subLoading ? <><Loader2 className="h-3 w-3 animate-spin" />Saving…</> : <>Save</>}
          </Btn>
        </>}
      >
        <div className="space-y-1.5">
          <label className="text-[10px] font-bold capitalize text-muted-foreground">Sub-status</label>
          <select value={subChoice} onChange={(e) => setSubChoice(e.target.value)} disabled={subLoading}
                  className="w-full rounded-xl border border-border bg-muted px-3 py-2.5 text-sm text-foreground focus:outline-none focus:ring-2 focus:ring-brand-primary/25 disabled:opacity-50">
            <option value="">None</option>
            {subOptions.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </select>
          <label className="text-[10px] font-bold capitalize text-muted-foreground">Note</label>
          <textarea value={subNote} onChange={(e) => setSubNote(e.target.value)} rows={2} disabled={subLoading}
                    placeholder="e.g. Demand letter sent by the advocate on 12 Nov"
                    className="w-full rounded-xl border border-border bg-muted px-3 py-2.5 text-sm text-foreground placeholder:text-muted-foreground/60 focus:outline-none focus:ring-2 focus:ring-brand-primary/25 resize-none disabled:opacity-50" />
          <p className="text-[10px] text-muted-foreground">Recorded in the loan&apos;s history with your name. To move an open loan into Defaulted, use Mark as Defaulted.</p>
        </div>
      </ModalShell>
      {/* Reject loan modal */}
      <ModalShell
        open={rejectOpen} onClose={() => { if (!rejectLoading) { setRejectOpen(false); setRejectReason(""); } }}
        loading={rejectLoading}
        Icon={X} title="Reject loan application"
        subtitle={`${memberLabel} will be notified by SMS and email`}
        iconBg="bg-red-50" iconColor="text-red-600"
        footer={<>
          <Btn variant="ghost" onClick={() => { setRejectOpen(false); setRejectReason(""); }} disabled={rejectLoading}>Cancel</Btn>
          <Btn variant="danger" onClick={handleRejectLoan} disabled={rejectLoading || !rejectReason.trim()}>
            {rejectLoading ? <><Loader2 className="h-3 w-3 animate-spin" />Rejecting…</> : <><X className="h-3 w-3" />Confirm Reject</>}
          </Btn>
        </>}
      >
        <div className="space-y-1.5">
          <label className="text-[10px] font-bold capitalize text-muted-foreground">Rejection reason *</label>
          <textarea
            value={rejectReason}
            onChange={(e) => setRejectReason(e.target.value)}
            placeholder="e.g. Insufficient income, Guarantor not eligible, Documents incomplete…"
            rows={3}
            disabled={rejectLoading}
            className="w-full rounded-xl border border-border bg-muted px-3 py-2.5 text-sm text-foreground placeholder:text-muted-foreground/60 focus:outline-none focus:ring-2 focus:ring-red-300 transition-all resize-none disabled:opacity-50"
          />
          <p className="text-[10px] text-muted-foreground">This message will be sent to the member via SMS and email.</p>
        </div>
      </ModalShell>

      {/* Return an approved loan for correction */}
      <ModalShell
        open={correctOpen} onClose={() => { if (!correctLoading) { setCorrectOpen(false); setCorrectReason(""); } }}
        loading={correctLoading}
        Icon={Undo2} title="Return for correction"
        subtitle={`${application_ref} goes back to Pending so you can edit it`}
        footer={<>
          <Btn variant="ghost" onClick={() => { setCorrectOpen(false); setCorrectReason(""); }} disabled={correctLoading}>Cancel</Btn>
          <Btn variant="primary" onClick={handleReturnForCorrection} disabled={correctLoading || !correctReason.trim()}>
            {correctLoading ? <><Loader2 className="h-3 w-3 animate-spin" />Returning…</> : "Return and edit"}
          </Btn>
        </>}
      >
        <div className="space-y-1.5">
          <label htmlFor="correct-reason" className="text-[10px] font-bold capitalize text-muted-foreground">What needs correcting? *</label>
          <textarea
            id="correct-reason"
            value={correctReason}
            onChange={(e) => setCorrectReason(e.target.value)}
            placeholder="e.g. NTSA charge left out, wrong duration…"
            rows={3}
            disabled={correctLoading}
            className="w-full rounded-xl border border-border bg-muted px-3 py-2.5 text-sm text-foreground placeholder:text-muted-foreground/60 focus:outline-none focus:ring-2 focus:ring-brand-primary/25 resize-none disabled:opacity-50"
          />
          <p className="text-[10px] text-muted-foreground">Recorded in the loan&apos;s history. The client isn&apos;t notified. Approve the loan again before disbursing it.</p>
        </div>
      </ModalShell>

      {/* Assign officer modal */}
      <ModalShell
        open={assignOfficerOpen} onClose={() => { if (!assignOfficerLoading) setAssignOfficerOpen(false); }}
        loading={assignOfficerLoading}
        Icon={UserCog} title="Assign staff"
        subtitle="Who this loan is credited to: their targets, collections and reports"
        footer={<>
          <Btn variant="ghost" onClick={() => setAssignOfficerOpen(false)} disabled={assignOfficerLoading}>Cancel</Btn>
          <Btn variant="primary" onClick={handleAssignOfficer} disabled={assignOfficerLoading}>
            {assignOfficerLoading ? <><Loader2 className="h-3 w-3 animate-spin" />Saving…</> : <><CheckCircle className="h-3 w-3" />Save</>}
          </Btn>
        </>}
      >
        <div className="space-y-1.5">
          <label className="text-[10px] font-bold capitalize text-muted-foreground">Staff member</label>
          <select
            value={selectedOfficerId}
            onChange={(e) => setSelectedOfficerId(e.target.value)}
            disabled={assignOfficerLoading}
            className="w-full rounded-xl border border-border bg-muted px-3 py-2.5 text-sm text-foreground focus:outline-none focus:ring-2 focus:ring-brand-primary/25 transition-all disabled:opacity-50"
          >
            <option value="">Unassigned</option>
            {officers.map((o) => (
              <option key={o.id} value={o.id}>{o.name}{o.role_label ? ` · ${o.role_label}` : ""}{o.branch_name ? ` — ${o.branch_name}` : ""}</option>
            ))}
          </select>
        </div>
      </ModalShell>

      {/* Flag for review modal */}
      <ModalShell
        open={reviewOpen} onClose={() => { if (!reviewLoading) { setReviewOpen(false); setReviewReason(""); } }}
        loading={reviewLoading}
        Icon={FileText} title="Flag loan for review"
        subtitle={`${memberLabel} will be notified of what is needed`}
        iconBg="bg-amber-50" iconColor="text-amber-600"
        footer={<>
          <Btn variant="ghost" onClick={() => { setReviewOpen(false); setReviewReason(""); }} disabled={reviewLoading}>Cancel</Btn>
          <Btn variant="primary" onClick={handleFlagReview} disabled={reviewLoading || !reviewReason.trim()}>
            {reviewLoading ? <><Loader2 className="h-3 w-3 animate-spin" />Flagging…</> : <><FileText className="h-3 w-3" />Send for Review</>}
          </Btn>
        </>}
      >
        <div className="space-y-1.5">
          <label className="text-[10px] font-bold capitalize text-muted-foreground">Review reason *</label>
          <textarea
            value={reviewReason}
            onChange={(e) => setReviewReason(e.target.value)}
            placeholder="e.g. Missing guarantor details, ID document not clear, Please provide latest payslip…"
            rows={3}
            disabled={reviewLoading}
            className="w-full rounded-xl border border-border bg-muted px-3 py-2.5 text-sm text-foreground placeholder:text-muted-foreground/60 focus:outline-none focus:ring-2 focus:ring-brand-primary/25 transition-all resize-none disabled:opacity-50"
          />
          <p className="text-[10px] text-muted-foreground">This message will be sent to the member via SMS and email.</p>
        </div>
      </ModalShell>

      <ConfirmModal
        open={approveOpen} onClose={() => setApproveOpen(false)}
        onConfirm={handleApproveLoan}
        title="Approve loan"
        description={`${application_ref} · ${fullName}`}
        confirmLabel="Approve" confirmVariant="primary" loading={actionLoading}
      >
        <div className="rounded-xl border border-border divide-y divide-border text-sm">
          <div className="flex justify-between px-4 py-2.5">
            <span className="text-muted-foreground">Principal</span>
            <span className="font-semibold text-foreground tabular-nums">{fmt(principal_amount)}</span>
          </div>
          <div className="flex justify-between px-4 py-2.5">
            <span className="text-muted-foreground">Product</span>
            <span className="font-semibold text-foreground">{loan_product?.name || "—"}</span>
          </div>
          <div className="flex justify-between px-4 py-2.5">
            <span className="text-muted-foreground">Client receives</span>
            <span className="font-semibold text-foreground tabular-nums">{fmt(payoutBreakdown(loan).net)}</span>
          </div>
          <label className="flex items-center justify-between px-4 py-2.5">
            <span className="text-muted-foreground">Approved on</span>
            <input type="date" value={approvalDate} max={todayISO()} onChange={(e) => setApprovalDate(e.target.value || todayISO())}
              className="rounded-md border border-border bg-background px-2 py-1 text-sm" />
          </label>
        </div>
        <div className="mt-3 max-h-64 overflow-y-auto">
          <ApprovalCollateral loanId={id} fmt={fmt} />
        </div>
      </ConfirmModal>

      {/* After approving: what was approved and what the client will get, then on to disbursing. */}
      <ModalShell
        open={approvedOpen} onClose={() => setApprovedOpen(false)}
        Icon={CheckCircle} title="Loan approved" subtitle={`${application_ref} · ${fullName}`}
        footer={<>
          <Btn variant="ghost" size="lg" onClick={() => setApprovedOpen(false)}>Done</Btn>
          {canDisburse && (
            <Btn variant="manual" size="lg" onClick={() => { setApprovedOpen(false); setManualDisburseOpen(true); }}>
              Manual Disburse
            </Btn>
          )}
          {canDisburse && (loan?.payee_type !== "third_party" || canBankToThirdParty || canK2ToThirdParty) && (
            <Btn variant="auto" size="lg" onClick={() => { setApprovedOpen(false); setAutoDisburseOpen(true); }}>
              <Send className="h-4 w-4" /> Auto Disburse
            </Btn>
          )}
        </>}
      >
        <div className="rounded-xl border border-border divide-y divide-border text-sm">
          {[
            ["Principal", fmt(principal_amount)],
            ["Interest", loan_yield != null ? fmt(loan_yield) : null],
            ["Processing fee", Number(processing_fee) > 0 ? fmt(processing_fee) : null],
            ["Legal fee", Number(legal_fee) > 0 ? fmt(legal_fee) : null],
            ...(loan?.extra_fees || []).filter((f) => Number(f.amount) > 0)
              .map((f) => [`${f.name}${f.deduct ? " (deducted)" : ""}`, fmt(f.amount)]),
            ["Total to repay", total_repayment != null ? fmt(total_repayment) : null],
            ["Client receives", loan?.disbursement_amount != null ? fmt(loan.disbursement_amount) : null],
            ["Due", due_date ? fmtDate(due_date) : null],
          ].filter(([, v]) => v).map(([k, v]) => (
            <div key={k} className={`flex justify-between px-4 py-2.5 ${k === "Client receives" ? "bg-brand-primary/[0.04]" : ""}`}>
              <span className="text-muted-foreground">{k}</span>
              <span className="font-semibold text-foreground tabular-nums">{v}</span>
            </div>
          ))}
        </div>
        <p className="text-xs text-muted-foreground">
          {canDisburse ? "Next: send the money to the client." : "It now waits for someone who can disburse."}
        </p>
      </ModalShell>

      {loan && (
        <SettlementDialog loan={loan} open={settleOpen} onClose={() => setSettleOpen(false)} fmt={fmt} fmtDate={fmtDate}
          onApplied={async () => { setLoan(await LoanService.getLoanApplication(loan.id)); loadSettlements(); showToast("success", "Settlement applied."); }} />
      )}
      <ConfirmModal
        open={earlyPayOpen} onClose={() => setEarlyPayOpen(false)}
        onConfirm={handleEarlyRepaymentDiscount}
        title="Apply early repayment discount"
        description="If the client repaid within the eligible window, the interest rate is reduced and the difference is deducted directly from the loan's outstanding balance."
        confirmLabel="Apply Discount" confirmVariant="earlyPay" loading={earlyPayLoading}
      >
        {loan_product?.early_repayment_discount_enabled && (
          <div className="rounded-xl bg-brand-secondary/10 border border-brand-secondary/30 p-4 space-y-2">
            <p className="text-[10px] font-bold capitalize text-brand-primary/60 mb-2">Discount terms</p>
            {[
              ["Threshold",     `${loan_product.early_repayment_threshold_days} days from disbursement`],
              ["Reduced rate",  `${loan_product.early_repayment_rate}% (vs ${interest_rate}% standard)`],
              ["Refund method", "Deducted from outstanding balance"],
            ].map(([label, value]) => (
              <div key={label} className="flex items-center justify-between text-xs">
                <span className="text-brand-primary/60">{label}</span>
                <span className="font-bold text-brand-primary">{value}</span>
              </div>
            ))}
          </div>
        )}
      </ConfirmModal>

      {/* ── Sticky nav ── */}
      <header className="sticky top-0 z-30 bg-card/95 backdrop-blur-md border-b border-border shadow-sm">
        <div className="max-w-6xl mx-auto px-5 h-14 flex items-center justify-between">
          <button onClick={() => navigate(-1)} className="flex items-center gap-1.5 text-xs font-semibold text-muted-foreground hover:text-brand-primary transition-colors">
            <ArrowLeft className="h-3.5 w-3.5" /> Back
          </button>
          <div className="flex items-center gap-2">
            <Btn variant="outline" onClick={() => navigate(`/loan-applications/${id}/statement`, { state: { applicantName: fullName } })}>
              <ScrollText className="h-3.5 w-3.5" /> Statement
            </Btn>
            <Btn variant="outline" onClick={() => navigate(`/loan-applications/${id}/agreement`)}>
              <FileSignature className="h-3.5 w-3.5" /> Agreement
            </Btn>
            {canApprove && (
              <Btn onClick={() => setApproveOpen(true)} disabled={actionLoading}>
                <BadgeCheck className="h-3.5 w-3.5" /> Approve
              </Btn>
            )}
            {loan_status === "Pending" && hasPermission("loans.change") && (
              <Btn variant="outline" onClick={() => navigate(`/loan-applications/${id}/edit`)}>
                <Pencil className="h-3.5 w-3.5" /> Edit
              </Btn>
            )}
            {canReject && (
              <Btn variant="danger" onClick={() => setRejectOpen(true)} disabled={actionLoading}>
                <X className="h-3.5 w-3.5" /> Reject
              </Btn>
            )}
            {canDisburse && (
              <>
                <Btn variant="manual" onClick={() => setManualDisburseOpen(true)} disabled={manualDisburseLoading || autoDisburseLoading}>
                  Manual Disburse
                </Btn>
                {(loan?.payee_type !== "third_party" || canBankToThirdParty || canK2ToThirdParty) && (
                  <Btn variant="auto" onClick={() => setAutoDisburseOpen(true)} disabled={manualDisburseLoading || autoDisburseLoading}>
                    <Send className="h-3.5 w-3.5" /> Auto Disburse
                  </Btn>
                )}
              </>
            )}
            {canRepay && (
              <Btn variant="repay" onClick={() => setRepayOpen(true)}>
                <ReceiptText className="h-3.5 w-3.5" /> Record Repayment
              </Btn>
            )}
            {canStkPush && (
              <Btn variant="outline" onClick={() => setStkOpen(true)}>
                <Smartphone className="h-3.5 w-3.5" /> Send Payment Prompt
              </Btn>
            )}
            {canCorrect && (
              <Btn variant="outline" onClick={() => setCorrectOpen(true)} disabled={actionLoading}>
                <Undo2 className="h-3.5 w-3.5" /> Return for correction
              </Btn>
            )}
            {(canAssignOfficer || canFlagReview || canSettle || canEarlyPay || canRollover || canTopUp || canWriteOff || canChangeSub) && (
              <DropdownMenu>
                <DropdownMenuTrigger asChild>
                  <button
                    className="inline-flex h-8 items-center gap-1 rounded-lg border border-border bg-card px-2.5 text-xs font-semibold text-muted-foreground hover:border-brand-primary/40 hover:text-brand-primary"
                    aria-label="More actions"
                  >
                    More <MoreHorizontal className="h-4 w-4" />
                  </button>
                </DropdownMenuTrigger>
                <DropdownMenuContent align="end" className="w-56">
                  {canSettle && (
                    <DropdownMenuItem onClick={() => setSettleOpen(true)} disabled={actionLoading} className="gap-2">
                      <Calendar className="h-4 w-4" /> Settle early
                    </DropdownMenuItem>
                  )}
                  {canEarlyPay && (
                    <DropdownMenuItem onClick={() => setEarlyPayOpen(true)} disabled={actionLoading} className="gap-2">
                      <TrendingDown className="h-4 w-4" /> Early repayment discount
                    </DropdownMenuItem>
                  )}
                  {canTopUp && (
                    <DropdownMenuItem onClick={startTopUp} disabled={actionLoading} className="gap-2">
                      <PlusCircle className="h-4 w-4" /> Top up
                    </DropdownMenuItem>
                  )}
                  {canRollover && (
                    <DropdownMenuItem onClick={() => setRolloverOpen(true)} disabled={actionLoading || rolloverLoading} className="gap-2">
                      <RefreshCw className="h-4 w-4" /> Roll over
                    </DropdownMenuItem>
                  )}
                  {canAssignOfficer && (
                    <DropdownMenuItem onClick={openAssignOfficer} disabled={actionLoading} className="gap-2">
                      <UserCog className="h-4 w-4" /> Assign officer
                    </DropdownMenuItem>
                  )}
                  {canFlagReview && (
                    <DropdownMenuItem onClick={() => setReviewOpen(true)} disabled={actionLoading} className="gap-2">
                      <FileText className="h-4 w-4" /> Flag for review
                    </DropdownMenuItem>
                  )}
                  {userRole === "business_admin" && ["Active", "Disbursed"].includes(loan_status) && (
                    <DropdownMenuItem onClick={openCorrection} disabled={actionLoading} className="gap-2">
                      <Undo2 className="h-4 w-4" /> Correct disbursement
                    </DropdownMenuItem>
                  )}
                  {userRole === "business_admin" && ["Active", "Disbursed"].includes(loan_status) && (
                    <DropdownMenuItem onClick={undoDisbursement} disabled={actionLoading}
                      className="gap-2 text-red-600 focus:bg-red-50 focus:text-red-700">
                      <Undo2 className="h-4 w-4" /> Undo disbursement
                    </DropdownMenuItem>
                  )}
                  {hasPermission("loans.change") && ["Active", "Disbursed"].includes(loan_status) && (
                    <DropdownMenuItem onClick={() => setExtendOpen(true)} disabled={actionLoading} className="gap-2">
                      <CalendarPlus className="h-4 w-4" /> Extend term
                    </DropdownMenuItem>
                  )}
                  {hasPermission("loans.change") && ["Active", "Disbursed"].includes(loan_status) && (
                    <DropdownMenuItem onClick={() => setRestructureOpen(true)} disabled={actionLoading} className="gap-2">
                      <CalendarClock className="h-4 w-4" /> Restructure
                    </DropdownMenuItem>
                  )}
                  {canChangeSub && (
                    <DropdownMenuItem onClick={openSubStatus} disabled={actionLoading || subLoading} className="gap-2">
                      <Tags className="h-4 w-4" /> Change sub-status
                    </DropdownMenuItem>
                  )}
                  {canWriteOff && (
                    <>
                      <DropdownMenuSeparator />
                      <DropdownMenuItem
                        onClick={() => setWriteOffOpen(true)}
                        disabled={actionLoading || writeOffLoading}
                        className="gap-2 text-red-600 focus:bg-red-50 focus:text-red-700"
                      >
                        <AlertCircle className="h-4 w-4" /> {defaultedSubs.length ? "Mark as Defaulted" : "Write off"}
                      </DropdownMenuItem>
                    </>
                  )}
                </DropdownMenuContent>
              </DropdownMenu>
            )}
          </div>
        </div>
      </header>

      <div className="max-w-6xl mx-auto px-5 pt-6 pb-0 space-y-5">

        {pendingSettlement && (
          <div className="rounded-2xl border border-amber-300 bg-amber-50 px-4 py-3 flex flex-wrap items-center gap-3 dark:bg-amber-500/10">
            <Calendar className="h-4 w-4 text-amber-600 shrink-0" />
            <p className="text-xs text-amber-800 dark:text-amber-300 flex-1">
              Early settlement applied: the client pays <b>{fmt(pendingSettlement.amount)}</b> by{" "}
              <b>{fmtDate(pendingSettlement.settle_on)}</b> to close this loan
              (interest {fmt(pendingSettlement.quote?.interest_waived)} and fees {fmt(pendingSettlement.quote?.fees_waived)} not charged).
            </p>
            {hasPermission("loans.change") && (
              <Btn variant="danger" onClick={cancelSettlement} className="py-1.5 px-2.5 text-[10px]">Cancel settlement</Btn>
            )}
          </div>
        )}

        <DisbursementFailureBanner
          loan={loan} fmt={fmt}
          onRetry={() => setRetryDisburseOpen(true)}
          retryLoading={retryDisburseLoading}
        />

        {/* ── Hero ── */}
        <div className="rounded-3xl overflow-hidden grid grid-cols-5 border border-border shadow-sm">
          <div className="col-span-2 bg-brand-accent relative px-6 py-4 flex flex-col justify-between overflow-hidden">
            <div className="absolute inset-0 opacity-10" style={{ backgroundImage: "radial-gradient(circle, rgba(154,209,71,0.15) 1px, transparent 1px)", backgroundSize: "24px 24px" }} />
            <div className="relative space-y-1">
              <p className="text-[10px] font-bold capitalize text-white/40">{loan_product?.name || "Loan Application"}</p>
              <h1 className="font-dm-mono text-2xl font-bold text-white leading-tight tracking-tight">{application_ref}</h1>
              <p className="text-[11px] text-white/35 mt-1 flex items-center gap-1.5">
                <Calendar className="h-3 w-3" /> {fmtDate(application_date)}
              </p>
            </div>
            <div className="relative flex flex-wrap gap-2 mt-3">
              <StatusPill status={loan.display_status || loan_status} />
              <ExtendLoanDialog loan={loan} open={extendOpen} onClose={() => setExtendOpen(false)}
                onDone={fetchLoan} fmt={fmt} fmtDate={fmtDate} />
              <RestructureLoanDialog loan={loan} open={restructureOpen} onClose={() => setRestructureOpen(false)}
                onDone={fetchLoan} fmt={fmt} fmtDate={fmtDate} />
              {loan?.restructured_on && (
                <span className="inline-flex items-center rounded-full bg-white/10 border border-white/15 px-2.5 py-0.5 text-[10px] font-bold text-white capitalize tracking-wide"
                      title={`Restructured on ${fmtDate(loan.restructured_on)}`}>
                  {loan.charges_frozen ? "Restructured · Zero-rated" : "Restructured"}
                </span>
              )}
              {loan?.sub_status && (
                <span className="inline-flex items-center gap-1.5 rounded-full bg-white/10 border border-white/15 px-2.5 py-0.5 text-[10px] font-bold text-white capitalize tracking-wide"
                      title="Sub-status">
                  <span className={`h-1.5 w-1.5 rounded-full ${subStatusStyle(loan.sub_status.colour).dot}`} />
                  {loan.sub_status.name}
                </span>
              )}
              {due_date && (
                <span className="inline-flex items-center gap-1 rounded-full bg-white/10 border border-white/15 px-2.5 py-0.5 text-[10px] font-bold text-white/60 capitalize tracking-wide">
                  <Clock className="h-2.5 w-2.5" /> Due {fmtDate(due_date)}
                </span>
              )}
              {topup && (
                <span className="inline-flex items-center gap-1 rounded-full bg-brand-secondary/20 border border-brand-secondary/30 px-2.5 py-0.5 text-[10px] font-bold text-brand-secondary capitalize tracking-wide">
                  <PlusCircle className="h-2.5 w-2.5" /> Top-up
                </span>
              )}
              {has_rollover && (
                <span className="inline-flex items-center gap-1 rounded-full bg-brand-secondary/20 border border-brand-secondary/30 px-2.5 py-0.5 text-[10px] font-bold text-brand-secondary capitalize tracking-wide">
                  <RefreshCw className="h-2.5 w-2.5" /> Rolled Over
                </span>
              )}
            </div>
          </div>

          <div className="col-span-3 bg-card px-6 py-4 flex flex-col justify-between gap-3 border-l border-border">
            <div className="flex items-center gap-4">
              {/* Photo, else the borrower's initials in brand green — no grey box. */}
              <div className="h-12 w-12 rounded-full border-2 border-brand-primary/25 dark:border-brand-secondary/30 flex items-center justify-center shrink-0 overflow-hidden">
                {applicant.profile_picture
                  ? <img src={applicant.profile_picture} alt={fullName} className="h-full w-full object-cover" />
                  : initials
                  ? <span className="text-sm font-bold tracking-wide text-brand-primary dark:text-brand-secondary">{initials}</span>
                  : <UserIcon className="h-5 w-5 text-brand-primary dark:text-brand-secondary" />}
              </div>
              <div>
                <p className="text-sm font-bold text-foreground">{fullName}</p>
                <div className="flex items-center gap-3 mt-1">
                  {applicant.email        && <span className="text-[11px] text-muted-foreground flex items-center gap-1"><Mail  className="h-2.5 w-2.5" />{applicant.email}</span>}
                  {applicant.phone_number && <span className="text-[11px] text-muted-foreground flex items-center gap-1"><Phone className="h-2.5 w-2.5" />{applicant.phone_number}</span>}
                </div>
              </div>
            </div>
            <div className="grid grid-cols-4 gap-4">
              {[
                { label: "Amount lent", value: fmt(principal_amount),                     accent: true  },
                { label: "Interest",    value: `${Number(interest_rate || 0).toFixed(2)}%`              },
                { label: "Outstanding", value: fmt(outstanding_balance)                                  },
                { label: "Loan ID",     value: `#${loan.id}`,                             mono:   true  },
              ].map((s) => (
                <div key={s.label} className="border-l-2 border-border pl-3">
                  <p className="text-[10px] font-bold capitalize text-muted-foreground">{s.label}</p>
                  <p className={`text-base font-bold leading-tight mt-0.5 ${s.accent ? "text-brand-primary" : "text-foreground"} ${s.mono ? "font-dm-mono text-sm" : ""}`}>
                    {s.value}
                  </p>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>

      {/* ── Tabs: one full-width column per tab, so sections never sit side by side ── */}
      <div className="max-w-6xl mx-auto px-5 pt-5 pb-10 space-y-4">
        {pendingRepayments.length > 0 && (
          <div className="flex items-start gap-3 rounded-xl border border-amber-300 bg-amber-50 px-4 py-3 dark:border-amber-700/60 dark:bg-amber-950/30">
            <Clock className="h-4 w-4 mt-0.5 shrink-0 text-amber-600 dark:text-amber-400" />
            <div className="flex-1 min-w-0">
              <p className="text-sm font-semibold text-foreground">
                {pendingRepayments.length === 1 ? "1 item is" : `${pendingRepayments.length} items are`} waiting for approval
              </p>
              <ul className="text-xs text-muted-foreground mt-0.5 space-y-0.5">
                {pendingRepayments.map((p) => <li key={p.id}>{p.text}{p.by ? ` (by ${p.by})` : ""}</li>)}
              </ul>
              <p className="text-xs text-muted-foreground mt-1">Not applied to the loan until approved.</p>
            </div>
            {hasPermission(["loans.verify_repayment", "loans.verify_actions"]) && (
              <Btn variant="outline" onClick={() => navigate("/finance/approvals")}>Review</Btn>
            )}
          </div>
        )}
        {unpaidFee && (
          <div className="flex flex-wrap items-center gap-3 rounded-xl border border-amber-300 bg-amber-50 px-4 py-3 dark:border-amber-700/60 dark:bg-amber-950/30">
            <p className="flex-1 min-w-0 text-sm text-foreground">{unpaidFee.message}</p>
            <Btn variant="outline" onClick={() => setUnpaidFee(null)}>Cancel</Btn>
            <Btn onClick={disburseWithoutFee} disabled={actionLoading}>Disburse without it</Btn>
          </div>
        )}
        <UpfrontFeeCard
          fee={loan.upfront_fee} fmt={fmt}
          waiting={["Pending", "Approved", "Disbursement_Failed"].includes(loan.loan_status)}
          canRecord={hasPermission("loans.repay")}
          onRecord={recordUpfrontFee}
        />
        <DetailTabs
          value={tab}
          onChange={setTab}
          tabs={[
            { key: "overview", label: "Overview", icon: LayoutGrid },
            { key: "notes", label: "Notes", icon: MessageSquare },
            { key: "documents", label: "Documents", icon: FolderOpen },
            { key: "collateral", label: "Collateral", icon: ShieldCheck },
            isFeatureEnabled("crb_reporting") && { key: "crb", label: "Credit bureau", icon: FileSearch },
            (guarantors.length > 0 || next_of_kin) && {
              key: "people",
              icon: Users,
              label: guarantors.length ? `Guarantor${guarantors.length > 1 ? "s" : ""}` : "Next of kin",
              count: guarantors.length > 1 ? guarantors.length : null,
            },
          ]}
        />

        {tab === "overview" && (
          <div className="space-y-4">
            <KeyDatesCard loan={loan} fmtDate={fmtDate} applied={application_date} due={due_date} paidTo={loan?.payee_type === "third_party" ? payeeLine(loan) : null} />

            {(() => {
              if (loan_yield == null && legal_fee == null && processing_fee == null) return null;
              const { legalFee: rLegal, processingFee: rProc } = resolvedFees(loan);
              const { net: netAmt } = payoutBreakdown(loan);
              const cells = [
                { label: "Principal", value: fmt(principal_amount) },
                { label: "Interest", value: fmt(loan_yield) },
                (rLegal > 0 || rProc > 0) && { label: !(rLegal > 0) ? "Processing fee" : rolled_over_from ? "Rollover + processing fee" : rProc > 0 ? "Chattel + processing fee" : "Chattel fee", value: fmt(rLegal + rProc) },
                ...(loan?.extra_fees || []).filter((f) => !f.skip).map((f) => ({
                  label: `${f.name}${f.deduct ? " (deducted)" : ""}${f.override ? (Number(f.amount) > 0 ? " (adjusted)" : " (waived)") : ""}`,
                  value: fmt(f.amount),
                })),
                loan?.topup && { label: `Cleared ${loan.topup.application_ref}`, value: fmt(loan.topup.payoff) },
                { label: ["Pending", "Approved", "Disbursing", "Disbursement_Failed"].includes(loan_status) ? "Client will receive" : "Client received", value: fmt(netAmt) },
                { label: "Total repayment", value: fmt(total_repayment), strong: true },
              ].filter(Boolean);
              return (
                <InfoCard title="Money" icon={Wallet}>
                  {/* Wraps: in one row, loans with many charges had them squeezed out of sight. */}
                  <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4">
                    {cells.map((c, i) => (
                      <div key={`${c.label}-${i}`} className={cn("min-w-0 break-words px-4 py-3 border-b border-border", c.strong && "bg-brand-primary/5")}>
                        <p className="text-[10px] font-bold capitalize text-muted-foreground">{c.label}</p>
                        <p className={cn("mt-1 font-bold", c.strong ? "text-lg text-brand-primary dark:text-brand-secondary" : "text-sm text-foreground")}>{c.value}</p>
                      </div>
                    ))}
                  </div>
                </InfoCard>
              );
            })()}

            {loan?.owed && ["Active", "Disbursed", "Written_Off"].includes(loan_status) && (
              <InfoCard title="Owed now" icon={Wallet}>
                <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-flow-col lg:auto-cols-fr lg:grid-cols-none divide-border">
                  {[
                    { label: "Principal owed", value: loan.owed.principal },
                    { label: "Interest owed", value: loan.owed.interest },
                    Number(loan.owed.fees) > 0 && { label: "Fees owed", value: loan.owed.fees },
                    Number(loan.owed.penalty) > 0 && { label: "Penalty owed", value: loan.owed.penalty },
                    { label: "Total outstanding", value: outstanding_balance, strong: true },
                  ].filter(Boolean).map((c) => (
                    <div key={c.label} className={cn("px-4 py-3 border-border lg:border-l lg:first:border-l-0", c.strong && "bg-brand-primary/5")}>
                      <p className="text-[10px] font-bold capitalize text-muted-foreground">{c.label}</p>
                      <p className={cn("mt-1 font-bold", c.strong ? "text-lg text-brand-primary dark:text-brand-secondary" : "text-sm text-foreground")}>{fmt(c.value)}</p>
                    </div>
                  ))}
                </div>
                {loan.in_duplum?.active && (() => {
                  const d = loan.in_duplum;
                  const cap = Number(d.cap) || 0;
                  const pct = cap > 0 ? Math.min(100, (Number(d.used) / cap) * 100) : 100;
                  const full = Number(d.room) <= 0;
                  return (
                    <div className="border-t border-border px-4 py-3 space-y-1.5">
                      <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                        <span className="font-semibold text-foreground">
                          In duplum cap{d.mode === "statutory" ? " (s.44A)" : " (strict)"}
                          {d.since && <span className="font-normal text-muted-foreground"> · non-performing since {fmtDate(d.since)}</span>}
                        </span>
                        <span className={cn("font-semibold", full ? "text-red-600" : "text-muted-foreground")}>
                          {fmt(d.used)} of {fmt(d.cap)} used{full ? ": no more charges can be added" : ` · ${fmt(d.room)} left`}
                        </span>
                      </div>
                      <div className="h-1.5 overflow-hidden rounded-full bg-muted">
                        <div className={cn("h-full rounded-full", full ? "bg-red-500" : pct > 75 ? "bg-amber-500" : "bg-brand-primary")}
                             style={{ width: `${pct}%` }} />
                      </div>
                      {Number(d.over_by) > 0 && (
                        <p className="text-[11px] text-red-600">
                          Charges already on this loan are {fmt(d.over_by)} over the cap. Waive that amount to stay compliant.
                        </p>
                      )}
                    </div>
                  );
                })()}
              </InfoCard>
            )}

            <LoanDetailsCard loan={loan} canEdit={hasPermission("loans.change")}
              onSaved={async () => setLoan(await LoanService.getLoanApplication(loan.id))} />

            <PenaltiesCard loanId={loan.id} canWaive={hasPermission("loans.waive_penalty")} fmt={fmt} fmtDate={fmtDate}
              canCharge={hasPermission("loans.charge") && ["Disbursed", "Active"].includes(loan.loan_status)}
              onChanged={fetchLoan} />

            {["Disbursed", "Active"].includes(loan.loan_status) && (
              <LoanMaturityCard loanId={loan.id} canEdit={hasPermission("loans.change")}
                canWriteOff={hasPermission("loans.write_off")} fmtDate={fmtDate} onChanged={fetchLoan} />
            )}

            {topup && (
              <InfoCard title="Top-up" icon={PlusCircle}
                action={<button onClick={() => navigate(`/loan-applications/${topup.id}`)}
                  className="text-xs font-semibold text-brand-primary hover:underline dark:text-brand-secondary">
                  Open {topup.application_ref}</button>}>
                <InfoRow label="Loan topped up" value={topup.application_ref} mono />
                <InfoRow label="Payout before clearing it" value={fmt(topup.base_disbursement_amount)} />
                <InfoRow label={topup.settled ? "Old balance cleared" : "Old balance to clear (today)"} value={fmt(topup.payoff)} />
                <InfoRow label={topup.settled ? "Paid to the client" : "Client receives (today)"}
                  value={fmt(loan.disbursement_amount)} accent last />
              </InfoCard>
            )}

            {topped_up_by && (
              <InfoCard title="Topped up" icon={PlusCircle}
                action={<button onClick={() => navigate(`/loan-applications/${topped_up_by.id}`)}
                  className="text-xs font-semibold text-brand-primary hover:underline dark:text-brand-secondary">
                  Open {topped_up_by.application_ref}</button>}>
                <InfoRow label="Top-up loan" value={topped_up_by.application_ref} mono />
                <InfoRow label="Status" value={topped_up_by.loan_status === "Pending" || topped_up_by.loan_status === "Approved"
                  ? `${topped_up_by.loan_status} — this loan is cleared when the top-up is paid out`
                  : topped_up_by.loan_status.replace("_", " ")} last />
              </InfoCard>
            )}

            {rolled_over_from && (
              <InfoCard title="Rollover Source" icon={RefreshCw}>
                <InfoRow label="Original Loan"  value={rolled_over_from.application_ref} mono />
                <InfoRow label="Rolled Balance" value={fmt(rolled_over_from.outstanding_balance)} last />
              </InfoCard>
            )}

            <ImportedFromCard loan={loan} fmt={fmt} fmtDate={fmtDate}
              canChangeProduct={userRole === "business_admin"} onChanged={fetchLoan} />
          </div>
        )}

        {tab === "notes" && (
          <NotesCard loanId={loan.id} canEdit={hasPermission("loans.change")} fmt={fmt} fmtDate={fmtDate} />
        )}

        {tab === "documents" && (
          <DocumentsCard loanId={loan.id} canEdit={hasPermission("loans.change")} fmtDate={fmtDate} />
        )}

        {tab === "crb" && isFeatureEnabled("crb_reporting") && (
          <CreditCheckCard loan={loan} canCheck={hasPermission("loans.crb_check")} isAdmin={userRole === "business_admin"}
            fmt={fmt} fmtDate={fmtDate} showToast={showToast} />
        )}

        {tab === "collateral" && (
          <CollateralCard loanId={loan.id} loanCategory={loan.product_category?.id} productId={loan.loan_product?.id} canEdit={hasPermission("loans.change")} fmt={fmt} fmtDate={fmtDate}
            canSell={hasPermission("loans.change") && hasPermission("loans.repay")} canWriteOff={hasPermission("loans.write_off")}
            isAdmin={userRole === "business_admin"} onChanged={fetchLoan}
            defaultActions={!!loan.loan_product?.uses_collateral && !!loan.loan_product?.in_default}
            productUsesCollateral={!!loan.loan_product?.uses_collateral} />
        )}

        {tab === "people" && (
          <div className="space-y-4">
            {guarantors.map((g) => {
              const docs = [
                { label: "Photo",              url: g.photo_url },
                { label: "ID Document",        url: g.id_document_url },
                { label: "Secondary Document", url: g.secondary_document_url },
                { label: "Other Document",     url: g.other_document_url },
              ].filter(d => d.url);
              return (
                <InfoCard key={g.id} title={g.full_name || "Guarantor"} icon={Users}>
                  <div className="grid sm:grid-cols-3">
                    <InfoRow label="Full Name"   value={g.full_name} />
                    <InfoRow label="Phone"       value={g.phone_number} />
                    {g.alt_phone && <InfoRow label="Second phone" value={g.alt_phone} />}
                    <InfoRow label="National ID" value={g.national_id} mono />
                    {g.member && <InfoRow label="Client" value={<Link to={`/members/${g.member}`} className="text-brand-primary hover:underline dark:text-brand-secondary">Open profile</Link>} />}
                  </div>
                  {docs.length > 0 && (
                    <div className="px-4 py-3 flex flex-wrap gap-4 border-t border-border">
                      {docs.map(d => (
                        <div key={d.label} className="flex items-center gap-1.5 text-xs">
                          <button type="button" onClick={() => viewDocument(d.url)} className="text-brand-primary hover:underline flex items-center gap-1">
                            <FileText className="h-3 w-3" />{d.label}
                          </button>
                          <button type="button" onClick={() => downloadDocument(d.url, `${g.full_name || "guarantor"}_${d.label.replace(/\s+/g, "_")}`)}
                            className="text-muted-foreground hover:text-brand-primary" title="Download">
                            <Download className="h-3 w-3" />
                          </button>
                          <button type="button" onClick={() => printDocument(d.url, `${g.full_name || "Guarantor"} — ${d.label}`)}
                            className="text-muted-foreground hover:text-brand-primary" title="Print">
                            <Printer className="h-3 w-3" />
                          </button>
                        </div>
                      ))}
                    </div>
                  )}
                </InfoCard>
              );
            })}
            {next_of_kin && (
              <InfoCard title="Next of Kin" icon={Heart}>
                <div className="grid sm:grid-cols-3">
                  <InfoRow label="Full Name"    value={next_of_kin.full_name} />
                  <InfoRow label="Relationship" value={next_of_kin.relationship} />
                  <InfoRow label="Phone"        value={next_of_kin.phone_number} />
                  <InfoRow label="Email"        value={next_of_kin.email} />
                  <InfoRow label="Address"      value={next_of_kin.physical_address} />
                </div>
              </InfoCard>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
