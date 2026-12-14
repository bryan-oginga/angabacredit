import { apiErrorMessage } from "@/utils/apiError";
import React, { useState, useEffect } from 'react';
import LoanService from '@/services/api/LoanService';
import MemberService from '@/services/api/MemberService';
import OrganizationSettingsService from '@/services/api/SettingsService';
import { useForm, Controller } from 'react-hook-form';
import { useNavigate, useParams } from 'react-router-dom';
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { useLocalization } from '@/contexts/localization/LocalizationContext';
import GuarantorSection, { GuarantorReview } from '@/components/loans/GuarantorSection';
import useGuarantor from '@/hooks/useGuarantor';
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import {
  User, AlertCircle, CheckCircle, Loader2, X, ChevronRight, ChevronLeft, Wallet, Users, ClipboardCheck, Coins, Phone, Mail, IdCard, ReceiptText, FileText, Upload, SlidersHorizontal, ChevronDown, ChevronUp, Info, Star, PlusCircle, Building2,
} from 'lucide-react';
import { cn } from '@/lib/utils';
import ExtraFeesEditor, { cleanFees } from './ExtraFeesEditor';
import ProductChargeOverrides, { chargeOverrideFees, chargeOverrideValues } from '@/components/loans/ProductChargeOverrides';
import { AmountInput } from "@/components/ui/amount-input";
import TermInput, { cycleUnit, ratePeriodText, termText } from "@/components/loans/TermInput";

// ── Constants ──────────────────────────────────────────────────────────────────

const STEPS = [
  { id: 1, name: 'Applicant',    icon: User           },
  { id: 2, name: 'Loan Details', icon: Wallet         },
  { id: 3, name: 'Guarantor',    icon: Users          },
  { id: 4, name: 'Review',       icon: ClipboardCheck },
];

// ── Helpers ────────────────────────────────────────────────────────────────────

const getMemberName = (member) =>
  member?.full_name ?? member?.name ?? member?.fullName ?? '—';

/**
 * Map the backend loan calculator preview response (see LoanService.calculateLoanPreview
 * → loans/api/views/loan_calculator.py) into the shape this component renders.
 * The backend is the single source of truth for this math — it's the exact same
 * _calculate_loan_details() call LoanApprovalService.approve() makes, so this
 * preview can never drift from the approved/disbursed totals.
 */
const mapLoanPreview = (data) => {
  if (!data) return null;
  const installmentAmounts = (data.installments || []).map(i => parseFloat(i.amount));
  const equalInstallments  = installmentAmounts.every(a => Math.abs(a - installmentAmounts[0]) < 0.01);

  return {
    principal:          parseFloat(data.principal),
    interest:            parseFloat(data.interest),
    legalFee:            parseFloat(data.legal_fee),
    legalFeeRate:        parseFloat(data.legal_fee_rate) / 100,
    processingFee:       parseFloat(data.processing_fee),
    extraFees:           (data.extra_fees || []).filter(f => !f.skip),
    total:               parseFloat(data.total_repayment),
    installmentsCount:   data.installments?.length ?? 0,
    installmentAmount:   installmentAmounts[0] ?? 0,
    equalInstallments,
    declining:           !equalInstallments && String(data.interest_calculation_method || '').startsWith('reducing'),
    interestRatePct:     parseFloat(data.interest_rate),
    memberReceives:      parseFloat(data.disbursement_amount),
    disbursementType:    data.disbursement_type,
    termLabel:           data.term,
  };
};

const fmt = (n) =>
  Number(n).toLocaleString('en-KE', { minimumFractionDigits: 2, maximumFractionDigits: 2 });

const fmtDuration = (product) =>
  product?.repayment_cycle ? product.term_label
  : product?.duration_unit === 'calendar_month'
    ? `${product.loan_duration} month${product.loan_duration != 1 ? 's' : ''} (calendar)`
    : `${product?.loan_duration} days`;

const CYCLE_LABELS = {
  daily: 'Daily', weekly: 'Weekly', biweekly: 'Every 2 weeks', monthly: 'Monthly',
  bimonthly: 'Every 2 months', quarterly: 'Quarterly', lump_sum: 'Lump sum at the end',
};

const NO_OVERRIDES = { interest_rate: '', legal_fee_rate: '', processing_fee: '', term_override: '', cycle_override: '', term_unit_override: '' };

// ── Sub-components ─────────────────────────────────────────────────────────────

// Tabs are clickable — a Pending application is already filled in, so any
// section can be opened directly (the one being left is validated first).
const StepBar = React.memo(({ currentStep, visited, onSelect, disabled }) => (
  <div className="flex items-center">
    {STEPS.map((step, index) => {
      const Icon = step.icon;
      const isActive = currentStep === step.id;
      const isDone   = !isActive && visited.has(step.id);
      return (
        <React.Fragment key={step.id}>
          <button type="button" onClick={() => onSelect(step.id)} disabled={disabled}
            aria-current={isActive ? 'step' : undefined}
            className="group flex flex-col items-center rounded-md focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-primary/40 disabled:cursor-not-allowed">
            <div className={cn(
              'flex h-9 w-9 items-center justify-center rounded-full border-2 transition-colors',
              isDone   && 'border-brand-primary bg-brand-primary text-white',
              isActive && 'border-brand-primary bg-card text-brand-primary',
              !isDone && !isActive && 'border-border bg-card text-muted-foreground group-hover:border-brand-primary/50 group-hover:text-brand-primary',
            )}>
              {isDone ? <CheckCircle className="h-5 w-5" /> : <Icon className="h-4 w-4" />}
            </div>
            <span className={cn(
              'mt-1.5 text-center text-xs font-medium',
              isActive && 'text-brand-primary',
              isDone   && 'text-brand-primary',
              !isDone && !isActive && 'text-muted-foreground group-hover:text-brand-primary',
            )}>
              {step.name}
            </span>
          </button>
          {index < STEPS.length - 1 && (
            <div className={cn(
              'mb-5 h-0.5 flex-1 mx-1.5 transition-colors',
              visited.has(step.id) && visited.has(step.id + 1) ? 'bg-brand-primary' : 'bg-border',
            )} />
          )}
        </React.Fragment>
      );
    })}
  </div>
));
StepBar.displayName = 'StepBar';

const Field = React.memo(({ label, icon: Icon, required, error, hint, children }) => (
  <div className="space-y-1.5">
    <Label className="flex items-center gap-2 text-sm font-medium text-muted-foreground">
      {label}
      {required && <span className="text-red-500">*</span>}
    </Label>
    {children}
    {hint  && !error && <p className="flex items-center gap-1 text-xs text-muted-foreground"><Info className="h-3 w-3" />{hint}</p>}
    {error && <p className="flex items-center gap-1 text-xs text-red-600"><AlertCircle className="h-3 w-3" />{error}</p>}
  </div>
));
Field.displayName = 'Field';

const ReviewRow = ({ label, value, overridden }) => (
  <div>
    <span className="text-xs text-muted-foreground flex items-center gap-1">
      {label}
      {overridden && (
        <span className="inline-flex items-center rounded px-1 py-0 text-[9px] font-bold uppercase tracking-wider bg-amber-100 text-amber-700 border border-amber-200">
          adjusted
        </span>
      )}
    </span>
    <p className="font-medium text-foreground">{value || '—'}</p>
  </div>
);

// ── Main Component ─────────────────────────────────────────────────────────────

export default function EditLoanApplication() {
  const { id }   = useParams();
  const navigate = useNavigate();
  const { currencySymbol } = useLocalization();

  const {
    register, handleSubmit, setValue, getValues,
    control, trigger, watch,
    formState: { errors },
  } = useForm({
    shouldUnregister: false,   // keep values when steps unmount
    mode: 'onChange',
    defaultValues: {
      applicant:        '',
      loan_product:     '',
      principal_amount: '',
    },
  });

  const [pageLoading,     setPageLoading]     = useState(true);
  const [submitting,      setSubmitting]       = useState(false);
  const [currentStep,     setCurrentStep]      = useState(1);
  const [visitedSteps,    setVisitedSteps]     = useState(() => new Set([1]));
  const [toast,           setToast]            = useState(null);
  const [loan,            setLoan]             = useState(null);
  const [loanProducts,    setLoanProducts]     = useState([]);
  const [selectedMember,  setSelectedMember]   = useState(null);
  const [selectedProduct, setSelectedProduct]  = useState(null);
  const [applicantId,     setApplicantId]      = useState(null);
  // Store membership number separately since the edit endpoint omits it;
  // we'll fetch it from the full member profile if needed.
  const [membershipNumber, setMembershipNumber] = useState(null);

  // Guarantor
  const guarantor = useGuarantor();

  // Rate overrides
  const [overridesOpen, setOverridesOpen] = useState(false);
  const [overrides,     setOverrides]     = useState(NO_OVERRIDES);

  // This loan's charges: its own, its figures for the product's, and a registration fee left off it.
  const [extraFees,    setExtraFees]    = useState([]);
  const [chargeValues, setChargeValues] = useState({});
  const [regFeeSkip,   setRegFeeSkip]   = useState(false);
  const sentFees = [...cleanFees(extraFees), ...chargeOverrideFees(selectedProduct?.charges, chargeValues),
                    ...(regFeeSkip ? [{ source: 'registration', skip: true }] : [])];
  const feesKey = JSON.stringify(sentFees);

  const watchedAmount = watch('principal_amount');
  const hasOverrides  =
    overrides.interest_rate !== '' ||
    overrides.legal_fee_rate !== '' ||
    overrides.processing_fee !== '' ||
    overrides.term_override !== '' ||
    overrides.cycle_override !== '';

  const updateOverride = (f, v) => setOverrides(p => ({ ...p, [f]: v }));
  // A new repayment cycle moves the duration unit to match (4 on monthly = 4 months).
  const changeCycle = (v) => setOverrides(p => {
    const unit = cycleUnit(selectedProduct, v);
    return { ...p, cycle_override: v, ...(unit !== null && { term_unit_override: unit }) };
  });
  const clearOverrides = ()      => setOverrides(NO_OVERRIDES);

  const [orgFeeToggles, setOrgFeeToggles] = useState({ legal_fee_enabled: true, processing_fee_enabled: true });
  const [loanDetails, setLoanDetails]               = useState(null);
  const [loanDetailsLoading, setLoanDetailsLoading]  = useState(false);
  const [previewError, setPreviewError]              = useState(null);

  useEffect(() => {
    OrganizationSettingsService.getSettings()
      .then((settings) => {
        setOrgFeeToggles({
          legal_fee_enabled:      settings?.financial?.legal_fee_enabled      ?? true,
          processing_fee_enabled: settings?.financial?.processing_fee_enabled ?? true,
        });
      })
      .catch(() => {});
  }, []);

  /* ── fetch the loan math preview from the backend (debounced) — never
     re-implement this math client-side, see mapLoanPreview() above ── */
  useEffect(() => {
    const principal = parseFloat(watchedAmount);
    if (!selectedProduct || isNaN(principal) || principal <= 0) {
      setLoanDetails(null);
      setPreviewError(null);
      return;
    }
    setLoanDetailsLoading(true);
    const handle = setTimeout(() => {
      LoanService.calculateLoanPreview({
        loan_product:     selectedProduct.id,
        principal_amount: principal,
        ...(overrides.interest_rate  !== '' && { interest_rate:  overrides.interest_rate }),
        ...(overrides.legal_fee_rate !== '' && { legal_fee_rate: overrides.legal_fee_rate }),
        ...(overrides.processing_fee !== '' && { processing_fee: overrides.processing_fee }),
        ...(overrides.term_override  !== '' && { term_override:  overrides.term_override }),
        ...(overrides.cycle_override !== '' && { cycle_override: overrides.cycle_override }),
        ...(overrides.term_override !== '' && overrides.term_unit_override && { term_unit_override: overrides.term_unit_override }),
        ...(applicantId && { applicant: applicantId }),
        ...(sentFees.length && { extra_fees: sentFees }),
      })
        .then((data) => { setLoanDetails(mapLoanPreview(data)); setPreviewError(null); })
        .catch((err) => {
          setLoanDetails(null);
          const d = err?.response?.data;
          setPreviewError(d?.term_override || d?.cycle_override || d?.interest_rate || d?.extra_fees || null);
        })
        .finally(() => setLoanDetailsLoading(false));
    }, 300);
    return () => clearTimeout(handle);
  }, [selectedProduct, watchedAmount, overrides.interest_rate, overrides.legal_fee_rate, overrides.processing_fee, overrides.term_override, overrides.cycle_override, overrides.term_unit_override, feesKey, applicantId]); // eslint-disable-line react-hooks/exhaustive-deps

  const showToast = (type, message) => {
    setToast({ type, message });
    setTimeout(() => setToast(null), type === "error" ? 10000 : 5000);
  };

  // ── Load existing loan + products ──────────────────────────────────────────
  useEffect(() => {
    const load = async () => {
      try {
        const [loanData, products] = await Promise.all([
          LoanService.getLoanApplicationForEdit(id),
          LoanService.listLoanProducts(),
        ]);

        setLoan(loanData);
        setLoanProducts(products.filter(p => p.is_active));

        // ── Applicant ──
        const member = loanData.applicant ?? null;
        setSelectedMember(member);

        const resolvedApplicantId =
          member?.id        ??
          member?.member_id ??
          loanData.applicant_id ??
          (typeof loanData.applicant === 'number' ? loanData.applicant : null);

        setApplicantId(resolvedApplicantId);
        setValue('applicant', resolvedApplicantId != null ? String(resolvedApplicantId) : '', {
          shouldValidate: false,
          shouldDirty: true,
        });

        // ── Product ──
        const productLookupId = loanData.loan_product?.id ?? loanData.loan_product;
        const product = products.find(
          p => p.id === productLookupId || p.id === parseInt(productLookupId),
        );
        if (product) {
          setSelectedProduct(product);
          setValue('loan_product', product.id.toString(), { shouldValidate: false });
        }

        // This loan's own rate, where it isn't the product's.
        if (product && loanData.interest_rate != null && Number(loanData.interest_rate) !== Number(product.interest_rate)) {
          updateOverride('interest_rate', String(loanData.interest_rate));
        }
        // This loan's own term and repayment cycle.
        if (loanData.term_override) updateOverride('term_override', String(loanData.term_override));
        if (loanData.cycle_override) updateOverride('cycle_override', loanData.cycle_override);
        if (loanData.term_unit_override) updateOverride('term_unit_override', loanData.term_unit_override);

        // Fees the officer set for this loan (null = the product's).
        if (loanData.processing_fee != null) updateOverride('processing_fee', String(loanData.processing_fee));
        if (loanData.legal_fee_rate != null) updateOverride('legal_fee_rate', String(loanData.legal_fee_rate));
        const fees = loanData.extra_fees || [];
        setExtraFees(fees.filter((f) => !f.source && f.name)
          .map((f) => ({ name: f.name, type: f.type || 'fixed', value: String(f.value), deduct: !!f.deduct, for_others: !!f.for_others })));
        setChargeValues(chargeOverrideValues(fees));
        setRegFeeSkip(fees.some((f) => f.source === 'registration' && f.skip));

        // ── Amount ──
        setValue('principal_amount', loanData.principal_amount, { shouldValidate: false });

        // ── Guarantor pre-fill ──
        guarantor.load(loanData.guarantor);

        // ── Registered guarantors + membership number (parallel) ──
        const memberId = resolvedApplicantId;
        if (memberId) {
          // Run both fetches in parallel; neither is critical
          const [gList, memberProfile] = await Promise.allSettled([
            MemberService.listGuarantors(memberId),
            // Try to fetch the full member profile to get membership_number.
            // If your MemberService doesn't have getMember, remove this line —
            // the membership number will just remain hidden (see UI below).
            MemberService.getMember?.(memberId),
          ]);

          if (gList.status === 'fulfilled') {
            guarantor.setRegisteredList(gList.value || []);
          }

          if (memberProfile.status === 'fulfilled' && memberProfile.value) {
            const profile = memberProfile.value;
            // Try every common key for membership number
            const num =
              profile.membership_number  ??
              profile.member_number      ??
              profile.membership_no      ??
              profile.membershipNumber   ??
              profile.membership_id      ??
              profile.account_number     ??
              null;
            if (num) setMembershipNumber(String(num));
          }
        }

      } catch (err) {
        showToast('error', apiErrorMessage(err, 'Failed to load loan application.'));
      } finally {
        setPageLoading(false);
      }
    };
    load();
  }, [id]);

  // ── Step validation ────────────────────────────────────────────────────────
  const validateStep = async (step) => {
    if (step === 1) {
      if (!applicantId) {
        showToast('error', 'Applicant data is missing. Please refresh the page.');
        return false;
      }
      return true;
    }
    if (step === 2) {
      if (!selectedProduct) {
        showToast('error', 'Please select a loan product.');
        return false;
      }
      const ok = await trigger(['loan_product', 'principal_amount']);
      if (!ok) return false;
      const amount = parseFloat(getValues('principal_amount'));
      if (!isNaN(amount)) {
        if (amount < parseFloat(selectedProduct.min_amount)) {
          showToast('error', `Minimum amount is ${currencySymbol} ${fmt(selectedProduct.min_amount)}.`);
          return false;
        }
        if (amount > parseFloat(selectedProduct.max_amount)) {
          showToast('error', `Maximum amount is ${currencySymbol} ${fmt(selectedProduct.max_amount)}.`);
          return false;
        }
      }
      return true;
    }
    if (step === 3) {
      const problem = guarantor.problem({ groupGuaranteed: !!loan.group_guaranteed });
      if (problem) {
        showToast('error', problem);
        return false;
      }
      return true;
    }
    return true;
  };

  const goToStep = (step) => {
    setCurrentStep(step);
    setVisitedSteps(prev => (prev.has(step) ? prev : new Set(prev).add(step)));
  };

  const handleSelectStep = async (step) => {
    if (step === currentStep) return;
    if (await validateStep(currentStep)) goToStep(step);
  };

  const handleNext = async (e) => {
    e.preventDefault();
    if (await validateStep(currentStep)) goToStep(Math.min(currentStep + 1, STEPS.length));
  };
  const handlePrevious = () => goToStep(Math.max(currentStep - 1, 1));

  // ── Submit ─────────────────────────────────────────────────────────────────
  const onSubmit = async (data) => {
    setSubmitting(true);
    try {
      const finalApplicantId = applicantId ?? data.applicant;

      if (!finalApplicantId) {
        showToast('error', 'Applicant is missing. Please refresh and try again.');
        setSubmitting(false);
        return;
      }

      // A blank rate means the product's, like the preview shows.
      const rate = overrides.interest_rate !== '' ? overrides.interest_rate : selectedProduct.interest_rate;

      if (guarantor.hasFiles) {
        const formData = new FormData();
        formData.append('applicant',        String(finalApplicantId));
        formData.append('loan_product',     data.loan_product);
        formData.append('principal_amount', data.principal_amount);
        guarantor.appendTo(formData);
        formData.append('interest_rate', rate);
        if (overrides.legal_fee_rate !== '') formData.append('legal_fee_rate', overrides.legal_fee_rate);
        if (overrides.processing_fee !== '') formData.append('processing_fee', overrides.processing_fee);
        // Always sent: blank puts the loan back on the product's term / cycle.
        formData.append('term_override', overrides.term_override);
        formData.append('cycle_override', overrides.cycle_override);
        formData.append('term_unit_override', overrides.term_override !== '' ? overrides.term_unit_override : '');
        formData.append('extra_fees', JSON.stringify(sentFees));
        await LoanService.updateLoanApplication(id, formData);
      } else {
        const payload = {
          applicant:        finalApplicantId,
          loan_product:     data.loan_product,
          principal_amount: data.principal_amount,
          ...guarantor.payload(),
          interest_rate: rate,
          ...(overrides.legal_fee_rate !== '' && { legal_fee_rate: parseFloat(overrides.legal_fee_rate) }),
          ...(overrides.processing_fee !== '' && { processing_fee: parseFloat(overrides.processing_fee) }),
          // Always sent: blank puts the loan back on the product's term / cycle.
          term_override: overrides.term_override !== '' ? parseInt(overrides.term_override, 10) : null,
          cycle_override: overrides.cycle_override,
          term_unit_override: overrides.term_override !== '' ? overrides.term_unit_override : '',
          extra_fees: sentFees,
        };

        await LoanService.updateLoanApplication(id, payload);
      }

      showToast('success', 'Loan application updated successfully!');
      setTimeout(() => navigate('/loan-applications'), 2000);
    } catch (err) {
      showToast('error', apiErrorMessage(err, 'Failed to update loan application.'));
    } finally {
      setSubmitting(false);
    }
  };

  const reviewData = getValues();
  // The loan's own term where it has one, else the product's.
  const loanTerm = overrides.term_override !== ''
    ? termText(selectedProduct, overrides.term_override, overrides.term_unit_override)
    : fmtDuration(selectedProduct);

  // ── Guards ─────────────────────────────────────────────────────────────────
  if (pageLoading) {
    return (
      <div className="flex items-center justify-center min-h-screen">
        <Loader2 className="h-8 w-8 animate-spin text-brand-primary" />
      </div>
    );
  }

  if (!loan) {
    return (
      <div className="flex flex-col items-center justify-center min-h-screen gap-3">
        <AlertCircle className="h-10 w-10 text-red-400" />
        <p className="text-muted-foreground">Loan application not found.</p>
        <Button variant="outline" onClick={() => navigate('/loan-applications')}>Back to list</Button>
      </div>
    );
  }

  if (!['Pending', 'pending'].includes(loan.loan_status)) {
    return (
      <div className="min-h-screen bg-background p-6">
        <div className="max-w-lg mx-auto mt-20">
          <Card className="border-amber-200">
            <CardContent className="pt-6 space-y-4 text-center">
              <AlertCircle className="h-12 w-12 text-amber-500 mx-auto" />
              <h2 className="text-lg font-semibold text-foreground">Cannot Edit This Loan</h2>
              <p className="text-sm text-muted-foreground">
                Loan <span className="font-mono font-bold">{loan.application_ref}</span> has status{' '}
                <strong>{loan.loan_status}</strong>. Only <strong>Pending</strong> applications can be edited.
              </p>
              <Button
                onClick={() => navigate('/loan-applications')}
                className="bg-brand-primary text-white hover:bg-brand-primary/90"
              >
                Back to Loan Applications
              </Button>
            </CardContent>
          </Card>
        </div>
      </div>
    );
  }

  // ── Render ─────────────────────────────────────────────────────────────────
  return (
    <div className="min-h-screen bg-background p-6">

      {toast && (
        <div className="fixed top-4 right-4 z-[100] max-w-md">
          <Alert className={cn(
            'flex items-center gap-3 shadow-lg',
            toast.type === 'success' ? 'bg-green-50 border-green-200' : 'bg-red-50 border-red-200',
          )}>
            {toast.type === 'success'
              ? <CheckCircle className="h-5 w-5 shrink-0 text-green-600" />
              : <AlertCircle className="h-5 w-5 shrink-0 text-red-600" />}
            <AlertDescription className={cn(
              'flex-1 text-sm',
              toast.type === 'success' ? 'text-green-800' : 'text-red-800',
            )}>
              {toast.message}
            </AlertDescription>
            <Button variant="ghost" size="sm" onClick={() => setToast(null)} className="h-6 w-6 p-0 shrink-0">
              <X className="h-4 w-4" />
            </Button>
          </Alert>
        </div>
      )}

      <div className="max-w-3xl mx-auto space-y-6">

        <div>
          <h1 className="text-2xl font-bold text-foreground">Edit Loan Application</h1>
          <p className="text-sm text-muted-foreground mt-0.5">
            <span className="font-mono font-semibold">{loan.application_ref}</span> — {loan.loan_status}
          </p>
        </div>

        <Card className="border border-border">
          <CardContent className="pt-5 pb-4 px-6">
            <StepBar currentStep={currentStep} visited={visitedSteps} onSelect={handleSelectStep} disabled={submitting} />
          </CardContent>
        </Card>

        <form onSubmit={handleSubmit(onSubmit)} className="space-y-5">

          {/* ══ STEP 1 — Applicant (read-only on edit) ══ */}
          {currentStep === 1 && (
            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2 text-base">
                  Applicant
                </CardTitle>
              </CardHeader>
              <CardContent>
                <input type="hidden" {...register('applicant')} />

                <div className="rounded-lg border border-brand-primary/20 bg-brand-primary/5 p-4 space-y-3">
                  <div className="flex items-center gap-2">
                    <CheckCircle className="h-4 w-4 text-brand-primary" />
                    <span className="text-sm font-semibold text-brand-primary">
                      Applicant cannot be changed on an existing application
                    </span>
                  </div>
                  <div className="grid grid-cols-2 gap-x-6 gap-y-2 text-sm">
                    <div>
                      <span className="text-xs text-muted-foreground">Name</span>
                      <p className="font-medium text-foreground">{getMemberName(selectedMember)}</p>
                    </div>
                    {/*
                      Membership number: the edit endpoint only returns {id, name, email}.
                      We attempt to fetch the full member profile on load (see useEffect).
                      If that succeeds membershipNumber state is set; otherwise hide the row.
                    */}
                    {membershipNumber ? (
                      <div>
                        <span className="text-xs text-muted-foreground">Membership #</span>
                        <p className="font-medium text-foreground">{membershipNumber}</p>
                      </div>
                    ) : (
                      <div>
                        <span className="text-xs text-muted-foreground">Email</span>
                        <p className="font-medium text-foreground">{selectedMember?.email || '—'}</p>
                      </div>
                    )}
                  </div>
                </div>
              </CardContent>
            </Card>
          )}

          {/* ══ STEP 2 — Loan Details ══ */}
          {currentStep === 2 && (
            <div className="space-y-5">
              <Card>
                <CardHeader>
                  <CardTitle className="flex items-center gap-2 text-base">
                    Loan Details
                  </CardTitle>
                </CardHeader>
                <CardContent className="space-y-5">
                  <div className="grid gap-5 md:grid-cols-2">
                    <Field label="Loan Product" icon={Coins} required error={errors.loan_product?.message}>
                      <Controller
                        name="loan_product"
                        control={control}
                        rules={{ required: 'Loan product is required' }}
                        render={({ field }) => (
                          <Select
                            onValueChange={(v) => {
                              field.onChange(v);
                              const p = loanProducts.find(p => p.id === parseInt(v));
                              setSelectedProduct(p || null);
                              clearOverrides();
                            }}
                            value={field.value}
                          >
                            <SelectTrigger className="h-10">
                              <SelectValue placeholder="Select a product" />
                            </SelectTrigger>
                            <SelectContent>
                              {loanProducts.map(p => (
                                <SelectItem key={p.id} value={p.id.toString()}>
                                  {p.name} — {p.interest_rate}% · {fmtDuration(p)}
                                </SelectItem>
                              ))}
                            </SelectContent>
                          </Select>
                        )}
                      />
                    </Field>

                    <Field
                      label={`Loan Amount (${currencySymbol})`}
                      icon={Coins}
                      required
                      error={errors.principal_amount?.message}
                    >
                      <AmountInput
                       
                        step="0.01"
                        placeholder="e.g. 50000"
                        className="h-10"
                        {...register('principal_amount', {
                          required: 'Amount is required',
                          validate: (val) => {
                            const v = parseFloat(val);
                            if (isNaN(v) || v <= 0) return 'Must be greater than 0';
                            if (selectedProduct) {
                              if (v < parseFloat(selectedProduct.min_amount))
                                return `Min is ${currencySymbol} ${fmt(selectedProduct.min_amount)}`;
                              if (v > parseFloat(selectedProduct.max_amount))
                                return `Max is ${currencySymbol} ${fmt(selectedProduct.max_amount)}`;
                            }
                            return true;
                          },
                        })}
                      />
                    </Field>
                  </div>

                  {selectedProduct && (
                    <div className="grid grid-cols-4 gap-3 rounded-lg border border-border bg-muted p-4">
                      {[
                        ['Interest Rate', `${selectedProduct.interest_rate}%${ratePeriodText(selectedProduct)}`],
                        ['Duration',      loanTerm],
                        ['Min Amount',    `${currencySymbol} ${fmt(selectedProduct.min_amount)}`],
                        ['Max Amount',    `${currencySymbol} ${fmt(selectedProduct.max_amount)}`],
                      ].map(([label, value]) => (
                        <div key={label}>
                          <p className="text-xs text-muted-foreground">{label}</p>
                          <p className="text-sm font-semibold text-foreground">{value}</p>
                        </div>
                      ))}
                    </div>
                  )}

                  {selectedProduct && (
                    <div className="rounded-lg border border-border overflow-hidden">
                      <button
                        type="button"
                        onClick={() => setOverridesOpen(o => !o)}
                        className={cn(
                          'w-full flex items-center justify-between px-4 py-3 text-sm font-medium transition-colors',
                          overridesOpen ? 'bg-amber-50 border-b border-amber-100' : 'bg-muted hover:bg-accent',
                        )}
                      >
                        <div className="flex items-center gap-2">
                          <span className={cn('font-semibold', hasOverrides ? 'text-amber-700' : 'text-muted-foreground')}>
                            Adjust Rate, Duration &amp; Charges
                          </span>
                          {hasOverrides && (
                            <span className="inline-flex items-center rounded-full px-2 py-0.5 text-[10px] font-bold bg-amber-100 text-amber-700 border border-amber-200">
                              OVERRIDDEN
                            </span>
                          )}
                        </div>
                        <div className="flex items-center gap-2">
                          {hasOverrides && (
                            <button
                              type="button"
                              onClick={e => { e.stopPropagation(); clearOverrides(); }}
                              className="text-[11px] font-bold text-muted-foreground hover:text-red-500 px-1"
                            >
                              Reset
                            </button>
                          )}
                          {overridesOpen
                            ? <ChevronUp className="h-4 w-4 text-muted-foreground" />
                            : <ChevronDown className="h-4 w-4 text-muted-foreground" />}
                        </div>
                      </button>

                      {overridesOpen && (
                        <div className="p-4 space-y-4 bg-amber-50/40">
                          <div className="flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2.5">
                            <Info className="h-3.5 w-3.5 text-amber-600 shrink-0 mt-0.5" />
                            <p className="text-xs text-amber-800">
                              These apply to this loan only. Leave empty to use product defaults.
                            </p>
                          </div>
                          <div className="grid gap-x-6 gap-y-6 sm:grid-cols-2 lg:grid-cols-3">
                            <Field label={`Interest Rate (%${ratePeriodText(selectedProduct)})`} icon={ReceiptText} hint={`Default: ${selectedProduct.interest_rate}%${ratePeriodText(selectedProduct)}`}>
                              <div className="relative">
                                <Input
                                  type="number" step="0.01" min="0"
                                  placeholder={`${selectedProduct.interest_rate}`}
                                  value={overrides.interest_rate}
                                  onChange={e => updateOverride('interest_rate', e.target.value)}
                                  className={cn('h-10 pr-8', overrides.interest_rate !== '' && 'border-amber-400')}
                                />
                                <span className="absolute right-3 top-1/2 -translate-y-1/2 text-xs text-muted-foreground pointer-events-none">%</span>
                              </div>
                            </Field>
                            <Field
                              label="Loan Duration"
                              icon={ReceiptText}
                              error={[].concat(previewError || [])[0]}
                              hint={`Default: ${fmtDuration(selectedProduct)}`
                                + (selectedProduct.min_term != null || selectedProduct.max_term != null
                                  ? ` · ${selectedProduct.min_term ?? 1}–${selectedProduct.max_term ?? '∞'}` : '')}
                            >
                              <TermInput
                                product={selectedProduct}
                                term={overrides.term_override} unit={overrides.term_unit_override}
                                onTerm={v => updateOverride('term_override', v)}
                                onUnit={v => updateOverride('term_unit_override', v)}
                              />
                            </Field>
                            {selectedProduct.other_cycles?.length > 0 && (
                              <Field label="Repayment Cycle" icon={ReceiptText}
                                hint={`Default: ${CYCLE_LABELS[selectedProduct.repayment_cycle] || selectedProduct.repayment_cycle}`}>
                                <select
                                  value={overrides.cycle_override}
                                  onChange={e => changeCycle(e.target.value)}
                                  className={cn('h-10 w-full rounded-md border border-border bg-card px-3 text-sm',
                                    overrides.cycle_override !== '' && 'border-amber-400')}
                                >
                                  <option value="">{CYCLE_LABELS[selectedProduct.repayment_cycle] || 'Product default'}</option>
                                  {selectedProduct.other_cycles.map(c => <option key={c} value={c}>{CYCLE_LABELS[c] || c}</option>)}
                                </select>
                              </Field>
                            )}
                            {orgFeeToggles.legal_fee_enabled && (
                              <Field label="Legal Fee (%)" icon={FileText} hint={`Default: ${selectedProduct.legal_fee_rate ?? 0}%`}>
                                <div className="relative">
                                  <Input
                                    type="number" step="0.01" min="0"
                                    placeholder={`${selectedProduct.legal_fee_rate ?? 0}`}
                                    value={overrides.legal_fee_rate}
                                    onChange={e => updateOverride('legal_fee_rate', e.target.value)}
                                    className={cn('h-10 pr-8', overrides.legal_fee_rate !== '' && 'border-amber-400')}
                                  />
                                  <span className="absolute right-3 top-1/2 -translate-y-1/2 text-xs text-muted-foreground pointer-events-none">%</span>
                                </div>
                              </Field>
                            )}
                            {orgFeeToggles.processing_fee_enabled && (
                              <Field label={`Processing Fee (${currencySymbol})`} icon={Coins} hint={`Default: ${currencySymbol} ${selectedProduct.processing_fee_fixed ?? '—'}`}>
                                <AmountInput
                                  step="0.01" min="0"
                                  placeholder={`${selectedProduct.processing_fee_fixed ?? 500}`}
                                  value={overrides.processing_fee}
                                  onChange={e => updateOverride('processing_fee', e.target.value)}
                                  className={cn('h-10', overrides.processing_fee !== '' && 'border-amber-400')}
                                />
                              </Field>
                            )}
                          </div>
                          <ProductChargeOverrides charges={selectedProduct.charges} values={chargeValues}
                                                  onChange={setChargeValues} currencySymbol={currencySymbol} compact />
                          <ExtraFeesEditor fees={extraFees} onChange={setExtraFees} currencySymbol={currencySymbol}
                                           canDeduct={selectedProduct.disbursement_type !== 'full'} compact />
                        </div>
                      )}
                    </div>
                  )}
                </CardContent>
              </Card>

              {loanDetails && (
                <Card className="border-brand-primary/30">
                  <CardHeader>
                    <CardTitle className="flex items-center gap-2 text-base">
                      Loan Breakdown
                      {loanDetailsLoading && <Loader2 className="h-3.5 w-3.5 animate-spin text-muted-foreground" />}
                    </CardTitle>
                  </CardHeader>
                  <CardContent>
                    <div className="grid grid-cols-2 md:grid-cols-3 gap-3">
                      {[
                        { label: 'Principal',    value: `${currencySymbol} ${fmt(loanDetails.principal)}`,         cls: 'bg-muted border-border' },
                        { label: loanDetails.disbursementType === 'full' ? 'Client Receives (full principal)' : 'Client Receives (after fees)',
                          value: `${currencySymbol} ${fmt(loanDetails.memberReceives)}`,
                          cls: 'bg-brand-primary border-brand-primary col-span-2 md:col-span-1', white: true },
                        { label: 'Interest',        value: `${currencySymbol} ${fmt(loanDetails.interest)}`,         cls: 'bg-muted border-border' },
                        ...(orgFeeToggles.legal_fee_enabled ? [{ label: 'Legal Fee', value: `${currencySymbol} ${fmt(loanDetails.legalFee)}`, cls: 'bg-muted border-border' }] : []),
                        ...(orgFeeToggles.processing_fee_enabled ? [{ label: 'Processing Fee', value: `${currencySymbol} ${fmt(loanDetails.processingFee)}`, cls: 'bg-muted border-border' }] : []),
                        ...loanDetails.extraFees.map((f) => ({ label: `${f.name}${f.deduct ? ' (deducted)' : ''}${f.override && Number(f.amount) === 0 ? ' (waived)' : ''}`,
                          value: `${currencySymbol} ${fmt(f.amount)}`, cls: 'bg-muted border-border' })),
                        { label: 'Installments',     value: `${loanDetails.installmentsCount}`,                       cls: 'bg-muted border-border' },
                        { label: loanDetails.equalInstallments ? 'Per Installment' : loanDetails.declining ? '1st Installment (declining)' : '1st Installment', value: `${currencySymbol} ${fmt(loanDetails.installmentAmount)}`,cls: 'bg-muted border-border' },
                        { label: 'Total Repayment',  value: `${currencySymbol} ${fmt(loanDetails.total)}`,
                          cls: 'bg-brand-primary border-brand-primary col-span-2 md:col-span-3', white: true },
                      ].map(({ label, value, cls, white }) => (
                        <div key={label} className={cn('rounded-lg border p-3', cls)}>
                          <p className={cn('text-xs', white ? 'text-white/70' : 'text-muted-foreground')}>{label}</p>
                          <p className={cn('text-base font-bold', white ? 'text-white' : 'text-foreground')}>{value}</p>
                        </div>
                      ))}
                    </div>
                  </CardContent>
                </Card>
              )}
            </div>
          )}

          {/* ══ STEP 3 — Guarantor ══ */}
          {currentStep === 3 && (
            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2 text-base">
                  Guarantor Details
                </CardTitle>
              </CardHeader>
              <CardContent className="space-y-5">

                <GuarantorSection g={guarantor} applicantId={applicantId} />
              </CardContent>
            </Card>
          )}

          {/* ══ STEP 4 — Review ══ */}
          {currentStep === 4 && (
            <div className="space-y-4">
              <Card>
                <CardHeader className="pb-2">
                  <CardTitle className="flex items-center gap-2 text-sm font-semibold text-muted-foreground">
                    Applicant
                  </CardTitle>
                </CardHeader>
                <CardContent>
                  <div className="grid grid-cols-2 gap-x-6 gap-y-1.5 text-sm">
                    <ReviewRow label="Name" value={getMemberName(selectedMember)} />
                    {membershipNumber
                      ? <ReviewRow label="Membership #" value={membershipNumber} />
                      : <ReviewRow label="Email"        value={selectedMember?.email} />
                    }
                  </div>
                </CardContent>
              </Card>

              <Card>
                <CardHeader className="pb-2">
                  <CardTitle className="flex items-center justify-between text-sm font-semibold text-muted-foreground">
                    <span className="flex items-center gap-2">
                      Loan Details
                    </span>
                    {hasOverrides && (
                      <span className="inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-bold bg-amber-100 text-amber-700 border border-amber-200">
                        <SlidersHorizontal className="h-3 w-3" /> Custom terms
                      </span>
                    )}
                  </CardTitle>
                </CardHeader>
                <CardContent>
                  <div className="grid grid-cols-2 gap-x-6 gap-y-1.5 text-sm">
                    <ReviewRow label="Product"   value={selectedProduct?.name} />
                    <ReviewRow label="Principal" value={`${currencySymbol} ${fmt(reviewData.principal_amount)}`} />
                    {loanDetails && (
                      <>
                        <ReviewRow label="Interest Rate"   value={`${loanDetails.interestRatePct}%${ratePeriodText(selectedProduct)}`}                            overridden={overrides.interest_rate  !== ''} />
                        <ReviewRow label="Duration"        value={loanTerm} overridden={overrides.term_override !== ''} />
                        <ReviewRow label="Interest"        value={`${currencySymbol} ${fmt(loanDetails.interest)}`}              overridden={overrides.interest_rate  !== ''} />
                        {orgFeeToggles.legal_fee_enabled && (
                          <ReviewRow label="Legal Fee"       value={`${currencySymbol} ${fmt(loanDetails.legalFee)}`}              overridden={overrides.legal_fee_rate !== ''} />
                        )}
                        {orgFeeToggles.processing_fee_enabled && (
                          <ReviewRow label="Processing Fee"  value={`${currencySymbol} ${fmt(loanDetails.processingFee)}`}         overridden={overrides.processing_fee !== ''} />
                        )}
                        {loanDetails.extraFees.map((f, i) => (
                          <ReviewRow key={`${f.name}-${i}`} label={`${f.name}${f.deduct ? ' (deducted)' : ''}`}
                                     value={`${currencySymbol} ${fmt(f.amount)}`} overridden={f.source !== 'product' || !!f.override} />
                        ))}
                        <ReviewRow label="Client Receives" value={`${currencySymbol} ${fmt(loanDetails.memberReceives)}`} />
                        <ReviewRow label="Installments"    value={`${loanDetails.installmentsCount}`} />
                        <ReviewRow label={loanDetails.equalInstallments ? 'Per Installment' : loanDetails.declining ? '1st Installment (declining)' : '1st Installment'} value={`${currencySymbol} ${fmt(loanDetails.installmentAmount)}`} />
                        <div className="col-span-2 mt-1 rounded-lg bg-brand-primary/5 border border-brand-primary/20 p-3">
                          <p className="text-xs text-muted-foreground">Total Repayment</p>
                          <p className="text-lg font-bold text-brand-primary">
                            {currencySymbol} {fmt(loanDetails.total)}
                          </p>
                        </div>
                      </>
                    )}
                  </div>
                </CardContent>
              </Card>

              <Card>
                <CardHeader className="pb-2">
                  <CardTitle className="flex items-center gap-2 text-sm font-semibold text-muted-foreground">
                    Guarantor
                  </CardTitle>
                </CardHeader>
                <CardContent>
                  <GuarantorReview g={guarantor} Row={ReviewRow} onAdd={() => goToStep(3)} />
                </CardContent>
              </Card>
            </div>
          )}

          {/* ── Navigation ── */}
          <div className="flex items-center justify-between pt-2">
            <Button
              type="button"
              variant="outline"
              onClick={() => navigate('/loan-applications')}
              disabled={submitting}
            >
              Cancel
            </Button>
            <div className="flex gap-3">
              {currentStep > 1 && (
                <Button type="button" variant="outline" onClick={handlePrevious} disabled={submitting}>
                  <ChevronLeft className="mr-1.5 h-4 w-4" /> Back
                </Button>
              )}
              {currentStep < STEPS.length ? (
                <Button
                  type="button"
                  onClick={handleNext}
                  className="bg-brand-primary text-white hover:bg-brand-primary/90"
                >
                  Next <ChevronRight className="ml-1.5 h-4 w-4" />
                </Button>
              ) : (
                <Button
                  type="submit"
                  disabled={submitting}
                  className="bg-brand-primary text-white font-semibold hover:bg-brand-primary/90 min-w-[180px]"
                >
                  {submitting
                    ? <><Loader2 className="mr-2 h-4 w-4 animate-spin" />Saving…</>
                    : <><CheckCircle className="mr-2 h-4 w-4" />Save Changes</>}
                </Button>
              )}
            </div>
          </div>

        </form>
      </div>
    </div>
  );
}