/**
 * LoanCalculator.jsx
 *
 * Route: /loan-calculator
 *
 * Quote a walk-in client without creating a loan application: pick one of the
 * organisation's loan products, adjust amount / rate / duration / fees, and
 * print or share the breakdown and repayment schedule.
 *
 * All math comes from LoanService.calculateLoanPreview (loans/api/views/
 * loan_calculator.py) — the same calculation approval runs, so a quote here
 * matches the loan the client would get. Nothing is saved.
 */
import { useEffect, useMemo, useState } from "react";
import { usePhoneExample } from "@/hooks/usePhoneExample";
import { useLocalization } from "@/contexts/localization/LocalizationContext";
import { useNavigate } from "react-router-dom";
import LoanService from "@/services/api/LoanService";
import OrganizationSettingsService from "@/services/api/SettingsService";
import { useAuth } from "@/hooks/auth/useAuth";
import { usePermissions } from "@/hooks/permissions/usePermissions";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import {
  Calculator, Printer, MessageCircle, Copy, Check, Loader2, RotateCcw, SlidersHorizontal, AlertCircle, FilePlus2,
  Coins, CalendarClock, Wallet, ChevronDown, Mail, Send,
} from "lucide-react";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { cn } from "@/lib/utils";
import ExtraFeesEditor, { cleanFees } from "./ExtraFeesEditor";
import ProductChargeOverrides, { chargeOverrideFees } from "@/components/loans/ProductChargeOverrides";
import { AmountInput } from "@/components/ui/amount-input";
import TermInput from "@/components/loans/TermInput";

const EMPTY_OVERRIDES = { interest_rate: "", term_override: "", term_unit_override: "", legal_fee_rate: "", processing_fee: "" };

// What staff type in: the loan amount, or what the client can repay / needs in
// hand (the backend then works out the loan amount — LoanService.solveLoanAmount).
const MODES = [
  { key: "amount",      label: "Loan amount",   sub: "I know the amount", icon: Coins,
    field: "Amount to borrow", hint: null },
  { key: "installment", label: "Can repay",     sub: "Per installment",   icon: CalendarClock,
    field: "Client can repay, per installment",
    hint: "We find the largest loan whose installments stay within this." },
  { key: "receive",     label: "Needs in hand", sub: "Cash to receive",   icon: Wallet,
    field: "Cash the client needs to receive",
    hint: "We find the loan amount that pays this out after any deductions." },
];


const RATE_PERIOD = { loan: "for the whole loan", day: "per day", week: "per week", month: "per month", year: "per year" };
const METHOD = {
  flat: "Flat rate",
  reducing_equal_principal: "Reducing balance (equal principal)",
  reducing_equal_installment: "Reducing balance (equal installments)",
  interest_only: "Interest only (principal at the end)",
};

const PRINT_CSS = `
@media print {
  @page { size: A4; margin: 12mm; }
  body * { visibility: hidden !important; }
  #loan-quote, #loan-quote * { visibility: visible !important; }
  #loan-quote { position: absolute; left: 0; top: 0; width: 100%; box-shadow: none !important; border: 0 !important; padding: 0 !important; }
  #loan-quote * { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
  /* The scroll panes must not clip the quote on paper. */
  .calc-panes, .calc-pane { height: auto !important; min-height: 0 !important; overflow: visible !important; }
}`;

const todayISO = () => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
};
const fmtDate = (iso) =>
  iso ? new Date(`${iso}T00:00:00`).toLocaleDateString("en-KE", { day: "numeric", month: "short", year: "numeric" }) : "—";
const num = (v) => Number(v ?? 0);

// First readable message from a DRF error body ({field: [msg]} or {detail}).
// Never shows a raw HTML error page (404/500 from Django or a proxy).
const errorText = (err) => {
  const data = err?.response?.data;
  const status = err?.response?.status;
  if (status === 404) return "The calculator isn't available on the server yet. Please try again shortly.";
  if (status >= 500) return "The server couldn't calculate this loan. Please try again.";
  if (!data) return err?.response ? "Could not calculate this loan." : "Couldn't reach the server — check your connection.";
  if (typeof data === "string") return data.trimStart().startsWith("<") ? "Could not calculate this loan." : data;
  if (data.detail) return data.detail;
  const first = Object.values(data)[0];
  return Array.isArray(first) ? String(first[0]) : String(first ?? "Could not calculate this loan.");
};

// Local numbers → international (the workspace's dial code) for a wa.me link.
const waPhone = (phone, dialCode) => {
  const cc = String(dialCode || "").replace(/\D/g, "");
  const d = String(phone || "").replace(/\D/g, "");
  if (!d) return "";
  if (String(phone).trim().startsWith("+") || (d.startsWith(cc) && d.length > 9)) return d;
  if (d.startsWith("0")) return `${cc}${d.slice(1)}`;
  if (d.length <= 9) return `${cc}${d}`;
  return d;
};

function Field({ label, hint, children }) {
  return (
    <div className="space-y-1.5">
      <Label className="text-xs font-bold uppercase tracking-wider text-muted-foreground">{label}</Label>
      {children}
      {hint && <p className="text-[11px] text-muted-foreground">{hint}</p>}
    </div>
  );
}

function SumRow({ label, value, note, strong }) {
  return (
    <div className={cn("flex items-baseline justify-between gap-4 py-1", strong && "mt-1 border-t border-neutral-300 pt-2")}>
      <span className={cn("text-[13px]", strong ? "font-bold" : "text-neutral-600")}>
        {label}
        {note && <span className="ml-1.5 text-[11px] text-neutral-500">({note})</span>}
      </span>
      <span className={cn("text-right tabular-nums", strong ? "text-base font-bold" : "text-[13px] font-medium")}>{value}</span>
    </div>
  );
}

export default function LoanCalculator() {
  const phoneExample = usePhoneExample();
  const { phoneCountryCode, currencySymbol } = useLocalization();
  const navigate = useNavigate();
  const { user } = useAuth();
  const { hasPermission } = usePermissions();

  const [products, setProducts] = useState([]);
  const [productsError, setProductsError] = useState(null);
  const [productId, setProductId] = useState("");
  const [amount, setAmount] = useState("");
  const [mode, setMode] = useState("amount");
  const [target, setTarget] = useState("");
  const [solved, setSolved] = useState(null);        // { amount, capped, belowMinimum }
  const [solving, setSolving] = useState(false);
  const [clientOpen, setClientOpen] = useState(false);
  const [startDate, setStartDate] = useState(todayISO());
  const [client, setClient] = useState({ name: "", phone: "", email: "" });
  const [adjustOpen, setAdjustOpen] = useState(false);
  // Email dialog: { to, sending, result: { ok, text } }
  const [emailDlg, setEmailDlg] = useState(null);
  const [overrides, setOverrides] = useState(EMPTY_OVERRIDES);
  const [extraFees, setExtraFees] = useState([]);
  const [chargeValues, setChargeValues] = useState({});   // this quote's figure for each product charge
  const [processingFeeEnabled, setProcessingFeeEnabled] = useState(false);

  const [quote, setQuote] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [copied, setCopied] = useState(false);

  const product = products.find((p) => String(p.id) === String(productId)) || null;
  const sentFees = [...cleanFees(extraFees), ...chargeOverrideFees(product?.charges, chargeValues)];
  const feesKey = JSON.stringify(sentFees);
  const adjusted = Object.values(overrides).some((v) => v !== "") || sentFees.length > 0;

  useEffect(() => {
    LoanService.listLoanProducts()
      .then((list) => setProducts(list.filter((p) => p.is_active)))
      .catch(() => setProductsError("Could not load your loan products."));
    OrganizationSettingsService.getSettings()
      .then((s) => setProcessingFeeEnabled(Boolean(s?.financial?.processing_fee_enabled)))
      .catch(() => {});
  }, []);

  // Terms sent with every backend call (preview and solve).
  const termsPayload = () => ({
    loan_product: product.id,
    start_date: startDate || null,
    ...Object.fromEntries(Object.entries(overrides).filter(([, v]) => v !== "")),
    ...(sentFees.length && { extra_fees: sentFees }),
  });

  // The amount being quoted: typed in, or worked out from the target.
  const effectiveAmount = mode === "amount" ? amount : (solved?.amount ?? "");

  /* Working backwards: ask the backend for the loan amount that meets the target. */
  useEffect(() => {
    if (mode === "amount") { setSolved(null); return; }
    const t = parseFloat(target);
    if (!product || !(t > 0)) { setSolved(null); setError(null); return; }
    setSolving(true);
    const handle = setTimeout(() => {
      LoanService.solveLoanAmount({ ...termsPayload(), target: mode, target_amount: t })
        .then((d) => { setSolved({ amount: d.principal_amount, capped: d.capped, belowMinimum: d.below_minimum }); setError(null); })
        .catch((err) => { setSolved(null); setQuote(null); setError(errorText(err)); })
        .finally(() => setSolving(false));
    }, 450);
    return () => clearTimeout(handle);
  }, [mode, target, product, startDate, overrides, feesKey]); // eslint-disable-line react-hooks/exhaustive-deps

  /* Debounced backend preview — never re-implement the loan math here. */
  useEffect(() => {
    const principal = parseFloat(effectiveAmount);
    if (!product || !(principal > 0)) {
      setQuote(null);
      if (mode === "amount") setError(null);
      return;
    }
    setLoading(true);
    const handle = setTimeout(() => {
      LoanService.calculateLoanPreview({ ...termsPayload(), principal_amount: principal })
        .then((data) => { setQuote(data); setError(null); })
        .catch((err) => { setQuote(null); setError(errorText(err)); })
        .finally(() => setLoading(false));
    }, 350);
    return () => clearTimeout(handle);
  }, [product, effectiveAmount, startDate, overrides, feesKey]); // eslint-disable-line react-hooks/exhaustive-deps

  const selectProduct = (id) => { setProductId(id); setOverrides(EMPTY_OVERRIDES); setExtraFees([]); setChargeValues({}); };
  const setOverride = (k, v) => setOverrides((o) => ({ ...o, [k]: v }));
  const resetAdjustments = () => { setOverrides(EMPTY_OVERRIDES); setExtraFees([]); setChargeValues({}); };
  const switchMode = (key) => { setMode(key); setTarget(""); setError(null); };
  // Take the worked-out amount into "Loan amount" mode, e.g. to round it.
  const applySolvedAmount = () => {
    if (!solved) return;
    setAmount(String(Math.floor(num(solved.amount))));
    setMode("amount");
  };

  const startApplication = () => navigate("/loan-applications/add", {
    state: { fromQuote: { productId: product.id, amount: Math.floor(num(effectiveAmount) * 100) / 100, overrides, extraFees, chargeValues } },
  });

  const amountWarning = useMemo(() => {
    if (mode !== "amount") return null;   // the backend reports limits when solving
    const a = parseFloat(amount);
    if (!product || !(a > 0)) return null;
    if (product.min_amount != null && a < num(product.min_amount)) return `Below this product's minimum of ${num(product.min_amount).toLocaleString("en-KE")}.`;
    if (product.max_amount != null && num(product.max_amount) > 0 && a > num(product.max_amount)) return `Above this product's maximum of ${num(product.max_amount).toLocaleString("en-KE")}.`;
    return null;
  }, [product, amount, mode]);

  /* ── derived quote figures ── */
  const q = useMemo(() => {
    if (!quote) return null;
    const cur = quote.currency || currencySymbol;
    const money = (v) => `${cur} ${num(v).toLocaleString("en-KE", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
    const rows = quote.installments || [];
    // Rows that only collect fees (e.g. a processing fee due on the release
    // date) aren't installments — keep them out of the "N installments of" figure.
    const feeOnly = rows.filter((r) => num(r.principal_component) === 0 && num(r.interest_component) === 0 && num(r.fee_component) > 0);
    const regular = rows.filter((r) => !feeOnly.includes(r));
    const amounts = regular.map((r) => num(r.amount));
    const equal = amounts.every((a) => Math.abs(a - amounts[0]) < 0.01);
    const upfront = feeOnly.length
      ? { amount: feeOnly.reduce((s, r) => s + num(r.amount), 0), due: feeOnly[0].due_date }
      : null;
    const hasFeeCol = rows.some((r) => num(r.fee_component) > 0);
    const totals = rows.reduce((t, r) => ({
      principal: t.principal + num(r.principal_component),
      interest: t.interest + num(r.interest_component),
      fee: t.fee + num(r.fee_component),
      amount: t.amount + num(r.amount),
    }), { principal: 0, interest: 0, fee: 0, amount: 0 });
    const w = quote.withholds || {};
    const charges = [
      ...(num(quote.processing_fee) > 0 ? [{ name: "Processing fee", amount: quote.processing_fee, deducted: !!w.processing_fee }] : []),
      ...(num(quote.legal_fee) > 0 ? [{ name: `Chattel fee (${num(quote.legal_fee_rate)}%)`, amount: quote.legal_fee, deducted: !!w.legal_fee }] : []),
      ...(quote.extra_fees || []).filter((f) => num(f.amount) > 0).map((f) => ({
        name: `${f.name}${f.type === "percent" ? ` (${num(f.value)}%)` : ""}${f.override ? " (adjusted)" : ""}`, amount: f.amount, deducted: !!f.deduct,
      })),
    ];
    return {
      money, rows, equal, hasFeeCol, totals, charges,
      interestDeducted: !!w.interest && num(quote.interest_withheld) > 0,
      regular, upfront,
      first: regular[0], last: regular[regular.length - 1],
    };
  }, [quote, currencySymbol]);

  const org = quote?.organisation || {};
  const orgName = org.name || user?.organization_name || "";
  const preparedBy = [user?.first_name, user?.last_name].filter(Boolean).join(" ");

  const shareText = () => {
    if (!quote || !q) return "";
    const lines = [
      `*Loan quotation${orgName ? ` — ${orgName}` : ""}*`,
      client.name && `Prepared for: ${client.name}`,
      `Product: ${quote.product_name}`,
      `Loan amount: ${q.money(quote.principal)}`,
      `Interest: ${q.money(quote.interest)} (${num(quote.interest_rate)}% ${RATE_PERIOD[quote.interest_rate_period] || ""})`.trim(),
      ...q.charges.map((c) => `${c.name}: ${q.money(c.amount)}${c.deducted ? " (deducted from payout)" : ""}`),
      `You receive: ${q.money(quote.disbursement_amount)}`,
      `Total to repay: ${q.money(quote.total_repayment)}`,
      q.first && (q.regular.length === 1
        ? `Repay once: ${q.money(q.first.amount)} on ${fmtDate(q.first.due_date)}`
        : q.equal
          ? `Repayment: ${q.regular.length} installments of ${q.money(q.first.amount)}, ${fmtDate(q.first.due_date)} to ${fmtDate(q.last.due_date)}`
          : `Repayment: ${q.regular.length} installments, first ${q.money(q.first.amount)} on ${fmtDate(q.first.due_date)}, last on ${fmtDate(q.last.due_date)}`),
      q.upfront && `Fees due ${fmtDate(q.upfront.due)}: ${q.money(q.upfront.amount)}`,
      `Duration: ${quote.term}`,
      `Total cost of credit: ${q.money(quote.total_cost_of_credit)}`,
      quote.apr != null && `Annual rate (APR): ${num(quote.apr).toFixed(2)}%`,
      "",
      "_Estimate only — subject to approval._",
    ];
    return lines.filter((l) => l !== false && l != null).join("\n");
  };

  const shareWhatsApp = () => {
    const url = `https://wa.me/${waPhone(client.phone, phoneCountryCode)}?text=${encodeURIComponent(shareText())}`;
    window.open(url, "_blank", "noopener");
  };

  const copySummary = async () => {
    try {
      await navigator.clipboard.writeText(shareText().replace(/[*_]/g, ""));
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch { /* clipboard blocked — nothing to do */ }
  };

  const sendEmail = async () => {
    const to = emailDlg?.to?.trim();
    if (!to || !/^\S+@\S+\.\S+$/.test(to)) {
      setEmailDlg((d) => ({ ...d, result: { ok: false, text: "Enter a valid email address." } }));
      return;
    }
    setEmailDlg((d) => ({ ...d, sending: true, result: null }));
    try {
      const res = await LoanService.emailLoanQuote({
        ...termsPayload(), principal_amount: parseFloat(effectiveAmount),
        email: to, client_name: client.name, show_apr: true,
      });
      setClient((c) => ({ ...c, email: to }));
      setEmailDlg((d) => ({ ...d, sending: false, result: { ok: true, text: res.detail || `Quote sent to ${to}.` } }));
    } catch (err) {
      setEmailDlg((d) => ({ ...d, sending: false, result: { ok: false, text: errorText(err) } }));
    }
  };

  const inputCls = "h-10 rounded-xl border-border bg-card shadow-none";

  return (
    <div className="space-y-6 p-4 md:p-6">
      <style>{PRINT_CSS}</style>

      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="flex items-center gap-2 text-xl font-bold text-foreground">
          Loan Calculator
        </h1>
        {quote && (
          <div className="flex flex-wrap gap-2">
            <Button variant="outline" size="sm" className="gap-1.5" onClick={copySummary}>
              {copied ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
              {copied ? "Copied" : "Copy summary"}
            </Button>
            <Button variant="outline" size="sm" className="gap-1.5" onClick={shareWhatsApp}>
              <MessageCircle className="h-3.5 w-3.5" /> WhatsApp
            </Button>
            <Button variant="outline" size="sm" className="gap-1.5"
                    onClick={() => setEmailDlg({ to: client.email, sending: false, result: null })}>
              <Send className="h-3.5 w-3.5" /> Send email
            </Button>
            <Button size="sm" className="gap-1.5" onClick={() => window.print()}>
              <Printer className="h-3.5 w-3.5" /> Print / Save PDF
            </Button>
          </div>
        )}
      </div>

      {/* Wide screens: each side scrolls on its own, so the settings and the
          quote stay in view together. Phones scroll the page as usual. */}
      <div className="calc-panes grid gap-6 lg:h-[calc(100vh-9rem)] lg:min-h-[520px] lg:grid-cols-[380px_minmax(0,1fr)]">
        {/* ── Inputs ── */}
        <div className="calc-pane space-y-6 lg:-mr-2 lg:overflow-y-auto lg:overscroll-contain lg:pb-4 lg:pr-2">
          <Card>
            <CardHeader className="pb-3"><CardTitle className="text-base">Loan</CardTitle></CardHeader>
            <CardContent className="space-y-4">
              {productsError && <p className="text-sm text-destructive">{productsError}</p>}
              <Field label="Loan product">
                <Select value={productId} onValueChange={selectProduct}>
                  <SelectTrigger className={inputCls}><SelectValue placeholder="Choose a product" /></SelectTrigger>
                  <SelectContent>
                    {products.map((p) => <SelectItem key={p.id} value={String(p.id)}>{p.name}</SelectItem>)}
                  </SelectContent>
                </Select>
              </Field>
              {product && (
                <p className="-mt-2 text-[11px] text-muted-foreground">
                  {num(product.interest_rate)}% {RATE_PERIOD[product.interest_rate_period] || ""} · {product.term_label}
                </p>
              )}
              <div className="space-y-1.5">
                <Label className="text-xs font-bold uppercase tracking-wider text-muted-foreground">Calculate from</Label>
                <div className="grid grid-cols-3 gap-2" role="tablist" aria-label="Calculate from">
                  {MODES.map((m) => {
                    const Icon = m.icon;
                    const active = mode === m.key;
                    return (
                      <button key={m.key} type="button" role="tab" aria-selected={active} onClick={() => switchMode(m.key)}
                              className={cn(
                                "flex flex-col items-center gap-1 rounded-xl border px-2 py-3 text-center transition-all",
                                active
                                  ? "border-brand-primary ring-1 ring-brand-primary dark:border-brand-secondary dark:ring-brand-secondary"
                                  : "border-border hover:border-brand-primary/40",
                              )}>
                        <Icon className={cn("h-5 w-5", active ? "text-brand-primary dark:text-brand-secondary" : "text-muted-foreground")}
                              strokeWidth={active ? 2.25 : 1.75} />
                        <span className={cn("text-xs font-semibold leading-tight", active ? "text-foreground" : "text-muted-foreground")}>
                          {m.label}
                        </span>
                        <span className="hidden text-[10px] leading-tight text-muted-foreground sm:block">{m.sub}</span>
                      </button>
                    );
                  })}
                </div>
              </div>
              {(() => {
                const m = MODES.find((x) => x.key === mode);
                const range = product && (product.min_amount != null || product.max_amount != null)
                  ? `Product range: ${num(product.min_amount).toLocaleString("en-KE")} – ${num(product.max_amount) > 0 ? num(product.max_amount).toLocaleString("en-KE") : "no limit"}`
                  : null;
                return (
                  <Field label={`${m.field}${quote?.currency ? ` (${quote.currency})` : ""}`} hint={m.hint || range}>
                    {mode === "amount"
                      ? <AmountInput min="1" step="100" inputMode="decimal" className={inputCls}
                               placeholder="e.g. 50000" value={amount} onChange={(e) => setAmount(e.target.value)} />
                      : <AmountInput min="1" step="100" inputMode="decimal" className={inputCls}
                               placeholder={mode === "installment" ? "e.g. 3000" : "e.g. 20000"}
                               value={target} onChange={(e) => setTarget(e.target.value)} />}
                  </Field>
                );
              })()}
              {mode !== "amount" && (solving || solved) && (
                <div className="-mt-1 rounded-xl border border-brand-primary/20 bg-brand-primary/5 px-3 py-2.5">
                  {solving && !solved
                    ? <p className="flex items-center gap-2 text-xs text-muted-foreground"><Loader2 className="h-3 w-3 animate-spin" /> Working it out…</p>
                    : (
                      <>
                        <p className="text-[11px] font-bold uppercase tracking-wider text-muted-foreground">
                          {mode === "installment" ? "Client can borrow up to" : "Client should borrow"}
                        </p>
                        <div className="flex items-baseline justify-between gap-2">
                          <p className="text-lg font-bold text-brand-primary tabular-nums dark:text-brand-secondary">
                            {quote?.currency || currencySymbol} {num(solved.amount).toLocaleString("en-KE", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
                          </p>
                          <button type="button" onClick={applySolvedAmount}
                                  className="text-xs font-semibold text-muted-foreground hover:text-brand-primary">
                            Use &amp; adjust
                          </button>
                        </div>
                        {solved.capped && (
                          <p className="mt-1 text-[11px] font-semibold text-amber-600">That's the product's maximum — the client could repay more.</p>
                        )}
                        {solved.belowMinimum && (
                          <p className="mt-1 text-[11px] font-semibold text-amber-600">Below this product's minimum amount.</p>
                        )}
                      </>
                    )}
                </div>
              )}
              {amountWarning && (
                <p className="-mt-2 flex items-center gap-1 text-[11px] font-semibold text-amber-600">
                  <AlertCircle className="h-3 w-3" /> {amountWarning}
                </p>
              )}
              <Field label="Disbursement date" hint="Due dates are counted from this date.">
                <Input type="date" className={inputCls} value={startDate} onChange={(e) => setStartDate(e.target.value)} />
              </Field>
            </CardContent>
          </Card>

          {product && (
            <Card>
              <div className="flex items-center gap-3 px-6 py-4">
                <button type="button" onClick={() => setAdjustOpen((o) => !o)} aria-expanded={adjustOpen}
                        className="flex min-w-0 flex-1 items-center gap-2 text-left">
                  <SlidersHorizontal className="h-4 w-4 shrink-0 text-brand-primary dark:text-brand-secondary" />
                  <span className="min-w-0">
                    <span className="block text-base font-semibold text-foreground">Adjust terms</span>
                    <span className={cn("block truncate text-xs", adjusted ? "font-semibold text-brand-primary dark:text-brand-secondary" : "text-muted-foreground")}>
                      {adjusted ? "Adjusted for this client" : "Using the product's rate, duration and fees"}
                    </span>
                  </span>
                </button>
                {adjusted && (
                  <button type="button" onClick={resetAdjustments}
                          className="flex shrink-0 items-center gap-1 text-xs font-semibold text-muted-foreground hover:text-brand-primary">
                    <RotateCcw className="h-3 w-3" /> Reset
                  </button>
                )}
                <button type="button" onClick={() => setAdjustOpen((o) => !o)} aria-label={adjustOpen ? "Collapse" : "Expand"}>
                  <ChevronDown className={cn("h-4 w-4 shrink-0 text-muted-foreground transition-transform", adjustOpen && "rotate-180")} />
                </button>
              </div>
              {adjustOpen && <CardContent className="space-y-4 pt-0">
                <p className="text-[11px] text-muted-foreground">Leave a field empty to use the product default.</p>
                <div className="grid grid-cols-2 gap-3">
                  <Field label="Interest %"
                         hint={product.min_interest_rate != null || product.max_interest_rate != null
                           ? `Allowed ${product.min_interest_rate ?? 0}–${product.max_interest_rate ?? "∞"}%` : null}>
                    <Input type="number" min="0" step="0.01" className={inputCls} placeholder={String(num(product.interest_rate))}
                           value={overrides.interest_rate} onChange={(e) => setOverride("interest_rate", e.target.value)} />
                  </Field>
                  <Field label="Duration"
                         hint={product.min_term != null || product.max_term != null
                           ? `Allowed ${product.min_term ?? 1}–${product.max_term ?? "∞"}` : null}>
                    <TermInput product={product} boxClassName="rounded-xl"
                               term={overrides.term_override} unit={overrides.term_unit_override}
                               onTerm={(v) => setOverride("term_override", v)}
                               onUnit={(v) => setOverride("term_unit_override", v)} />
                  </Field>
                  {(num(product.legal_fee_rate) > 0 || num(quote?.legal_fee) > 0 || overrides.legal_fee_rate !== "") && (
                  <Field label="Chattel fee %">
                    <Input type="number" min="0" step="0.01" className={inputCls} placeholder={String(num(product.legal_fee_rate))}
                           value={overrides.legal_fee_rate} onChange={(e) => setOverride("legal_fee_rate", e.target.value)} />
                  </Field>
                  )}
                  {processingFeeEnabled && (
                    <Field label="Processing fee">
                      <AmountInput min="0" step="0.01" className={inputCls}
                             placeholder={quote ? String(num(quote.processing_fee)) : ""}
                             value={overrides.processing_fee} onChange={(e) => setOverride("processing_fee", e.target.value)} />
                    </Field>
                  )}
                </div>
                <ProductChargeOverrides charges={product.charges} values={chargeValues} onChange={setChargeValues}
                                        currencySymbol={quote?.currency || currencySymbol} />
                <ExtraFeesEditor fees={extraFees} onChange={setExtraFees}
                                 currencySymbol={quote?.currency || currencySymbol} canDeduct={product.disbursement_type !== "full"} compact />
              </CardContent>}
            </Card>
          )}

          <Card>
            <button type="button" onClick={() => setClientOpen((o) => !o)} aria-expanded={clientOpen}
                    className="flex w-full items-center justify-between gap-3 px-6 py-4 text-left">
              <span className="min-w-0">
                <span className="block text-base font-semibold text-foreground">Client details</span>
                <span className="block truncate text-xs text-muted-foreground">
                  {client.name || client.phone || client.email
                    ? [client.name, client.phone, client.email].filter(Boolean).join(" · ")
                    : "Optional — name, phone and email for the quote"}
                </span>
              </span>
              <ChevronDown className={cn("h-4 w-4 shrink-0 text-muted-foreground transition-transform", clientOpen && "rotate-180")} />
            </button>
            {clientOpen && <CardContent className="space-y-4 pt-0">
              <Field label="Name">
                <Input className={inputCls} placeholder="Shown on the quote" value={client.name}
                       onChange={(e) => setClient((c) => ({ ...c, name: e.target.value }))} />
              </Field>
              <Field label="Phone" hint="WhatsApp opens a chat with this number.">
                <Input type="tel" className={inputCls} placeholder={phoneExample} value={client.phone}
                       onChange={(e) => setClient((c) => ({ ...c, phone: e.target.value }))} />
              </Field>
              <Field label="Email" hint="Used by the Email button.">
                <Input type="email" className={inputCls} placeholder="client@example.com" value={client.email}
                       onChange={(e) => setClient((c) => ({ ...c, email: e.target.value }))} />
              </Field>
            </CardContent>}
          </Card>
        </div>

        {/* ── Quote ── */}
        <div className="calc-pane min-w-0 lg:-mr-2 lg:overflow-y-auto lg:overscroll-contain lg:pb-4 lg:pr-2">
          {error && (
            <div className="mb-4 flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700 dark:border-red-500/30 dark:bg-red-500/10 dark:text-red-300">
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" /> {error}
            </div>
          )}

          {!quote && !error && (
            <div className="flex min-h-[320px] flex-col items-center justify-center rounded-xl border border-dashed border-border p-8 text-center">
              {(loading || solving)
                ? <Loader2 className="h-6 w-6 animate-spin text-muted-foreground" />
                : <>
                    <Calculator className="h-8 w-8 text-brand-primary dark:text-brand-secondary" />
                    <p className="mt-3 font-semibold text-foreground">
                      {mode === "amount" ? "Choose a product and enter an amount"
                        : mode === "installment" ? "Choose a product and enter what the client can repay"
                        : "Choose a product and enter what the client needs in hand"}
                    </p>
                    <p className="mt-1 text-sm text-muted-foreground">The full breakdown and repayment schedule appear here.</p>
                  </>}
            </div>
          )}

          {quote && q && (
            /* Paper: always black on white, whatever the app theme. */
            <article id="loan-quote"
                     className={cn("rounded-xl border border-border bg-white p-6 text-neutral-900 shadow-sm md:p-8 transition-opacity", loading && "opacity-60")}>
              {/* Letterhead */}
              <header className="flex items-center justify-between gap-4 border-b border-neutral-300 pb-4">
                <div className="flex min-w-0 items-center gap-3">
                  {org.logo_url && <img src={org.logo_url} alt="" className="h-11 w-11 shrink-0 object-contain" />}
                  <div className="min-w-0">
                    <p className="truncate text-[15px] font-bold leading-tight">{org.legal_name || orgName}</p>
                    <p className="truncate text-[11px] leading-snug text-neutral-600">
                      {[org.address, org.phone, org.email].filter(Boolean).join(" · ")}
                    </p>
                  </div>
                </div>
                <div className="shrink-0 text-right">
                  <p className="text-[13px] font-bold uppercase tracking-[0.18em]">Loan quotation</p>
                  <p className="text-[12px] font-semibold">{quote.product_name} · {quote.term}</p>
                  <p className="text-[11px] text-neutral-600">
                    {client.name ? `Prepared for ${client.name} · ` : "Prepared "}{fmtDate(todayISO())}
                  </p>
                </div>
              </header>

              {/* Key figures — three equal tiles */}
              <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-3">
                <div className="rounded-lg bg-brand-primary px-4 py-3 text-white">
                  <p className="text-[10px] font-bold uppercase tracking-wider text-white/70">Client receives</p>
                  <p className="mt-0.5 text-xl font-bold tabular-nums">{q.money(quote.disbursement_amount)}</p>
                  <p className="text-[11px] text-white/70">on {fmtDate(quote.start_date)}</p>
                </div>
                <div className="rounded-lg border border-neutral-300 px-4 py-3">
                  <p className="text-[10px] font-bold uppercase tracking-wider text-neutral-500">
                    {q.regular.length === 1 ? "Single repayment" : q.equal ? `${q.regular.length} installments of` : `First of ${q.regular.length} installments`}
                  </p>
                  <p className="mt-0.5 text-xl font-bold tabular-nums">{q.first ? q.money(q.first.amount) : "—"}</p>
                  <p className="truncate text-[11px] text-neutral-500">
                    {q.upfront
                      ? `+ ${q.money(q.upfront.amount)} fees on ${fmtDate(q.upfront.due)}`
                      : q.first && (q.regular.length === 1 ? `Due ${fmtDate(q.first.due_date)}` : `From ${fmtDate(q.first.due_date)}`)}
                  </p>
                </div>
                <div className="rounded-lg border border-neutral-300 px-4 py-3">
                  <p className="text-[10px] font-bold uppercase tracking-wider text-neutral-500">Total to repay</p>
                  <p className="mt-0.5 text-xl font-bold tabular-nums">{q.money(quote.total_repayment)}</p>
                  <p className="text-[11px] text-neutral-500">
                    {quote.apr != null ? `APR ${num(quote.apr).toFixed(2)}%` : `Cost of credit ${q.money(quote.total_cost_of_credit)}`}
                  </p>
                </div>
              </div>

              {/* Breakdown | cost of credit — same row style both sides */}
              <section className="mt-5 grid gap-x-8 gap-y-4 md:grid-cols-2">
                <div>
                  <p className="mb-1 text-[10px] font-bold uppercase tracking-wider text-neutral-500">Loan breakdown</p>
                  <SumRow label="Loan amount" value={q.money(quote.principal)} />
                  <SumRow label="Interest" value={q.money(quote.interest)}
                          note={[`${num(quote.interest_rate)}% ${RATE_PERIOD[quote.interest_rate_period] || ""}`.trim(),
                                 METHOD[quote.interest_calculation_method]?.split(" (")[0].toLowerCase()].filter(Boolean).join(", ")} />
                  {q.charges.map((c) => (
                    <SumRow key={c.name} label={c.name} note={c.deducted ? "deducted" : null} value={q.money(c.amount)} />
                  ))}
                  {q.interestDeducted && <SumRow label="Interest deducted upfront" value={q.money(quote.interest_withheld)} />}
                  <SumRow label="Total to repay" value={q.money(quote.total_repayment)} strong />
                </div>
                <div>
                  <p className="mb-1 text-[10px] font-bold uppercase tracking-wider text-neutral-500">Cost of credit</p>
                  <SumRow label="Cash received" value={q.money(quote.disbursement_amount)} />
                  <SumRow label="Total repaid" value={q.money(quote.total_repayment)} />
                  {quote.apr != null && (
                    <SumRow label="Annual rate (APR)" note="incl. fees" value={`${num(quote.apr).toFixed(2)}%`} />
                  )}
                  <SumRow label="Total cost of credit" value={q.money(quote.total_cost_of_credit)} strong />
                </div>
              </section>

              {/* Schedule */}
              {q.rows.length > 0 && (
                <section className="mt-5">
                  <p className="mb-2 text-[11px] font-bold uppercase tracking-wider text-neutral-500">Repayment schedule</p>
                  <div className="overflow-x-auto">
                    <table className="w-full text-[12px] tabular-nums">
                      <thead>
                        <tr className="bg-brand-primary text-white">
                          <th className="px-3 py-2 text-left font-semibold">#</th>
                          <th className="px-3 py-2 text-left font-semibold">Due date</th>
                          <th className="px-3 py-2 text-right font-semibold">Principal</th>
                          <th className="px-3 py-2 text-right font-semibold">Interest</th>
                          {q.hasFeeCol && <th className="px-3 py-2 text-right font-semibold">Fees</th>}
                          <th className="px-3 py-2 text-right font-semibold">Amount due</th>
                        </tr>
                      </thead>
                      <tbody>
                        {q.rows.map((r) => (
                          <tr key={r.number} className="border-b border-neutral-200">
                            <td className="px-3 py-1.5">{r.number}</td>
                            <td className="px-3 py-1.5">{fmtDate(r.due_date)}</td>
                            <td className="px-3 py-1.5 text-right">{q.money(r.principal_component)}</td>
                            <td className="px-3 py-1.5 text-right">{q.money(r.interest_component)}</td>
                            {q.hasFeeCol && <td className="px-3 py-1.5 text-right">{q.money(r.fee_component)}</td>}
                            <td className="px-3 py-1.5 text-right font-semibold">{q.money(r.amount)}</td>
                          </tr>
                        ))}
                      </tbody>
                      <tfoot>
                        <tr className="font-bold">
                          <td className="px-3 py-2" colSpan={2}>Total</td>
                          <td className="px-3 py-2 text-right">{q.money(q.totals.principal)}</td>
                          <td className="px-3 py-2 text-right">{q.money(q.totals.interest)}</td>
                          {q.hasFeeCol && <td className="px-3 py-2 text-right">{q.money(q.totals.fee)}</td>}
                          <td className="px-3 py-2 text-right">{q.money(q.totals.amount)}</td>
                        </tr>
                      </tfoot>
                    </table>
                  </div>
                </section>
              )}

              <footer className="mt-6 border-t border-neutral-300 pt-3 text-[11px] leading-relaxed text-neutral-500">
                This quotation is an estimate and does not commit {orgName || "the lender"} to a loan. All loans are subject to approval.
                Due dates assume the loan is disbursed on {fmtDate(quote.start_date)}; a later disbursement moves them accordingly.
                {preparedBy && <> Prepared by {preparedBy}.</>}
              </footer>
            </article>
          )}

          {quote && hasPermission("loans.add") && (
            <div className="mt-4 flex justify-end">
              <Button variant="outline" size="sm" className="gap-1.5" onClick={startApplication}>
                <FilePlus2 className="h-3.5 w-3.5" /> Start an application
              </Button>
            </div>
          )}
        </div>
      </div>

      <Dialog open={!!emailDlg} onOpenChange={(open) => { if (!open && !emailDlg?.sending) setEmailDlg(null); }}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2">
              <Mail className="h-4 w-4 text-brand-primary dark:text-brand-secondary" /> Send quote by email
            </DialogTitle>
            <DialogDescription>
              Sent from {orgName || "your organisation"} with the full breakdown and repayment schedule.
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-3">
            <Field label="Client email">
              <Input type="email" autoFocus className={inputCls} placeholder="client@example.com"
                     value={emailDlg?.to || ""} disabled={emailDlg?.sending}
                     onChange={(e) => setEmailDlg((d) => ({ ...d, to: e.target.value, result: null }))}
                     onKeyDown={(e) => { if (e.key === "Enter") sendEmail(); }} />
            </Field>
            {!client.name && (
              <p className="text-[11px] text-muted-foreground">Tip: add the client's name under Client details to greet them by name.</p>
            )}
            {emailDlg?.result && (
              <p className={cn("flex items-center gap-1.5 text-sm font-medium",
                emailDlg.result.ok ? "text-brand-primary dark:text-brand-secondary" : "text-red-600")}>
                {emailDlg.result.ok ? <Check className="h-4 w-4" /> : <AlertCircle className="h-4 w-4" />}
                {emailDlg.result.text}
              </p>
            )}
          </div>
          <DialogFooter>
            <Button variant="outline" size="sm" onClick={() => setEmailDlg(null)} disabled={emailDlg?.sending}>
              {emailDlg?.result?.ok ? "Done" : "Cancel"}
            </Button>
            {!emailDlg?.result?.ok && (
              <Button size="sm" className="gap-1.5" onClick={sendEmail} disabled={emailDlg?.sending}>
                {emailDlg?.sending ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Send className="h-3.5 w-3.5" />}
                Send quote
              </Button>
            )}
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
