import React, { useState, useEffect } from "react";
import { useParams, useNavigate } from "react-router-dom";
import { Button } from "@/components/ui/button";
import { ArrowLeft, Loader2, ReceiptText, Download } from "lucide-react";
import { cn } from "@/lib/utils";
import BillingService from "@/services/api/BillingService";

const fmtDate = (d) =>
  d
    ? new Date(d).toLocaleDateString("en-GB", { day: "2-digit", month: "short", year: "numeric" })
    : "—";

const money = (v) =>
  Number(v || 0).toLocaleString("en-KE", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

const STATUS = {
  Paid: { label: "Paid", className: "text-brand-primary dark:text-brand-secondary" },
  Pending: { label: "Not paid", className: "text-amber-700 dark:text-amber-400" },
  Overdue: { label: "Overdue", className: "text-red-700 dark:text-red-400" },
};

/* Lime-then-green rule, as on the PDF letterhead. */
const BrandRule = ({ className }) => (
  <div className={cn("flex h-[3px]", className)}>
    <div className="w-28 bg-brand-secondary" />
    <div className="flex-1 bg-brand-primary" />
  </div>
);

const Label = ({ children, className }) => (
  <p className={cn("text-[11px] font-bold uppercase tracking-[0.12em] text-muted-foreground mb-2", className)}>
    {children}
  </p>
);

const Section = ({ children }) => (
  <p className="mt-10 mb-3 flex items-center gap-2 text-xs font-bold uppercase tracking-[0.14em] text-brand-primary dark:text-brand-secondary">
    <span className="h-2 w-2 bg-brand-secondary" />
    {children}
  </p>
);

const KV = ({ rows }) => (
  <dl className="text-sm">
    {rows.filter(Boolean).map(([k, v]) => (
      <div key={k} className="flex justify-between gap-4 border-b border-border py-1.5 last:border-b-0">
        <dt className="text-muted-foreground">{k}</dt>
        <dd className="text-right font-semibold text-foreground">{v}</dd>
      </div>
    ))}
  </dl>
);

const PayCard = ({ title, tag, rows, note }) => (
  <div className="flex flex-col border border-border bg-brand-secondary/5">
    <div className="flex items-center justify-between bg-brand-primary px-4 py-2.5 text-sm font-bold text-white">
      <span>{title}</span>
      {tag && <span className="text-[10px] font-bold uppercase tracking-wider text-brand-secondary">{tag}</span>}
    </div>
    <dl className="text-sm">
      {rows.filter(Boolean).map(([k, v, big]) => (
        <div key={k} className="flex justify-between gap-4 border-b border-border px-4 py-2">
          <dt className="text-muted-foreground">{k}</dt>
          <dd className={cn("text-right font-bold text-brand-primary dark:text-brand-secondary", big && "text-base tracking-wide")}>
            {v}
          </dd>
        </div>
      ))}
    </dl>
    {note && <p className="px-4 py-2.5 text-xs text-muted-foreground">{note}</p>}
  </div>
);

const InvoiceDetailPage = () => {
  const { id } = useParams();
  const navigate = useNavigate();
  const [invoice, setInvoice] = useState(null);
  const sym = invoice?.currency || "KES";   // KES or USD, as invoiced
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [downloading, setDownloading] = useState(false);
  const [downloadError, setDownloadError] = useState(null);

  useEffect(() => {
    const load = async () => {
      setLoading(true);
      setError(null);
      try {
        const res = await BillingService.getInvoice(id);
        setInvoice(res.data?.data ?? null);
      } catch {
        setError("Failed to load invoice. Please try again.");
      } finally {
        setLoading(false);
      }
    };
    load();
  }, [id]);

  const handleDownload = async () => {
    setDownloading(true);
    setDownloadError(null);
    try {
      await BillingService.downloadInvoicePdf(invoice.id, invoice.invoice_number);
    } catch {
      setDownloadError("Could not download invoice PDF. Please try again.");
    } finally {
      setDownloading(false);
    }
  };

  if (loading) {
    return (
      <div className="flex h-[70vh] flex-col items-center justify-center">
        <Loader2 className="mb-4 h-10 w-10 animate-spin text-brand-primary" />
        <span className="text-sm font-medium text-muted-foreground">Loading invoice…</span>
      </div>
    );
  }

  if (error || !invoice) {
    return (
      <div className="flex h-[70vh] flex-col items-center justify-center gap-4">
        <ReceiptText className="h-16 w-16 text-muted-foreground/50" />
        <p className="font-medium text-muted-foreground">{error ?? "Invoice not found"}</p>
        <Button variant="outline" onClick={() => navigate("/billing")}>
          <ArrowLeft className="mr-2 h-4 w-4" />
          Back to Billing
        </Button>
      </div>
    );
  }

  const paid = invoice.is_paid;
  const status = STATUS[invoice.status] ?? STATUS.Pending;
  const issuer = invoice.issuer ?? {};
  const plan = invoice.plan_name || "Subscription";
  const months = invoice.billing_period_months || 1;
  const period =
    invoice.period_start && invoice.period_end
      ? `${fmtDate(invoice.period_start)} – ${fmtDate(invoice.period_end)}`
      : "—";
  const amount = `${sym} ${money(invoice.amount_due)}`;
  const partPaid = Boolean(invoice.is_part_paid);
  const description = invoice.invoice_description || `${plan} subscription`;
  // Breakdown (plan, fees, discount) when the invoice carries one.
  const items = invoice.line_items || [];
  const subtotal = items.filter((li) => Number(li.amount) > 0).reduce((s, li) => s + Number(li.amount), 0);
  const discounts = items.filter((li) => Number(li.amount) < 0);

  return (
    <div className="min-h-screen bg-background p-4 md:p-8">
      <div className="mx-auto max-w-4xl space-y-4">
        {/* Toolbar */}
        <div className="flex items-center justify-between">
          <Button variant="ghost" onClick={() => navigate("/billing")} className="gap-2 px-2">
            <ArrowLeft className="h-4 w-4" />
            Back to Billing
          </Button>
          <div className="flex gap-2">
            <Button variant="outline" onClick={handleDownload} disabled={downloading} className="gap-2">
              {downloading ? <Loader2 className="h-4 w-4 animate-spin" /> : <Download className="h-4 w-4" />}
              Download PDF
            </Button>
            {!paid && (
              <Button
                onClick={() => navigate(`/billing/invoices/${invoice.id}/pay`)}
                className="bg-brand-primary font-semibold text-white hover:bg-brand-primary/90"
              >
                Pay now
              </Button>
            )}
          </div>
        </div>
        {downloadError && <p className="text-sm text-red-600">{downloadError}</p>}

        {/* Document */}
        <article className="border border-border bg-card px-6 py-8 shadow-sm md:px-12 md:py-10">
          {/* Letterhead */}
          <header className="flex flex-col gap-6 sm:flex-row sm:items-start sm:justify-between">
            <div>
              <p className="text-2xl font-bold tracking-tight text-brand-primary dark:text-brand-secondary">
                {issuer.name || "LendPoint"}
              </p>
              <p className="mt-1.5 text-xs leading-relaxed text-muted-foreground">
                {issuer.company && <>A product of {issuer.company}<br /></>}
                {[issuer.site, issuer.email, issuer.phone].filter(Boolean).join("  ·  ")}
              </p>
            </div>
            <div className="sm:text-right">
              <h1 className="text-3xl font-bold uppercase leading-none tracking-[0.08em] text-brand-primary dark:text-brand-secondary">
                {paid ? "Receipt" : "Invoice"}
              </h1>
              <p className="mt-2 font-mono text-sm font-bold tracking-wide text-foreground">
                {invoice.invoice_number}
              </p>
              <p className={cn("mt-2 text-sm font-bold uppercase tracking-[0.14em]", status.className)}>
                {status.label}
              </p>
            </div>
          </header>

          <BrandRule className="mb-8 mt-6" />

          {/* Parties + details */}
          <div className="grid gap-8 md:grid-cols-[1.1fr_1fr] md:gap-12">
            <div className="text-sm">
              <Label>{paid ? "Received from" : "Billed to"}</Label>
              <p className="text-base font-bold text-brand-primary dark:text-brand-secondary">
                {invoice.organization_name ?? "Your organisation"}
              </p>
              {invoice.contact_name && <p className="text-foreground">{invoice.contact_name}</p>}
              {invoice.billing_address && <p className="text-muted-foreground">{invoice.billing_address}</p>}
              {invoice.organization_email && <p className="text-muted-foreground">{invoice.organization_email}</p>}
              {invoice.phone_number && <p className="text-muted-foreground">{invoice.phone_number}</p>}
              {invoice.account_number && (
                <p className="mt-2">
                  <span className="text-muted-foreground">Account no.</span>{" "}
                  <span className="font-bold text-foreground">{invoice.account_number}</span>
                </p>
              )}
            </div>
            <div>
              <Label>Details</Label>
              <KV
                rows={[
                  ["Issue date", fmtDate(invoice.issue_date)],
                  ["Due date", fmtDate(invoice.due_date)],
                  ["Plan", plan],
                  ["Billing period", period],
                  paid && ["Paid on", fmtDate(invoice.payment_date)],
                ]}
              />
            </div>
          </div>

          {/* Line items */}
          <div className="mt-10 overflow-x-auto">
            <table className="w-full min-w-[520px] text-sm">
              <thead>
                <tr className="bg-brand-primary text-left text-xs font-bold text-white">
                  <th className="w-1/2 px-4 py-3">Description</th>
                  <th className="px-4 py-3">Period</th>
                  <th className="px-4 py-3 text-right">Amount ({sym})</th>
                </tr>
              </thead>
              <tbody>
                {items.length > 0 ? items.map((li, i) => (
                  <tr key={i} className="border-b border-border align-top">
                    <td className="px-4 py-3">
                      <p className={`font-semibold ${Number(li.amount) < 0 ? "text-emerald-700 dark:text-emerald-400" : "text-foreground"}`}>{li.description}</p>
                      {li.detail && <p className="mt-0.5 text-xs text-muted-foreground">{li.detail}</p>}
                    </td>
                    <td className="px-4 py-3 text-foreground">{i === 0 ? period : ""}</td>
                    <td className={`whitespace-nowrap px-4 py-3 text-right font-semibold tabular-nums ${Number(li.amount) < 0 ? "text-emerald-700 dark:text-emerald-400" : "text-foreground"}`}>
                      {Number(li.amount) < 0 ? `− ${money(-Number(li.amount))}` : money(li.amount)}
                    </td>
                  </tr>
                )) : (
                <tr className="border-b border-border align-top">
                  <td className="px-4 py-3">
                    <p className="font-semibold text-foreground">{description}</p>
                    <p className="mt-0.5 text-xs text-muted-foreground">
                      {plan} plan · {months} month{months === 1 ? "" : "s"}
                    </p>
                  </td>
                  <td className="px-4 py-3 text-foreground">{period}</td>
                  <td className="whitespace-nowrap px-4 py-3 text-right font-semibold tabular-nums text-foreground">
                    {money(invoice.amount_due)}
                  </td>
                </tr>
                )}
              </tbody>
            </table>
          </div>

          {/* Totals */}
          <div className="ml-auto mt-4 w-full max-w-xs text-sm tabular-nums">
            <div className="flex justify-between px-4 py-2">
              <span>Subtotal</span>
              <span className="font-semibold">{items.length ? `${sym} ${money(subtotal)}` : amount}</span>
            </div>
            {discounts.map((li, i) => (
              <div key={i} className="flex justify-between px-4 py-2 text-emerald-700 dark:text-emerald-400">
                <span>{li.description}</span>
                <span className="font-semibold">− {sym} {money(-Number(li.amount))}</span>
              </div>
            ))}
            {(paid || partPaid) && (
              <div className="flex justify-between px-4 py-2">
                <span>{paid ? "Paid" : "Paid so far"}</span>
                <span className="font-semibold">{paid ? amount : `− ${sym} ${money(invoice.amount_paid)}`}</span>
              </div>
            )}
            <div className="flex justify-between border-t-[3px] border-brand-secondary bg-brand-secondary/10 px-4 py-3 text-lg font-bold text-brand-primary dark:text-brand-secondary">
              <span>{paid || partPaid ? "Balance due" : "Amount due"}</span>
              <span>{paid ? `${sym} ${money(0)}` : partPaid ? `${sym} ${money(invoice.balance_due)}` : amount}</span>
            </div>
          </div>

          {/* Payment */}
          {paid ? (
            <>
              <Section>Payment received</Section>
              <div className="grid gap-4 md:grid-cols-2">
                <PayCard
                  title="Payment details"
                  tag="Paid"
                  rows={[
                    ["Amount", amount],
                    ["Method", invoice.payment_method || "—"],
                    invoice.payment_reference && ["Reference", <span className="font-mono">{invoice.payment_reference}</span>],
                    ["Paid on", fmtDate(invoice.payment_date)],
                  ]}
                />
                <PayCard
                  title="Your subscription"
                  rows={[["Plan", plan], ["Covers", period]]}
                  note="Your workspace stays active for the period above."
                />
              </div>
            </>
          ) : (
            <>
              <Section>How to pay</Section>
              <div className="grid gap-4 md:grid-cols-2">
                {invoice.paybill && (
                  <PayCard
                    title="Pay with M-Pesa"
                    tag="Paybill"
                    rows={[
                      ["Paybill no.", invoice.paybill, true],
                      ["Account no.", invoice.account_number || "—", true],
                      ["Amount", amount],
                    ]}
                    note="M-Pesa → Lipa na M-Pesa → Paybill. Use your account number exactly as shown."
                  />
                )}
                <PayCard
                  title="Pay online"
                  tag={invoice.paybill ? "Card · M-Pesa" : "Card"}
                  rows={[
                    ["Accepted", invoice.paybill ? "Visa · Mastercard · M-Pesa" : "Visa · Mastercard"],
                    ["Amount", amount],
                  ]}
                  note={
                    <>
                      <button
                        type="button"
                        onClick={() => navigate(`/billing/invoices/${invoice.id}/pay`)}
                        className="font-semibold text-brand-primary underline-offset-2 hover:underline dark:text-brand-secondary"
                      >
                        Pay this invoice
                      </button>{" "}
                      — secure checkout by Paystack.
                    </>
                  }
                />
              </div>
            </>
          )}

          {/* Footer */}
          <footer className="mt-12">
            <BrandRule className="h-px" />
            <div className="flex flex-col justify-between gap-2 pt-3 text-xs text-muted-foreground sm:flex-row">
              <p>
                <span className="font-bold text-brand-primary dark:text-brand-secondary">
                  {issuer.name || "LendPoint"}{issuer.company ? ` by ${issuer.company}` : ""}
                </span>
                <br />
                {paid ? "Thank you for your payment." : `Thank you for choosing ${issuer.name || "LendPoint"}.`}
              </p>
              <p className="sm:text-right">
                Questions?{" "}
                <a href={`mailto:${issuer.email}`} className="font-medium text-brand-primary hover:underline dark:text-brand-secondary">
                  {issuer.email}
                </a>
              </p>
            </div>
          </footer>
        </article>
      </div>
    </div>
  );
};

export default InvoiceDetailPage;
