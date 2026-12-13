import React, { useState, useEffect } from "react";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
} from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { CreditCard, Loader2, AlertCircle, ArrowRight, ArrowLeft } from "lucide-react";
import { cn } from "@/lib/utils";
import BillingService from "@/services/api/BillingService";
import MpesaPayPanel from "@/components/billing/MpesaPayPanel";
import { billingMoney } from "@/lib/billingMoney";
import { useAuth } from "@/hooks/auth/useAuth";

const MONTH_OPTIONS = [1, 3, 6, 12];

// Pay an existing unpaid invoice, or (no invoice) pay ahead on the current plan.
// payment = subscription.payment from /billing/subscription/: Kenyan lenders
// pay by M-Pesa (prompt or paybill); others by Paystack.
const PaymentModal = ({ open, onClose, invoice, monthlyPrice, payment, onSuccess, onPaid }) => {
  const { user } = useAuth();
  // The invoice's currency: KES (M-Pesa) or USD (Paystack).
  const sym = invoice?.currency || payment?.currency || "KES";
  const money = billingMoney(payment);   // USD shown in the workspace's currency
  const isMpesa = (payment?.method ?? "mpesa") === "mpesa";
  const [email, setEmail] = useState(user?.email || "");
  const [months, setMonths] = useState(invoice?.billing_period_months || 1);
  const [step, setStep] = useState("months"); // months | pay
  const [payInvoice, setPayInvoice] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  // A plan-upgrade invoice (billing_period_months 0) is a one-off prorated
  // charge — paid as it is, with no months to choose.
  const isUpgradeInvoice = invoice?.billing_period_months === 0;
  // An itemised invoice (plan + onboarding…) or one already part-paid is paid as
  // issued — no months to choose (the backend won't re-price it either).
  const isFixedInvoice = isUpgradeInvoice || Number(invoice?.amount_paid || 0) > 0
    || (invoice?.line_items || []).length > 0;

  useEffect(() => {
    if (!open) return;
    setMonths(invoice?.billing_period_months || 1);
    setError(null);
    setLoading(false);
    if (isMpesa && isFixedInvoice) {
      setPayInvoice(invoice);
      setStep("pay");
    } else {
      setPayInvoice(null);
      setStep("months");
    }
  }, [open, invoice, isMpesa, isFixedInvoice]);

  // An invoice carries its own plan's price (a trial's invoice for the plan it
  // chose); paying ahead with no invoice uses the current plan's renewal price.
  const price = invoice && !isUpgradeInvoice
    ? Number(invoice.amount_due) / (invoice.billing_period_months || 1)
    : Number(monthlyPrice ?? invoice?.amount_due ?? 0);
  const amount = isUpgradeInvoice || (invoice && months === (invoice.billing_period_months || 1))
    ? Number(invoice.amount_due)
    : price * months;

  const continueMpesa = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await BillingService.checkout({ kind: "renew", months, invoiceId: invoice?.id });
      setPayInvoice(res.data?.data?.invoice);
      setStep("pay");
    } catch (err) {
      setError(err?.response?.data?.message ?? "Couldn't prepare the invoice. Please try again.");
    } finally {
      setLoading(false);
    }
  };

  const continuePaystack = async () => {
    if (!email.trim().includes("@")) {
      setError("Please enter a valid email address.");
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const callbackUrl = `${window.location.origin}/billing`;
      const res = isUpgradeInvoice
        ? await BillingService.initiatePaystack(invoice.id, email.trim(), callbackUrl)
        : await BillingService.renewPaystack(months, email.trim(), callbackUrl, invoice?.id);
      const authorizationUrl = res.data?.data?.authorization_url;
      if (!authorizationUrl) throw new Error();
      onSuccess?.();
      window.location.href = authorizationUrl;
    } catch (err) {
      setError(err?.response?.data?.message ?? "Failed to start checkout. Please try again.");
      setLoading(false);
    }
  };

  const title = invoice ? `Pay ${invoice.invoice_number}` : "Pay ahead";
  const description = step === "pay"
    ? "Pay with an M-Pesa prompt or through the paybill."
    : invoice ? "Choose how many months this payment covers." : "Pay for one or more months on your current plan.";

  return (
    <Dialog open={open} onOpenChange={() => !loading && onClose()}>
      <DialogContent className="max-w-md">
        <DialogHeader>
          <DialogTitle className="text-xl font-bold text-foreground">{title}</DialogTitle>
          <DialogDescription className="text-sm text-muted-foreground">{description}</DialogDescription>
        </DialogHeader>

        {error && (
          <Alert className="border-red-200 bg-red-50">
            <AlertCircle className="h-4 w-4 text-red-600" />
            <AlertDescription className="text-red-800 text-sm font-medium">{error}</AlertDescription>
          </Alert>
        )}

        {step === "pay" && payInvoice ? (
          <div className="space-y-4">
            <MpesaPayPanel
              invoice={payInvoice}
              paybill={payment?.paybill}
              accountNumber={payment?.account_number}
              stkEnabled={payment?.stk_enabled}
              defaultPhone={payment?.phone_number}
              sym={sym}
              onPaid={() => onPaid?.()}
            />
            {!isUpgradeInvoice && (
              <button
                type="button"
                onClick={() => setStep("months")}
                className="flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground"
              >
                <ArrowLeft className="h-3.5 w-3.5" /> Change months
              </button>
            )}
          </div>
        ) : (
          <div className="space-y-5">
            <div className="flex items-end justify-between border-b border-border pb-4">
              <div>
                <p className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">Total</p>
                <p className="text-3xl font-bold text-brand-primary dark:text-brand-secondary">
                  {money(amount, sym)}
                </p>
                {money.charged(amount, sym) && (
                  <p className="text-xs text-muted-foreground">{money.charged(amount, sym)} on Paystack</p>
                )}
              </div>
              {!isUpgradeInvoice && (
                <p className="text-sm text-muted-foreground">
                  {months} month{months > 1 ? "s" : ""} × {money(price, sym)}
                </p>
              )}
            </div>

            {!isUpgradeInvoice && (
              <div className="space-y-2">
                <Label className="text-sm font-semibold text-foreground">How many months?</Label>
                <div className="grid grid-cols-4 gap-2">
                  {MONTH_OPTIONS.map((m) => (
                    <button
                      key={m}
                      type="button"
                      onClick={() => setMonths(m)}
                      className={cn(
                        "h-11 rounded-lg text-sm font-bold border transition-all",
                        months === m
                          ? "bg-brand-primary text-white border-brand-primary"
                          : "bg-card text-muted-foreground border-border hover:border-brand-primary/40"
                      )}
                    >
                      {m} mo
                    </button>
                  ))}
                </div>
              </div>
            )}

            {!isMpesa && (
              <div className="space-y-2">
                <Label htmlFor="paystack-email" className="text-sm font-semibold text-foreground">
                  Email for the receipt
                </Label>
                <Input
                  id="paystack-email"
                  type="email"
                  placeholder="you@example.com"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  className="h-11"
                />
                <p className="flex items-center gap-1.5 text-xs text-muted-foreground">
                  <CreditCard className="h-3.5 w-3.5" /> You'll pay by card on Paystack's secure checkout.
                </p>
              </div>
            )}

            <div className="flex gap-3">
              <Button variant="outline" onClick={onClose} className="flex-1 h-11" disabled={loading}>
                Cancel
              </Button>
              <Button
                onClick={isMpesa ? continueMpesa : continuePaystack}
                disabled={loading || amount <= 0}
                className="flex-1 h-11 bg-brand-primary hover:bg-brand-primary/90 text-white font-semibold"
              >
                {loading ? <Loader2 className="h-4 w-4 mr-2 animate-spin" /> : null}
                {isMpesa ? "Continue to pay" : "Continue to checkout"}
                {!loading && <ArrowRight className="h-4 w-4 ml-2" />}
              </Button>
            </div>
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
};

export default PaymentModal;
