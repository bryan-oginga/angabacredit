import { apiErrorMessage } from "@/utils/apiError";
import { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { CheckCircle2, FilePlus2, Loader2, Info } from "lucide-react";
import MemberPortalService from "@/services/api/MemberPortalService";
import CustomFieldInput from "@/components/loans/CustomFieldInput";
import { useCurrency } from "@/hooks/useCurrency";
import { AmountInput } from "@/components/ui/amount-input";

const Skeleton = ({ className }) => (
  <div className={`bg-muted rounded animate-pulse ${className}`} />
);

const apiError = apiErrorMessage;

export default function MemberLoanApplyPage() {
  const { fmt } = useCurrency();
  const navigate = useNavigate();

  const [options, setOptions]     = useState(null);
  const [loading, setLoading]     = useState(true);
  const [loadError, setLoadError] = useState(null);

  const [productId, setProductId] = useState(null);
  const [amount, setAmount]       = useState("");
  const [term, setTerm]           = useState("");
  const [custom, setCustom]       = useState({});
  const [itemType, setItemType]   = useState(null);
  const [fieldErrors, setFieldErrors] = useState({});
  const [error, setError]         = useState(null);
  const [submitting, setSubmitting] = useState(false);
  const [submitted, setSubmitted] = useState(null);

  useEffect(() => {
    (async () => {
      try {
        setOptions(await MemberPortalService.getApplyOptions());
      } catch (err) {
        setLoadError(apiError(err, "Unable to load loan products. Please try again."));
      } finally {
        setLoading(false);
      }
    })();
  }, []);

  const product = useMemo(
    () => options?.products?.find((p) => p.id === productId) ?? null,
    [options, productId],
  );
  const flexibleTerm = product && (product.min_term != null || product.max_term != null);
  const itemTypes = product?.categories || [];
  // A field shows when it's for every item type or for the one chosen.
  const loanFields = (product?.loan_fields || [])
    .filter((f) => !(f.categories || []).length || f.categories.includes(itemType));

  const choose = (p) => {
    setProductId(p.id);
    setCustom({});
    setItemType(null);
    setFieldErrors({});
    setTerm("");
    setError(null);
  };

  const submit = async (e) => {
    e.preventDefault();
    if (!product) return;
    const value = Number(amount);
    if (!value || value <= 0) {
      setError("Enter the amount you'd like to borrow.");
      return;
    }
    if (value < Number(product.min_amount) || value > Number(product.max_amount)) {
      setError(`Enter an amount between ${fmt(product.min_amount)} and ${fmt(product.max_amount)}.`);
      return;
    }
    if (itemTypes.length && !itemType) {
      setError("Choose what the loan is for.");
      return;
    }
    const keys = new Set(loanFields.map((f) => f.key));
    setSubmitting(true);
    setError(null);
    setFieldErrors({});
    try {
      const res = await MemberPortalService.applyForLoan({
        loan_product: product.id,
        principal_amount: value,
        term_override: flexibleTerm && term ? Number(term) : undefined,
        custom_fields: Object.fromEntries(Object.entries(custom).filter(([k]) => keys.has(k))),
        product_category: itemType || undefined,
      });
      setSubmitted(res);
    } catch (err) {
      const cf = err?.response?.data?.errors?.custom_fields;
      if (cf && typeof cf === "object" && !Array.isArray(cf)) setFieldErrors(cf);
      setError(apiError(err, "We couldn't submit your application. Please try again."));
    } finally {
      setSubmitting(false);
    }
  };

  if (loading) {
    return (
      <div className="min-h-screen bg-background p-6 md:p-10">
        <div className="max-w-3xl mx-auto space-y-6">
          <div className="space-y-2 pb-5 border-b border-border">
            <Skeleton className="h-3 w-24" />
            <Skeleton className="h-7 w-48" />
          </div>
          <div className="flex justify-center py-16">
            <Loader2 className="h-7 w-7 animate-spin text-brand-primary" />
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-background p-6 md:p-10">
      <div className="max-w-3xl mx-auto space-y-6">

        {/* Header */}
        <div className="border-b border-border pb-5">
          <p className="text-xs font-semibold uppercase tracking-widest text-brand-primary dark:text-brand-secondary mb-1">
            Client Portal
          </p>
          <h1 className="text-2xl font-bold text-foreground">Apply for a Loan</h1>
          <p className="text-sm text-muted-foreground mt-0.5">
            Your application goes to your lender for review before any money is paid out.
          </p>
        </div>

        {loadError ? (
          <Card className="border-border bg-card shadow-sm">
            <CardContent className="py-12 text-center space-y-4">
              <p className="text-sm text-muted-foreground">{loadError}</p>
              <Button variant="outline" onClick={() => navigate("/member/support")}>Contact support</Button>
            </CardContent>
          </Card>
        ) : submitted ? (
          <Card className="border-border bg-card shadow-sm">
            <CardContent className="py-12 flex flex-col items-center text-center">
              <CheckCircle2 className="h-10 w-10 text-brand-primary dark:text-brand-secondary mb-3" />
              <p className="font-semibold text-foreground">Application submitted</p>
              <p className="text-sm text-muted-foreground mt-1">
                Reference <span className="font-mono text-foreground">{submitted.application_ref}</span>.
                We'll let you know once it has been reviewed.
              </p>
              <Button
                className="mt-6 bg-brand-primary hover:bg-brand-primary/90 text-white"
                onClick={() => navigate("/member/loans")}
              >
                View My Loans
              </Button>
            </CardContent>
          </Card>
        ) : !options?.can_apply ? (
          <Card className="border-border bg-card shadow-sm">
            <CardContent className="py-12 flex flex-col items-center text-center">
              <Info className="h-8 w-8 text-brand-primary dark:text-brand-secondary mb-3" />
              <p className="text-sm text-muted-foreground max-w-sm">
                {options?.applications_open === false
                  ? options.detail
                  : "Your account isn't set up for online applications yet. Please contact your lender."}
              </p>
              <Button variant="outline" className="mt-4" onClick={() => navigate("/member/support")}>
                Contact support
              </Button>
            </CardContent>
          </Card>
        ) : !options.products?.length ? (
          <Card className="border-border bg-card shadow-sm">
            <CardContent className="py-12 flex flex-col items-center text-center">
              <FilePlus2 className="h-8 w-8 text-brand-primary dark:text-brand-secondary mb-3" />
              <p className="text-sm text-muted-foreground max-w-sm">
                There are no loan products open for online applications right now. Please contact your lender.
              </p>
            </CardContent>
          </Card>
        ) : (
          <form onSubmit={submit} className="space-y-6">

            {/* Limit */}
            <div className="flex items-center justify-between rounded-lg border border-border bg-card px-5 py-4">
              <span className="text-sm text-muted-foreground">Your loan limit</span>
              <span className="text-lg font-bold text-foreground">{fmt(options.loan_limit ?? 0)}</span>
            </div>

            {/* Product */}
            <Card className="border-border bg-card shadow-sm">
              <CardHeader className="pb-3">
                <CardTitle className="text-sm font-semibold text-muted-foreground">1. Choose a loan</CardTitle>
              </CardHeader>
              <CardContent className="pt-0 space-y-2">
                {options.products.map((p) => {
                  const selected = p.id === productId;
                  return (
                    <button
                      type="button"
                      key={p.id}
                      disabled={!p.eligible}
                      onClick={() => choose(p)}
                      className={`w-full text-left rounded-lg border px-4 py-3 transition-colors ${
                        selected
                          ? "border-brand-primary ring-1 ring-brand-primary"
                          : "border-border hover:bg-accent"
                      } ${p.eligible ? "" : "opacity-60 cursor-not-allowed"}`}
                    >
                      <div className="flex items-start justify-between gap-3">
                        <div className="min-w-0">
                          <p className="text-sm font-semibold text-foreground">{p.name}</p>
                          {p.description && (
                            <p className="text-xs text-muted-foreground mt-0.5 line-clamp-2">{p.description}</p>
                          )}
                        </div>
                        <p className="text-sm font-semibold text-foreground whitespace-nowrap">
                          {p.interest_rate}% <span className="text-xs font-normal text-muted-foreground">{p.interest_rate_period?.toLowerCase()}</span>
                        </p>
                      </div>
                      <p className="text-xs text-muted-foreground mt-2">
                        {fmt(p.min_amount)} – {fmt(p.max_amount)} · {p.term_label}
                      </p>
                      {!p.eligible && (
                        <p className="text-xs text-muted-foreground mt-1">
                          Needs a credit score of {p.minimum_credit_score} (yours is {options.credit_score}).
                        </p>
                      )}
                    </button>
                  );
                })}
              </CardContent>
            </Card>

            {/* Details */}
            {product && (
              <Card className="border-border bg-card shadow-sm">
                <CardHeader className="pb-3">
                  <CardTitle className="text-sm font-semibold text-muted-foreground">2. Loan details</CardTitle>
                </CardHeader>
                <CardContent className="pt-0 space-y-4">
                  <div className="space-y-1.5">
                    <Label htmlFor="amount" className="text-xs font-semibold text-muted-foreground">Amount</Label>
                    <AmountInput
                      id="amount"
                     
                      inputMode="decimal"
                      min={product.min_amount}
                      max={product.max_amount}
                      step="any"
                      placeholder={`${fmt(product.min_amount)} – ${fmt(product.max_amount)}`}
                      value={amount}
                      onChange={(e) => setAmount(e.target.value)}
                    />
                  </div>

                  {flexibleTerm && (
                    <div className="space-y-1.5">
                      <Label htmlFor="term" className="text-xs font-semibold text-muted-foreground">
                        Term ({product.term_unit}) — optional
                      </Label>
                      <Input
                        id="term"
                        type="number"
                        inputMode="numeric"
                        min={product.min_term ?? 1}
                        max={product.max_term ?? undefined}
                        placeholder={`Default: ${product.term_label}`}
                        value={term}
                        onChange={(e) => setTerm(e.target.value)}
                      />
                    </div>
                  )}

                  {itemTypes.length > 0 && (
                    <div className="space-y-1.5">
                      <Label className="text-xs font-semibold text-muted-foreground">What is it for?</Label>
                      <div className="flex flex-wrap gap-2">
                        {itemTypes.map((t) => (
                          <button key={t.id} type="button" onClick={() => setItemType(t.id)}
                            className={`rounded-full border px-3 py-1.5 text-sm font-medium transition-colors ${itemType === t.id
                              ? "border-brand-primary bg-brand-primary text-white"
                              : "border-border hover:border-brand-primary"}`}>
                            {t.name}
                          </button>
                        ))}
                      </div>
                    </div>
                  )}

                  {loanFields.map((f) => (
                    <CustomFieldInput
                      key={f.key}
                      field={f}
                      value={custom[f.key]}
                      error={fieldErrors[f.key]}
                      onChange={(k, v) => setCustom((c) => ({ ...c, [k]: v }))}
                    />
                  ))}

                  {error && <p className="text-sm text-destructive">{error}</p>}

                  <div className="flex gap-3 justify-end pt-2">
                    <Button type="button" variant="outline" onClick={() => navigate("/member/loans")}>
                      Cancel
                    </Button>
                    <Button
                      type="submit"
                      disabled={submitting || !amount}
                      className="bg-brand-primary hover:bg-brand-primary/90 text-white gap-2"
                    >
                      {submitting && <Loader2 className="h-4 w-4 animate-spin" />}
                      Submit Application
                    </Button>
                  </div>
                </CardContent>
              </Card>
            )}
          </form>
        )}
      </div>
    </div>
  );
}
