import { useEffect, useState } from "react";
import {
  CreditCard,
  Loader2,
  CheckCircle2,
  XCircle,
  AlertCircle,
  ShieldAlert,
  LogOut,
  Mail,
  Phone,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { cn } from "@/lib/utils";
import { useAuth } from "@/hooks/auth/useAuth";
import { useFeatures } from "@/contexts/features/FeaturesContext";
import BillingService from "@/services/api/BillingService";
import MpesaPayPanel from "@/components/billing/MpesaPayPanel";
import { billingMoney } from "@/lib/billingMoney";
import { isStaffRole } from "@/config/roles";

const POLL_INTERVAL_MS = 5000;
const MAX_POLL_ATTEMPTS = 24; // 2 minutes

// Suspensions the tenant can pay their way out of — shows the plan/payment flow.
const PAYABLE_REASONS = new Set(["trial_expired", "non_payment", null, undefined]);

const REASON_COPY = {
  trial_expired: "Your free trial has ended.",
  non_payment: "Your subscription payment is overdue.",
};


// Enterprise is sold on custom pricing, never a fixed self-serve number —
// mirrors frontend/landing/src/data/pricingPlans.js's isCustomPricing.
const isCustomPricingPlan = (plan) => plan.name === "Enterprise";

// Only a business admin can pay for the workspace (the billing API refuses
// everyone else). Borrowers and investors must never see LendPoint plans or
// prices — to them it's just their lender's service being unavailable.
// Mirrors the mobile app's account-suspended screen.
function NotBillingScreen({ isClient, logout }) {
  return (
    <div className="min-h-screen flex items-center justify-center bg-background px-4 py-10">
      <div className="w-full max-w-md">
        <div className="bg-card rounded-2xl border border-border shadow-sm p-8 text-center">
          <AlertCircle className="mx-auto mb-4 h-7 w-7 text-amber-600" />
          <h1 className="text-2xl font-bold text-foreground">
            {isClient ? "Service temporarily unavailable" : "Your workspace is paused"}
          </h1>
          <p className="text-muted-foreground mt-2 text-sm">
            {isClient
              ? "We can't open your account right now. Please contact your lender for help."
              : "Access is paused until the subscription is renewed. Please ask your administrator to restore access."}
          </p>
        </div>

        <div className="text-center mt-6">
          <button
            onClick={() => logout()}
            className="inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-muted-foreground"
          >
            <LogOut className="h-3.5 w-3.5" />
            Log out
          </button>
        </div>
      </div>
    </div>
  );
}

function ContactSupportScreen({ reason, supportEmail, supportPhone, accountNumber, logout }) {
  const reasonText = reason === "policy_violation"
    ? "Your account has been suspended due to a policy violation."
    : "Your account has been suspended by an administrator.";

  return (
    <div className="min-h-screen flex items-center justify-center bg-background px-4 py-10">
      <div className="w-full max-w-md">
        <div className="bg-card rounded-2xl border border-border shadow-sm p-8 text-center">
          <ShieldAlert className="mx-auto mb-4 h-7 w-7 text-red-600" />
          <h1 className="text-2xl font-bold text-foreground">{reasonText}</h1>
          <p className="text-muted-foreground mt-2 text-sm">
            This isn't a billing issue, so it can't be resolved by paying — please contact
            support to review your account.
          </p>

          {accountNumber && (
            <div className="mt-5 bg-muted rounded-lg p-3 border border-border">
              <span className="text-xs font-semibold text-muted-foreground uppercase">Account Number</span>
              <p className="font-mono font-bold text-lg text-foreground">{accountNumber}</p>
            </div>
          )}

          <div className="mt-6 space-y-3 text-left">
            {supportEmail && (
              <a
                href={`mailto:${supportEmail}`}
                className="flex items-center gap-3 p-3 rounded-xl border border-border hover:border-brand-primary hover:bg-brand-primary/5 transition-all"
              >
                <Mail className="h-4 w-4 text-brand-primary flex-shrink-0" />
                <span className="text-sm font-medium text-foreground">{supportEmail}</span>
              </a>
            )}
            {supportPhone && (
              <a
                href={`tel:${supportPhone}`}
                className="flex items-center gap-3 p-3 rounded-xl border border-border hover:border-brand-primary hover:bg-brand-primary/5 transition-all"
              >
                <Phone className="h-4 w-4 text-brand-primary flex-shrink-0" />
                <span className="text-sm font-medium text-foreground">{supportPhone}</span>
              </a>
            )}
          </div>
        </div>

        <div className="text-center mt-6">
          <button
            onClick={() => logout()}
            className="inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-muted-foreground"
          >
            <LogOut className="h-3.5 w-3.5" />
            Log out
          </button>
        </div>
      </div>
    </div>
  );
}

export default function SubscriptionLockedPage() {
  const { logout, user, loading: authLoading } = useAuth();
  const canPay = user?.role === "business_admin";
  const {
    suspensionReason,
    accountNumber: tenantAccountNumber,
    supportEmail,
    supportPhone,
  } = useFeatures();

  const [plans, setPlans] = useState([]);
  const [currency, setCurrency] = useState("KES");
  // USD prices shown in the workspace's own currency (display_currency / display_rate).
  const [display, setDisplay] = useState(null);
  const money = billingMoney(display);
  const [plansLoading, setPlansLoading] = useState(true);
  const [selectedPlan, setSelectedPlan] = useState(null);
  const [billingCycle, setBillingCycle] = useState("monthly");
  const [email, setEmail] = useState(user?.email || "");
  const [step, setStep] = useState("plans"); // plans -> pay -> processing -> success/failed
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [pollResult, setPollResult] = useState(null);
  const [checkoutId, setCheckoutId] = useState(null);
  // Kenyan lenders pay by M-Pesa (prompt or paybill); others by Paystack.
  const [payment, setPayment] = useState(null);
  const [mpesaInvoice, setMpesaInvoice] = useState(null);
  // If the subscription call failed, go by the currency the plans came in.
  const isMpesa = payment ? payment.method === "mpesa" : currency === "KES";

  useEffect(() => {
    if (!canPay) return;
    BillingService.getSubscription()
      .then((res) => setPayment(res.data?.data?.payment ?? null))
      .catch((err) => setPayment(err?.response?.data?.data?.payment ?? null));
  }, [canPay]);

  useEffect(() => {
    if (!canPay) return;
    let mounted = true;
    BillingService.getPlans()
      .then((res) => {
        if (!mounted) return;
        setPlans((res.data?.data || []).filter((p) => !p.is_trial && p.is_active));
        setCurrency(res.data?.currency || "KES");
        setDisplay(res.data || null);
      })
      .catch(() => {})
      .finally(() => mounted && setPlansLoading(false));
    return () => { mounted = false; };
  }, [canPay]);

  // Paystack redirects back here with ?reference=...&trxref=... once the
  // hosted checkout completes — pick that up and resume the processing/poll UI.
  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const reference = params.get("reference");
    if (!reference) return;
    window.history.replaceState({}, "", window.location.pathname);
    setCheckoutId(reference);
    setStep("processing");
  }, []);

  useEffect(() => {
    if (step !== "processing" || !checkoutId) return;
    let attempts = 0;
    const interval = setInterval(async () => {
      attempts += 1;
      try {
        const res = await BillingService.checkPaystackStatus(checkoutId);
        const data = res.data?.data;
        if (data?.is_terminal) {
          clearInterval(interval);
          setPollResult(data);
          if (data.is_successful) {
            setStep("success");
            setTimeout(() => window.location.reload(), 2500);
          } else {
            setStep("failed");
          }
        }
      } catch {
        // network hiccup — keep polling
      }
      if (attempts >= MAX_POLL_ATTEMPTS) {
        clearInterval(interval);
        setStep("failed");
        setPollResult({
          result_description: "Payment confirmation timed out. Please check your email for a receipt.",
        });
      }
    }, POLL_INTERVAL_MS);
    return () => clearInterval(interval);
  }, [step, checkoutId]);

  const choosePlan = (plan) => {
    setMpesaInvoice(null);
    setSelectedPlan(plan);
    setError(null);
    setStep("pay");
  };

  const amountDue = selectedPlan
    ? billingCycle === "yearly" ? selectedPlan.yearly_price : selectedPlan.monthly_price
    : 0;

  const canContinue = isMpesa || email.trim().includes("@");

  const handleMpesaContinue = async () => {
    setError(null);
    setLoading(true);
    try {
      const res = await BillingService.checkout({ kind: "subscribe", planId: selectedPlan.id, billingCycle });
      setMpesaInvoice(res.data?.data?.invoice ?? null);
    } catch (err) {
      setError(err?.response?.data?.message ?? "Couldn't prepare the invoice. Please try again.");
    } finally {
      setLoading(false);
    }
  };

  const handlePay = async () => {
    if (!selectedPlan) return;
    setError(null);
    if (!email || !email.includes("@")) {
      setError("Please enter a valid email address.");
      return;
    }
    setLoading(true);
    try {
      const callbackUrl = `${window.location.origin}/subscription-locked`;
      const res = await BillingService.subscribePaystack(selectedPlan.id, billingCycle, email.trim(), callbackUrl);
      const authorizationUrl = res.data?.data?.authorization_url;
      if (!authorizationUrl) {
        setError("Failed to start checkout. Please try again.");
        setLoading(false);
        return;
      }
      window.location.href = authorizationUrl;
    } catch (err) {
      setError(err?.response?.data?.message ?? "Failed to initiate payment. Please try again.");
      setLoading(false);
    }
  };

  if (authLoading) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-background">
        <Loader2 className="h-6 w-6 animate-spin text-muted-foreground" />
      </div>
    );
  }

  if (!canPay) {
    return <NotBillingScreen isClient={user?.role !== undefined && !isStaffRole(user?.role)} logout={logout} />;
  }

  if (suspensionReason && !PAYABLE_REASONS.has(suspensionReason)) {
    return (
      <ContactSupportScreen
        reason={suspensionReason}
        supportEmail={supportEmail}
        supportPhone={supportPhone}
        accountNumber={tenantAccountNumber}
        logout={logout}
      />
    );
  }

  const reasonText = REASON_COPY[suspensionReason] || "Your workspace access has been paused.";

  return (
    <div className="min-h-screen flex items-center justify-center bg-background px-4 py-10">
      <div className="w-full max-w-2xl">
        <div className="text-center mb-8">
          <AlertCircle className="mx-auto mb-4 h-7 w-7 text-amber-600" />
          <h1 className="text-2xl font-bold text-foreground">{reasonText}</h1>
          <p className="text-muted-foreground mt-2">
            Choose a plan below and pay to restore full access immediately.
          </p>
        </div>

        <div className="bg-card rounded-2xl border border-border shadow-sm p-6">
          {error && (
            <Alert className="border-red-200 bg-red-50 mb-5">
              <AlertCircle className="h-4 w-4 text-red-600" />
              <AlertDescription className="text-red-800 text-sm font-medium">{error}</AlertDescription>
            </Alert>
          )}

          {/* ── PLAN SELECTION ── */}
          {step === "plans" && (
            <div className="space-y-4">
              <div className="flex items-center justify-center gap-2 mb-2">
                {["monthly", "yearly"].map((cycle) => (
                  <button
                    key={cycle}
                    onClick={() => setBillingCycle(cycle)}
                    className={cn(
                      "px-4 py-1.5 rounded-full text-sm font-medium border",
                      billingCycle === cycle
                        ? "bg-brand-primary text-white border-brand-primary"
                        : "border-border text-muted-foreground hover:border-border"
                    )}
                  >
                    {cycle === "monthly" ? "Monthly" : "Yearly"}
                  </button>
                ))}
              </div>

              {plansLoading && (
                <div className="flex justify-center py-10">
                  <Loader2 className="h-6 w-6 animate-spin text-muted-foreground" />
                </div>
              )}

              {!plansLoading && plans.length === 0 && (
                <p className="text-center text-sm text-muted-foreground py-8">
                  No plans available right now. Please contact support.
                </p>
              )}

              <div className="grid sm:grid-cols-2 gap-4">
                {plans.map((plan, i) => {
                  const customPricing = isCustomPricingPlan(plan);
                  // An odd card out sits alone on the last row: centre it at one column's width.
                  const loneLast = plans.length % 2 === 1 && i === plans.length - 1;
                  return (
                    <button
                      key={plan.id}
                      onClick={() => customPricing
                        ? window.location.assign(`mailto:${supportEmail || "info@briliotechnologies.com"}`)
                        : choosePlan(plan)}
                      className={cn(
                        "text-left rounded-xl border-2 border-border hover:border-brand-primary hover:bg-brand-primary/5 transition-all p-5",
                        loneLast && "sm:col-span-2 sm:justify-self-center sm:w-[calc(50%-0.5rem)]"
                      )}
                    >
                      <p className="font-semibold text-foreground">{plan.name}</p>
                      {customPricing ? (
                        <p className="flex flex-wrap items-baseline justify-between gap-x-3 mt-1">
                          <span className="text-2xl font-bold text-brand-primary whitespace-nowrap">Custom Pricing</span>
                          <span className="text-xs font-medium text-brand-primary whitespace-nowrap">Contact sales →</span>
                        </p>
                      ) : (
                        <p className="text-2xl font-bold text-brand-primary mt-1">
                          {money(billingCycle === "yearly" ? plan.yearly_price : plan.monthly_price, currency)}
                          <span className="text-sm font-normal text-muted-foreground">
                            /{billingCycle === "yearly" ? "yr" : "mo"}
                          </span>
                        </p>
                      )}
                      {plan.description && (
                        <p className="text-xs text-muted-foreground mt-2">{plan.description}</p>
                      )}
                    </button>
                  );
                })}
              </div>
            </div>
          )}

          {/* ── PAYMENT ── */}
          {step === "pay" && selectedPlan && (
            <div className="space-y-5">
              <div className="bg-gradient-to-br from-brand-primary/5 to-brand-primary/10 rounded-xl p-5 border border-brand-primary/20">
                <div className="flex items-center justify-between">
                  <span className="text-sm font-medium text-muted-foreground">{selectedPlan.name} — {billingCycle}</span>
                  <span className="text-right text-2xl font-bold text-brand-primary">
                    {money(amountDue, currency)}
                    {money.charged(amountDue, currency) && (
                      <span className="block text-xs font-normal text-muted-foreground">{money.charged(amountDue, currency)}</span>
                    )}
                  </span>
                </div>
              </div>

              {isMpesa && mpesaInvoice ? (
                <MpesaPayPanel
                  invoice={mpesaInvoice}
                  paybill={payment?.paybill}
                  accountNumber={payment?.account_number || tenantAccountNumber}
                  sym={currency}
                  stkEnabled={payment?.stk_enabled}
                  defaultPhone={payment?.phone_number}
                  onPaid={() => {
                    setStep("success");
                    setTimeout(() => window.location.reload(), 2000);
                  }}
                />
              ) : isMpesa ? (
                <p className="text-sm text-muted-foreground">
                  Pay with M-Pesa.
                </p>
              ) : (<>
              <div className="flex items-center gap-3 p-4 rounded-xl border-2 border-brand-primary bg-brand-primary/5">
                  <CreditCard className="h-5 w-5 text-brand-primary" />
                  <div>
                    <p className="font-semibold text-foreground">PayStack</p>
                    <p className="text-xs text-muted-foreground">Pay by card</p>
                  </div>
                </div>
  
                <div className="rounded-xl border-2 border-brand-primary/30 bg-brand-primary/5 p-4 space-y-2">
                  <Label htmlFor="email" className="text-sm font-bold text-foreground flex items-center gap-1">
                    Email Address <span className="text-red-500">*</span>
                  </Label>
                  <div className="relative">
                    <Mail className="absolute left-3 top-1/2 -translate-y-1/2 h-5 w-5 text-brand-primary" />
                    <Input
                      id="email"
                      type="email"
                      autoFocus
                      placeholder="you@example.com"
                      value={email}
                      onChange={(e) => setEmail(e.target.value)}
                      className="h-12 pl-10 text-base border-brand-primary/40 focus-visible:ring-brand-primary"
                    />
                  </div>
                  <p className="text-xs text-muted-foreground">Required — you'll be redirected to Paystack's secure checkout.</p>
                </div>
              </>)}

              <div className="flex gap-3">
                <Button variant="outline" className="flex-1" onClick={() => { setMpesaInvoice(null); setStep("plans"); }} disabled={loading}>
                  Back
                </Button>
                {!(isMpesa && mpesaInvoice) && (
                  <Button
                    className="flex-1 bg-brand-primary hover:bg-brand-primary/90 text-white"
                    onClick={isMpesa ? handleMpesaContinue : handlePay}
                    disabled={loading || !canContinue}
                  >
                    {loading ? <Loader2 className="h-4 w-4 mr-2 animate-spin" /> : null}
                    {isMpesa ? "Continue to pay" : "Continue"}
                  </Button>
                )}
              </div>
            </div>
          )}

          {/* ── PROCESSING ── */}
          {step === "processing" && (
            <div className="py-10 flex flex-col items-center text-center space-y-5">
              <div className="relative">
                <CreditCard className="h-10 w-10 text-brand-primary animate-pulse" />
                <div className="absolute -top-1 -right-1 h-5 w-5 bg-brand-primary rounded-full animate-ping" />
              </div>
              <div>
                <h3 className="font-bold text-foreground mb-2 text-lg">Confirming Payment</h3>
                <p className="text-sm text-muted-foreground">Confirming your payment with Paystack</p>
              </div>
              <div className="flex items-center gap-2 text-xs text-muted-foreground">
                <Loader2 className="h-3 w-3 animate-spin" />
                <span>Waiting for confirmation…</span>
              </div>
            </div>
          )}

          {/* ── SUCCESS ── */}
          {step === "success" && (
            <div className="py-10 flex flex-col items-center text-center space-y-5">
              <CheckCircle2 className="h-10 w-10 text-emerald-600" />
              <div>
                <h3 className="font-bold text-foreground mb-2 text-lg">Payment Successful!</h3>
                <p className="text-sm text-muted-foreground">Unlocking your workspace…</p>
              </div>
            </div>
          )}

          {/* ── FAILED ── */}
          {step === "failed" && (
            <div className="py-8 space-y-5">
              <div className="flex flex-col items-center text-center space-y-4">
                <XCircle className="h-10 w-10 text-red-500" />
                <div>
                  <h3 className="font-bold text-foreground mb-2 text-lg">Payment Failed</h3>
                  <p className="text-sm text-muted-foreground">
                    {pollResult?.result_description ?? "The payment was not completed."}
                  </p>
                </div>
              </div>
              <Button
                className="w-full bg-brand-primary hover:bg-brand-primary/90 text-white"
                onClick={() => setStep(selectedPlan ? "pay" : "plans")}
              >
                Try Again
              </Button>
            </div>
          )}
        </div>

        <div className="text-center mt-6">
          <button
            onClick={() => logout()}
            className="inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-muted-foreground"
          >
            <LogOut className="h-3.5 w-3.5" />
            Log out
          </button>
        </div>
      </div>
    </div>
  );
}
