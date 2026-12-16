import { useState, useEffect } from "react";
import { useForm } from "react-hook-form";
import ProcessingFeeField from "@/components/loans/ProcessingFeeField";
import ProductReviewSummary from "@/components/loans/ProductReviewSummary";
import NetDeductionOptions, { NET_DEDUCTION_DEFAULTS, FeePlacementSelect, FullDisbursementPreview, chargesProcessingFee, effectiveProcessingFee, formatProcessingFee } from "@/components/loans/NetDeductionOptions";
import ProductChargesEditor, { cleanCharges } from "@/components/loans/ProductChargesEditor";
import { useNavigate } from "react-router-dom";
import LoanServices from "@/services/api/LoanService";
import ProductFieldsSection, { PRODUCT_FIELDS_DRAFT, saveProductFieldsDraft } from "./ProductFieldsSection";
import PenaltyRulesSection, { savePenaltyRulesDraft } from "./PenaltyRulesSection";
import InDuplumSection from "./InDuplumSection";
import AgreementTermsSection from "./AgreementTermsSection";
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
  Package, Percent, Calendar, Gauge, Tag, TrendingUp, FileText,
  AlertCircle, CheckCircle, Loader2, X, ArrowRight, Info,
  ChevronRight, ChevronLeft, Settings, ClipboardList, AlertTriangle, ScrollText,
} from "lucide-react";
import { AmountInput } from "@/components/ui/amount-input";

// ── Constants ──────────────────────────────────────────────────────────────────

const STEPS = [
  { id: 1, name: "Basic Info",    icon: Package          },
  { id: 2, name: "Loan Terms",   icon: Calendar          },
  { id: 3, name: "Limits",       icon: Gauge             },
  { id: 4, name: "Fees",         icon: Tag               },
  // Drafts held here and written once Create Product has an id for them.
  { id: 5, name: "Details",      icon: ClipboardList     },
  { id: 6, name: "Penalties",    icon: AlertTriangle     },
  { id: 7, name: "Agreement",    icon: ScrollText        },
  { id: 8, name: "Status",       icon: Settings          },
];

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

const AddLoanProduct = () => {
  const navigate = useNavigate();
  const {
    register, handleSubmit, setValue, watch,
    formState: { errors }, trigger,
  } = useForm({
    defaultValues: {
      is_active:                        true,
      minimum_credit_score:             "0",
      disbursement_type:                "net",
      legal_fee_rate:                   "",
      processing_fee_fixed:             "",
      processing_fee_rate:              "",
      processing_fee_min:               "",
      early_repayment_discount_enabled: false,
      early_repayment_threshold_days:   "14",
      early_repayment_rate:             "10.00",
      duration_unit:                    "days",
    },
  });

  const [toast, setToast]       = useState(null);
  const [loading, setLoading]   = useState(false);
  const [isActive, setIsActive] = useState(true);
  const [earlyRepayEnabled, setEarlyRepayEnabled] = useState(false);
  const [disbursementType, setDisbursementType]   = useState("net");
  const [deductions, setDeductions]               = useState({ ...NET_DEDUCTION_DEFAULTS });
  const [charges, setCharges]                     = useState([]);
  const [loanType, setLoanType]                   = useState("installment");
  const [durationMode, setDurationMode]           = useState("preset");
  const [currentStep, setCurrentStep]             = useState(1);
  const [fieldsDraft, setFieldsDraft]             = useState(PRODUCT_FIELDS_DRAFT);
  const [penaltyDraft, setPenaltyDraft]           = useState([]);
  const [agreementDraft, setAgreementDraft]       = useState("");
  const [inDuplum, setInDuplum]                   = useState("statutory");
  const [flex, setFlex]                           = useState({ ...FLEX_DEFAULTS });
  const [orgProcessingFee, setOrgProcessingFee]   = useState("500");
  const [orgProcessingFeeType, setOrgProcessingFeeType] = useState("flat");
  const [orgFeeToggles, setOrgFeeToggles] = useState({ legal_fee_enabled: false, processing_fee_enabled: false });
  const { currencySymbol, countryCode } = useLocalization();
  // In duplum is Kenyan law (Banking Act s.44A): no cap, and no section, elsewhere.
  const inDuplumApplies = countryCode === "KE";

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

  // ── Toast ──────────────────────────────────────────────────────────────────

  const showToast = (type, message) => {
    setToast({ type, message });
    setTimeout(() => setToast(null), type === "error" ? 10000 : 5000);
  };

  // ── Step fields for validation ─────────────────────────────────────────────

  const STEP_FIELDS = {
    1: ["name", "interest_rate", "minimum_credit_score", "description"],
    2: flex.enabled ? [] : loanType === "bullet" ? ["loan_duration"] : ["loan_duration", "installment_frequency"],
    3: ["min_amount", "max_amount", "disbursement_type"],
    4: ["legal_fee_rate", "processing_fee_fixed"],
    5: [], 6: [], 7: [], 8: [],
  };

  const handleNext = async (e) => {
    e.preventDefault();
    const isValid = await trigger(STEP_FIELDS[currentStep]);
    if (isValid) setCurrentStep((prev) => Math.min(prev + 1, STEPS.length));
  };

  const handlePrevious = () => setCurrentStep((prev) => Math.max(prev - 1, 1));

  // ── Submit ─────────────────────────────────────────────────────────────────

  const SubmitFormData = async (data) => {
    setLoading(true);
    let created = null;
    try {
      const formData = new FormData();
      Object.keys(data).forEach((key) => {
        if (key === "is_active") formData.append(key, isActive);
        // Early repayment goes in as the product's real columns (below);
        // the form's own keys were never model fields and got dropped.
        else if (key === "early_repayment_discount_enabled" || key === "early_repayment_rate" || key === "early_repayment_threshold_days") return;
        else if (key === "disbursement_type") formData.append(key, disbursementType);
        // Blank legal_fee_rate/processing_fee_fixed means "inherit the default"
        // — omit the key entirely so the backend applies its own default/null
        // instead of rejecting an empty string as an invalid decimal.
        else if ((key === "legal_fee_rate" || key === "processing_fee_fixed" || key === "processing_fee_rate" || key === "processing_fee_min") && data[key] === "") return;
        else formData.append(key, data[key]);
      });
      formData.append("loan_type", loanType);
      formData.append("early_repayment_discount_rate", earlyRepayEnabled ? (data.early_repayment_rate || 0) : 0);
      formData.append("early_repayment_min_days", earlyRepayEnabled ? (data.early_repayment_threshold_days || 0) : 0);
      Object.entries(deductions).forEach(([key, value]) => formData.append(key, value));
      formData.append("charges", JSON.stringify(cleanCharges(charges)));
      // Multipart can't carry null — a blank limit is simply left out (= no limit).
      // Lists go one value per key (an empty list is just left out) — a bare
      // array would arrive as "" or "weekly,monthly".
      Object.entries(flexPayload(flex)).forEach(([key, value]) => {
        if (value === null) return;
        if (Array.isArray(value)) { formData.delete(key); value.forEach((v) => formData.append(key, v)); }
        else formData.set(key, value);
      });
      // Collateral, check-off, settlement and agreement are product columns — they go in with the create.
      Object.entries({ ...fieldsDraft.rule, ...fieldsDraft.checkoff, ...fieldsDraft.settle })
        .forEach(([key, value]) => formData.append(key, value));
      (fieldsDraft.payee?.payee_options || []).forEach((k) => formData.append("payee_options", k));
      formData.append("agreement_terms", agreementDraft);
      formData.append("in_duplum", inDuplumApplies ? inDuplum : "off");

      created = await LoanServices.addLoanProduct(formData);
      // Fields, template and penalty rules need the new id.
      const failed = [
        ...await saveProductFieldsDraft(created.id, fieldsDraft),
        ...await savePenaltyRulesDraft(created.id, penaltyDraft),
      ];
      if (failed.length) {
        showToast("error", `Product created, but ${failed.join(", ")} could not be saved. Opening it so you can finish.`);
        setTimeout(() => navigate(`/loan-products/${created.id}/update`), 4000);
      } else {
        showToast("success", "Loan product created successfully!");
        setTimeout(() => navigate("/loan-products"), 2000);
      }
    } catch (error) {
      console.error("Failed to add loan product", error);
      // Show the server's actual reason (e.g. {"field": ["message"]}), not a bare "failed".
      const d = error.response?.data;
      const firstMsg = (v) => (typeof v === "string" ? v : Array.isArray(v) ? firstMsg(v[0])
        : v && typeof v === "object" ? firstMsg(Object.values(v)[0]) : null);
      const fieldKey = d && typeof d === "object" && !d.detail && !d.message ? Object.keys(d)[0] : null;
      const errorMsg =
        d?.detail || d?.message ||
        (fieldKey ? `${fieldKey.replace(/_/g, " ")}: ${firstMsg(d[fieldKey])}` : null) ||
        "Failed to create loan product";
      showToast("error", errorMsg);
    } finally {
      // Once the product exists, keep the button locked so a second click can't create a copy.
      if (!created) setLoading(false);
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

        {/* Page Header */}
        <div>
          <h1 className="text-3xl font-bold tracking-tight">Add Loan Product</h1>
          <p className="text-muted-foreground mt-1">
            Define the loan product details, limits, fees, and repayment structure
          </p>
        </div>

        {/* Progress Steps */}
        <Card>
          <CardContent className="pt-6">
            <div className="flex items-start justify-between">
              {STEPS.map((step, index) => {
                const StepIcon        = step.icon;
                const isStepActive    = currentStep === step.id;
                const isStepCompleted = currentStep > step.id;
                return (
                  <div key={step.id} className="flex items-start flex-1">
                    <div className="flex flex-col items-center flex-1">
                      <div className={`flex items-center justify-center w-10 h-10 rounded-full border-2 transition-all
                        ${isStepActive    ? "border-brand-primary bg-brand-primary text-white"     : ""}
                        ${isStepCompleted ? "border-brand-primary bg-brand-primary text-white" : ""}
                        ${!isStepActive && !isStepCompleted ? "border-border bg-card text-muted-foreground" : ""}
                      `}>
                        {isStepCompleted ? <CheckCircle className="h-5 w-5" /> : <StepIcon className="h-5 w-5" />}
                      </div>
                      <span className={`text-xs font-medium mt-2 text-center whitespace-nowrap
                        ${isStepActive    ? "text-brand-primary"   : ""}
                        ${isStepCompleted ? "text-brand-primary" : ""}
                        ${!isStepActive && !isStepCompleted ? "text-muted-foreground" : ""}
                      `}>
                        {step.name}
                      </span>
                    </div>
                    {index < STEPS.length - 1 && (
                      <div className={`h-0.5 flex-1 mx-2 mt-5 transition-all
                        ${currentStep > step.id ? "bg-brand-primary" : "bg-border"}
                      `} />
                    )}
                  </div>
                );
              })}
            </div>
          </CardContent>
        </Card>

        <form onSubmit={handleSubmit(SubmitFormData)} className="space-y-6">

          {/* ── Step 1: Basic Information ──────────────────────────────── */}
          {currentStep === 1 && (
            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2">
                  <Package className="h-5 w-5 text-brand-primary" />
                  Basic Information
                </CardTitle>
                <CardDescription>Core details about this loan product</CardDescription>
              </CardHeader>
              <CardContent className="grid gap-6">
                <div className="space-y-2">
                  <Label htmlFor="name" className="flex items-center gap-2">
                    <FileText className="h-4 w-4" />
                    Product Name <span className="text-red-500">*</span>
                  </Label>
                  <Input
                    id="name"
                    placeholder="e.g., Emergency Loan, Business Loan"
                    {...register("name", { required: "Product name is required" })}
                    className={errors.name ? "border-red-500" : ""}
                  />
                  <FieldError error={errors.name} />
                </div>
                <div className="space-y-2">
                  <Label htmlFor="interest_rate" className="flex items-center gap-2">
                    <Percent className="h-4 w-4" />
                    Interest Rate <span className="text-red-500">*</span>
                  </Label>
                  <Input
                    id="interest_rate"
                    type="number"
                    step="0.01"
                    placeholder="e.g., 20"
                    {...register("interest_rate", {
                      required: "Interest rate is required",
                      min: { value: 0, message: "Must be 0 or greater" },
                      max: { value: 1000, message: "Must be 1000 or less" },
                    })}
                    className={errors.interest_rate ? "border-red-500" : ""}
                  />
                  <FieldError error={errors.interest_rate} />
                </div>
                <div className="space-y-2">
                  <Label htmlFor="minimum_credit_score" className="flex items-center gap-2">
                    <TrendingUp className="h-4 w-4" />
                    Minimum Credit Score <span className="text-red-500">*</span>
                  </Label>
                  <Input
                    id="minimum_credit_score"
                    type="number"
                    placeholder="e.g., 50"
                    {...register("minimum_credit_score", {
                      required: "Minimum credit score is required",
                      min: { value: 0,   message: "Must be 0 or greater" },
                      max: { value: 100, message: "Must be 100 or less"   },
                    })}
                    className={errors.minimum_credit_score ? "border-red-500" : ""}
                  />
                  <FieldError error={errors.minimum_credit_score} />
                </div>
                <div className="space-y-2">
                  <Label htmlFor="description">
                    Description <span className="text-red-500">*</span>
                  </Label>
                  <Textarea
                    id="description"
                    rows={4}
                    placeholder="Describe the loan product, its purpose, eligibility criteria, and any special terms..."
                    {...register("description", {
                      required: "Description is required",
                      minLength: { value: 20, message: "Description must be at least 20 characters" },
                    })}
                    className={errors.description ? "border-red-500" : ""}
                  />
                  <FieldError error={errors.description} />
                </div>
              </CardContent>
            </Card>
          )}

          {/* ── Step 2: Loan Terms ────────────────────────────────────── */}
          {currentStep === 2 && (
            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2">
                  <Calendar className="h-5 w-5 text-brand-primary" />
                  Loan Terms
                </CardTitle>
                <CardDescription>Duration and repayment schedule configuration</CardDescription>
              </CardHeader>
              <CardContent className="grid gap-6">
                <TermsModeSwitch flex={flex} setFlex={setFlex} />
                {flex.enabled ? (
                  <FlexibleTermsSection flex={flex} setFlex={setFlex} interestRate={watch("interest_rate")} />
                ) : (<>

                {/* Loan Type Toggle */}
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
                  <Label>
                    Loan Duration <span className="text-red-500">*</span>
                  </Label>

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
                      <Select onValueChange={(value) => setValue("loan_duration", value, { shouldValidate: true })}>
                        <SelectTrigger id="loan_duration" className={errors.loan_duration ? "border-red-500" : ""}>
                          <SelectValue placeholder="Select duration" />
                        </SelectTrigger>
                        <SelectContent>
                          {DURATION_OPTIONS.map((opt) => (
                            <SelectItem key={`${opt.value}-${opt.days}`} value={opt.value}>
                              {opt.label} ({opt.days})
                            </SelectItem>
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
                    <Label htmlFor="installment_frequency">
                      Installment Frequency <span className="text-red-500">*</span>
                    </Label>
                    <Select onValueChange={(value) => setValue("installment_frequency", value, { shouldValidate: true })}>
                      <SelectTrigger id="installment_frequency" className={errors.installment_frequency ? "border-red-500" : ""}>
                        <SelectValue placeholder="Select frequency" />
                      </SelectTrigger>
                      <SelectContent>
                        {FREQUENCY_OPTIONS.map((opt) => (
                          <SelectItem key={opt.value} value={opt.value}>
                            {opt.label} ({opt.sub})
                          </SelectItem>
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
                  <Alert>
                    <Info className="h-4 w-4" />
                    <AlertDescription>Select a duration{loanType === "installment" ? " and frequency" : ""} to preview the repayment schedule.</AlertDescription>
                  </Alert>
                )}
                </>)}
              </CardContent>
            </Card>
          )}

          {/* ── Step 3: Financial Limits & Disbursement ───────────────── */}
          {currentStep === 3 && (
            <div className="space-y-5">

              {/* Loan Amount Limits */}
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
                      Minimum Amount ({currencySymbol}) <span className="text-red-500">*</span>
                    </Label>
                    <AmountInput
                      id="min_amount"
                     
                      step="0.01"
                      placeholder="e.g., 500"
                      {...register("min_amount", {
                        required: "Minimum amount is required",
                        min: { value: 1, message: "Must be greater than 0" },
                      })}
                      className={errors.min_amount ? "border-red-500" : ""}
                    />
                    <FieldError error={errors.min_amount} />
                  </div>
                  <div className="space-y-2">
                    <Label htmlFor="max_amount" className="flex items-center gap-2">
                      Maximum Amount ({currencySymbol}) <span className="text-red-500">*</span>
                    </Label>
                    <AmountInput
                      id="max_amount"
                     
                      step="0.01"
                      placeholder="e.g., 500000"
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
                      className={errors.max_amount ? "border-red-500" : ""}
                    />
                    <FieldError error={errors.max_amount} />
                  </div>
                </CardContent>
              </Card>

              {/* Disbursement Method */}
              <Card>
                <CardHeader>
                  <CardTitle className="flex items-center gap-2">
                    Disbursement Method
                  </CardTitle>
                  <CardDescription>
                    Controls how much money the client actually receives when the loan is disbursed
                  </CardDescription>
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

              {/* Fee Configuration */}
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
                        <Tag className="h-4 w-4" />
                        Legal Fee (% of principal)
                      </Label>
                      <Input
                        id="legal_fee_rate"
                        type="number"
                        step="0.01"
                        placeholder="Optional"
                        {...register("legal_fee_rate", {
                          min: { value: 0, message: "Legal fee cannot be negative" },
                        })}
                        className={errors.legal_fee_rate ? "border-red-500" : ""}
                      />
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

              {/* Early Repayment Discount */}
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
                          <Calendar className="h-4 w-4" />
                          Days before due date <span className="text-red-500">*</span>
                        </Label>
                        <Input
                          id="early_repayment_threshold_days"
                          type="number"
                          placeholder="e.g., 14"
                          {...register("early_repayment_threshold_days", {
                            required: earlyRepayEnabled ? "Days before the due date is required" : false,
                            min: { value: 1, message: "Must be at least 1 day" },
                          })}
                          className={errors.early_repayment_threshold_days ? "border-red-500" : ""}
                        />
                        <FieldError error={errors.early_repayment_threshold_days} />
                      </div>
                      <div className="space-y-2">
                        <Label htmlFor="early_repayment_rate" className="flex items-center gap-2">
                          <Percent className="h-4 w-4" />
                          Discount off the balance (%) <span className="text-red-500">*</span>
                        </Label>
                        <Input
                          id="early_repayment_rate"
                          type="number"
                          step="0.01"
                          placeholder="e.g., 10"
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
                          className={errors.early_repayment_rate ? "border-red-500" : ""}
                        />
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

          {/* ── Step 8: Status + Full Review ──────────────────────────── */}
          {currentStep === 8 && (
            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2">
                  <Settings className="h-5 w-5 text-brand-primary" />
                  Product Status
                </CardTitle>
                <CardDescription>
                  Control whether this product is available for new applications
                </CardDescription>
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
                  title="Review before creating"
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
                        { label: "Collateral", value: fieldsDraft.rule.collateral_type
                            ? `${fieldsDraft.rule.collateral_type}${fieldsDraft.rule.collateral_required ? " (required)" : ""}${fieldsDraft.rule.collateral_cap ? ", caps the loan" : ""}`
                            : "None" },
                        { label: "Extra fields", value: fieldsDraft.fields.length || "None" },
                        ...(inDuplumApplies ? [{ label: "In duplum cap", value: { statutory: "Statutory (s.44A)", strict: "Strict", off: "Off" }[inDuplum] }] : []),
                        { label: "Penalties", value: penaltyDraft.length ? `${penaltyDraft.length} rule${penaltyDraft.length > 1 ? "s" : ""}` : "Organisation default" },
                        { label: "Agreement clauses", value: agreementDraft.trim() ? "Custom" : "Standard" },
                        { label: "Status", value: isActive ? "Active" : "Inactive" },
                    ] },
                  ]}
                />
              </CardContent>
            </Card>
          )}

        </form>

        {/* ── Steps 5-7: kept as drafts, saved by Create Product ───────────
            Outside the <form> so their own buttons can't submit it. */}
        {currentStep === 5 && (
          <ProductFieldsSection productName={watch("name")} draft={fieldsDraft} onDraftChange={setFieldsDraft} />
        )}
        {currentStep === 6 && (
          <div className="space-y-6">
            <InDuplumSection value={inDuplum} onChange={setInDuplum} />
            <PenaltyRulesSection draft={penaltyDraft} onDraftChange={setPenaltyDraft} />
          </div>
        )}
        {currentStep === 7 && <AgreementTermsSection draft={agreementDraft} onDraftChange={setAgreementDraft} />}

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
            {currentStep < STEPS.length ? (
              <Button type="button" onClick={handleNext} disabled={loading}>
                Next <ChevronRight className="ml-2 h-4 w-4" />
              </Button>
            ) : (
              <Button type="button" size="lg" onClick={handleSubmit(SubmitFormData)} disabled={loading} className="min-w-[200px]">
                {loading ? (
                  <><Loader2 className="mr-2 h-4 w-4 animate-spin" />Creating...</>
                ) : (
                  <>Create Product <ArrowRight className="ml-2 h-4 w-4" /></>
                )}
              </Button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};

export default AddLoanProduct;