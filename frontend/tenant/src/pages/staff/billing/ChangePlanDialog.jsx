import React, { useState, useEffect, useCallback } from "react";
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
import { Badge } from "@/components/ui/badge";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Loader2, AlertCircle, ArrowRight, CheckCircle2, Info } from "lucide-react";
import { cn } from "@/lib/utils";
import BillingService from "@/services/api/BillingService";
import MpesaPayPanel from "@/components/billing/MpesaPayPanel";
import { useAuth } from "@/hooks/auth/useAuth";
import { billingMoney } from "@/lib/billingMoney";

const MONTH_OPTIONS = [1, 3, 6, 12];

const ACTION_LABEL = {
  trial: "Pay & choose plan",
  upgrade: "Pay & upgrade",
  downgrade: "Schedule change",
  renew: "Pay & switch",
  cancel_downgrade: "Stay on this plan",
};

// Change plan from the Billing page. The backend (billing.plan_change) decides
// how each change works and returns a quote per plan: in a trial, pay for the
// chosen plan (starting when the trial ends); prorated difference for an
// upgrade; downgrade at the end of the paid period; or a fresh period when the
// subscription has run out.
// payment = subscription.payment: Kenyan lenders pay a paid change by M-Pesa
// (the backend returns the invoice), others go to Paystack.
const ChangePlanDialog = ({ open, onClose, onChanged, payment }) => {
  const { user } = useAuth();
  const sym = payment?.currency || "KES";   // what LendPoint bills this lender in
  const money = billingMoney(payment);      // USD shown in the workspace's currency
  const [options, setOptions] = useState(null);
  const [selectedId, setSelectedId] = useState(null);
  const [months, setMonths] = useState(1);
  const [email, setEmail] = useState(user?.email || "");
  const [loading, setLoading] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState(null);
  const [payInvoice, setPayInvoice] = useState(null);
  const isMpesa = (payment?.method ?? "mpesa") === "mpesa";

  const load = useCallback(async (m) => {
    setLoading(true);
    setError(null);
    try {
      const res = await BillingService.getPlanChangeOptions(m);
      setOptions(res.data?.data ?? null);
    } catch (err) {
      setError(err?.response?.data?.message ?? "Could not load plans. Please try again.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (open) {
      setPayInvoice(null);
      setSubmitting(false);
      setSelectedId(null);
      setMonths(1);
      load(1);
    }
  }, [open, load]);

  const plans = options?.plans ?? [];
  const selected = plans.find((p) => p.id === selectedId);
  const quote = selected?.quote;
  const needsEmail = quote?.requires_payment && !isMpesa;
  const canSubmit = quote && !submitting && (!needsEmail || email.trim().includes("@"));

  const changeMonths = (m) => {
    setMonths(m);
    load(m);
  };

  const handleSubmit = async () => {
    setSubmitting(true);
    setError(null);
    try {
      const res = await BillingService.changePlan({
        planId: selected.id,
        months,
        email: email.trim(),
        callbackUrl: `${window.location.origin}/billing`,
      });
      const invoice = res.data?.data?.invoice;
      if (invoice) {
        setPayInvoice(invoice);
        setSubmitting(false);
        return;
      }
      const authorizationUrl = res.data?.data?.authorization_url;
      if (authorizationUrl) {
        window.location.href = authorizationUrl;
        return;
      }
      onChanged?.(res.data?.message ?? "Plan updated.");
    } catch (err) {
      setError(err?.response?.data?.message ?? "Could not change plan. Please try again.");
      setSubmitting(false);
    }
  };

  const formatDate = (d) =>
    d ? new Date(d).toLocaleDateString("en-KE", { day: "numeric", month: "short", year: "numeric" }) : "—";

  return (
    <Dialog open={open} onOpenChange={() => !submitting && onClose()}>
      <DialogContent className="max-w-2xl max-h-[90vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle className="text-xl font-bold text-foreground">Change Plan</DialogTitle>
          <DialogDescription className="text-sm text-muted-foreground">
            {options ? `You're on ${options.current_plan}${options.is_trial ? " (free trial)" : ""}.` : "Choose a plan"}
          </DialogDescription>
        </DialogHeader>

        {payInvoice ? (
          <div className="space-y-4">
            <MpesaPayPanel
              invoice={payInvoice}
              paybill={payment?.paybill}
              accountNumber={payment?.account_number}
              stkEnabled={payment?.stk_enabled}
              defaultPhone={payment?.phone_number}
              sym={sym}
              onPaid={() => onChanged?.(`Payment received — you're on ${selected?.name ?? "your new plan"}.`)}
            />
            <Button variant="outline" onClick={() => setPayInvoice(null)} className="w-full h-10">
              Back to plans
            </Button>
          </div>
        ) : (<>
        {options?.pending_plan && (
          <Alert className="border-amber-200 bg-amber-50">
            <Info className="h-4 w-4 text-amber-600" />
            <AlertDescription className="text-amber-900 text-sm">
              You're moving to {options.pending_plan} on {formatDate(options.pending_plan_date)}.
            </AlertDescription>
          </Alert>
        )}

        {error && (
          <Alert className="border-red-200 bg-red-50">
            <AlertCircle className="h-4 w-4 text-red-600" />
            <AlertDescription className="text-red-800 text-sm font-medium">{error}</AlertDescription>
          </Alert>
        )}

        {loading && !options ? (
          <div className="flex justify-center py-12">
            <Loader2 className="h-6 w-6 animate-spin text-brand-primary" />
          </div>
        ) : (
          <div className="grid gap-3 sm:grid-cols-3">
            {plans.map((plan) => {
              const selectable = plan.self_serve && plan.quote;
              const isSelected = plan.id === selectedId;
              return (
                <button
                  key={plan.id}
                  type="button"
                  disabled={!selectable}
                  onClick={() => setSelectedId(plan.id)}
                  className={cn(
                    "text-left rounded-xl border-2 p-4 transition-all flex flex-col gap-2",
                    isSelected
                      ? "border-brand-primary bg-brand-primary/5 shadow-sm"
                      : "border-border bg-card",
                    selectable ? "hover:border-brand-primary/50 cursor-pointer" : "cursor-default"
                  )}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-foreground">{plan.name}</span>
                    {plan.is_current && (
                      <Badge variant="outline" className="text-[10px] bg-emerald-50 text-emerald-700 border-emerald-200">
                        Current
                      </Badge>
                    )}
                    {plan.is_pending && (
                      <Badge variant="outline" className="text-[10px] bg-amber-50 text-amber-700 border-amber-200">
                        Scheduled
                      </Badge>
                    )}
                  </div>
                  <div className="text-lg font-bold text-foreground">
                    {plan.monthly_price != null ? (
                      <>
                        {money(plan.monthly_price, sym)}
                        <span className="text-xs font-normal text-muted-foreground"> /month</span>
                      </>
                    ) : (
                      <span className="text-sm font-semibold">Custom pricing</span>
                    )}
                  </div>
                  <p className="text-xs text-muted-foreground line-clamp-3">{plan.description}</p>
                  {!plan.self_serve && !plan.is_current && (
                    <p className="text-xs font-medium text-brand-primary">Contact us to move to {plan.name}</p>
                  )}
                </button>
              );
            })}
          </div>
        )}

        {quote && (
          <div className="space-y-4">
            {(quote.kind === "renew" || quote.kind === "trial") && (
              <div className="space-y-2">
                <Label className="text-sm font-bold text-foreground">How many months?</Label>
                <div className="grid grid-cols-4 gap-2">
                  {MONTH_OPTIONS.map((m) => (
                    <button
                      key={m}
                      type="button"
                      onClick={() => changeMonths(m)}
                      className={cn(
                        "h-10 rounded-lg text-sm font-bold border transition-all",
                        months === m
                          ? "bg-brand-primary text-white border-brand-primary"
                          : "bg-card text-muted-foreground border-border hover:border-brand-primary/40"
                      )}
                    >
                      {m}
                    </button>
                  ))}
                </div>
              </div>
            )}

            <div className="rounded-xl p-4 border border-brand-primary/20 bg-brand-primary/5 space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-sm font-medium text-muted-foreground">
                  {quote.requires_payment ? "To pay now" : "Charge today"}
                </span>
                <span className="text-right text-2xl font-bold text-brand-primary">
                  {money(quote.amount, sym)}
                  {money.charged(quote.amount, sym) && (
                    <span className="block text-xs font-normal text-muted-foreground">{money.charged(quote.amount, sym)}</span>
                  )}
                </span>
              </div>
              <p className="text-sm text-foreground flex gap-2">
                <CheckCircle2 className="h-4 w-4 text-brand-primary shrink-0 mt-0.5" />
                {quote.message}
              </p>
            </div>

            {needsEmail && (
              <div className="space-y-2">
                <Label htmlFor="plan-change-email" className="text-sm font-bold text-foreground">
                  Email for the receipt <span className="text-red-500">*</span>
                </Label>
                <Input
                  id="plan-change-email"
                  type="email"
                  placeholder="you@example.com"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                />
                <p className="text-xs text-muted-foreground">You'll pay by card on Paystack's secure checkout.</p>
              </div>
            )}
          </div>
        )}

        <div className="flex gap-3 pt-2">
          <Button variant="outline" onClick={onClose} className="flex-1 h-11" disabled={submitting}>
            Cancel
          </Button>
          <Button
            onClick={handleSubmit}
            disabled={!canSubmit}
            className="flex-1 h-11 bg-brand-primary hover:bg-brand-primary/90 text-white font-semibold"
          >
            {submitting ? (
              <>
                <Loader2 className="h-4 w-4 mr-2 animate-spin" />
                Processing...
              </>
            ) : (
              <>
                {quote ? (quote.requires_payment && isMpesa ? "Continue to pay" : ACTION_LABEL[quote.kind] ?? "Continue") : "Choose a plan"}
                <ArrowRight className="h-4 w-4 ml-2" />
              </>
            )}
          </Button>
        </div>
        </>)}
      </DialogContent>
    </Dialog>
  );
};

export default ChangePlanDialog;
