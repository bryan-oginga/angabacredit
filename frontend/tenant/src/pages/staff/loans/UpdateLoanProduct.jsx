import { apiErrorMessage } from "@/utils/apiError";
import { useState, useEffect } from "react";
import { useForm } from "react-hook-form";
import ProcessingFeeField from "@/components/loans/ProcessingFeeField";
import ProductReviewSummary from "@/components/loans/ProductReviewSummary";
import NetDeductionOptions, { NET_DEDUCTION_DEFAULTS, FeePlacementSelect, FullDisbursementPreview, chargesProcessingFee, effectiveProcessingFee, formatProcessingFee } from "@/components/loans/NetDeductionOptions";
import ProductChargesEditor, { cleanCharges } from "@/components/loans/ProductChargesEditor";
import PenaltyRulesSection from "./PenaltyRulesSection";
import InDuplumSection from "./InDuplumSection";
import MaturityActionSection from "./MaturityActionSection";
import ProductFieldsSection from "./ProductFieldsSection";
import AgreementTermsSection from "./AgreementTermsSection";
import { useNavigate, useParams } from "react-router-dom";
import LoanService from "@/services/api/LoanService";
import { FLEX_DEFAULTS, FlexibleTermsSection, TermsModeSwitch, flexFromProduct, flexPayload } from "./FlexibleTermsSection";
import OrganizationSettingsService from "@/services/api/SettingsService";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { useLocalization } from "@/contexts/localization/LocalizationContext";
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import {
  Package, Percent, Calendar, Coins, TrendingUp, FileText, AlertCircle, CheckCircle, Loader2, X, ArrowRight, Info, ChevronRight, ChevronLeft, Settings,
  ClipboardList, AlertTriangle, ScrollText,
} from "lucide-react";
import { AmountInput } from "@/components/ui/amount-input";

// ── Constants ──────────────────────────────────────────────────────────────────

const STEPS = [
  { id: 1, name: "Basic Info",   icon: Package        },
  { id: 2, name: "Loan Terms",  icon: Calendar        },
  { id: 3, name: "Limits",      icon: Coins      },
  { id: 4, name: "Fees",        icon: Coins },
  // These save themselves (their own Save buttons), not via Save Changes.
  { id: 5, name: "Details",     icon: ClipboardList   },
  { id: 6, name: "Penalties",   icon: AlertTriangle   },
  { id: 7, name: "Agreement",   icon: ScrollText      },
  { id: 8, name: "Status",      icon: Settings        },
];

const STATUS_STEP = 8;

const DURATION_OPTIONS = [
  { value: "7",   label: "1 Week",    days: "7 days"   },
  { value: "14",  label: "2 Weeks",   days: "14 days"  },
  { value: "30",  label: "1 Month",   days: "30 days"  },
  { value: "31",  label: "1 Month",   days: "31 days"  },
  { value: "60",  label: "2 Months",  days: "60 days"  },
  { value: "90",  label: "3 Months",  days: "90 days"  },
  { value: "180", label: "6 Months",  days: "180 days" },
  { value: "270", label: "9 Months",  days: "270 days" },
  { value: "365", label: "1 Year",    days: "365 days" },
];

const DURATION_MODES = [
  { value: "preset",         label: "Preset"         },
  { value: "custom",         label: "Custom Days"    },
  { value: "calendar_month", label: "Calendar Month" }, // bullet loans only
];

const FREQUENCY_OPTIONS = [
  { value: "1",  label: "Daily",     sub: "Every day"     },
  { value: "7",  label: "Weekly",    sub: "Every 7 days"  },
  { value: "14", label: "Bi-Weekly", sub: "Every 14 days" },
  { value: "30", label: "Monthly",   sub: "Every 30 days" },
];

// ── Helpers ────────────────────────────────────────────────────────────────────

const calcInstallments = (duration, frequency) => {
  const d = parseInt(duration, 10);
  const f = parseInt(frequency, 10);
  if (!d || !f) return null;
  return Math.floor(d / f);
};

const frequencyLabel = (val) =>
  FREQUENCY_OPTIONS.find((o) => o.value === String(val))?.label?.toLowerCase() ?? "";

// ── Component ──────────────────────────────────────────────────────────────────

const UpdateLoanProduct = () => {
  const navigate = useNavigate();
  const { id }   = useParams();
  const { currencySymbol } = useLocalization();

  const {
    register, handleSubmit, setValue, watch, reset,
    formState: { errors }, trigger,
  } = useForm();

  const [toast, setToast]               = useState(null);
  const [loading, setLoading]           = useState(false);
  const [fetchLoading, setFetchLoading] = useState(true);
  const [isActive, setIsActive]         = useState(true);
  const [earlyRepayEnabled, setEarlyRepayEnabled] = useState(false);
  const [disbursementType, setDisbursementType]   = useState("net");
  const [deductions, setDeductions]               = useState({ ...NET_DEDUCTION_DEFAULTS });
  const [charges, setCharges]                     = useState([]);
  const [loanType, setLoanType]                   = useState("installment");
  const [durationMode, setDurationMode]           = useState("preset");
  const [currentStep, setCurrentStep]             = useState(1);
  const [visitedSteps, setVisitedSteps]           = useState(() => new Set([1]));
  const [orgProcessingFee, setOrgProcessingFee]   = useState("500");
  const [orgProcessingFeeType, setOrgProcessingFeeType] = useState("flat");
  const [orgFeeToggles, setOrgFeeToggles] = useState({ legal_fee_enabled: false, processing_fee_enabled: false });

  useEffect(() => {
    OrganizationSettingsService.getSettings()
      .then((settings) => {
        const fee = settings?.financial?.loan_processing_fee;
        if (fee != null) setOrgProcessingFee(String(fee));
        setOrgProcessingFeeType(settings?.financial?.loan_processing_fee_type || "flat");
        setOrgFeeToggles({
          legal_fee_enabled:      settings?.financial?.legal_fee_enabled      ?? false,
          processing_fee_enabled: settings?.financial?.processing_fee_enabled ?? false,
        });
      })
      .catch(() => {});
  }, []);

  // What this product really charges. A processing fee that's switched off,
  // or set to 0 with no % or minimum, isn't shown in the disbursement options
  // — there's nothing to deduct or schedule.
  const procFee = effectiveProcessingFee({
    fixed:   watch("processing_fee_fixed"),
    rate:    watch("processing_fee_rate"),
    orgFee:  orgProcessingFee,
    orgType: orgProcessingFeeType,
  });
  const orgProcessingFeeLabel = orgProcessingFeeType === "percent"
    ? `${Number(orgProcessingFee)}% of principal`
    : `${currencySymbol} ${Number(orgProcessingFee).toLocaleString()}`;
  const productFees = {
    ...orgFeeToggles,
    processing_fee_enabled: chargesProcessingFee({
      enabled: orgFeeToggles.processing_fee_enabled,
      fixed:   procFee.flat,
      rate:    procFee.rate,
      min:     watch("processing_fee_min"),
    }),
  };

  const [flex, setFlex] = useState({ ...FLEX_DEFAULTS });

  // Tabs 6 and 7 save with their own buttons. Track unsaved edits there so the
  // main Save doesn't report success and leave the page with them lost.
  const [unsaved, setUnsaved] = useState({});
  const markDirty = (key) => (dirty) => setUnsaved((u) => (u[key] === dirty ? u : { ...u, [key]: dirty }));

  // Flexible terms replace the duration/frequency inputs — keep those (still
  // registered with "required" rules) satisfied so the form can submit.
  useEffect(() => {
    if (!flex.enabled) return;
    setValue("loan_duration", flex.term || "1");
    if (!watch("installment_frequency")) setValue("installment_frequency", "7");
  }, [flex.enabled, flex.term]);

  const watchedDuration  = watch("loan_duration");
  const watchedFrequency = watch("installment_frequency");
  const installmentCount = calcInstallments(watchedDuration, watchedFrequency);

  const switchDurationMode = (mode) => {
    setDurationMode(mode);
    setValue("duration_unit", mode === "calendar_month" ? "calendar_month" : "days");
    setValue("loan_duration", mode === "calendar_month" ? "1" : "", { shouldValidate: false });
  };

  const durationSummaryLabel = () => {
    const val = watch("loan_duration");
    if (!val) return "—";
    if (durationMode === "calendar_month") {
      return `${val} month${val != 1 ? "s" : ""} (calendar — same date next month)`;
    }
    const preset = DURATION_OPTIONS.find((o) => o.value === String(val));
    return preset ? `${preset.label} (${preset.days})` : `${val} days (custom)`;
  };

  // ── Load existing product ──────────────────────────────────────────────────

  useEffect(() => { loadProduct(); }, [id]);

  const loadProduct = async () => {
    setFetchLoading(true);
    try {
      const data = await LoanService.getLoanProduct(id);

      reset({
        name:                           data.name                           || "",
        interest_rate:                  data.interest_rate                  || "",
        minimum_credit_score:           data.minimum_credit_score           ?? 0,
        loan_duration:                  String(data.loan_duration           || ""),
        duration_unit:                  data.duration_unit                  || "days",
        installment_frequency:          String(data.installment_frequency   || ""),
        min_amount:                     data.min_amount                     || "",
        max_amount:                     data.max_amount                     || "",
        description:                    data.description                    || "",
        legal_fee_rate:                 data.legal_fee_rate                 ?? "",
        processing_fee_fixed:           data.processing_fee_fixed           ?? "",
        processing_fee_rate:            data.processing_fee_rate            ?? "",
        processing_fee_min:             data.processing_fee_min             ?? "",
        // The form's early-repayment fields map to the product's
        // early_repayment_min_days / early_repayment_discount_rate columns.
        early_repayment_threshold_days: Number(data.early_repayment_min_days) > 0 ? String(data.early_repayment_min_days) : "14",
        early_repayment_rate:           Number(data.early_repayment_discount_rate) > 0 ? String(data.early_repayment_discount_rate) : "10.00",
      });

      // Select components need explicit setValue
      setValue("loan_duration",         String(data.loan_duration         || ""));
      setValue("installment_frequency", String(data.installment_frequency || ""));

      setIsActive(data.is_active ?? true);
      setEarlyRepayEnabled(Number(data.early_repayment_discount_rate) > 0);
      setDisbursementType(data.disbursement_type ?? "net");
      setDeductions({
        deduct_processing_fee: data.deduct_processing_fee ?? NET_DEDUCTION_DEFAULTS.deduct_processing_fee,
        deduct_legal_fee:      data.deduct_legal_fee      ?? NET_DEDUCTION_DEFAULTS.deduct_legal_fee,
        deduct_interest:       data.deduct_interest       ?? NET_DEDUCTION_DEFAULTS.deduct_interest,
        fee_placement:         data.fee_placement         ?? NET_DEDUCTION_DEFAULTS.fee_placement,
      });
      setCharges(data.charges ?? []);
      setLoanType(data.loan_type ?? "installment");
      setFlex(flexFromProduct(data));

      if (data.duration_unit === "calendar_month") {
        setDurationMode("calendar_month");
      } else if (DURATION_OPTIONS.some((o) => o.value === String(data.loan_duration))) {
        setDurationMode("preset");
      } else {
        setDurationMode("custom");
      }
    } catch (err) {
      console.error("Failed to load product:", err);
      showToast("error", apiErrorMessage(err, "Failed to load loan product details"));
      setTimeout(() => navigate("/loan-products"), 2000);
    } finally {
      setFetchLoading(false);
    }
  };

  // ── Toast ──────────────────────────────────────────────────────────────────

  const showToast = (type, message) => {
    setToast({ type, message });
    setTimeout(() => setToast(null), type === "error" ? 10000 : 5000);
  };

  // ── Step fields ────────────────────────────────────────────────────────────

  const STEP_FIELDS = {
    1: ["name", "interest_rate", "minimum_credit_score", "description"],
    2: flex.enabled ? [] : loanType === "bullet" ? ["loan_duration"] : ["loan_duration", "installment_frequency"],
    3: ["min_amount", "max_amount", "disbursement_type"],
    4: ["legal_fee_rate", "processing_fee_fixed"],
    5: [], 6: [], 7: [], 8: [],
  };

  const goToStep = (step) => {
    setCurrentStep(step);
    setVisitedSteps((prev) => (prev.has(step) ? prev : new Set(prev).add(step)));
  };

  // Every section is pre-filled from the saved product, so any tab can be
  // opened directly — the section being left is still validated first.
  const handleSelectStep = async (step) => {
    if (step === currentStep) return;
    if (await trigger(STEP_FIELDS[currentStep])) goToStep(step);
  };

  const handleNext = async (e) => {
    e.preventDefault();
    const isValid = await trigger(STEP_FIELDS[currentStep]);
    if (isValid) goToStep(Math.min(currentStep + 1, STEPS.length));
  };

  const handlePrevious = () => goToStep(Math.max(currentStep - 1, 1));

  // Save is available from any section — validate the open one first.
  const handleSave = async (e) => {
    e.preventDefault();
    const pending = [
      unsaved.maturity && { step: 6, name: "At maturity" },
      unsaved.agreement && { step: 7, name: "Agreement clauses" },
    ].filter(Boolean);
    if (pending.length) {
      goToStep(pending[0].step);
      showToast("error", `${pending.map((p) => p.name).join(" and ")} has unsaved changes. Press its own Save button first.`);
      return;
    }
    if (await trigger(STEP_FIELDS[currentStep])) handleSubmit(onSubmit, onInvalid)();
  };

  // A field on another tab failed validation: open that tab and say so,
  // instead of the Save button silently doing nothing.
  const onInvalid = (errs) => {
    const bad = Object.keys(errs);
    const owner = Object.keys(STEP_FIELDS).find((k) => STEP_FIELDS[k].some((f) => bad.includes(f)));
    const step = owner ? Number(owner) : bad.some((f) => f.startsWith("early_repayment")) ? 4 : currentStep;
    goToStep(step);
    const first = errs[bad[0]];
    showToast("error", `Not saved: ${first?.message || "check the highlighted field"}`);
  };

  // ── Submit ─────────────────────────────────────────────────────────────────

  const onSubmit = async (data) => {
    setLoading(true);
    try {
      // Early repayment: the backend columns are early_repayment_discount_rate
      // and early_repayment_min_days (a 0 rate = off). The form's own keys
      // were never model fields, so DRF silently dropped them.
      const { early_repayment_rate, early_repayment_threshold_days, early_repayment_discount_enabled, ...formData } = data;
      const payload = {
        ...formData,
        // Blank legal_fee_rate/processing_fee_fixed means "inherit the
        // default" — an empty string would be rejected by the backend's
        // DecimalField as an invalid number. legal_fee_rate's column isn't
        // nullable (model default 0), so blank maps to 0; processing_fee's
        // column is nullable and null is what triggers the tenant-settings
        // fallback in the backend, so blank maps to null there.
        legal_fee_rate:                   data.legal_fee_rate === "" ? 0 : data.legal_fee_rate,
        processing_fee_fixed:             data.processing_fee_fixed === "" ? null : data.processing_fee_fixed,
        processing_fee_rate:              data.processing_fee_rate === "" ? null : data.processing_fee_rate,
        processing_fee_min:               data.processing_fee_min === "" ? null : data.processing_fee_min,
        is_active:                        isActive,
        early_repayment_discount_rate:    earlyRepayEnabled ? early_repayment_rate : 0,
        early_repayment_min_days:         earlyRepayEnabled ? (early_repayment_threshold_days || 0) : 0,
        disbursement_type:                disbursementType,
        ...deductions,
        charges:                          cleanCharges(charges),
        loan_type:                        loanType,
        ...flexPayload(flex),
      };
      await LoanService.updateLoanProduct(id, payload);
      showToast("success", "Loan product updated successfully!");
      setTimeout(() => navigate("/loan-products"), 2000);
    } catch (error) {
      console.error("Failed to update loan product:", error);
      // Show the server's actual reason (e.g. {"field": ["message"]}), not a bare "failed".
      const d = error.response?.data;
      const firstMsg = (v) => (typeof v === "string" ? v : Array.isArray(v) ? firstMsg(v[0])
        : v && typeof v === "object" ? firstMsg(Object.values(v)[0]) : null);
      const fieldKey = d && typeof d === "object" && !d.detail && !d.message ? Object.keys(d)[0] : null;
      const errorMsg =
        d?.detail || d?.message ||
        (fieldKey ? `${fieldKey.replace(/_/g, " ")}: ${firstMsg(d[fieldKey])}` : null) ||
        "Failed to update loan product";
      showToast("error", errorMsg);
    } finally {
      setLoading(false);
    }
  };

  // ── Render helpers ─────────────────────────────────────────────────────────

  const FieldError = ({ error }) =>
    error ? (
      <p className="text-sm text-red-600 flex items-center gap-1 mt-1">
        <AlertCircle className="h-3 w-3 shrink-0" />
        {error.message}
      </p>
    ) : null;

  if (fetchLoading) {
    return (
      <div className="flex h-[60vh] flex-col items-center justify-center">
        <Loader2 className="h-8 w-8 animate-spin text-brand-accent mb-3" />
        <span className="text-sm text-muted-foreground">Loading loan product...</span>
      </div>
    );
  }

  // ── JSX ────────────────────────────────────────────────────────────────────

  return (
    <div className="min-h-screen bg-muted/40 p-6">

      {/* Toast */}
      {toast && (
        <div className="fixed top-4 right-4 z-[100] animate-in slide-in-from-top-5">
          <Alert className={`shadow-lg max-w-md ${
            toast.type === "success" ? "bg-green-50 border-green-200" : "bg-red-50 border-red-200"
          }`}>
            <div className="flex items-center gap-3">
              {toast.type === "success"
                ? <CheckCircle className="h-5 w-5 text-green-600 shrink-0" />
                : <AlertCircle className="h-5 w-5 text-red-600 shrink-0" />}
              <AlertDescription className={toast.type === "success" ? "text-green-800" : "text-red-800"}>
                {toast.message}
              </AlertDescription>
              <Button variant="ghost" size="sm" onClick={() => setToast(null)} className="ml-auto h-6 w-6 p-0">
                <X className="h-4 w-4" />
              </Button>
            </div>
          </Alert>
        </div>
      )}

      <div className="max-w-4xl mx-auto space-y-6">

        <div>
          <h1 className="text-3xl font-bold tracking-tight">Update Loan Product</h1>
          <p className="text-muted-foreground mt-1">Edit the loan product details, limits, fees, and repayment structure</p>
        </div>

        {/* Progress Steps */}
        <Card>
          <CardContent className="pt-6">
            <div className="flex items-center justify-between">
              {STEPS.map((step, index) => {
                const StepIcon        = step.icon;
                const isStepActive    = currentStep === step.id;
                const isStepCompleted = !isStepActive && visitedSteps.has(step.id);
                return (
                  <div key={step.id} className="flex items-center flex-1">
                    <button type="button" onClick={() => handleSelectStep(step.id)} disabled={loading}
                      aria-current={isStepActive ? "step" : undefined}
                      className="group flex flex-col items-center flex-1 rounded-md focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/40 disabled:cursor-not-allowed">
                      <div className={`flex items-center justify-center w-10 h-10 rounded-full border-2 transition-all
                        ${isStepActive    ? "border-brand-primary bg-brand-primary text-white" : ""}
                        ${isStepCompleted ? "border-brand-primary bg-brand-primary text-white" : ""}
                        ${!isStepActive && !isStepCompleted ? "border-border bg-card text-muted-foreground group-hover:border-brand-primary/50 group-hover:text-brand-primary" : ""}
                      `}>
                        {isStepCompleted ? <CheckCircle className="h-5 w-5" /> : <StepIcon className="h-5 w-5" />}
                      </div>
                      <span className={`text-xs font-medium mt-2 text-center
                        ${isStepActive    ? "text-brand-primary dark:text-brand-secondary" : ""}
                        ${isStepCompleted ? "text-brand-primary dark:text-brand-secondary" : ""}
                        ${!isStepActive && !isStepCompleted ? "text-muted-foreground group-hover:text-brand-primary" : ""}
                      `}>
                        {step.name}
                      </span>
                    </button>
                    {index < STEPS.length - 1 && (
                      <div className={`h-0.5 flex-1 mx-2 transition-all
                        ${visitedSteps.has(step.id) && visitedSteps.has(step.id + 1) ? "bg-brand-primary" : "bg-border"}
                      `} />
                    )}
                  </div>
                );
              })}
            </div>
          </CardContent>
        </Card>

        <form onSubmit={handleSubmit(onSubmit, onInvalid)} className="space-y-6">

          {/* ── Step 1 ────────────────────────────────────────────────── */}
          {currentStep === 1 && (
            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2">
                  <Package className="h-5 w-5 text-brand-primary dark:text-brand-secondary" /> Basic Information
                </CardTitle>
                <CardDescription>Core details about this loan product</CardDescription>
              </CardHeader>
              <CardContent className="grid gap-6">
                <div className="space-y-2">
                  <Label htmlFor="name" className="flex items-center gap-2">
                    <FileText className="h-4 w-4" /> Product Name <span className="text-red-500">*</span>
                  </Label>
                  <Input id="name" placeholder="e.g., Emergency Loan"
                    {...register("name", { required: "Product name is required" })}
                    className={errors.name ? "border-red-500" : ""} />
                  <FieldError error={errors.name} />
                </div>
                <div className="space-y-2">
                  <Label htmlFor="interest_rate" className="flex items-center gap-2">
                    <Percent className="h-4 w-4" /> Interest Rate <span className="text-red-500">*</span>
                  </Label>
                  <Input id="interest_rate" type="number" step="0.01" placeholder="e.g., 20"
                    {...register("interest_rate", {
                      required: "Interest rate is required",
                      min: { value: 0, message: "Must be 0 or greater" },
                      max: { value: 1000, message: "Must be 1000 or less" },
                    })}
                    className={errors.interest_rate ? "border-red-500" : ""} />
                  <FieldError error={errors.interest_rate} />
                </div>
                <div className="space-y-2">
                  <Label htmlFor="minimum_credit_score" className="flex items-center gap-2">
                    <TrendingUp className="h-4 w-4" /> Minimum Credit Score <span className="text-red-500">*</span>
                  </Label>
                  <Input id="minimum_credit_score" type="number" placeholder="e.g., 50"
                    {...register("minimum_credit_score", {
                      required: "Minimum credit score is required",
                      min: { value: 0,   message: "Must be 0 or greater" },
                      max: { value: 100, message: "Must be 100 or less"   },
                    })}
                    className={errors.minimum_credit_score ? "border-red-500" : ""} />
                  <FieldError error={errors.minimum_credit_score} />
                </div>
                <div className="space-y-2">
                  <Label htmlFor="description">Description <span className="text-red-500">*</span></Label>
                  <Textarea id="description" rows={4}
                    placeholder="Describe the loan product, its purpose, eligibility criteria..."
                    {...register("description", {
                      required: "Description is required",
                      minLength: { value: 20, message: "Description must be at least 20 characters" },
                    })}
                    className={errors.description ? "border-red-500" : ""} />
                  <FieldError error={errors.description} />
                </div>
              </CardContent>
            </Card>
          )}

          {/* ── Step 2 ────────────────────────────────────────────────── */}
          {currentStep === 2 && (
            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2">
                  <Calendar className="h-5 w-5 text-brand-primary dark:text-brand-secondary" /> Loan Terms
                </CardTitle>
                <CardDescription>Duration and repayment schedule configuration</CardDescription>
              </CardHeader>
              <CardContent className="grid gap-6">
                <TermsModeSwitch flex={flex} setFlex={setFlex} />
                {flex.enabled ? (
                  <FlexibleTermsSection flex={flex} setFlex={setFlex} interestRate={watch("interest_rate")} />
                ) : (<>
                <div className="space-y-2">
                  <Label className="flex items-center gap-2">
                    <FileText className="h-4 w-4" /> Loan Type <span className="text-red-500">*</span>
                  </Label>
                  <div className="grid grid-cols-2 gap-3">
                    {[
                      { value: "installment", label: "Installment", desc: "Regular scheduled payments (daily / weekly / bi-weekly / monthly)" },
                      { value: "bullet",      label: "Bullet",      desc: "Single lump-sum repayment on the due date" },
                    ].map(({ value, label, desc }) => (
                      <button
                        key={value} type="button"
                        onClick={() => {
                          setLoanType(value);
                          setValue("loan_type", value);
                          if (value !== "bullet" && durationMode === "calendar_month") {
                            switchDurationMode("preset");
                          }
                        }}
                        className={`text-left rounded-xl border-2 p-3.5 transition-all ${
                          loanType === value
                            ? "border-brand-primary bg-brand-primary/5"
                            : "border-border bg-card hover:border-border"
                        }`}
                      >
                        <div className="flex items-center gap-2 mb-1">
                          <div className={`h-3 w-3 rounded-full border-2 flex items-center justify-center shrink-0 ${
                            loanType === value ? "border-brand-primary" : "border-border"
                          }`}>
                            {loanType === value && <div className="h-1.5 w-1.5 rounded-full bg-brand-primary" />}
                          </div>
                          <span className="text-sm font-bold text-foreground">{label}</span>
                        </div>
                        <p className="text-xs text-muted-foreground ml-5">{desc}</p>
                      </button>
                    ))}
                  </div>
                  <input type="hidden" {...register("loan_type")} value={loanType} />
                </div>

                <div className="space-y-2">
                  <Label>Loan Duration <span className="text-red-500">*</span></Label>

                  {/* Duration mode selector */}
                  <div className={`grid gap-2 ${loanType === "bullet" ? "grid-cols-3" : "grid-cols-2"}`}>
                    {DURATION_MODES.filter((m) => m.value !== "calendar_month" || loanType === "bullet").map((m) => (
                      <button
                        key={m.value} type="button"
                        onClick={() => switchDurationMode(m.value)}
                        className={`rounded-lg border-2 py-2 text-xs font-semibold transition-all ${
                          durationMode === m.value
                            ? "border-brand-primary bg-brand-primary/5 text-brand-primary"
                            : "border-border bg-card text-muted-foreground hover:border-border"
                        }`}
                      >
                        {m.label}
                      </button>
                    ))}
                  </div>

                  {durationMode === "preset" && (
                    <>
                      <Select
                        value={watchedDuration}
                        onValueChange={(value) => setValue("loan_duration", value, { shouldValidate: true })}
                      >
                        <SelectTrigger id="loan_duration" className={errors.loan_duration ? "border-red-500" : ""}>
                          <SelectValue placeholder="Select duration" />
                        </SelectTrigger>
                        <SelectContent>
                          {DURATION_OPTIONS.map((opt) => (
                            <SelectItem key={`${opt.value}-${opt.days}`} value={opt.value}>{opt.label} ({opt.days})</SelectItem>
                          ))}
                        </SelectContent>
                      </Select>
                      <input type="hidden" {...register("loan_duration", { required: "Loan duration is required" })} />
                    </>
                  )}

                  {durationMode === "custom" && (
                    <Input
                      id="loan_duration_custom"
                      type="number"
                      min="1"
                      placeholder="e.g., 45"
                      {...register("loan_duration", {
                        required: "Custom duration is required",
                        min: { value: 1, message: "Must be at least 1 day" },
                      })}
                      className={errors.loan_duration ? "border-red-500" : ""}
                    />
                  )}

                  {durationMode === "calendar_month" && (
                    <>
                      <Input
                        id="loan_duration_months"
                        type="number"
                        min="1"
                        max="12"
                        placeholder="e.g., 1"
                        {...register("loan_duration", {
                          required: "Number of months is required",
                          min: { value: 1, message: "Must be at least 1 month" },
                          max: { value: 12, message: "Must be 12 months or fewer" },
                        })}
                        className={errors.loan_duration ? "border-red-500" : ""}
                      />
                      <p className="text-xs text-muted-foreground">
                        Due date lands on the same day of the month as disbursement, {watchedDuration || "N"} month
                        {watchedDuration != 1 ? "s" : ""} later — e.g. disbursed 12 Jul → due 12 Aug — regardless of
                        whether that month has 28, 30, or 31 days.
                      </p>
                    </>
                  )}

                  <input type="hidden" {...register("duration_unit")} />
                  <FieldError error={errors.loan_duration} />
                </div>

                {loanType === "installment" && (
                  <div className="space-y-2">
                    <Label htmlFor="installment_frequency">Installment Frequency <span className="text-red-500">*</span></Label>
                    <Select
                      value={watchedFrequency}
                      onValueChange={(value) => setValue("installment_frequency", value, { shouldValidate: true })}
                    >
                      <SelectTrigger id="installment_frequency" className={errors.installment_frequency ? "border-red-500" : ""}>
                        <SelectValue placeholder="Select frequency" />
                      </SelectTrigger>
                      <SelectContent>
                        {FREQUENCY_OPTIONS.map((opt) => (
                          <SelectItem key={opt.value} value={opt.value}>{opt.label} ({opt.sub})</SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                    <input type="hidden" {...register("installment_frequency", { required: loanType === "installment" ? "Installment frequency is required" : false })} />
                    <FieldError error={errors.installment_frequency} />
                  </div>
                )}

                {loanType === "bullet" && durationMode === "calendar_month" && watchedDuration ? (
                  <Alert className="border-brand-primary/20 bg-brand-primary/5">
                    <Info className="h-4 w-4 text-brand-primary" />
                    <AlertDescription className="text-brand-primary/90">
                      Bullet loan — client repays the full amount in a single payment,{" "}
                      <strong>{watchedDuration} calendar month{watchedDuration != 1 ? "s" : ""}</strong> from
                      disbursement, due on the same day of the month regardless of month length.
                    </AlertDescription>
                  </Alert>
                ) : loanType === "bullet" && watchedDuration ? (
                  <Alert className="border-brand-primary/20 bg-brand-primary/5">
                    <Info className="h-4 w-4 text-brand-primary" />
                    <AlertDescription className="text-brand-primary/90">
                      Bullet loan — client repays the full amount in a single payment on the due date
                      (<strong>{watchedDuration} days</strong> from disbursement).
                    </AlertDescription>
                  </Alert>
                ) : loanType === "installment" && installmentCount !== null ? (
                  <Alert className="border-brand-primary/20 bg-brand-primary/5">
                    <Info className="h-4 w-4 text-brand-primary" />
                    <AlertDescription className="text-brand-primary/90">
                      A <strong>{watchedDuration}-day</strong> loan with{" "}
                      <strong>{frequencyLabel(watchedFrequency)}</strong> payments will generate{" "}
                      <strong>{installmentCount} installment{installmentCount !== 1 ? "s" : ""}</strong>.
                    </AlertDescription>
                  </Alert>
                ) : (
                  <Alert><Info className="h-4 w-4" /><AlertDescription>Select a duration{loanType === "installment" ? " and frequency" : ""} to preview the repayment schedule.</AlertDescription></Alert>
                )}
                </>)}
              </CardContent>
            </Card>
          )}

          {/* ── Step 3: Financial Limits & Disbursement ───────────────── */}
          {currentStep === 3 && (
            <div className="space-y-5">
              <Card>
                <CardHeader>
                  <CardTitle className="flex items-center gap-2">
                    Financial Limits
                  </CardTitle>
                  <CardDescription>Set the minimum and maximum loan amounts for this product</CardDescription>
                </CardHeader>
                <CardContent className="grid gap-6 md:grid-cols-2">
                  <div className="space-y-2">
                    <Label htmlFor="min_amount" className="flex items-center gap-2">
                      Minimum Amount <span className="text-red-500">*</span>
                    </Label>
                    <AmountInput id="min_amount" step="0.01" placeholder="e.g., 500"
                      {...register("min_amount", {
                        required: "Minimum amount is required",
                        min: { value: 1, message: "Must be greater than 0" },
                      })}
                      className={errors.min_amount ? "border-red-500" : ""} />
                    <FieldError error={errors.min_amount} />
                  </div>
                  <div className="space-y-2">
                    <Label htmlFor="max_amount" className="flex items-center gap-2">
                      Maximum Amount <span className="text-red-500">*</span>
                    </Label>
                    <AmountInput id="max_amount" step="0.01" placeholder="e.g., 500000"
                      {...register("max_amount", {
                        required: "Maximum amount is required",
                        min: { value: 1, message: "Must be greater than 0" },
                        validate: (val) => {
                          const min = parseFloat(watch("min_amount"));
                          const max = parseFloat(val);
                          if (min && max && max <= min)
                            return "Maximum amount must be greater than minimum amount";
                          return true;
                        },
                      })}
                      className={errors.max_amount ? "border-red-500" : ""} />
                    <FieldError error={errors.max_amount} />
                  </div>
                </CardContent>
              </Card>

              <Card>
                <CardHeader>
                  <CardTitle className="flex items-center gap-2">
                    Disbursement Method
                  </CardTitle>
                  <CardDescription>Controls how much money the client actually receives when the loan is disbursed</CardDescription>
                </CardHeader>
                <CardContent className="space-y-3">
                  <div className="grid gap-3 md:grid-cols-2">
                    {[
                      { type: "net", title: "Net Disbursement",
                        desc: <>Charges are <strong>deducted from the payout</strong>. Client applies for the full amount but receives less. Used by most local lenders.</> },
                      { type: "full", title: "Full Disbursement",
                        desc: <>Client receives the <strong>full principal</strong>. Fees are added on top and repaid alongside interest. Common in formal bank lending.</> },
                    ].map((o) => {
                      const on = disbursementType === o.type;
                      return (
                        <button key={o.type} type="button"
                          onClick={() => { setDisbursementType(o.type); setValue("disbursement_type", o.type); }}
                          className={`h-full w-full text-left rounded-xl border-2 p-4 transition-all ${
                            on ? "border-brand-primary bg-brand-primary/5" : "border-border bg-card hover:border-brand-primary/40"
                          }`}>
                          <div className="flex items-center gap-2 mb-1.5">
                            <div className={`h-4 w-4 rounded-full border-2 flex items-center justify-center shrink-0 ${on ? "border-brand-primary" : "border-muted-foreground/40"}`}>
                              {on && <div className="h-2 w-2 rounded-full bg-brand-primary" />}
                            </div>
                            <span className="text-sm font-bold text-foreground">{o.title}</span>
                            {o.badge && (
                              <span className="inline-flex items-center rounded-full px-2 py-0.5 text-[10px] font-bold bg-brand-primary text-white">{o.badge}</span>
                            )}
                          </div>
                          <p className="text-xs text-muted-foreground leading-relaxed ml-6">{o.desc}</p>
                        </button>
                      );
                    })}
                  </div>

                  {disbursementType === "net" && (
                    <NetDeductionOptions
                      value={deductions} onChange={setDeductions} currencySymbol={currencySymbol}
                      interestRate={watch("interest_rate")} legalFeeRate={watch("legal_fee_rate")}
                      processingFee={procFee.flat}
                      processingFeeRate={procFee.rate}
                      feesEnabled={productFees}
                    />
                  )}

                  {disbursementType === "full" && (
                    <div className="space-y-3 rounded-xl border border-border bg-card p-4 shadow-sm">
                      <FullDisbursementPreview
                        currencySymbol={currencySymbol}
                        interestRate={watch("interest_rate")} legalFeeRate={watch("legal_fee_rate")}
                        processingFee={procFee.flat}
                        processingFeeRate={procFee.rate}
                        feesEnabled={productFees}
                      />
                      {productFees.processing_fee_enabled && (
                        <div className="border-t border-border pt-3">
                          <FeePlacementSelect value={deductions} onChange={setDeductions} />
                        </div>
                      )}
                    </div>
                  )}

                  <input type="hidden" {...register("disbursement_type")} value={disbursementType} />
                </CardContent>
              </Card>

            </div>
          )}

          {/* ── Step 4: Fees & Early Repayment ───────────────────────── */}
          {currentStep === 4 && (
            <div className="space-y-5">
              <Card>
                <CardHeader>
                  <CardTitle className="flex items-center gap-2">
                    Fee Configuration
                  </CardTitle>
                  <CardDescription>Charged at approval</CardDescription>
                </CardHeader>
                <CardContent className="grid gap-5 md:grid-cols-3">
                  {orgFeeToggles.legal_fee_enabled && (
                    <div className="space-y-2">
                      <Label htmlFor="legal_fee_rate" className="flex items-center gap-2">
                        <Coins className="h-4 w-4" /> Legal Fee (% of principal)
                      </Label>
                      <Input id="legal_fee_rate" type="number" step="0.01" placeholder="Optional"
                        {...register("legal_fee_rate", {
                          min: { value: 0, message: "Legal fee cannot be negative" },
                        })}
                        className={errors.legal_fee_rate ? "border-red-500" : ""} />
                      <FieldError error={errors.legal_fee_rate} />
                    </div>
                  )}
                  {orgFeeToggles.processing_fee_enabled && (
                    <ProcessingFeeField watch={watch} setValue={setValue} register={register}
                      currencySymbol={currencySymbol} defaultLabel={orgProcessingFeeLabel} />
                  )}
                  {!orgFeeToggles.legal_fee_enabled && !orgFeeToggles.processing_fee_enabled && (
                    <p className="text-sm text-muted-foreground md:col-span-3">
                      Legal and processing fees are off. Turn them on in Settings → Financial.
                    </p>
                  )}
                </CardContent>
              </Card>

              <Card>
                <CardHeader>
                  <CardTitle className="flex items-center gap-2">
                    Other Charges
                  </CardTitle>
                  <CardDescription>Extra fees on every loan, e.g. risk sharing</CardDescription>
                </CardHeader>
                <CardContent>
                  <ProductChargesEditor charges={charges} onChange={setCharges}
                    currencySymbol={currencySymbol} canDeduct={disbursementType === "net"} />
                </CardContent>
              </Card>

              <Card>
                <CardHeader>
                  <CardTitle className="flex items-center gap-2">
                    Early Repayment Discount
                  </CardTitle>
                  <CardDescription>A discount for clearing the loan well before its due date</CardDescription>
                </CardHeader>
                <CardContent className="space-y-5">
                  <div className="flex items-center justify-between rounded-lg border p-4">
                    <div className="space-y-0.5">
                      <Label className="text-base font-medium">Enable Early Repayment Discount</Label>
                    </div>
                    <Switch
                      checked={earlyRepayEnabled}
                      onCheckedChange={(val) => {
                        setEarlyRepayEnabled(val);
                        setValue("early_repayment_discount_enabled", val);
                      }}
                    />
                  </div>

                  {earlyRepayEnabled && (
                    <div className="grid gap-5 md:grid-cols-2 pl-1">
                      <div className="space-y-2">
                        <Label htmlFor="early_repayment_threshold_days" className="flex items-center gap-2">
                          <Calendar className="h-4 w-4" /> Days before due date <span className="text-red-500">*</span>
                        </Label>
                        <Input id="early_repayment_threshold_days" type="number" placeholder="e.g., 14"
                          {...register("early_repayment_threshold_days", {
                            required: earlyRepayEnabled ? "Days before the due date is required" : false,
                            min: { value: 1, message: "Must be at least 1 day" },
                          })}
                          className={errors.early_repayment_threshold_days ? "border-red-500" : ""} />
                        <FieldError error={errors.early_repayment_threshold_days} />
                      </div>
                      <div className="space-y-2">
                        <Label htmlFor="early_repayment_rate" className="flex items-center gap-2">
                          <Percent className="h-4 w-4" /> Discount off the balance (%) <span className="text-red-500">*</span>
                        </Label>
                        <Input id="early_repayment_rate" type="number" step="0.01" placeholder="e.g., 10"
                          {...register("early_repayment_rate", {
                            required: earlyRepayEnabled ? "Discount is required" : false,
                            min: { value: 0, message: "Must be 0 or greater" },
                            validate: (val) => {
                              if (!earlyRepayEnabled) return true;
                              const rate = parseFloat(val);
                              if (!(rate > 0) || rate > 100) return "Enter a discount between 0 and 100%";
                              return true;
                            },
                          })}
                          className={errors.early_repayment_rate ? "border-red-500" : ""} />
                        <FieldError error={errors.early_repayment_rate} />
                      </div>
                      <p className="md:col-span-2 text-[11px] text-muted-foreground/70">
                        e.g. a client who clears the loan at least {watch("early_repayment_threshold_days") || "14"} days before the due date gets {watch("early_repayment_rate") || "10"}% off the outstanding balance.
                      </p>
                    </div>
                  )}
                </CardContent>
              </Card>
            </div>
          )}

          {/* ── Status ────────────────────────────────────────────────── */}
          {currentStep === STATUS_STEP && (
            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2">
                  <Settings className="h-5 w-5 text-brand-primary dark:text-brand-secondary" /> Product Status
                </CardTitle>
                <CardDescription>Control whether this product is available for new applications</CardDescription>
              </CardHeader>
              <CardContent className="space-y-6">
                <div className="flex items-center justify-between rounded-lg border p-4">
                  <div className="space-y-0.5">
                    <Label htmlFor="is_active" className="text-base font-medium">Active Product</Label>
                    <p className="text-sm text-muted-foreground">
                      When active, clients can apply for this loan product
                    </p>
                  </div>
                  <Switch id="is_active" checked={isActive} onCheckedChange={setIsActive} />
                </div>
                <ProductReviewSummary
                  title="Review before saving"
                  name={watch("name")}
                  interestRate={watch("interest_rate")}
                  isActive={isActive}
                  sections={[
                    { key: "product", title: "Product", rows: [
                        { label: "Loan type", value: loanType === "bullet" ? "Bullet (lump sum)" : "Installment (scheduled)" },
                        { label: "Minimum credit score", value: watch("minimum_credit_score") || "0" },
                        { label: "Limits", value: `${currencySymbol} ${Number(watch("min_amount") || 0).toLocaleString()} – ${currencySymbol} ${Number(watch("max_amount") || 0).toLocaleString()}` },
                    ] },
                    { key: "terms", title: "Repayment", rows: [
                        { label: "Duration", value: durationSummaryLabel() },
                        ...(loanType === "installment" ? [{ label: "Frequency", value: FREQUENCY_OPTIONS.find((o) => o.value === watch("installment_frequency"))?.label || "—" }] : []),
                        ...(loanType === "installment" && installmentCount !== null ? [{ label: "Installments", value: installmentCount }] : []),
                        { label: "Disbursement", value: disbursementType === "net" ? "Net of fees" : "Full principal",
                          hint: disbursementType === "net" ? "Client receives principal minus fees" : "Fees added on top" },
                    ] },
                    { key: "fees", title: "Fees", rows: [
                        ...(orgFeeToggles.processing_fee_enabled ? [{ label: "Processing fee", value: formatProcessingFee(procFee, currencySymbol),
                          hint: watch("processing_fee_min") ? `Minimum ${currencySymbol} ${Number(watch("processing_fee_min")).toLocaleString()}` : undefined }] : []),
                        ...(orgFeeToggles.legal_fee_enabled ? [{ label: "Legal fee", value: `${watch("legal_fee_rate") || "0"}% of principal` }] : []),
                        { label: "Early repayment", value: earlyRepayEnabled
                            ? `${watch("early_repayment_rate") || "—"}% off the balance, ${watch("early_repayment_threshold_days") || "—"}+ days before due`
                            : "Off" },
                    ] },
                    { key: "rules", title: "Rules", rows: [
                        { label: "Status", value: isActive ? "Active" : "Inactive" },
                    ] },
                  ]}
                />
              </CardContent>
            </Card>
          )}

        </form>

        {/* ── Steps 5-7: save themselves. Outside the <form> so their own
            buttons can't submit it, and kept mounted (just hidden) so
            unsaved edits survive switching tabs. ─────────────────────── */}
        <div className={currentStep === 5 ? "" : "hidden"}>
          <ProductFieldsSection productId={id} />
        </div>
        <div className={currentStep === 6 ? "space-y-6" : "hidden"}>
          <InDuplumSection productId={id} />
          <PenaltyRulesSection productId={id} />
          <MaturityActionSection productId={id} onDirtyChange={markDirty("maturity")} />
        </div>
        <div className={currentStep === 7 ? "" : "hidden"}>
          <AgreementTermsSection productId={id} onDirtyChange={markDirty("agreement")} />
        </div>

        {/* ── Navigation ────────────────────────────────────────────── */}
        <div className="flex gap-4 justify-between">
          <Button type="button" variant="outline" onClick={() => navigate("/loan-products")} disabled={loading}>
            Cancel
          </Button>
          <div className="flex gap-4">
            {currentStep > 1 && (
              <Button type="button" variant="outline" onClick={handlePrevious} disabled={loading}>
                <ChevronLeft className="mr-2 h-4 w-4" /> Previous
              </Button>
            )}
            {currentStep < STEPS.length && (
              <Button type="button" variant="outline" onClick={handleNext} disabled={loading}>
                Next <ChevronRight className="ml-2 h-4 w-4" />
              </Button>
            )}
            <Button type="button" size="lg" onClick={handleSave} disabled={loading}
              className="min-w-[200px] bg-brand-accent hover:bg-brand-accent/90">
              {loading ? (
                <><Loader2 className="mr-2 h-4 w-4 animate-spin" />Saving...</>
              ) : (
                <>Save Changes <ArrowRight className="ml-2 h-4 w-4" /></>
              )}
            </Button>
          </div>
        </div>

      </div>
    </div>
  );
};

export default UpdateLoanProduct;