// OrganizationSettingsModal.jsx
import React, { useEffect, useState, useRef } from "react";
import { useForm } from "react-hook-form";
import OrganizationSettingsService from "@/services/api/SettingsService";
import GroupService from "@/services/api/GroupService";
import MemberAccountService from "@/services/api/MemberAccountService";
import {
  Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Card, CardContent } from "@/components/ui/card";
import { useTheme } from "@/contexts/theme/ThemeContext";
import { useFeatures } from "@/contexts/features/FeaturesContext";
import {
  Building2, Phone, Palette, Globe, Coins, Scale, UserCheck, Landmark, AlertCircle, CheckCircle, Loader2, ChevronLeft, ChevronRight, Info, Bell, Upload, X, Tags, Gift, Car,
  ChevronDown, Smartphone,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { CLIENT_LANGUAGES, getPhoneProfile, timezoneLabel } from "@/utils/localization";
import { useCountries } from "@/hooks/useCountries";
import LoanClassificationEditor, { sameBands } from "./LoanClassificationEditor";
import LoanSubStatusesCard from "./LoanSubStatusesCard";
import CollateralTypesCard from "./CollateralTypesCard";
import { AmountInput } from "@/components/ui/amount-input";

// ─── Steps ────────────────────────────────────────────────────────────────────
// Governance is split in two: loan rules, and clients (how they join + commissions).
// Maker-checker on actions other than repayments (loans.models.ActionApproval.Kind).
const APPROVAL_ACTIONS = [
  { value: "write_off",           label: "Writing off a loan" },
  { value: "waive_penalty",       label: "Waiving penalties" },
  { value: "charge",              label: "Adding a penalty or fee by hand" },
  { value: "manual_disbursement", label: "Marking a loan as disbursed (cash / bank)" },
  { value: "collateral_sale",     label: "Recording a collateral sale" },
  { value: "collateral_release",  label: "Releasing collateral to the client" },
  { value: "limit_change",        label: "Changing a loan limit or credit score" },
  { value: "rollover",            label: "Rolling a loan over into a new loan" },
];

const STEPS = [
  { id: "organization",  name: "Organization",  icon: Building2 },
  { id: "contact",       name: "Contact",       icon: Phone     },
  { id: "localization",  name: "Localization",  icon: Globe     },
  { id: "financial",     name: "Financial",     icon: Coins     },
  { id: "loans",         name: "Loan Rules",    icon: Scale     },
  // Saves on its own (each sub-status is saved as it's added), so no Save button.
  { id: "statuses",      name: "Loan Statuses", icon: Tags      },
  // Saves on its own too.
  { id: "collateral",    name: "Collateral Types", icon: Car     },
  { id: "clients",       name: "Clients",       icon: UserCheck },
  { id: "cbk",           name: "Regulatory Reports", icon: Landmark },
  { id: "notifications", name: "Notifications", icon: Bell      },
];

// ─── Step bar ─────────────────────────────────────────────────────────────────
// Every step is clickable; each one saves on its own, so there's no order to follow.
const StepBar = ({ steps, currentStep, savedSteps, onSelect }) => (
  <div className="flex items-center overflow-x-auto pb-2 gap-0 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">
    {steps.map((step, index) => {
      const Icon     = step.icon;
      const isActive = currentStep === step.id;
      const isDone   = !isActive && savedSteps.has(step.id);
      return (
        <React.Fragment key={step.id}>
          <button
            type="button"
            onClick={() => onSelect(step.id)}
            aria-current={isActive ? "step" : undefined}
            className="group flex flex-col items-center min-w-[52px] rounded-md focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-primary/40"
          >
            <div className={cn(
              "flex h-7 w-7 items-center justify-center rounded-full border-2 transition-all",
              isDone   && "border-brand-primary bg-brand-primary text-white",
              isActive && "border-brand-primary bg-white text-brand-primary shadow-sm shadow-brand-primary/20",
              !isDone && !isActive && "border-border bg-card text-muted-foreground group-hover:border-brand-primary/50 group-hover:text-brand-primary",
            )}>
              {isDone ? <CheckCircle className="h-3.5 w-3.5" /> : <Icon className="h-3 w-3" />}
            </div>
            <span className={cn(
              "mt-1 text-center text-[9px] font-semibold leading-tight whitespace-nowrap",
              isActive             ? "text-brand-primary" : "",
              isDone               ? "text-brand-primary" : "",
              !isDone && !isActive ? "text-muted-foreground group-hover:text-brand-primary" : "",
            )}>
              {step.name}
            </span>
          </button>
          {index < steps.length - 1 && (
            <div className="mb-4 h-0.5 flex-1 mx-0.5 min-w-[8px] bg-border" />
          )}
        </React.Fragment>
      );
    })}
  </div>
);

// ─── Primitives ───────────────────────────────────────────────────────────────
const SectionHead = ({ icon: Icon, label }) => (
  <div className="flex items-center gap-2 mb-3">
    <Icon className="h-4 w-4 text-brand-primary dark:text-brand-secondary" />
    <h3 className="text-base font-semibold text-foreground">{label}</h3>
  </div>
);

const FieldError = ({ error }) =>
  error ? (
    <p className="flex items-center gap-1 text-xs text-red-600 mt-1">
      <AlertCircle className="h-3 w-3 shrink-0" />{error.message}
    </p>
  ) : null;

const ToggleRow = ({ label, desc, field, watch, setValue }) => (
  <div className="flex items-center justify-between gap-3 px-3 py-2 bg-muted rounded-xl border border-border">
    <div className="min-w-0 flex-1">
      <p className="truncate text-xs font-semibold text-foreground" title={desc}>{label}</p>
    </div>
    <Switch
      checked={!!watch(field)}
      onCheckedChange={(v) => setValue(field, v)}
      className="data-[state=checked]:bg-brand-primary shrink-0"
    />
  </div>
);

// Small heading for a group inside a step.
const SubHead = ({ icon: Icon, children }) => (
  <div className="flex flex-wrap items-baseline gap-x-2 pt-1">
    <p className="flex items-center gap-1.5 text-[11px] font-bold capitalize text-muted-foreground">
      {Icon && <Icon className="h-3.5 w-3.5 text-brand-primary dark:text-brand-secondary" />}{children}
    </p>
  </div>
);

// Pill choices in one row (an option's desc is its hover tooltip).
const Segmented = ({ value, onChange, options }) => (
  <div>
    <div className="flex rounded-lg border border-border bg-muted p-0.5">
      {options.map((o) => (
        <button key={o.value} type="button" onClick={() => onChange(o.value)} title={o.desc}
          className={cn(
            "flex-1 whitespace-nowrap rounded-md px-2 py-1.5 text-xs font-semibold transition-all",
            value === o.value ? "bg-brand-primary text-white shadow-sm" : "text-muted-foreground hover:text-foreground",
          )}>
          {o.label}
        </button>
      ))}
    </div>
  </div>
);

// A compact switch tile with its value box on the right (only while switched on).
// Without children it's a plain switch row in the same style.
// A switchable setting: label + description always visible, and the row
// lights up in brand green when it's on so enabled fees stand out.
const FeeRow = ({ label, desc, field, watch, setValue, prefix, suffix, wide, children }) => {
  const on = !!watch(field);
  return (
    <div className={cn(
      "flex min-h-[64px] items-center gap-3 rounded-xl border px-3.5 py-2.5 transition-colors",
      on ? "border-brand-primary/50 bg-brand-primary/[0.04] dark:border-brand-secondary/50" : "border-border"
    )}>
      <Switch
        checked={on}
        onCheckedChange={(v) => setValue(field, v)}
        className="data-[state=checked]:bg-brand-primary shrink-0"
      />
      <button type="button" onClick={() => setValue(field, !on)} className="min-w-0 flex-1 text-left">
        <p className={cn("text-sm font-semibold", on ? "text-brand-primary dark:text-brand-secondary" : "text-foreground")}>{label}</p>
        {desc && <p className="mt-0.5 text-[11px] leading-snug text-muted-foreground">{desc}</p>}
      </button>
      {children !== undefined && <div className={cn("shrink-0", wide ? "w-44" : "w-32")}>
        {on ? (
          <div className="relative">
            {prefix && <span className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-[11px] font-medium text-muted-foreground">{prefix}</span>}
            {children}
            {suffix && <span className="pointer-events-none absolute right-2.5 top-1/2 -translate-y-1/2 text-[11px] font-medium text-muted-foreground">{suffix}</span>}
          </div>
        ) : (
          <p className="text-right text-[11px] font-medium text-muted-foreground">Off</p>
        )}
      </div>}
    </div>
  );
};

// An amount box with a currency / % picker in front, for FeeRow children.
// Referral target under a commission row: pay the flat amount once per N new
// clients instead of per client. 0 = off. Hidden for a % commission.
const TargetRow = ({ field, amountField, watch, setValue, currency, who }) => {
  const target = Number.parseInt(watch(field), 10) || 0;
  const on = target > 0;
  const amount = Number(watch(amountField) || 0).toLocaleString();
  return (
    <div className="-mt-1 ml-3 flex flex-wrap items-center gap-2 rounded-b-xl border border-t-0 border-border px-3 py-2 text-xs">
      <label className="flex items-center gap-2 cursor-pointer">
        <input type="checkbox" checked={on} className="accent-[var(--brand-primary,#14532d)]"
          onChange={(e) => setValue(field, e.target.checked ? 3 : 0, { shouldDirty: true })} />
        <span className="font-semibold text-foreground">Target</span>
      </label>
      {on ? (
        <span className="flex items-center gap-1.5 text-muted-foreground">
          {currency} {amount} for every
          <Input type="number" min="1" step="1" value={target} className="h-7 w-14 px-2 text-xs"
            onChange={(e) => setValue(field, Math.max(1, Number.parseInt(e.target.value, 10) || 1), { shouldDirty: true })} />
          new clients {who} brings in
        </span>
      ) : (
        <span className="text-muted-foreground">Off: paid for each new client.</span>
      )}
    </div>
  );
};

const AmountWithUnit = ({ register, watch, amountField, typeField, currency, flatPlaceholder, percentPlaceholder, onTypeChange }) => {
  const isPercent = watch(typeField) === "percent";
  const typeReg = register(typeField);
  return (
    <div className="flex h-8 overflow-hidden rounded-md border border-input bg-background focus-within:ring-1 focus-within:ring-ring">
      <div className="relative shrink-0 border-r border-input bg-muted">
        <select aria-label="Amount type"
          className="h-full cursor-pointer appearance-none bg-transparent pl-2 pr-5 text-[11px] font-medium text-foreground outline-none"
          {...typeReg}
          onChange={(e) => { typeReg.onChange(e); onTypeChange?.(e.target.value); }}>
          <option value="flat">{currency}</option>
          <option value="percent">%</option>
        </select>
        <ChevronDown className="pointer-events-none absolute right-1 top-1/2 h-3 w-3 -translate-y-1/2 text-muted-foreground" />
      </div>
      <AmountInput unstyled
        decimals={isPercent ? 2 : 0}
        placeholder={isPercent ? percentPlaceholder : flatPlaceholder}
        className="h-full w-full min-w-0 bg-transparent px-2 text-right text-sm outline-none"
        {...register(amountField, { min: { value: 0, message: "Can't be negative" } })} />
    </div>
  );
};

// ─── Logo uploader with preview ───────────────────────────────────────────────
const LogoUploader = ({ register, setValue, watch }) => {
  const [preview, setPreview] = useState(null);
  const inputRef = useRef(null);

  const handleFile = (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setValue("logo", e.target.files);
    const reader = new FileReader();
    reader.onload = (ev) => setPreview(ev.target.result);
    reader.readAsDataURL(file);
  };

  const clearLogo = () => {
    setPreview(null);
    setValue("logo", null);
    if (inputRef.current) inputRef.current.value = "";
  };

  return (
    <div className="space-y-2">
      <Label className="text-sm">Organization Logo</Label>

      {preview ? (
        /* ── Preview card ── */
        <div className="relative flex items-center gap-4 rounded-xl border-2 border-brand-primary/30 bg-brand-primary/5 p-4">
          <div className="flex h-16 w-16 shrink-0 items-center justify-center rounded-lg border border-border bg-card shadow-sm overflow-hidden">
            <img src={preview} alt="Logo preview" className="max-h-full max-w-full object-contain" />
          </div>
          <div className="flex-1 min-w-0">
            <p className="text-sm font-semibold text-foreground truncate">
              {watch("logo")?.[0]?.name || "logo"}
            </p>
            <p className="text-xs text-muted-foreground mt-0.5">
              {watch("logo")?.[0]?.size
                ? `${(watch("logo")[0].size / 1024).toFixed(1)} KB`
                : ""}
            </p>
            <button
              type="button"
              onClick={() => inputRef.current?.click()}
              className="mt-1.5 text-[11px] font-semibold text-brand-primary underline underline-offset-2"
            >
              Replace
            </button>
          </div>
          <button
            type="button"
            onClick={clearLogo}
            className="absolute top-2 right-2 flex h-6 w-6 items-center justify-center rounded-full bg-muted hover:bg-red-100 hover:text-red-500 transition-colors"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      ) : (
        /* ── Drop zone ── */
        <button
          type="button"
          onClick={() => inputRef.current?.click()}
          className="w-full flex flex-col items-center gap-2 rounded-xl border-2 border-dashed border-border bg-muted py-6 hover:border-brand-primary/40 hover:bg-brand-primary/5 transition-all"
        >
          <Upload className="h-4 w-4 text-brand-primary" />
          <div className="text-center">
            <p className="text-sm font-semibold text-muted-foreground">Click to upload logo</p>
            <p className="text-xs text-muted-foreground mt-0.5">PNG, JPG or SVG · max 2 MB</p>
          </div>
        </button>
      )}

      {/* Hidden input — not registered via register() so we manage it manually */}
      <input
        ref={inputRef}
        type="file"
        accept="image/*"
        className="hidden"
        onChange={handleFile}
      />
    </div>
  );
};

// Decimals arrive as "500.00"; show them as 500 so the value fits its box
// (the backend accepts either). Empty → the default.
const num = (v, fallback) => {
  const raw = v === null || v === undefined || v === "" ? fallback : v;
  const n = Number(raw);
  return Number.isFinite(n) ? String(n) : raw;
};

// ─── Modal ────────────────────────────────────────────────────────────────────
const OrganizationSettingsModal = ({ open, onClose, existingSettings, refresh }) => {
  const {
    register, getValues, reset, trigger,
    watch, setValue, formState: { errors },
  } = useForm();

  const { label, isFeatureEnabled, refreshFeatures, trialEndsAt } = useFeatures();
  // Group lending: the plan makes it available, this switch decides whether the organisation uses it.
  const groupLendingOnPlan = isFeatureEnabled('group_lending');
  const groupLendingSaved = useRef(false);
  const memberLabel    = label('member', 'Member');
  const membersLabel   = label('members', 'Members');

  const [toast,        setToast]        = useState(null);
  const [currentStep,  setCurrentStep]  = useState("organization");
  // CBK reports: Professional and up (plan feature cbk_reporting); the switch below decides whether they're used.
  const cbkOnPlan = isFeatureEnabled('cbk_reporting');
  // Starter has no CBK reports, so it doesn't get the CBK Reports step at all.
  const steps = cbkOnPlan ? STEPS : STEPS.filter((s) => s.id !== "cbk");
  const stepIndex = Math.max(steps.findIndex((s) => s.id === currentStep), 0);
  const [isSubmitting, setIsSubmitting] = useState(false);
  // Steps saved in this session (ticked in the step bar). Anything saved means
  // the page behind the modal reloads its settings when the modal closes.
  const [savedSteps,   setSavedSteps]   = useState(() => new Set());

  useEffect(() => { if (open) { setCurrentStep("organization"); setSavedSteps(new Set()); } }, [open]);

  // Account types a guarantor recovery can take from (besides the Client balance).
  const [accountTypes, setAccountTypes] = useState([]);
  useEffect(() => {
    if (!open) return;
    MemberAccountService.listTypes()
      .then((d) => setAccountTypes(d?.results ?? d ?? []))
      .catch(() => setAccountTypes([]));
  }, [open]);

  const handleClose = () => {
    if (savedSteps.size) refresh();
    onClose();
  };

  const { applyBrand } = useTheme();

  // Country is the one localization choice: currency + symbol, phone format,
  // timezone and language all follow it (backend COUNTRIES via useCountries).
  const countries = useCountries();
  const countryCode = watch("country_code") || existingSettings?.localization?.country_code || "UG";
  const country = countries.find((c) => c.iso === countryCode);
  const currencyCode = country?.currency || existingSettings?.localization?.currency_code || "UGX";
  const phoneExample = getPhoneProfile(country?.phone_code || existingSettings?.localization?.phone_country_code).placeholder;
  const timezones = [...new Set([...countries.map((c) => c.timezone), watch("timezone")].filter(Boolean))].sort();
  const chooseCountry = (iso) => {
    setValue("country_code", iso, { shouldDirty: true });
    const c = countries.find((x) => x.iso === iso);
    if (c) {
      setValue("timezone", c.timezone, { shouldDirty: true });
      setValue("default_language", c.language, { shouldDirty: true });
    }
  };

  const hexaToHex = (color) => {
    if (!color) return color;
    return color.length === 9 ? color.substring(0, 7) : color;
  };

  useEffect(() => {
    if (!open || !existingSettings) return;
    const profile = existingSettings.profile       || {};
    const loc     = existingSettings.localization  || {};
    const fin     = existingSettings.financial     || {};
    const gov     = existingSettings.governance    || {};
    const notif   = existingSettings.notifications || {};

    reset({
      // Organization
      organization_name:         profile.organization_name         || "",
      trading_name:              profile.trading_name              || "",
      registration_number:       profile.registration_number       || "",
      tax_identification_number: profile.tax_identification_number || "",
      // Contact
      primary_email:    profile.primary_email    || "",
      support_email:    profile.support_email    || "",
      primary_phone:    profile.primary_phone    || "",
      support_phone:    profile.support_phone    || "",
      physical_address: profile.physical_address || "",
      postal_address:   profile.postal_address   || "",
      city:             profile.city             || "",
      website:          profile.website          || "",
      notification_from_name:  profile.notification_from_name  || "",
      notification_from_email: profile.notification_from_email || "",
      client_sign_in_url:      profile.client_sign_in_url      || "",
      // Branding
      brand_primary_color:   hexaToHex(profile.brand_primary_color)   || "#194335",
      brand_secondary_color: hexaToHex(profile.brand_secondary_color) || "#9AD147",
      brand_accent_color:    hexaToHex(profile.brand_accent_color)    || "#042C22",
      // Localization
      country_code:     loc.country_code     || "KE",
      timezone:         loc.timezone         || "Africa/Kampala",
      default_language: loc.default_language || "en",
      // Financial
      default_loan_interest_rate: num(fin.default_loan_interest_rate, "12.00"),
      loan_processing_fee:        num(fin.loan_processing_fee, "500"),   // amount or %, per the type below
      loan_processing_fee_type:   fin.loan_processing_fee_type   || "flat",
      membership_registration_fee: num(fin.membership_registration_fee, "0"),   // flat amount
      late_payment_penalty_rate:  num(fin.late_payment_penalty_rate, "2.00"),   // amount or %, per the type below
      late_payment_penalty_type:  fin.late_payment_penalty_type  || "percent",
      penalty_grace_period_days:  fin.penalty_grace_period_days  || 3,
      fiscal_year_start_month:    fin.fiscal_year_start_month    || 1,
      legal_fee_enabled:          fin.legal_fee_enabled          ?? false,
      processing_fee_enabled:     fin.processing_fee_enabled     ?? false,
      registration_fee_enabled:   fin.registration_fee_enabled   ?? false,
      registration_fee_collection:     fin.registration_fee_collection     || "upfront",
      registration_fee_loan_recovery:  fin.registration_fee_loan_recovery  || "deduct",
      registration_fee_loan_placement: fin.registration_fee_loan_placement || "first",
      registration_fee_after_kyc:      fin.registration_fee_after_kyc      ?? false,
      activate_on_registration_fee:    fin.activate_on_registration_fee    ?? false,
      rollover_enabled:           fin.rollover_enabled           ?? false,
      grace_period_enabled:       fin.grace_period_enabled       ?? false,
      guarantor_recovery_enabled:      fin.guarantor_recovery_enabled      ?? false,
      guarantor_recovery_after_days:   fin.guarantor_recovery_after_days   ?? 30,
      guarantor_recovery_account_type: fin.guarantor_recovery_account_type != null ? String(fin.guarantor_recovery_account_type) : "",
      default_legal_fee_rate:     num(fin.default_legal_fee_rate, "0.00"),
      interest_calculation_method: fin.interest_calculation_method || "simple",
      // Governance
      max_loan_amount:  num(gov.max_loan_amount, "1000000.00"),
      // No cap saved = switch off.
      daily_cap_enabled:      gov.daily_disbursement_cap != null,
      daily_disbursement_cap: gov.daily_disbursement_cap != null ? num(gov.daily_disbursement_cap, "") : "",
      limit_disbursement_to_funds: gov.limit_disbursement_to_funds ?? false,
      available_funds: gov.available_funds ?? null,
      min_loan_amount:  num(gov.min_loan_amount, "1000.00"),
      insights_first_loan_cap:        num(gov.insights_first_loan_cap, "50000.00"),
      insights_monthly_interest_rate: num(gov.insights_monthly_interest_rate, "20.00"),
      allow_multiple_active_loans: gov.allow_multiple_active_loans ?? false,
      repayment_allocation_order:  gov.repayment_allocation_order  || "newest",
      spill_over_repayments:       gov.spill_over_repayments       ?? false,
      require_mpesa_code:          gov.require_mpesa_code          ?? false,
      require_repayment_approval:  gov.require_repayment_approval  ?? false,
      count_release_day:           gov.count_release_day           ?? false,
      count_due_date:              gov.count_due_date              ?? false,
      officers_see_own_clients_only: gov.officers_see_own_clients_only ?? false,
      loan_officers_see_branch_loans: gov.loan_officers_see_branch_loans ?? false,
      credit_admins_own_collection_sheet: gov.credit_admins_own_collection_sheet ?? false,
      approval_required_actions:   gov.approval_required_actions   || [],
      approvers_need_second_person: !!gov.approvers_need_second_person,
      cbk_reports_enabled: gov.cbk_reports_enabled ?? false,
      loan_classification: gov.loan_classification?.length ? gov.loan_classification : (gov.loan_classification_default || []),
      allow_self_registration: gov.allow_self_registration ?? true,
      kyc_required_for_activation: gov.kyc_required_for_activation ?? true,
      allow_online_loan_applications: gov.allow_online_loan_applications ?? true,
      group_lending_enabled:   false,   // loaded below from the group lending settings
      // "penalty" | "rollover" | "per_member"
      overdue_strategy: gov.overdue_strategy || "penalty",
      // Commissions
      commission_trigger:          gov.commission_trigger          || "first_loan",
      client_commissions_enabled:  gov.client_commissions_enabled  ?? false,
      client_commission_amount:    num(gov.client_commission_amount, "0.00"),
      client_commission_type:      gov.client_commission_type      || "flat",
      staff_commissions_enabled:   gov.staff_commissions_enabled   ?? false,
      staff_commission_amount:     num(gov.staff_commission_amount, "0.00"),
      staff_commission_type:       gov.staff_commission_type       || "flat",
      client_commission_target:    gov.client_commission_target    ?? 0,
      staff_commission_target:     gov.staff_commission_target     ?? 0,
      staff_monthly_client_target: gov.staff_monthly_client_target ?? 0,
      staff_target_bonus:          num(gov.staff_target_bonus, "0.00"),
      loan_cleared_commission_enabled: gov.loan_cleared_commission_enabled ?? false,
      loan_cleared_commission_amount:  num(gov.loan_cleared_commission_amount, "0.00"),
      loan_cleared_commission_type:    gov.loan_cleared_commission_type    || "flat",
      interest_commission_enabled:     gov.interest_commission_enabled     ?? false,
      interest_commission_percent:     num(gov.interest_commission_percent, "0.00"),
      // Notifications — simple channel on/off
      email_enabled: notif.email_enabled ?? true,
      sms_enabled:   notif.sms_enabled   ?? true,
      client_login_code_required:   notif.client_login_code_required ?? true,
      client_login_code_after_days: notif.client_login_code_after_days ?? 30,
    });
  }, [existingSettings, reset, open]);

  useEffect(() => {
    if (!open || !groupLendingOnPlan) return;
    GroupService.getRules()
      .then((r) => { groupLendingSaved.current = !!r.enabled; setValue("group_lending_enabled", !!r.enabled); })
      .catch(() => {});
  }, [open, groupLendingOnPlan, setValue]);

  const showToast = (type, message) => {
    setToast({ type, message });
    setTimeout(() => setToast(null), type === "error" ? 10000 : 5000);
  };

  const STEP_FIELDS = {
    organization: ["organization_name", "registration_number"],
    contact:      ["primary_email", "primary_phone"],
    localization: ["timezone"],
    financial:    ["default_loan_interest_rate"],
    loans:        ["max_loan_amount", "min_loan_amount", "insights_first_loan_cap", "insights_monthly_interest_rate"],
    clients:      ["client_commission_amount", "staff_commission_amount", "staff_monthly_client_target", "staff_target_bonus", "loan_cleared_commission_amount", "interest_commission_percent"],
  };

  // Which settings sections each step saves. Organization (incl. branding) and
  // Contact are both the profile; Notifications also holds the sender identity.
  // Loan Rules, Clients (incl. commissions) and CBK Reports are all governance.
  const STEP_SECTIONS = {
    organization: ["profile"], contact: ["profile"], localization: ["localization"],
    financial: ["financial"], loans: ["governance"], clients: ["governance"],
    cbk: ["governance"], notifications: ["notifications", "profile"],
  };

  // Back/Next move through the steps this plan shows (no CBK Reports on Starter).
  const goTo = (index) => setCurrentStep(steps[Math.min(Math.max(index, 0), steps.length - 1)].id);

  // Save the current step only: validate its fields, send its section(s).
  const saveStep = async () => {
    if (!STEP_SECTIONS[currentStep]) return;   // Loan Statuses saves each change itself
    const fields = STEP_FIELDS[currentStep] || [];
    if (fields.length && !(await trigger(fields))) return;
    await onSubmit(getValues(), currentStep);
  };

  // backend/settings/api/views/organization_view.py _GATED_SECTION_FIELDS
  // 403s the WHOLE section if a gated field is merely present in the
  // payload, even unchanged. Only include custom_branding fields below
  // when the tenant's plan actually has that feature — otherwise tenants
  // without it can't save the rest of the section.
  const onSubmit = async (data, step) => {
    setIsSubmitting(true);
    try {
      const full = {
        profile: {
          organization_name:         data.organization_name,
          trading_name:              data.trading_name,
          registration_number:       data.registration_number,
          tax_identification_number: data.tax_identification_number,
          primary_email:             data.primary_email,
          support_email:             data.support_email,
          primary_phone:             data.primary_phone,
          support_phone:             data.support_phone,
          physical_address:          data.physical_address,
          postal_address:            data.postal_address,
          city:                      data.city,
          website:                   data.website,
          notification_from_name:    data.notification_from_name  || "",
          notification_from_email:   data.notification_from_email || "",
          client_sign_in_url:        data.client_sign_in_url || "",
          ...(isFeatureEnabled('custom_branding') ? {
            brand_primary_color:   data.brand_primary_color,
            brand_secondary_color: data.brand_secondary_color,
            brand_accent_color:    data.brand_accent_color,
          } : {}),
          ...(isFeatureEnabled('custom_branding') && data.logo?.length > 0 ? { logo: data.logo } : {}),
        },
        localization: {
          country_code:     data.country_code,
          timezone:         data.timezone,
          default_language: data.default_language,
        },
        financial: {
          default_loan_interest_rate: data.default_loan_interest_rate,
          loan_processing_fee:        data.loan_processing_fee,
          loan_processing_fee_type:   data.loan_processing_fee_type,
          membership_registration_fee: data.membership_registration_fee, // flat fee
          late_payment_penalty_rate:  data.late_payment_penalty_rate,
          late_payment_penalty_type:  data.late_payment_penalty_type,
          // An emptied or decimal input would be rejected by the integer field
          penalty_grace_period_days:  Number.parseInt(data.penalty_grace_period_days, 10) || 3,
          fiscal_year_start_month:    data.fiscal_year_start_month,
          legal_fee_enabled:          data.legal_fee_enabled,
          processing_fee_enabled:     data.processing_fee_enabled,
          registration_fee_enabled:   data.registration_fee_enabled,
          registration_fee_collection:     data.registration_fee_collection,
          registration_fee_loan_recovery:  data.registration_fee_loan_recovery,
          registration_fee_loan_placement: data.registration_fee_loan_placement,
          registration_fee_after_kyc:      data.registration_fee_after_kyc,
          activate_on_registration_fee:    data.activate_on_registration_fee,
          rollover_enabled:           data.rollover_enabled,
          grace_period_enabled:       data.grace_period_enabled,
          guarantor_recovery_enabled:      data.guarantor_recovery_enabled,
          guarantor_recovery_after_days:   Number.parseInt(data.guarantor_recovery_after_days, 10) || 30,
          guarantor_recovery_account_type: data.guarantor_recovery_account_type ? Number(data.guarantor_recovery_account_type) : null,
          default_legal_fee_rate:     data.default_legal_fee_rate,
          interest_calculation_method: data.interest_calculation_method,
        },
        governance: {
          max_loan_amount:  data.max_loan_amount,
          daily_disbursement_cap: data.daily_cap_enabled && Number(data.daily_disbursement_cap) > 0
            ? data.daily_disbursement_cap : null,
          limit_disbursement_to_funds: data.limit_disbursement_to_funds,
          min_loan_amount:  data.min_loan_amount,
          insights_first_loan_cap:        data.insights_first_loan_cap,
          insights_monthly_interest_rate: data.insights_monthly_interest_rate,
          overdue_strategy: data.overdue_strategy,
          allow_multiple_active_loans: data.allow_multiple_active_loans,
          repayment_allocation_order:  data.repayment_allocation_order,
          spill_over_repayments:       data.spill_over_repayments,
          require_mpesa_code:          data.require_mpesa_code,
          require_repayment_approval:  data.require_repayment_approval,
          count_release_day:           data.count_release_day,
          count_due_date:              !!data.count_due_date,
          officers_see_own_clients_only: data.officers_see_own_clients_only,
          loan_officers_see_branch_loans: data.loan_officers_see_branch_loans,
          credit_admins_own_collection_sheet: data.credit_admins_own_collection_sheet,
          approval_required_actions:   data.approval_required_actions || [],
          approvers_need_second_person: !!data.approvers_need_second_person,
          cbk_reports_enabled: data.cbk_reports_enabled,
          // Unchanged from CBK's = store nothing, so the default keeps applying.
          loan_classification: sameBands(data.loan_classification, existingSettings?.governance?.loan_classification_default)
            ? [] : data.loan_classification,
          allow_self_registration: data.allow_self_registration,
          kyc_required_for_activation: data.kyc_required_for_activation,
          allow_online_loan_applications: data.allow_online_loan_applications,
          commission_trigger:          data.commission_trigger,
          client_commissions_enabled:  data.client_commissions_enabled,
          client_commission_amount:    data.client_commission_amount || "0",
          client_commission_type:      data.client_commission_type,
          staff_commissions_enabled:   data.staff_commissions_enabled,
          staff_commission_amount:     data.staff_commission_amount || "0",
          staff_commission_type:       data.staff_commission_type,
          // A target only works with a flat amount.
          client_commission_target:    data.client_commission_type === "flat" ? (Number.parseInt(data.client_commission_target, 10) || 0) : 0,
          staff_commission_target:     data.staff_commission_type === "flat" ? (Number.parseInt(data.staff_commission_target, 10) || 0) : 0,
          staff_monthly_client_target: Number.parseInt(data.staff_monthly_client_target, 10) || 0,
          staff_target_bonus:          data.staff_target_bonus || "0",
          loan_cleared_commission_enabled: data.loan_cleared_commission_enabled,
          loan_cleared_commission_amount:  data.loan_cleared_commission_amount || "0",
          loan_cleared_commission_type:    data.loan_cleared_commission_type,
          interest_commission_enabled:     data.interest_commission_enabled,
          interest_commission_percent:     data.interest_commission_percent || "0",
        },
        notifications: {
          email_enabled: data.email_enabled,
          sms_enabled:   data.sms_enabled,
          client_login_code_required:   !!data.client_login_code_required,
          // Whole days, 1–365 (the backend validates the same range).
          client_login_code_after_days: Math.min(365, Math.max(1, Number.parseInt(data.client_login_code_after_days, 10) || 30)),
        },
      };
      const payload = Object.fromEntries(STEP_SECTIONS[step].map((section) => [section, full[section]]));

      await OrganizationSettingsService.updateSettings(payload);

      // CBK reports and commissions show or hide menu items.
      if (step === "cbk" || step === "clients") refreshFeatures?.();

      if (step === "clients" && groupLendingOnPlan && data.group_lending_enabled !== groupLendingSaved.current) {
        await GroupService.updateRules({ enabled: data.group_lending_enabled });
        groupLendingSaved.current = data.group_lending_enabled;
        refreshFeatures?.();   // shows or hides Groups in the menu
      }

      // Currency, phone format and dates across the app follow the new market.
      if (STEP_SECTIONS[step].includes("localization")) {
        window.dispatchEvent(new Event("localization:changed"));
      }

      // Re-inject brand CSS variables immediately — no reload needed
      if (step === "organization" && isFeatureEnabled('custom_branding')) {
        applyBrand({
          primary:   data.brand_primary_color,
          secondary: data.brand_secondary_color,
          accent:    data.brand_accent_color,
        });
      }

      setSavedSteps((prev) => new Set(prev).add(step));
      showToast("success", `${STEPS.find((s) => s.id === step)?.name} settings saved`);
    } catch (err) {
      const msg =
        err.response?.data?.message ||
        err.response?.data?.error   ||
        (err.response?.data?.errors ? JSON.stringify(err.response.data.errors) : null) ||
        err.message ||
        "Failed to update settings";
      showToast("error", msg);
    } finally {
      setIsSubmitting(false);
    }
  };

  if (!open) return null;

  return (
    <Dialog open={open} onOpenChange={(isOpen) => { if (!isOpen) handleClose(); }}>
      {/* Wide enough for all the steps; the grid column is capped at the dialog's width
          (minmax(0,1fr)), so on narrower screens the step bar scrolls instead of
          pushing the content past the right edge. */}
      <DialogContent className="w-[95vw] max-w-6xl grid-cols-[minmax(0,1fr)] max-h-[90vh] overflow-y-auto overflow-x-hidden [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">

        {/* Toast */}
        {toast && (
          <div className="fixed top-4 right-4 z-[100]">
            <Alert className={cn(
              "flex items-center gap-3 shadow-lg max-w-md border rounded-xl",
              toast.type === "success"
                ? "bg-card border-l-4 border-l-brand-primary border-border"
                : "bg-card border-l-4 border-l-red-500 border-border",
            )}>
              {toast.type === "success"
                ? <CheckCircle className="h-4 w-4 text-brand-primary shrink-0" />
                : <AlertCircle className="h-4 w-4 text-red-500 shrink-0" />}
              <AlertDescription className="text-sm text-foreground font-medium">
                {toast.message}
              </AlertDescription>
            </Alert>
          </div>
        )}

        <DialogHeader>
          <DialogTitle className="text-xl font-bold text-foreground">Organization Settings</DialogTitle>
          <DialogDescription className="sr-only">
            Configure your organization's details and preferences
          </DialogDescription>
        </DialogHeader>

        <Card className="border border-border mt-3">
          <CardContent className="pt-3 pb-2 px-3">
            <StepBar steps={steps} currentStep={currentStep} savedSteps={savedSteps} onSelect={setCurrentStep} />
          </CardContent>
        </Card>

        <form onSubmit={(e) => { e.preventDefault(); saveStep(); }} className="space-y-4 mt-3">

          {/* ── Step 1: Organization ── */}
          {currentStep === "organization" && (
            <Card className="border border-border">
              <CardContent className="p-4 space-y-4">
                <SectionHead icon={Building2} label="Organization Details" />
                <div className="grid gap-4 md:grid-cols-2">
                  <div className="space-y-1.5">
                    <Label className="text-sm">Legal Name <span className="text-red-500">*</span></Label>
                    <Input placeholder="e.g., ABC Microfinance Ltd" className={cn("h-10", errors.organization_name && "border-red-500")}
                      {...register("organization_name", { required: "Organization name is required" })} />
                    <FieldError error={errors.organization_name} />
                  </div>
                  <div className="space-y-1.5">
                    <Label className="text-sm">Trading Name</Label>
                    <Input placeholder="Display name (optional)" className="h-10" {...register("trading_name")} />
                  </div>
                  <div className="space-y-1.5">
                    <Label className="text-sm">Registration Number <span className="text-red-500">*</span></Label>
                    <Input placeholder="Business registration #" className={cn("h-10", errors.registration_number && "border-red-500")}
                      {...register("registration_number", { required: "Registration number is required" })} />
                    <FieldError error={errors.registration_number} />
                  </div>
                  <div className="space-y-1.5">
                    <Label className="text-sm">TIN / VAT Number</Label>
                    <Input placeholder="Tax ID (optional)" className="h-10" {...register("tax_identification_number")} />
                  </div>
                </div>

                {/* Branding lives on the Organization step (same profile section, saved together). */}
                <div className="border-t border-border pt-4 space-y-4">
                  <SectionHead icon={Palette} label="Brand Identity" />
                  <div className="grid gap-4 md:grid-cols-3">
                    {[
                      { id: "brand_primary_color",   label: "Primary Color",   placeholder: "#194335" },
                      { id: "brand_secondary_color", label: "Secondary Color", placeholder: "#9AD147" },
                      { id: "brand_accent_color",    label: "Accent Color",    placeholder: "#042C22" },
                    ].map(({ id, label, placeholder }) => (
                      <div key={id} className="space-y-1.5">
                        <Label className="text-sm">{label}</Label>
                        <div className="flex gap-2">
                          <Input type="color" className="h-10 w-14 p-1 cursor-pointer" {...register(id)} />
                          <Input type="text" value={watch(id) || ""} onChange={(e) => setValue(id, e.target.value)}
                            className="h-10 flex-1 font-mono text-sm" placeholder={placeholder} />
                        </div>
                      </div>
                    ))}
                  </div>
                  <LogoUploader register={register} setValue={setValue} watch={watch} />
                </div>
              </CardContent>
            </Card>
          )}

          {/* ── Step 2: Contact ── */}
          {currentStep === "contact" && (
            <Card className="border border-border">
              <CardContent className="p-4 space-y-4">
                <SectionHead icon={Phone} label="Contact Information" />
                <div className="grid gap-4 md:grid-cols-2">
                  <div className="space-y-1.5">
                    <Label className="text-sm">Primary Email <span className="text-red-500">*</span></Label>
                    <Input type="email" placeholder="contact@organization.com" className={cn("h-10", errors.primary_email && "border-red-500")}
                      {...register("primary_email", { required: "Primary email is required", pattern: { value: /^[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}$/i, message: "Invalid email" } })} />
                    <FieldError error={errors.primary_email} />
                  </div>
                  <div className="space-y-1.5">
                    <Label className="text-sm">Support Email</Label>
                    <Input type="email" placeholder="support@organization.com" className="h-10" {...register("support_email")} />
                  </div>
                  <div className="space-y-1.5">
                    <Label className="text-sm">Primary Phone <span className="text-red-500">*</span></Label>
                    <Input placeholder={phoneExample} className={cn("h-10", errors.primary_phone && "border-red-500")}
                      {...register("primary_phone", { required: "Primary phone is required" })} />
                    <FieldError error={errors.primary_phone} />
                  </div>
                  <div className="space-y-1.5">
                    <Label className="text-sm">Support Phone</Label>
                    <Input placeholder={phoneExample} className="h-10" {...register("support_phone")} />
                  </div>
                  <div className="space-y-1.5">
                    <Label className="text-sm">Physical Address</Label>
                    <Input placeholder="Street address, building, floor" className="h-10" {...register("physical_address")} />
                  </div>
                  <div className="space-y-1.5">
                    <Label className="text-sm">Website</Label>
                    <Input placeholder="www.organization.com" className="h-10" {...register("website")} />
                  </div>
                  <div className="space-y-1.5">
                    <Label className="text-sm">City</Label>
                    <Input placeholder="e.g. Kampala" className="h-10" {...register("city")} />
                  </div>
                  <div className="space-y-1.5">
                    <Label className="text-sm">Country</Label>
                    <div className="flex h-10 items-center justify-between rounded-md border border-input bg-muted/40 px-3 text-sm">
                      <span>{country?.name || existingSettings?.localization?.country_name || "—"}</span>
                      <button type="button" onClick={() => setCurrentStep("localization")}
                        className="text-xs font-medium text-brand-primary hover:underline dark:text-brand-secondary">
                        Change in Localization
                      </button>
                    </div>
                  </div>
                </div>
              </CardContent>
            </Card>
          )}

          {/* ── Step 4: Localization ── */}
          {currentStep === "localization" && (
            <Card className="border border-border">
              <CardContent className="p-4 space-y-4">
                <SectionHead icon={Globe} label="Localization Settings" />
                <div className="grid gap-4 md:grid-cols-2">
                  <div className="space-y-1.5 md:col-span-2">
                    <Label className="text-sm">Country <span className="text-red-500">*</span></Label>
                    <select className="flex h-10 w-full rounded-md border border-input bg-background px-3 py-2 text-sm"
                      value={countryCode} onChange={(e) => chooseCountry(e.target.value)}>
                      {countries.map((c) => (
                        <option key={c.iso} value={c.iso}>{c.name} — {c.currency} ({c.symbol})</option>
                      ))}
                    </select>
                  </div>
                  <div className="space-y-1.5">
                    <Label className="text-sm">Timezone</Label>
                    <select className="flex h-10 w-full rounded-md border border-input bg-background px-3 py-2 text-sm"
                      value={watch("timezone") || ""} onChange={(e) => setValue("timezone", e.target.value, { shouldDirty: true })}>
                      {timezones.map((tz) => <option key={tz} value={tz}>{timezoneLabel(tz)}</option>)}
                    </select>
                  </div>
                  <div className="space-y-1.5">
                    <Label className="text-sm">Default Language</Label>
                    <select className="flex h-10 w-full rounded-md border border-input bg-background px-3 py-2 text-sm" {...register("default_language")}>
                      {CLIENT_LANGUAGES.map((l) => <option key={l.code} value={l.code}>{l.label}</option>)}
                    </select>
                    <p className="text-xs text-muted-foreground">Your clients' main language, kept on record. The app itself is in English.</p>
                  </div>
                </div>
              </CardContent>
            </Card>
          )}

          {/* ── Financial ── */}
          {currentStep === "financial" && (
            <Card className="border border-border">
              <CardContent className="p-4 space-y-3">
                <SectionHead icon={Coins} label="Financial Configuration" />
                <div className="grid gap-3 md:grid-cols-3">
                  <div className="space-y-1">
                    <Label className="text-xs">Default Interest Rate (%) <span className="text-red-500">*</span></Label>
                    <Input type="number" step="0.01" placeholder="12.00"
                      className={cn("h-9", errors.default_loan_interest_rate && "border-red-500")}
                      {...register("default_loan_interest_rate", {
                        required: "Loan interest rate is required",
                        max: { value: 1000, message: "Must be 1000 or less" },
                      })} />
                    <FieldError error={errors.default_loan_interest_rate} />
                  </div>
                  <div className="space-y-1">
                    <Label className="text-xs">Late Payment Penalty</Label>
                    <div className="[&>div]:h-9">
                      <AmountWithUnit register={register} watch={watch}
                        amountField="late_payment_penalty_rate" typeField="late_payment_penalty_type"
                        currency={currencyCode} flatPlaceholder="500" percentPlaceholder="2" />
                    </div>
                  </div>
                  <div className="space-y-1">
                    <Label className="text-xs">Interest Method</Label>
                    <Segmented value={watch("interest_calculation_method")} onChange={(v) => setValue("interest_calculation_method", v)}
                      options={[
                        { value: "simple", label: "Flat", desc: "Charged once on the full principal." },
                        { value: "reducing_balance", label: "Reducing", desc: "Charged on the remaining balance each instalment." },
                      ]} />
                  </div>
                </div>

                <SubHead hint="Off = not charged.">Fees &amp; Grace Period</SubHead>
                <div className="grid gap-2 md:grid-cols-2">
                  <FeeRow label="Legal / Chattel Fee" desc="% of principal."
                    field="legal_fee_enabled" watch={watch} setValue={setValue} suffix="%">
                    <Input type="number" step="0.01" placeholder="0.00" className="h-8 pr-7 text-right"
                      {...register("default_legal_fee_rate")} />
                  </FeeRow>
                  <FeeRow label="Processing Fee"
                    desc="Per loan."
                    field="processing_fee_enabled" watch={watch} setValue={setValue} wide>
                    <AmountWithUnit register={register} watch={watch}
                      amountField="loan_processing_fee" typeField="loan_processing_fee_type"
                      currency={currencyCode} flatPlaceholder="500" percentPlaceholder="2" />
                  </FeeRow>
                  <FeeRow label="Registration / Acquisition Fee" desc="One-time, per new client."
                    field="registration_fee_enabled" watch={watch} setValue={setValue} prefix={currencyCode}>
                    <AmountInput step="1" placeholder="0" className="h-8 pl-11 text-right"
                      {...register("membership_registration_fee")} />
                  </FeeRow>
                  <FeeRow label="Overdue Grace Period" desc="Days before a loan counts as overdue."
                    field="grace_period_enabled" watch={watch} setValue={setValue} suffix="days">
                    <Input type="number" min="0" max="30" step="1" placeholder="3" className="h-8 pr-11 text-right"
                      {...register("penalty_grace_period_days")} />
                  </FeeRow>
                </div>
                {watch("registration_fee_enabled") && (
                  <div className="rounded-lg border border-border p-3 space-y-3">
                    <div className="space-y-1.5">
                      <Label className="text-xs">How can clients pay the registration fee?</Label>
                      <Segmented value={watch("registration_fee_collection")}
                        onChange={(v) => setValue("registration_fee_collection", v, { shouldDirty: true })}
                        options={[
                          { value: "upfront", label: "Upfront only", desc: "Paid before the client is activated." },
                          { value: "loan", label: "Through first loan", desc: "Activate now; the first loan carries the fee." },
                          { value: "either", label: "Either", desc: "Staff choose per client at registration." },
                        ]} />
                    </div>
                    {watch("registration_fee_collection") !== "loan" && (
                      <div className="grid gap-2 md:grid-cols-2 border-t border-border pt-3">
                        <ToggleRow label="Fee Only After KYC"
                          desc="Staff can't record it, and mobile money payments wait on Unmatched, until KYC is verified."
                          field="registration_fee_after_kyc" watch={watch} setValue={setValue} />
                        <ToggleRow label="Paying the Fee Activates the Client"
                          desc="The payment that clears the fee activates the client and sends their login."
                          field="activate_on_registration_fee" watch={watch} setValue={setValue} />
                      </div>
                    )}
                    {watch("registration_fee_collection") !== "upfront" && (
                      <div className="grid gap-3 md:grid-cols-2 border-t border-border pt-3">
                        <div className="space-y-1.5">
                          <Label className="text-xs">On net-payout products</Label>
                          <Segmented value={watch("registration_fee_loan_recovery")}
                            onChange={(v) => setValue("registration_fee_loan_recovery", v, { shouldDirty: true })}
                            options={[
                              { value: "deduct", label: "Deduct from payout", desc: "Income when the loan goes out." },
                              { value: "repay", label: "Add to repayment", desc: "Income as the client repays it." },
                            ]} />
                          <p className="text-[11px] text-muted-foreground">Full-payout products always add it to the repayment.</p>
                        </div>
                        <div className="space-y-1.5">
                          <Label className="text-xs">When repaid, collect it with</Label>
                          <Segmented value={watch("registration_fee_loan_placement")}
                            onChange={(v) => setValue("registration_fee_loan_placement", v, { shouldDirty: true })}
                            options={[
                              { value: "first", label: "First installment", desc: "Collected early, clear to the client." },
                              { value: "spread", label: "All installments", desc: "Split evenly across the loan." },
                            ]} />
                        </div>
                      </div>
                    )}
                  </div>
                )}
                <div className="grid gap-2 md:grid-cols-3">
                  <FeeRow label="Loan Rollover"
                    desc="Roll a balance into a new loan."
                    field="rollover_enabled" watch={watch} setValue={setValue} />
                  <FeeRow label="Daily Disbursement Limit" desc="Max paid out per day."
                    field="daily_cap_enabled" watch={watch} setValue={setValue} prefix={currencyCode}>
                    <AmountInput step="1" min="0" placeholder="500000" className="h-8 pl-11 text-right"
                      {...register("daily_disbursement_cap")} />
                  </FeeRow>
                  <FeeRow label="Only Lend Available Funds"
                    desc={watch("available_funds") == null
                      ? "Needs Accounting on."
                      : `Available: ${currencyCode} ${Number(watch("available_funds")).toLocaleString()}`}
                    field="limit_disbursement_to_funds" watch={watch} setValue={setValue} />
                </div>
                <div className="grid gap-2 md:grid-cols-2">
                  <FeeRow label="Guarantor Recovery"
                    desc="Pay an installment this many days overdue from the guarantor's account."
                    field="guarantor_recovery_enabled" watch={watch} setValue={setValue} suffix="days">
                    <Input type="number" min="1" max="365" step="1" placeholder="30" className="h-8 pr-11 text-right"
                      {...register("guarantor_recovery_after_days")} />
                  </FeeRow>
                  {watch("guarantor_recovery_enabled") && (
                    <div className="space-y-1 rounded-xl border border-border px-3.5 py-2.5">
                      <Label className="text-xs">Take from the guarantor's</Label>
                      <select className="flex h-9 w-full rounded-md border border-input bg-background px-3 text-sm"
                        value={watch("guarantor_recovery_account_type") ?? ""}
                        onChange={(e) => setValue("guarantor_recovery_account_type", e.target.value, { shouldDirty: true })}>
                        <option value="">Client balance</option>
                        {accountTypes.filter((t) => t.is_active || String(t.id) === watch("guarantor_recovery_account_type")).map((t) => (
                          <option key={t.id} value={String(t.id)}>{t.name} ({t.code})</option>
                        ))}
                      </select>
                      <p className="text-[11px] leading-snug text-muted-foreground">
                        Only guarantors who are clients. Up to the amount they guaranteed. Both sides get an SMS, and the loan agreement states it.
                      </p>
                    </div>
                  )}
                </div>
              </CardContent>
            </Card>
          )}

          {/* ── Loan Rules ── */}
          {currentStep === "loans" && (
            <Card className="border border-border">
              <CardContent className="p-4 space-y-3">
                <SectionHead icon={Scale} label="Loan Rules" />
                <div className="grid gap-3 grid-cols-2 md:grid-cols-4">
                  <div className="space-y-1">
                    <Label className="text-xs">Maximum Loan</Label>
                    <AmountInput step="0.01" placeholder="1000000.00"
                      className={cn("h-9", errors.max_loan_amount && "border-red-500")}
                      {...register("max_loan_amount", { required: "Maximum loan amount is required" })} />
                    <FieldError error={errors.max_loan_amount} />
                  </div>
                  <div className="space-y-1">
                    <Label className="text-xs">Minimum Loan</Label>
                    <AmountInput step="0.01" placeholder="1000.00"
                      className={cn("h-9", errors.min_loan_amount && "border-red-500")}
                      {...register("min_loan_amount", { required: "Minimum loan amount is required" })} />
                    <FieldError error={errors.min_loan_amount} />
                  </div>
                  <div className="space-y-1">
                    <Label className="text-xs">AI First Loan Cap</Label>
                    <AmountInput step="500" min="1000" placeholder="50000.00"
                      className={cn("h-9", errors.insights_first_loan_cap && "border-red-500")}
                      {...register("insights_first_loan_cap", {
                        required: "First loan cap is required",
                        min: { value: 1000, message: "Must be at least 1,000" },
                      })} />
                    <FieldError error={errors.insights_first_loan_cap} />
                  </div>
                  <div className="space-y-1">
                    <Label className="text-xs">AI Monthly Interest (%)</Label>
                    <Input type="number" step="0.5" min="0" max="100" placeholder="20"
                      className={cn("h-9", errors.insights_monthly_interest_rate && "border-red-500")}
                      {...register("insights_monthly_interest_rate", {
                        required: "Interest rate is required",
                        min: { value: 0, message: "Can't be negative" },
                        max: { value: 100, message: "Must be 100 or less" },
                      })} />
                    <FieldError error={errors.insights_monthly_interest_rate} />
                  </div>
                </div>

                <div className="grid gap-3 md:grid-cols-2">
                  <ToggleRow label="Approve Repayments by Staff"
                    desc="Staff entries wait. Automatic payments post themselves."
                    field="require_repayment_approval" watch={watch} setValue={setValue} />
                  <ToggleRow label="Transaction Code Required"
                    desc="For mobile money repayments and payouts staff record."
                    field="require_mpesa_code" watch={watch} setValue={setValue} />
                  <ToggleRow label="Allow Multiple Active Loans"
                    desc="Off: one open loan per client."
                    field="allow_multiple_active_loans" watch={watch} setValue={setValue} />
                  <ToggleRow label="Count the Release Day"
                    desc="15 days from 20 Nov: due 4 Dec, not 5."
                    field="count_release_day" watch={watch} setValue={setValue} />
                  <ToggleRow label="Count the Due Date"
                    desc="Due 26 Nov: 7 days past due on 2 Dec, not 6."
                    field="count_due_date" watch={watch} setValue={setValue} />
                </div>
                <div className="rounded-xl border border-border p-3 space-y-2">
                  <p className="text-xs font-semibold text-foreground">Other actions that need a second person</p>
                  <div className="grid gap-1.5 sm:grid-cols-2">
                    {APPROVAL_ACTIONS.map((a) => {
                      const list = watch("approval_required_actions") || [];
                      const on = list.includes(a.value);
                      return (
                        <label key={a.value} className="flex items-start gap-2 text-xs cursor-pointer">
                          <input type="checkbox" checked={on} className="mt-0.5 accent-[var(--brand-primary,#14532d)]"
                            onChange={() => setValue("approval_required_actions", on ? list.filter((x) => x !== a.value) : [...list, a.value], { shouldDirty: true })} />
                          <span>{a.label}</span>
                        </label>
                      );
                    })}
                  </div>
                  <label className="flex items-start gap-2 border-t border-border pt-2 text-xs cursor-pointer">
                    <input type="checkbox" className="mt-0.5 accent-[var(--brand-primary,#14532d)]"
                      checked={!!watch("approvers_need_second_person")}
                      onChange={(e) => setValue("approvers_need_second_person", e.target.checked, { shouldDirty: true })} />
                    <span>
                      <span className="font-semibold text-foreground">No self-approval.</span>{" "}
                      Approvers and admins also send these for approval, and someone else must approve. With only one approver, theirs go straight through.
                    </span>
                  </label>
                </div>

                {watch("allow_multiple_active_loans") && (
                  <div className="grid gap-3 rounded-xl border border-border p-3 md:grid-cols-2">
                    <div className="space-y-1">
                      <Label className="text-xs">Payment by ID number goes to</Label>
                      <Segmented value={watch("repayment_allocation_order")} onChange={(v) => setValue("repayment_allocation_order", v)}
                        options={[
                          { value: "newest", label: "Newest", desc: "Newest loan first." },
                          { value: "oldest", label: "Oldest", desc: "Oldest loan first." },
                          { value: "most_overdue", label: "Most overdue", desc: "Most overdue loan first." },
                        ]} />
                    </div>
                    <div className="flex items-start justify-between gap-3">
                      <div>
                        <p className="text-xs font-semibold text-foreground">Carry extra to other loans</p>
                      </div>
                      <Switch checked={!!watch("spill_over_repayments")} onCheckedChange={(v) => setValue("spill_over_repayments", v)}
                        className="data-[state=checked]:bg-brand-primary shrink-0" />
                    </div>
                  </div>
                )}

                <div className="space-y-1">
                  <Label className="text-xs">
                    Overdue loans,{" "}
                    <button type="button" onClick={() => setCurrentStep("financial")} className="font-bold text-brand-primary underline underline-offset-2">
                      {watch("grace_period_enabled")
                        ? `after the ${watch("penalty_grace_period_days") || 3}-day grace period`
                        : "from the day after the due date (no grace period)"}
                    </button>
                  </Label>
                  <Segmented value={watch("overdue_strategy")} onChange={(v) => setValue("overdue_strategy", v)}
                    options={[
                      { value: "penalty", label: "Auto-penalty", desc: watch("late_payment_penalty_type") === "flat"
                        ? `${currencyCode} ${Number(watch("late_payment_penalty_rate") || 0).toLocaleString()} penalty added to the overdue instalment.`
                        : `${watch("late_payment_penalty_rate") || "0"}% penalty added to the overdue instalment.` },
                      { value: "rollover", label: "Auto-rollover", desc: "The overdue balance rolls into a new loan." },
                      { value: "per_member", label: `Per ${memberLabel.toLowerCase()}`, desc: `Chosen on each ${memberLabel.toLowerCase()}'s page.` },
                    ]} />
                </div>
              </CardContent>
            </Card>
          )}

          {/* ── Loan Statuses: the organisation's own sub-statuses ── */}
          {currentStep === "statuses" && (
            <Card className="border border-border">
              <CardContent className="p-4 space-y-3">
                <SectionHead icon={Tags} label="Loan Statuses" />
                <LoanSubStatusesCard showTitle={false} />
              </CardContent>
            </Card>
          )}

          {/* ── Collateral types and their fields ── */}
          {currentStep === "collateral" && (
            <Card className="border border-border">
              <CardContent className="p-4 space-y-3">
                <SectionHead icon={Car} label="Collateral Types" />
                <CollateralTypesCard />
              </CardContent>
            </Card>
          )}

          {/* ── Clients: how new clients join, and commissions ── */}
          {currentStep === "clients" && (() => {
            const cur = currencyCode;
            const money = (v) => `${cur} ${Number(v || 0).toLocaleString()}`;
            const clientOn = !!watch("client_commissions_enabled");
            const staffOn = !!watch("staff_commissions_enabled");
            const target = Number.parseInt(watch("staff_monthly_client_target"), 10) || 0;
            const bonus = Number(watch("staff_target_bonus") || 0);
            const perClient = Number(watch("staff_commission_amount") || 0);
            // A % commission is a share of the first loan, so it only works with the first-loan trigger.
            const anyPercent = (clientOn && watch("client_commission_type") === "percent")
              || (staffOn && watch("staff_commission_type") === "percent");
            const onCommissionType = (v) => { if (v === "percent") setValue("commission_trigger", "first_loan"); };
            return (
              <Card className="border border-border">
                <CardContent className="p-4 space-y-3">
                  <SectionHead icon={UserCheck} label={`${membersLabel} & Commissions`} />
                  {/* Two columns: who can join and see what (left), commissions (right). */}
                  <div className="grid gap-x-6 gap-y-3 md:grid-cols-2 items-start">
                  <div className="space-y-2">
                    <SubHead icon={UserCheck}>{membersLabel}</SubHead>
                    <ToggleRow label="Self-Registration"
                      desc="Public sign-up link and USSD."
                      field="allow_self_registration" watch={watch} setValue={setValue} />
                    <ToggleRow label="KYC Before Activation"
                      desc="Off = activate without marking KYC verified."
                      field="kyc_required_for_activation" watch={watch} setValue={setValue} />
                    <ToggleRow label="Online Loan Applications"
                      desc="From the web portal, as Pending."
                      field="allow_online_loan_applications" watch={watch} setValue={setValue} />
                    {groupLendingOnPlan ? (
                      <ToggleRow label="Group Lending" desc="Groups guarantee members' loans."
                        field="group_lending_enabled" watch={watch} setValue={setValue} />
                    ) : (
                      <div className="px-3 py-2 bg-muted rounded-xl border border-border">
                        <p className="text-xs font-semibold text-foreground">Group Lending</p>
                        <p className="text-[11px] text-muted-foreground leading-snug">
                          {trialEndsAt ? "Not in trial · " : ""}Professional+
                        </p>
                      </div>
                    )}
                    <ToggleRow label="Loan officers see only their own clients"
                      desc={`Each officer sees the ${membersLabel.toLowerCase()} they manage. Set it on the ${memberLabel.toLowerCase()}'s page.`}
                      field="officers_see_own_clients_only" watch={watch} setValue={setValue} />
                    <ToggleRow label="Loan officers see all loans in their branch"
                      desc="Off: each loan officer sees only the loans assigned to them. Branch managers always see their whole branch."
                      field="loan_officers_see_branch_loans" watch={watch} setValue={setValue} />
                    <ToggleRow label="Credit admins collect only their own loans"
                      desc="Their collection sheets list only the loans assigned to them."
                      field="credit_admins_own_collection_sheet" watch={watch} setValue={setValue} />
                  </div>

                  <div className="space-y-2">
                    <SubHead icon={Gift} hint={`Flat amount, or % of the new ${memberLabel.toLowerCase()}'s first loan.`}>Commissions</SubHead>
                    <FeeRow label={`${membersLabel} earn for referrals`} desc="Shown in their portal and app."
                      field="client_commissions_enabled" watch={watch} setValue={setValue} wide>
                      <AmountWithUnit register={register} watch={watch}
                        amountField="client_commission_amount" typeField="client_commission_type"
                        currency={cur} flatPlaceholder="200" percentPlaceholder="1" onTypeChange={onCommissionType} />
                    </FeeRow>
                    {clientOn && watch("client_commission_type") !== "percent" && (
                      <TargetRow field="client_commission_target" amountField="client_commission_amount"
                        watch={watch} setValue={setValue} currency={cur} who={`the ${memberLabel.toLowerCase()}`} />
                    )}
                    <FeeRow label="Staff earn for new clients" desc="Whoever brought them in."
                      field="staff_commissions_enabled" watch={watch} setValue={setValue} wide>
                      <AmountWithUnit register={register} watch={watch}
                        amountField="staff_commission_amount" typeField="staff_commission_type"
                        currency={cur} flatPlaceholder="200" percentPlaceholder="1" onTypeChange={onCommissionType} />
                    </FeeRow>
                    {staffOn && watch("staff_commission_type") !== "percent" && (
                      <TargetRow field="staff_commission_target" amountField="staff_commission_amount"
                        watch={watch} setValue={setValue} currency={cur} who="the staff member" />
                    )}
                    <FeeRow label="Staff earn when a loan is cleared" desc="Whoever the loan is assigned to, once it's fully repaid."
                      field="loan_cleared_commission_enabled" watch={watch} setValue={setValue} wide>
                      <AmountWithUnit register={register} watch={watch}
                        amountField="loan_cleared_commission_amount" typeField="loan_cleared_commission_type"
                        currency={cur} flatPlaceholder="250" percentPlaceholder="1" />
                    </FeeRow>
                    <FeeRow label="Staff earn on interest collected"
                      desc="A % of the interest in every repayment, credited to whoever the loan is assigned to as soon as it's paid."
                      field="interest_commission_enabled" watch={watch} setValue={setValue} suffix="%">
                      <Input type="number" step="0.01" min="0" max="100" placeholder="10" className="h-8 pr-7 text-right"
                        {...register("interest_commission_percent", {
                          min: { value: 0, message: "Can't be negative" },
                          max: { value: 100, message: "Can't be more than 100%" },
                        })} />
                    </FeeRow>

                  {(clientOn || staffOn) && (
                    <div className="space-y-3 pt-1">
                      {staffOn && (
                        <div className="grid gap-3 grid-cols-2">
                          <div className="space-y-1">
                            <Label className="text-xs">Staff target (new clients/month)</Label>
                            <Input type="number" step="1" min="0" placeholder="0 = none" className="h-9"
                              {...register("staff_monthly_client_target", { min: { value: 0, message: "Can't be negative" } })} />
                          </div>
                          <div className="space-y-1">
                            <Label className="text-xs">Bonus when target met ({cur})</Label>
                            <AmountInput step="1" min="0" placeholder="0" className="h-9"
                              {...register("staff_target_bonus", { min: { value: 0, message: "Can't be negative" } })} />
                          </div>
                        </div>
                      )}
                      <div className="space-y-1">
                        <Label className="text-xs">Earned when the new {memberLabel.toLowerCase()}…</Label>
                        <Segmented value={watch("commission_trigger")}
                          onChange={(v) => { if (!(anyPercent && v === "activation")) setValue("commission_trigger", v); }}
                          options={[
                            { value: "first_loan", label: "Gets first loan", desc: "Skips sign-ups that never borrow." },
                            { value: "activation", label: "Is activated", desc: anyPercent ? "Not with a % commission: there's no loan yet." : "As soon as they're approved." },
                          ]} />
                        {anyPercent && (
                          <p className="text-[11px] text-muted-foreground">A % commission is paid on the first loan.</p>
                        )}
                      </div>
                    </div>
                  )}
                  </div>
                  </div>

                  {clientOn && !watch("allow_self_registration") && (
                    <p className="flex items-start gap-1.5 text-[11px] text-amber-700">
                      <AlertCircle className="h-3.5 w-3.5 shrink-0 mt-px" />
                      Self-registration is off, so {membersLabel.toLowerCase()} get no sign-up link. Staff can still record referrers on each profile.
                    </p>
                  )}
                </CardContent>
              </Card>
            );
          })()}

          {/* ── Regulatory Reports ── */}
          {currentStep === "cbk" && cbkOnPlan && (
            <Card className="border border-border shadow-sm">
              <CardContent className="p-4 space-y-4">
                <ToggleRow
                  label="Regulatory Reports"
                  desc="Loan classification, loan register and return summary in Reports."
                  field="cbk_reports_enabled" watch={watch} setValue={setValue}
                />
                {watch("cbk_reports_enabled") ? (
                  <LoanClassificationEditor
                    value={watch("loan_classification")}
                    defaults={existingSettings?.governance?.loan_classification_default}
                    onChange={(rows) => setValue("loan_classification", rows, { shouldDirty: true })}
                  />
                ) : (
null
                )}
              </CardContent>
            </Card>
          )}

          {/* ── Step 8: Notifications ── */}
          {currentStep === "notifications" && (
            <Card className="border border-border">
              <CardContent className="p-4 space-y-4">
                <SectionHead icon={Bell} label="Notification Preferences" />
                <div className="space-y-2.5">
                  <ToggleRow
                    label="Email Notifications"
                    desc="Send notifications via email to clients"
                    field="email_enabled"
                    watch={watch} setValue={setValue}
                  />
                  <ToggleRow
                    label="SMS Notifications"
                    desc="Send notifications via SMS to clients"
                    field="sms_enabled"
                    watch={watch} setValue={setValue}
                  />
                </div>
                {!watch("email_enabled") && !watch("sms_enabled") && (
                  <Alert className="bg-red-50 border-red-200 rounded-xl">
                    <AlertCircle className="h-4 w-4 text-red-500 shrink-0" />
                    <AlertDescription className="text-xs font-medium text-red-700 ml-2">
                      Both channels are off — no notifications (loan approvals, repayment receipts,
                      overdue reminders, etc.) will reach clients.
                    </AlertDescription>
                  </Alert>
                )}
                {watch("email_enabled") && !watch("sms_enabled") && (
                  <Alert className="bg-amber-50 border-amber-200 rounded-xl">
                    <AlertCircle className="h-4 w-4 text-amber-500 shrink-0" />
                    <AlertDescription className="text-xs font-medium text-amber-700 ml-2">
                      SMS is off — clients will only receive notifications by email. Any SMS sends
                      (including manual ones) will be blocked while this is disabled.
                    </AlertDescription>
                  </Alert>
                )}
                {!watch("email_enabled") && watch("sms_enabled") && (
                  <Alert className="bg-amber-50 border-amber-200 rounded-xl">
                    <AlertCircle className="h-4 w-4 text-amber-500 shrink-0" />
                    <AlertDescription className="text-xs font-medium text-amber-700 ml-2">
                      Email is off — clients will only receive notifications by SMS. Any email sends
                      (including manual ones) will be blocked while this is disabled.
                    </AlertDescription>
                  </Alert>
                )}

                {/* ── Client app sign-in code (accounts.services.pin_login_service) ── */}
                <div className="space-y-2.5">
                  <SubHead icon={Smartphone}>App sign-in</SubHead>
                  <ToggleRow
                    label="SMS code when clients sign in to the app"
                    desc="Asked on a new phone and after a long break. Short breaks are PIN only."
                    field="client_login_code_required"
                    watch={watch} setValue={setValue}
                  />
                  {watch("client_login_code_required") ? (
                    <div className="flex flex-wrap items-center gap-2 px-3 text-xs text-muted-foreground">
                      <span>Ask again after</span>
                      <Input type="number" min={1} max={365} className="h-8 w-20 text-xs"
                        {...register("client_login_code_after_days")} />
                      <span>days without signing in on that phone. Always asked on a new phone.</span>
                    </div>
                  ) : (
                    <Alert className="bg-amber-50 border-amber-200 rounded-xl">
                      <AlertCircle className="h-4 w-4 text-amber-500 shrink-0" />
                      <AlertDescription className="text-xs font-medium text-amber-700 ml-2">
                        Clients sign in with their phone number and PIN only. That's quicker, but anyone who
                        knows a client's number can try PINs from another phone (3 wrong tries lock it for
                        30 minutes). Forgotten PINs still need a code.
                      </AlertDescription>
                    </Alert>
                  )}
                </div>

                {/* ── Email Sender Identity ── */}
                <div>
                  <div className="flex items-center gap-2 mb-3 mt-1">
                    <div className="h-px flex-1 bg-border" />
                    <span className="text-[10px] font-semibold text-muted-foreground capitalize">Email Sender Identity</span>
                    <div className="h-px flex-1 bg-border" />
                  </div>
                  <div className="grid gap-4 md:grid-cols-2">
                    <div className="space-y-1.5 md:col-span-2">
                      <p className="text-xs text-muted-foreground">
                        Emails are sent as <span className="font-medium text-foreground">
                          {watch("trading_name")?.trim() || watch("organization_name") || "your organization"}
                        </span>: your trading name, or the organization name if there's none.
                      </p>
                    </div>
                    <div className="space-y-1.5">
                      <Label className="text-sm">From Email</Label>
                      <Input
                        type="email"
                        placeholder="noreply@yourorg.co.ke"
                        className="h-10"
                        {...register("notification_from_email", {
                          pattern: { value: /^[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}$/i, message: "Invalid email" }
                        })}
                      />
                      <FieldError error={errors.notification_from_email} />
                      <p className="text-xs text-muted-foreground">A verified sending domain.</p>
                    </div>
                    <div className="space-y-1.5 md:col-span-2">
                      <Label className="text-sm">Client Sign-in Link</Label>
                      <Input
                        type="url"
                        placeholder="https://yourorg.co.ke (blank: the default app)"
                        className="h-10"
                        {...register("client_sign_in_url")}
                      />
                    </div>
                  </div>
                </div>

              </CardContent>
            </Card>
          )}

          {/* ── Navigation: Save keeps you on this step; Back / Next just move. ── */}
          <div className="flex items-center justify-between pt-2 border-t border-border">
            <Button type="button" variant="outline" onClick={handleClose} disabled={isSubmitting} className="h-9 text-sm">
              {savedSteps.size ? "Done" : "Cancel"}
            </Button>
            <div className="flex gap-2.5">
              {stepIndex > 0 && (
                <Button type="button" variant="outline" onClick={() => goTo(stepIndex - 1)} disabled={isSubmitting} className="h-9 text-sm">
                  <ChevronLeft className="mr-1 h-4 w-4" /> Back
                </Button>
              )}
              {currentStep !== "statuses" && currentStep !== "collateral" && (
                <Button type="submit" disabled={isSubmitting}
                  className="h-9 bg-brand-primary text-white font-semibold hover:bg-brand-primary/90 min-w-[110px] gap-2 text-sm">
                  {isSubmitting
                    ? <><Loader2 className="h-3.5 w-3.5 animate-spin" /> Saving…</>
                    : <><CheckCircle className="h-3.5 w-3.5" /> Save</>}
                </Button>
              )}
              {stepIndex < steps.length - 1 && (
                <Button type="button" variant="outline" onClick={() => goTo(stepIndex + 1)} disabled={isSubmitting} className="h-9 text-sm">
                  Next <ChevronRight className="ml-1 h-4 w-4" />
                </Button>
              )}
            </div>
          </div>

        </form>
      </DialogContent>
    </Dialog>
  );
};

export default OrganizationSettingsModal;