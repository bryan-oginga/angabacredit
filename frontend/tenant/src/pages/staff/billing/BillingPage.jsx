import { apiErrorMessage } from "@/utils/apiError";
import React, { useState, useEffect } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import {
  CheckCircle2,
  Eye,
  CreditCard,
  AlertCircle,
  Loader2,
  ArrowUpRight,
  X,
  Download,
  Smartphone,
  Copy,
  Check,
  ReceiptText,
  CalendarClock,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { billingMoney } from "@/lib/billingMoney";
import PaymentModal from "./PaymentModal";
import ChangePlanDialog from "./ChangePlanDialog";
import BillingService from "@/services/api/BillingService";

const fmtDate = (d) =>
  d ? new Date(d).toLocaleDateString("en-KE", { day: "numeric", month: "short", year: "numeric" }) : "—";

const STATUS_TEXT = {
  Paid: "text-emerald-700 dark:text-emerald-400",
  Pending: "text-amber-700 dark:text-amber-400",
  Overdue: "text-red-700 dark:text-red-400",
};

function StatusText({ status }) {
  return (
    <span className={cn("text-xs font-bold uppercase tracking-wider", STATUS_TEXT[status] ?? STATUS_TEXT.Pending)}>
      {status === "Pending" ? "Not paid" : status}
    </span>
  );
}

function CopyValue({ value }) {
  const [copied, setCopied] = useState(false);
  if (!value) return <span className="font-mono font-bold">—</span>;
  return (
    <button
      type="button"
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(String(value));
          setCopied(true);
          setTimeout(() => setCopied(false), 1500);
        } catch { /* ignore */ }
      }}
      className="group inline-flex items-center gap-2 font-mono text-base font-bold tracking-wide text-foreground"
      title="Copy"
    >
      {value}
      {copied
        ? <Check className="h-3.5 w-3.5 text-brand-primary" />
        : <Copy className="h-3.5 w-3.5 text-muted-foreground group-hover:text-brand-primary" />}
    </button>
  );
}

function Stat({ label, children, tone }) {
  return (
    <div className="space-y-1">
      <p className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">{label}</p>
      <div className={cn("text-sm font-semibold text-foreground", tone)}>{children}</div>
    </div>
  );
}

function InvoiceTable({ rows, sym, money, onView, onPay, onDownload }) {
  return (
    <div className="overflow-x-auto">
      <Table>
        <TableHeader>
          <TableRow className="bg-brand-primary hover:bg-brand-primary border-0">
            <TableHead className="text-white font-semibold pl-6">Invoice</TableHead>
            <TableHead className="text-white font-semibold">Description</TableHead>
            <TableHead className="text-white font-semibold">Issued</TableHead>
            <TableHead className="text-white font-semibold">Due</TableHead>
            <TableHead className="text-white font-semibold">Status</TableHead>
            <TableHead className="text-white font-semibold text-right">Amount</TableHead>
            <TableHead className="text-white font-semibold text-right pr-6">Actions</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {rows.map((inv) => (
            <TableRow key={inv.id} className="hover:bg-accent/60">
              <TableCell className="pl-6 font-mono text-sm font-semibold">{inv.invoice_number}</TableCell>
              <TableCell className="text-sm text-muted-foreground max-w-[260px] truncate">
                {inv.invoice_description || "Subscription"}
              </TableCell>
              <TableCell className="text-sm text-muted-foreground whitespace-nowrap">{fmtDate(inv.issue_date)}</TableCell>
              <TableCell className={cn("text-sm whitespace-nowrap", inv.status === "Overdue" ? "text-red-700 font-medium" : "text-muted-foreground")}>
                {fmtDate(inv.due_date)}
              </TableCell>
              <TableCell><StatusText status={inv.status} /></TableCell>
              <TableCell className="text-right font-semibold whitespace-nowrap">
                {money(inv.amount_due, inv.currency || sym)}
                {inv.is_part_paid && (
                  <p className="text-xs font-normal text-muted-foreground">
                    Paid {money(inv.amount_paid, inv.currency || sym)} · Balance {money(inv.balance_due, inv.currency || sym)}
                  </p>
                )}
                {!inv.is_paid && money.charged(inv.is_part_paid ? inv.balance_due : inv.amount_due, inv.currency || sym) && (
                  <p className="text-xs font-normal text-muted-foreground">
                    {money.charged(inv.is_part_paid ? inv.balance_due : inv.amount_due, inv.currency || sym)}
                  </p>
                )}
              </TableCell>
              <TableCell className="pr-6">
                <div className="flex items-center justify-end gap-1">
                  <Button variant="ghost" size="sm" className="h-8 w-8 p-0" onClick={() => onView(inv.id)} title="View">
                    <Eye className="h-4 w-4" />
                  </Button>
                  <Button variant="ghost" size="sm" className="h-8 w-8 p-0" onClick={() => onDownload(inv)} title="Download PDF">
                    <Download className="h-4 w-4" />
                  </Button>
                  {inv.status !== "Paid" && (
                    <Button
                      size="sm"
                      className="h-8 px-3 ml-1 bg-brand-primary hover:bg-brand-primary/90 text-white text-xs"
                      onClick={() => onPay(inv)}
                    >
                      Pay now
                    </Button>
                  )}
                </div>
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}

const fmtMonth = (period) =>
  new Date(`${period}-01T00:00:00`).toLocaleDateString("en-KE", { month: "long", year: "numeric" });
const kes = (v) => `KES ${Number(v).toLocaleString("en-KE", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

/** SMS sent on LendPoint's SMS account: this month so far, what it costs, and past months. */
function SmsUsageCard({ sms, onView }) {
  // On their own SMS account with nothing sent through ours: nothing to show.
  if (!sms || (!sms.on_platform && !sms.history.some((h) => h.sent > 0))) return null;
  const pct = sms.limit ? Math.min(100, Math.round((sms.used / sms.limit) * 100)) : 0;
  const current = sms.history.find((h) => h.period === sms.period);
  const showCost = sms.billed;

  return (
    <Card className="overflow-hidden">
      <div className="space-y-4 px-6 py-4">
        <div>
          <h3 className="font-semibold text-foreground">SMS usage</h3>
          <p className="text-sm text-muted-foreground">
            {sms.trial ? "SMS included in your free trial."
              : showCost ? `${kes(sms.rate)} per SMS, added to your LendPoint invoice. Long messages count as 2 or more.`
              : "SMS sent through LendPoint."}
          </p>
        </div>
        <div className="grid grid-cols-2 gap-4 sm:grid-cols-3">
          <Stat label={sms.trial ? "Sent this trial" : `Sent in ${fmtMonth(sms.period)}`}>
            {sms.used.toLocaleString()}{sms.limit > 0 && ` of ${sms.limit.toLocaleString()}`}
          </Stat>
          {showCost && <Stat label="Cost this month">{kes(current?.cost ?? 0)}</Stat>}
          {showCost && (
            <Stat label="To add to your next invoice">
              {kes(sms.unbilled_amount)} ({sms.unbilled_units.toLocaleString()} SMS)
            </Stat>
          )}
        </div>
        {sms.limit > 0 && (
          <div className="h-1.5 overflow-hidden rounded-full bg-muted">
            <div className={cn("h-full", pct >= 100 ? "bg-red-500" : pct >= 80 ? "bg-amber-500" : "bg-brand-primary")}
                 style={{ width: `${pct}%` }} />
          </div>
        )}
      </div>
      {showCost && sms.history.length > 0 && (
        <div className="overflow-x-auto">
          <Table>
            <TableHeader>
              <TableRow className="bg-brand-primary hover:bg-brand-primary border-0">
                <TableHead className="text-white font-semibold pl-6">Month</TableHead>
                <TableHead className="text-white font-semibold text-right">SMS sent</TableHead>
                <TableHead className="text-white font-semibold text-right">Cost</TableHead>
                <TableHead className="text-white font-semibold pr-6">Invoice</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {sms.history.map((h) => (
                <TableRow key={h.period} className="hover:bg-accent/60">
                  <TableCell className="pl-6 text-sm font-medium">{fmtMonth(h.period)}</TableCell>
                  <TableCell className="text-right text-sm tabular-nums">{h.sent.toLocaleString()}</TableCell>
                  <TableCell className="text-right text-sm font-semibold tabular-nums">{kes(h.cost)}</TableCell>
                  <TableCell className="pr-6 text-sm text-muted-foreground">
                    {h.invoices.map((i) => (
                      <button key={i.id} type="button" onClick={() => onView(i.id)} className="mr-2 underline">
                        {i.number} ({i.paid ? "paid" : "not paid"})
                      </button>
                    ))}
                    {h.unbilled_units > 0 && `${h.unbilled_units.toLocaleString()} SMS on your next invoice`}
                    {!h.invoices.length && !h.unbilled_units && (h.sent > 0 ? "No charge" : "—")}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}
    </Card>
  );
}

const BillingPage = () => {
  const navigate = useNavigate();
  const { id: payInvoiceId } = useParams(); // /billing/invoices/:id/pay
  const [invoices, setInvoices] = useState([]);
  const [subscription, setSubscription] = useState(null);
  const [payment, setPayment] = useState(null);
  // LendPoint bills in KES (Kenya, M-Pesa) or USD (elsewhere, Paystack); USD
  // amounts are shown in the workspace's own currency (lib/billingMoney).
  const sym = payment?.currency || subscription?.currency || "KES";
  const money = billingMoney(payment);
  const [loading, setLoading] = useState(true);
  const [paymentModal, setPaymentModal] = useState({ open: false, invoice: null });
  const [changePlanOpen, setChangePlanOpen] = useState(false);
  const [toast, setToast] = useState(null);

  const showToast = (type, message) => {
    setToast({ type, message });
    setTimeout(() => setToast(null), type === "error" ? 10000 : 4000);
  };

  const handleDownload = async (invoice) => {
    try {
      await BillingService.downloadInvoicePdf(invoice.id, invoice.invoice_number);
    } catch (err) {
      showToast("error", apiErrorMessage(err, "Could not download invoice PDF. Please try again."));
    }
  };

  const loadData = async () => {
    setLoading(true);
    try {
      const [subRes, invRes] = await Promise.allSettled([
        BillingService.getSubscription(),
        BillingService.getInvoices(),
      ]);
      if (subRes.status === "fulfilled") {
        const data = subRes.value.data?.data ?? null;
        setSubscription(data);
        setPayment(data?.payment ?? null);
      } else {
        setSubscription(null);
        setPayment(subRes.reason?.response?.data?.data?.payment ?? null);
      }
      if (invRes.status === "fulfilled") setInvoices(invRes.value.data?.data ?? []);
      if (subRes.status === "rejected" && invRes.status === "rejected") {
        showToast("error", "Failed to load billing information");
      }
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadData();
    // Set just before the reload that follows a plan change or payment.
    const message = sessionStorage.getItem("planChangeMessage");
    if (message) {
      sessionStorage.removeItem("planChangeMessage");
      showToast("success", message);
    }
  }, []);

  // Paid plan changes switch the plan's menus — reload to pick them up.
  const reloadWith = (message) => {
    sessionStorage.setItem("planChangeMessage", message);
    window.location.reload();
  };

  const handleCancelPlanChange = async () => {
    try {
      const res = await BillingService.cancelPlanChange();
      showToast("success", res.data?.message ?? "Scheduled change cancelled.");
      loadData();
    } catch (err) {
      showToast("error", err?.response?.data?.message ?? "Could not cancel the scheduled change.");
    }
  };

  // Paystack (lenders outside Kenya) redirects back with ?reference=...
  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const reference = params.get("reference");
    if (!reference) return;
    window.history.replaceState({}, "", window.location.pathname);
    BillingService.checkPaystackStatus(reference)
      .then((res) => {
        const data = res.data?.data;
        if (data?.is_successful) reloadWith("Payment received — your billing is up to date.");
        else if (data?.is_terminal) showToast("error", data.result_description || "Payment was not completed.");
      })
      .catch((err) => showToast("error", apiErrorMessage(err, "Could not confirm payment status. Please check the invoice.")));
  }, []);

  // Opened from /billing/invoices/:id/pay (the invoice PDF's QR code): open that invoice's payment.
  useEffect(() => {
    if (loading || !payInvoiceId) return;
    const inv = invoices.find((i) => String(i.id) === String(payInvoiceId));
    if (inv && inv.status !== "Paid") setPaymentModal({ open: true, invoice: inv });
    else if (inv) showToast("success", `${inv.invoice_number} is already paid.`);
    // Tidy the address bar without a route change (that would remount the page and close the dialog).
    window.history.replaceState(window.history.state, "", "/billing");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [loading, payInvoiceId]);

  const isMpesa = (payment?.method ?? "mpesa") === "mpesa";
  const unpaid = invoices.filter((i) => i.status !== "Paid");
  const nextDue = [...unpaid].sort((a, b) => (a.due_date || "").localeCompare(b.due_date || ""))[0];
  const isTrial = Boolean(subscription?.is_trial);

  const primaryAction = () => {
    if (isTrial || !subscription) setChangePlanOpen(true);
    else setPaymentModal({ open: true, invoice: nextDue ?? null });
  };
  const primaryLabel = isTrial || !subscription ? "Choose a plan & pay" : nextDue ? "Pay now" : "Pay ahead";

  return (
    <div className="min-h-screen bg-background p-6 md:p-10">
      {toast && (
        <div className="fixed top-6 right-6 z-[100] animate-in slide-in-from-top-2">
          <Alert className={cn(
            "flex items-center gap-3 shadow-xl border-l-4 min-w-[340px] bg-card",
            toast.type === "success" ? "border-l-brand-primary" : "border-l-red-500"
          )}>
            {toast.type === "success"
              ? <CheckCircle2 className="h-5 w-5 text-brand-primary" />
              : <AlertCircle className="h-5 w-5 text-red-600" />}
            <AlertDescription className="flex-1 font-medium">{toast.message}</AlertDescription>
            <Button variant="ghost" size="sm" onClick={() => setToast(null)} className="h-6 w-6 p-0">
              <X className="h-4 w-4" />
            </Button>
          </Alert>
        </div>
      )}

      <div className="max-w-7xl mx-auto space-y-6">
        {/* Header */}
        <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between border-b border-border pb-6">
          <div>
            <h1 className="text-2xl font-bold text-foreground">Billing & Subscription</h1>
            <p className="text-sm text-muted-foreground mt-1">Your plan, how you pay, and every invoice.</p>
          </div>
          {!loading && (
            <div className="flex gap-2">
              <Button
                variant="outline"
                onClick={() => setChangePlanOpen(true)}
                disabled={!subscription}
                className="h-10 border-brand-primary text-brand-primary hover:bg-brand-primary/5"
              >
                <ArrowUpRight className="h-4 w-4 mr-1.5" />
                Change plan
              </Button>
              <Button onClick={primaryAction} className="h-10 bg-brand-primary hover:bg-brand-primary/90 text-white font-semibold">
                {isMpesa ? <Smartphone className="h-4 w-4 mr-1.5" /> : <CreditCard className="h-4 w-4 mr-1.5" />}
                {primaryLabel}
              </Button>
            </div>
          )}
        </div>

        {loading ? (
          <div className="flex items-center justify-center py-24">
            <Loader2 className="h-7 w-7 animate-spin text-brand-primary" />
          </div>
        ) : (
          <>
            {/* What needs attention */}
            {isTrial ? (
              <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between rounded-xl border border-border border-l-4 border-l-brand-secondary bg-card px-5 py-4">
                <div className="flex items-start gap-3">
                  <CalendarClock className="h-5 w-5 mt-0.5 text-brand-primary dark:text-brand-secondary shrink-0" />
                  <div>
                    <p className="font-semibold text-foreground">Your free trial ends {fmtDate(subscription?.end_date)}</p>
                    <p className="text-sm text-muted-foreground">Choose a plan and pay to keep your workspace running without a break.</p>
                  </div>
                </div>
                <Button onClick={() => setChangePlanOpen(true)} className="bg-brand-primary hover:bg-brand-primary/90 text-white shrink-0">
                  Choose a plan
                </Button>
              </div>
            ) : nextDue && (
              <div className={cn(
                "flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between rounded-xl border border-border border-l-4 bg-card px-5 py-4",
                nextDue.status === "Overdue" ? "border-l-red-500" : "border-l-amber-500"
              )}>
                <div className="flex items-start gap-3">
                  <ReceiptText className={cn("h-5 w-5 mt-0.5 shrink-0", nextDue.status === "Overdue" ? "text-red-600" : "text-amber-600")} />
                  <div>
                    <p className="font-semibold text-foreground">
                      {nextDue.status === "Overdue" ? "Overdue: " : ""}
                      {money(nextDue.is_part_paid ? nextDue.balance_due : nextDue.amount_due, nextDue.currency || sym)}
                      {nextDue.is_part_paid ? " balance" : ""} due {fmtDate(nextDue.due_date)}
                    </p>
                    {nextDue.is_part_paid && (
                      <p className="text-sm text-muted-foreground">
                        Paid {money(nextDue.amount_paid, nextDue.currency || sym)} of {money(nextDue.amount_due, nextDue.currency || sym)} so far.
                      </p>
                    )}
                    <p className="text-sm text-muted-foreground">
                      {nextDue.invoice_number} · {nextDue.invoice_description || "Subscription"}
                      {money.charged(nextDue.is_part_paid ? nextDue.balance_due : nextDue.amount_due, nextDue.currency || sym)
                        && ` · ${money.charged(nextDue.is_part_paid ? nextDue.balance_due : nextDue.amount_due, nextDue.currency || sym)}`}
                    </p>
                  </div>
                </div>
                <Button
                  onClick={() => setPaymentModal({ open: true, invoice: nextDue })}
                  className="bg-brand-primary hover:bg-brand-primary/90 text-white shrink-0"
                >
                  Pay now
                </Button>
              </div>
            )}

            <div className="grid lg:grid-cols-3 gap-6">
              {/* Subscription */}
              <Card className="lg:col-span-2">
                <CardContent className="p-5 space-y-4">
                  {subscription ? (
                    <>
                      <div className="flex flex-wrap items-start justify-between gap-4">
                        <div>
                          <p className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">Current plan</p>
                          <h2 className="text-2xl font-bold text-foreground mt-1">
                            {subscription.plan_name}
                            {isTrial && <span className="ml-2 text-sm font-semibold text-amber-700">Free trial</span>}
                          </h2>
                          {subscription.plan_description && (
                            <p className="text-sm text-muted-foreground mt-1 max-w-md line-clamp-2">{subscription.plan_description}</p>
                          )}
                        </div>
                        <div className="text-right">
                          {isTrial ? (
                            <p className="text-3xl font-bold text-brand-primary dark:text-brand-secondary">Free</p>
                          ) : (
                            <p className="text-3xl font-bold text-brand-primary dark:text-brand-secondary">
                              {money(subscription.plan_monthly_price, sym)}
                              <span className="text-sm font-medium text-muted-foreground"> /month</span>
                            </p>
                          )}
                          {!isTrial && money.charged(subscription.plan_monthly_price, sym) && (
                            <p className="text-xs text-muted-foreground">{money.charged(subscription.plan_monthly_price, sym)} /month</p>
                          )}
                          {subscription.discount_active && (
                            <p className="text-xs text-muted-foreground">
                              <span className="line-through">{money(subscription.full_monthly_price, sym)}</span>
                              <span className="ml-1.5 font-medium text-emerald-700">
                                Discount{subscription.discount_ends_on ? ` until ${fmtDate(subscription.discount_ends_on)}` : ""}
                              </span>
                            </p>
                          )}
                        </div>
                      </div>

                      <div className="grid grid-cols-2 sm:grid-cols-4 gap-4 border-t border-border pt-4">
                        <Stat label="Status" tone={subscription.subscription_status === "active" ? "text-emerald-700 dark:text-emerald-400" : "text-red-700"}>
                          {subscription.subscription_status?.charAt(0).toUpperCase() + subscription.subscription_status?.slice(1)}
                        </Stat>
                        <Stat label={isTrial ? "Trial ends" : "Paid until"} tone={isTrial ? "text-amber-700" : undefined}>
                          {fmtDate(isTrial ? subscription.end_date : subscription.next_billing_date)}
                        </Stat>
                        <Stat label="Next billing">{fmtDate(subscription.next_billing_date)}</Stat>
                        <Stat label="Unpaid invoices" tone={unpaid.length ? "text-amber-700" : undefined}>
                          {unpaid.length}
                        </Stat>
                      </div>

                      {subscription.pending_plan_name && (
                        <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-sm dark:bg-amber-950/30 dark:border-amber-900">
                          <span className="text-amber-900 dark:text-amber-200">
                            Moving to <span className="font-semibold">{subscription.pending_plan_name}</span> on {fmtDate(subscription.pending_plan_date)}
                          </span>
                          <Button size="sm" variant="ghost" onClick={handleCancelPlanChange} className="h-7 text-xs text-amber-900 hover:bg-amber-100">
                            Keep {subscription.plan_name}
                          </Button>
                        </div>
                      )}
                    </>
                  ) : (
                    <p className="text-sm text-muted-foreground">No active subscription found.</p>
                  )}
                </CardContent>
              </Card>

              {/* How you pay */}
              <Card>
                <CardContent className="p-5 space-y-3">
                  <div className="flex items-start gap-3">
                    {isMpesa
                      ? <Smartphone className="h-6 w-6 text-brand-primary dark:text-brand-secondary" />
                      : <CreditCard className="h-6 w-6 text-brand-primary dark:text-brand-secondary" />}
                    <div>
                      <p className="font-semibold text-foreground">{isMpesa ? "M-Pesa" : "Card (Paystack)"}</p>
                      <p className="text-xs text-muted-foreground">
                        {isMpesa ? "Prompt or paybill — matched to your invoice automatically" : "Visa and Mastercard, secure checkout"}
                      </p>
                    </div>
                  </div>

                  <div className="rounded-xl border border-border divide-y divide-border">
                    {isMpesa && (
                      <div className="flex items-center justify-between px-4 py-2">
                        <span className="text-sm text-muted-foreground">Paybill no.</span>
                        <CopyValue value={payment?.paybill} />
                      </div>
                    )}
                    <div className="flex items-center justify-between px-4 py-2">
                      <span className="text-sm text-muted-foreground">Account no.</span>
                      <CopyValue value={payment?.account_number ?? subscription?.account_number} />
                    </div>
                  </div>

                  <Button onClick={primaryAction} className="w-full h-10 bg-brand-primary hover:bg-brand-primary/90 text-white font-semibold">
                    {primaryLabel}
                  </Button>
                </CardContent>
              </Card>
            </div>

            <SmsUsageCard sms={subscription?.sms} onView={(id) => navigate(`/billing/invoices/${id}`)} />

            {/* Invoices */}
            <Card className="overflow-hidden">
              <div className="flex items-center justify-between px-6 py-4">
                <h3 className="font-semibold text-foreground">Invoices</h3>
                <span className="text-xs text-muted-foreground">{invoices.length} total</span>
              </div>
              {invoices.length === 0 ? (
                <div className="flex flex-col items-center py-16 text-muted-foreground gap-3 border-t border-border">
                  <ReceiptText className="h-9 w-9 text-brand-primary/60" />
                  <p className="text-sm font-medium">No invoices yet</p>
                  <p className="text-xs">Invoices appear here when you choose a plan or renew.</p>
                </div>
              ) : (
                <InvoiceTable
                  rows={invoices}
                  sym={sym}
                  money={money}
                  onView={(id) => navigate(`/billing/invoices/${id}`)}
                  onPay={(invoice) => setPaymentModal({ open: true, invoice })}
                  onDownload={handleDownload}
                />
              )}
            </Card>
          </>
        )}
      </div>

      <ChangePlanDialog
        open={changePlanOpen}
        onClose={() => setChangePlanOpen(false)}
        onChanged={reloadWith}
        payment={payment}
      />

      <PaymentModal
        open={paymentModal.open}
        onClose={() => setPaymentModal({ open: false, invoice: null })}
        invoice={paymentModal.invoice}
        monthlyPrice={subscription?.renewal_monthly_price ?? subscription?.plan_monthly_price}
        payment={payment}
        onSuccess={() => setPaymentModal({ open: false, invoice: null })}
        onPaid={() => reloadWith("Payment received — your billing is up to date.")}
      />
    </div>
  );
};

export default BillingPage;
