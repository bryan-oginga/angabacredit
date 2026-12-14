import React, { useState, useEffect, useRef } from 'react';
import LoanService from '@/services/api/LoanService';
import ProductDetailsForm, { EMPTY_DETAILS, detailsPayload, missingDetails, sentItems } from "./ProductDetailsForm";
import { PhotoPicker, uploadCollateralPhotos } from "@/components/collateral/CollateralPhotos";
import { usePermissions } from '@/hooks/permissions/usePermissions';
import MemberService from '@/services/api/MemberService';
import StaffService from '@/services/api/StaffService';
import GroupService from '@/services/api/GroupService';
import OrganizationSettingsService from '@/services/api/SettingsService';
import { useForm, Controller } from 'react-hook-form';
import { useNavigate, useLocation } from 'react-router-dom';
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import {
  AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent,
  AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { useLocalization } from '@/contexts/localization/LocalizationContext';
import GuarantorSection, { GuarantorReview } from '@/components/loans/GuarantorSection';
import useGuarantor from '@/hooks/useGuarantor';
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import {
  Command, CommandEmpty, CommandGroup, CommandInput, CommandItem,
} from "@/components/ui/command";
import {
  Popover, PopoverContent, PopoverTrigger,
} from "@/components/ui/popover";
import {
  User, Search, AlertCircle, CheckCircle, Loader2, X, ChevronRight, ChevronLeft, Wallet, Users, ClipboardCheck, Coins, Phone, Mail, IdCard, ReceiptText, FileText, Upload, SlidersHorizontal, ChevronDown, ChevronUp, Info, Star, PlusCircle, Building2, AlertTriangle,
} from 'lucide-react';
import { cn } from '@/lib/utils';
import { apiErrorMessage } from '@/utils/apiError';
import ExtraFeesEditor, { cleanFees, EMPTY_FEE } from './ExtraFeesEditor';
import ProductChargeOverrides, { chargeOverrideFees, chargeOverrideValues } from '@/components/loans/ProductChargeOverrides';
import { effectiveProcessingFee, formatProcessingFee } from '@/components/loans/NetDeductionOptions';
import { AmountInput } from "@/components/ui/amount-input";
import ActivateClientInline from "./ActivateClientInline";
import TermInput, { cycleUnit, ratePeriodText, termText } from "@/components/loans/TermInput";

/* ══════════════════════════ CONSTANTS ══════════════════════════ */

const STEPS = [
  { id: 1, name: 'Applicant',    icon: User           },
  { id: 2, name: 'Loan Details', icon: Wallet         },
  { id: 3, name: 'Guarantor',    icon: Users          },
  { id: 4, name: 'Review',       icon: ClipboardCheck },
];

const BRAND       = 'var(--brand-primary)';
const BRAND_DARK  = 'var(--brand-accent)';
const BRAND_LIME  = 'var(--brand-secondary)';

/* ══════════════════════════ HELPERS ══════════════════════════ */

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
    // (a registration fee left off this loan comes back as a bare marker — not a charge)
    extraFees:           (data.extra_fees || []).filter(f => !f.skip),
    total:               parseFloat(data.total_repayment),
    installmentsCount:   data.installments?.length ?? 0,
    installmentAmount:   installmentAmounts[0] ?? 0,
    installmentSchedule: data.installments || [],
    equalInstallments,
    // Uneven installments on a flat loan come from fees or rounding, not a
    // declining balance — only call it reducing-balance when it is.
    declining:           !equalInstallments && String(data.interest_calculation_method || '').startsWith('reducing'),
    interestRatePct:     parseFloat(data.interest_rate),
    memberReceives:      parseFloat(data.disbursement_amount),
    disbursementType:    data.disbursement_type,
    withholds:           data.withholds || {},
    interestMethod:      data.interest_calculation_method,
    termLabel:           data.term,
    // Set only when "Only lend available funds" is on (staff only): cash there is to lend.
    availableFunds:      data.available_funds != null ? parseFloat(data.available_funds) : null,
  };
};

const fmt = (n) =>
  Number(n).toLocaleString('en-KE', { minimumFractionDigits: 2, maximumFractionDigits: 2 });

const fmtDuration = (product) =>
  product?.repayment_cycle ? product.term_label
  : product?.duration_unit === 'calendar_month'
    ? `${product.loan_duration} month${product.loan_duration != 1 ? 's' : ''} (calendar)`
    : `${product?.loan_duration} days`;

/* ══════════════════════════ SUB-COMPONENTS ══════════════════════════ */

/** Step progress bar */
const StepBar = React.memo(({ currentStep }) => (
  <div className="flex items-center">
    {STEPS.map((step, index) => {
      const Icon     = step.icon;
      const isActive = currentStep === step.id;
      const isDone   = currentStep > step.id;
      return (
        <React.Fragment key={step.id}>
          <div className="flex flex-col items-center">
            <div className={cn(
              'flex h-9 w-9 items-center justify-center rounded-full border-2 transition-colors',
              isDone   && 'border-brand-primary bg-brand-primary text-white',
              isActive && 'border-brand-primary bg-card text-brand-primary',
              !isDone && !isActive && 'border-border bg-card text-muted-foreground',
            )}>
              {isDone ? <CheckCircle className="h-4 w-4" /> : <Icon className="h-4 w-4" />}
            </div>
            <span className={cn(
              'mt-1.5 text-center text-xs font-semibold',
              isActive && 'text-brand-primary',
              isDone   && 'text-brand-primary',
              !isDone && !isActive && 'text-muted-foreground',
            )}>
              {step.name}
            </span>
          </div>
          {index < STEPS.length - 1 && (
            <div className={cn('mb-5 h-0.5 flex-1 mx-2 transition-colors', isDone ? 'bg-brand-primary' : 'bg-border')} />
          )}
        </React.Fragment>
      );
    })}
  </div>
));
StepBar.displayName = 'StepBar';

/** Form field wrapper */
const Field = React.memo(({ label, icon: Icon, required, error, hint, children }) => (
  <div className="space-y-1.5">
    <Label className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-muted-foreground">
      {label}
      {required && <span className="text-red-400 font-bold">*</span>}
    </Label>
    {children}
    {hint && !error && (
      <p className="flex items-center gap-1 text-[10px] text-muted-foreground">
        <Info className="h-3 w-3 shrink-0" />{hint}
      </p>
    )}
    {error && (
      <p className="flex items-center gap-1 text-[10px] text-red-500 font-semibold">
        <AlertCircle className="h-3 w-3 shrink-0" />{error}
      </p>
    )}
  </div>
));
Field.displayName = 'Field';

/** Review row — used in step 4 and member card */
const ReviewRow = ({ label, value, overridden }) => (
  <div>
    <span className="text-[10px] font-bold uppercase tracking-wider text-muted-foreground flex items-center gap-1">
      {label}
      {overridden && (
        <span className="inline-flex items-center rounded px-1 py-0 text-[9px] font-bold uppercase tracking-wider bg-brand-primary/10 text-brand-primary border border-brand-primary/20 ml-1">
          adjusted
        </span>
      )}
    </span>
    <p className="font-semibold text-sm text-foreground mt-0.5">{value || '—'}</p>
  </div>
);

/** Branded input — consistent across all steps */
// `amount` → a money field with thousands separators (AmountInput).
const BrandInput = React.forwardRef(({ amount, className, ...props }, ref) => {
  const Field = amount ? AmountInput : Input;
  return (
    <Field
      ref={ref}
      {...props}
      className={cn(
        'h-10 rounded-xl border-border bg-muted text-sm',
        'focus:ring-2 focus:ring-brand-primary/20 focus:border-brand-primary/40',
        'transition-all',
        className,
      )}
    />
  );
});
BrandInput.displayName = 'BrandInput';

/* ══════════════════════════ MAIN COMPONENT ══════════════════════════ */

const CYCLE_LABELS = {
  daily: 'Daily', weekly: 'Weekly', biweekly: 'Every 2 weeks', monthly: 'Monthly',
  bimonthly: 'Every 2 months', quarterly: 'Quarterly', lump_sum: 'Lump sum at the end',
};

const AddLoanApplication = () => {
  const {
    register, handleSubmit, setValue, getValues, control, trigger, watch,
    formState: { errors },
  } = useForm({
    mode: 'onChange',
    defaultValues: {
      applicant:        '',
      loan_product:     '',
      principal_amount: '',
    },
  });

  const navigate           = useNavigate();
  const { currencySymbol } = useLocalization();

  const [loading,       setLoading]       = useState(false);
  const [currentStep,   setCurrentStep]   = useState(1);
  const [toast,         setToast]         = useState(null);
  const [loanProducts,  setLoanProducts]  = useState([]);
  const [memberSearch,  setMemberSearch]  = useState('');
  const [members,       setMembers]       = useState([]);
  const [selectedMember,  setSelectedMember]  = useState(null);
  // Loan officer this loan is credited to. Only admins/branch managers get the list
  // (the API refuses others); a loan officer's own applications are theirs automatically.
  const [officers,        setOfficers]        = useState(null);
  const [officerId,       setOfficerId]       = useState('auto');
  useEffect(() => {
    StaffService.getLoanOfficers()
      .then((d) => setOfficers(d?.results ?? d ?? []))
      .catch(() => setOfficers(null));
  }, []);
  const chosenOfficer = officerId !== 'auto' ? (officers || []).find(o => String(o.id) === officerId) : null;
  // Group lending: the client's group, savings and savings-based loan cap (in_group false otherwise).
  const [groupInfo,       setGroupInfo]       = useState(null);
  const [limitReview,     setLimitReview]     = useState(null);
  const [selectedProduct, setSelectedProduct] = useState(null);
  const { hasPermission } = usePermissions();
  // The product's own fields + collateral (ProductDetailsForm); spec = what the product asks for.
  const [productDetails, setProductDetails] = useState(EMPTY_DETAILS);
  const [productSpec, setProductSpec] = useState(null);
  const [detailErrors, setDetailErrors] = useState({});
  // One-third rule blocked the application: an approver can tick this and submit again.
  const [affordability, setAffordability] = useState({ message: "", override: false });
  const [openMemberSearch, setOpenMemberSearch] = useState(false);
  const [orgProcessingFee, setOrgProcessingFee]  = useState(500);
  const [orgProcessingFeeType, setOrgProcessingFeeType] = useState('flat');
  const [orgFeeToggles, setOrgFeeToggles] = useState({ legal_fee_enabled: false, processing_fee_enabled: false });
  // Concurrent-loans policy is now an organization-wide governance setting
  // (settings.GovernanceSettings.allow_multiple_active_loans) instead of a
  // per-product toggle — see loans/models/loan_application.py clean().
  const [orgAllowMultipleLoans, setOrgAllowMultipleLoans] = useState(false);
  // The product's processing fee as charged: its own flat fee/% or the org default.
  const productProcessingFeeLabel = formatProcessingFee(effectiveProcessingFee({
    fixed:   selectedProduct?.processing_fee_fixed ?? selectedProduct?.processing_fee,
    rate:    selectedProduct?.processing_fee_rate,
    orgFee:  orgProcessingFee,
    orgType: orgProcessingFeeType,
  }), currencySymbol);

  /* active loan check */
  const [activeLoanCheck, setActiveLoanCheck] = useState({
    checking: false, hasActive: false, loanRef: null, status: null,
  });

  /* registered guarantors */
  const [loadingGuarantors,    setLoadingGuarantors]    = useState(false);
  const guarantor = useGuarantor();

  /* rate overrides */
  const [overridesOpen, setOverridesOpen] = useState(false);
  const [overrides,     setOverrides]     = useState({ interest_rate: '', legal_fee_rate: '', processing_fee: '', term_override: '', cycle_override: '', term_unit_override: '' });
  const [extraFees,     setExtraFees]     = useState([]);
  // This loan's figure for each of the product's own charges ("" = product's, "0" = waived).
  const [chargeValues,  setChargeValues]  = useState({});
  const chargeFees = chargeOverrideFees(selectedProduct?.charges, chargeValues);
  // The client's registration fee, when they pay it through their first loan:
  // the server adds it; the officer can only leave it off this loan.
  const [regFeeSkip, setRegFeeSkip] = useState(false);
  const sentFees = [...cleanFees(extraFees), ...chargeFees,
                    ...(regFeeSkip ? [{ source: 'registration', skip: true }] : [])];
  const feesKey  = JSON.stringify(sentFees);
  const [previewError,  setPreviewError]  = useState(null);
  const [confirmData,   setConfirmData]   = useState(null);   // form values awaiting the duration check

  /* ── derived ── */
  const watchedAmount = watch('principal_amount');
  const hasOverrides  = overrides.interest_rate !== '' || overrides.legal_fee_rate !== '' || overrides.processing_fee !== '' || overrides.term_override !== '' || overrides.cycle_override !== '';
  const anyAdjusted   = hasOverrides || chargeFees.length > 0;
  const canDeductFees = selectedProduct?.disbursement_type !== 'full';

  const [loanDetails, setLoanDetails]               = useState(null);
  // Chattel fee: only where one is charged (by the organisation, the product or this loan), or
  // where a lender that charges it has set it to 0 for this client.
  const showChattel = Number(overrides.legal_fee_rate) > 0 || loanDetails?.legalFee > 0
    || (orgFeeToggles.legal_fee_enabled && (Number(selectedProduct?.legal_fee_rate) > 0 || overrides.legal_fee_rate !== ''));
  const [loanDetailsLoading, setLoanDetailsLoading]  = useState(false);
  const regFeeEntry = loanDetails?.extraFees?.find(f => f.source === 'registration' && Number(f.amount) > 0) || null;
  useEffect(() => { setRegFeeSkip(false); }, [selectedMember?.id]);

  /* ── fetch the loan math preview from the backend (debounced) — never
     re-implement this math client-side, see mapLoanPreview() above ── */
  useEffect(() => {
    const principal = parseFloat(watchedAmount);
    if (!selectedProduct || isNaN(principal) || principal <= 0) {
      setLoanDetails(null);
      return;
    }
    setLoanDetailsLoading(true);
    const handle = setTimeout(() => {
      LoanService.calculateLoanPreview({
        loan_product:     selectedProduct.id,
        principal_amount: principal,
        ...(selectedMember?.id && { applicant: selectedMember.id }),
        ...(overrides.interest_rate  !== '' && { interest_rate:  overrides.interest_rate }),
        ...(overrides.legal_fee_rate !== '' && { legal_fee_rate: overrides.legal_fee_rate }),
        ...(overrides.processing_fee !== '' && { processing_fee: overrides.processing_fee }),
        ...(overrides.term_override  !== '' && { term_override:  overrides.term_override }),
        ...(overrides.cycle_override !== '' && { cycle_override: overrides.cycle_override }),
        ...(overrides.term_override !== '' && overrides.term_unit_override && { term_unit_override: overrides.term_unit_override }),
        ...(sentFees.length && { extra_fees: sentFees }),
      })
        .then((data) => { setLoanDetails(mapLoanPreview(data)); setPreviewError(null); })
        .catch((err) => {
          setLoanDetails(null);
          const d = err?.response?.data;
          setPreviewError(d?.term_override || d?.cycle_override || d?.interest_rate || d?.extra_fees || d?.detail || null);
        })
        .finally(() => setLoanDetailsLoading(false));
    }, 300);
    return () => clearTimeout(handle);
  }, [selectedProduct, watchedAmount, overrides.interest_rate, overrides.legal_fee_rate, overrides.processing_fee, overrides.term_override, overrides.cycle_override, overrides.term_unit_override, feesKey, selectedMember?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  /* ── load products ── */
  useEffect(() => {
    (async () => {
      try {
        const products = await LoanService.listLoanProducts();
        setLoanProducts(products.filter(p => p.is_active));
      } catch (err) {
        showToast('error', apiErrorMessage(err, 'Failed to load loan products'));
      }
    })();
  }, []);

  useEffect(() => {
    OrganizationSettingsService.getSettings()
      .then((settings) => {
        const fee = settings?.financial?.loan_processing_fee;
        if (fee != null) setOrgProcessingFee(fee);
        setOrgProcessingFeeType(settings?.financial?.loan_processing_fee_type || 'flat');
        setOrgFeeToggles({
          legal_fee_enabled:      settings?.financial?.legal_fee_enabled      ?? false,
          processing_fee_enabled: settings?.financial?.processing_fee_enabled ?? false,
        });
        setOrgAllowMultipleLoans(Boolean(settings?.governance?.allow_multiple_active_loans));
      })
      .catch(() => {});
  }, []);

  /* ── helpers ── */
  const showToast = (type, message) => {
    setToast({ type, message });
    setTimeout(() => setToast(null), type === "error" ? 10000 : 5000);
  };

  // A new repayment cycle moves the duration unit to match (4 on monthly = 4 months).
  const updateOverride = (field, value) => setOverrides(prev => {
    const next = { ...prev, [field]: value };
    if (field === 'cycle_override') {
      const unit = cycleUnit(selectedProduct, value);
      if (unit !== null) next.term_unit_override = unit;
    }
    return next;
  });
  const clearOverrides = () => { setOverrides({ interest_rate: '', legal_fee_rate: '', processing_fee: '', term_override: '', cycle_override: '', term_unit_override: '' }); setExtraFees([]); setChargeValues({}); setRegFeeSkip(false); };

  const handleProductSelect = (productId) => {
    const product = loanProducts.find(p => p.id === parseInt(productId));
    setSelectedProduct(product || null);
    setProductDetails(EMPTY_DETAILS); setDetailErrors({});
    setValue('loan_product', productId);
    clearOverrides();
    setOverridesOpen(false);
  };

  /* ── arriving from the Loan Calculator: fill in the quoted terms once ── */
  const location     = useLocation();
  const quoteApplied = useRef(false);
  useEffect(() => {
    const quote = location.state?.fromQuote;
    if (!quote || quoteApplied.current || !loanProducts.length) return;
    quoteApplied.current = true;
    if (!loanProducts.some(p => String(p.id) === String(quote.productId))) return;
    handleProductSelect(String(quote.productId));   // resets overrides — set them after
    setValue('principal_amount', String(quote.amount), { shouldValidate: true });
    const quoted = { interest_rate: '', legal_fee_rate: '', processing_fee: '', term_override: '', cycle_override: '', term_unit_override: '', ...quote.overrides };
    setOverrides(quoted);
    setExtraFees(quote.extraFees || []);
    setChargeValues(quote.chargeValues || {});
    setOverridesOpen(Object.values(quoted).some(v => v !== '') || (quote.extraFees || []).length > 0
      || Object.values(quote.chargeValues || {}).some(v => v !== ''));
    // Drop the state so a refresh doesn't fill the form again.
    navigate(location.pathname, { replace: true, state: null });
    showToast('success', 'Loan terms filled in from the calculator — choose the applicant to continue.');
  }, [loanProducts]); // eslint-disable-line react-hooks/exhaustive-deps

  /* ── arriving from a loan's "Top up": the client, their product, and the loan it clears ── */
  const [topup, setTopup] = useState(null);       // { loanId, loanRef, balance, productId, member }
  const topupRef = useRef(null);                  // read inside handleMemberSelect (no stale closure)
  const topupApplied = useRef(false);
  useEffect(() => {
    const t = location.state?.topup;
    if (!t || topupApplied.current || !loanProducts.length) return;
    topupApplied.current = true;
    topupRef.current = t;
    setTopup(t);
    if (t.member) handleMemberSelect(t.member);
    const product = t.productId && loanProducts.find(p => String(p.id) === String(t.productId));
    if (product) {
      handleProductSelect(String(product.id));   // resets overrides — set them after
      // The previous loan's rate and term, and a top-up charge for staff to fill in (blank = none).
      const str = (v) => (v != null && v !== '' ? String(v) : '');
      setOverrides({
        interest_rate: str(t.interestRate),
        // Never copied: the product works it out on the new amount (copying it charged it twice
        // on products that also have a processing fee among their own charges).
        processing_fee: '',
        legal_fee_rate: Number(t.legalFeeRate) > 0 ? str(t.legalFeeRate) : '',
        term_override: str(t.termOverride), cycle_override: t.cycleOverride || '', term_unit_override: t.termUnitOverride || '',
      });
      // The previous loan's own charges, its values for the product's charges, and a top-up fee row.
      const prev = t.extraFees || [];
      const own = prev.filter((f) => !f.source && f.name && Number(f.value) > 0
          // One-off to that loan: its own top-up fee, or an old balance typed in as a charge.
          && !/^(top-?up fee|outstanding bal)/i.test(f.name.trim()))
        .map((f) => ({ name: f.name, type: f.type || 'fixed', value: String(f.value), deduct: !!f.deduct, for_others: !!f.for_others }));
      setExtraFees([...own, { ...EMPTY_FEE, name: 'Top-up fee', deduct: product.disbursement_type !== 'full' }]);
      setChargeValues(chargeOverrideValues(prev));
      setOverridesOpen(true);
    }
    navigate(location.pathname, { replace: true, state: null });
  }, [loanProducts]); // eslint-disable-line react-hooks/exhaustive-deps
  // What the top-up clears: unpaid "principal", principal + "arrears", or "full" (everything owed).
  const [payoffMode, setPayoffMode] = useState('principal');
  const topupBalance = topup ? parseFloat(topup.options?.[payoffMode] ?? topup.balance) || 0 : 0;
  const clientReceives = loanDetails ? Math.max(loanDetails.memberReceives - topupBalance, 0) : 0;
  // Warn while typing, not only when the disbursement is refused at the end.
  const shortOfFunds = loanDetails?.availableFunds != null && clientReceives > loanDetails.availableFunds;
  // The old balance also typed in as a charge, or a processing fee entered on top of the product's own.
  const doubleBalance = topup && extraFees.some((f) => /(outstanding|previous|old)\b.*\bbal/i.test(f.name) && Number(f.value) > 0);
  const doubleProcessing = Number(overrides.processing_fee) > 0 && (selectedProduct?.charges || []).some(
    (c) => /processing/i.test(c.name) && Number(chargeValues[c.name] || c.value) > 0);
  // "Waive charges": processing, chattel and every other charge set to 0 for this top-up.
  const waiveCharges = () => {
    setOverrides((o) => ({ ...o, processing_fee: '0', ...(orgFeeToggles.legal_fee_enabled && { legal_fee_rate: '0' }) }));
    setExtraFees([]);
    setChargeValues(Object.fromEntries((selectedProduct?.charges || []).map((c) => [c.name, '0'])));
    setOverridesOpen(true);
    showToast('success', 'Charges waived for this top-up — you can still add one back below.');
  };

  /* ── member search ── */
  const searchMembers = async (q) => {
    if (!q || q.length < 2) return setMembers([]);
    try { setMembers(await MemberService.searchMembers(q)); }
    catch (e) { console.error(e); }
  };

  /* ── member select: check active loans + fetch guarantors in parallel ── */
  const handleMemberSelect = async (member) => {
    setSelectedMember(member);
    setValue('applicant', member.id);
    setOpenMemberSearch(false);
    setMemberSearch('');
    setMembers([]);

    guarantor.reset();

    setActiveLoanCheck({ checking: true, hasActive: false, loanRef: null, status: null });
    setLoadingGuarantors(true);
    setLimitReview(null);
    MemberService.getLimitReview(member.id).then(setLimitReview).catch(() => {});
    setGroupInfo(null);
    GroupService.eligibility(member.id).then(setGroupInfo).catch(() => {});

    const [loansResult, guarantorsResult] = await Promise.allSettled([
      LoanService.listLoanApplications({ applicant: member.id }),
      MemberService.listGuarantors(member.id),
    ]);

    if (loansResult.status === 'fulfilled') {
      const ACTIVE = ['Pending', 'Approved', 'Disbursing', 'Disbursed', 'Active'];
      const blocking = loansResult.value.find(l => ACTIVE.includes(l.loan_status)
        && String(l.id) !== String(topupRef.current?.loanId));
      setActiveLoanCheck(blocking
        ? { checking: false, hasActive: true, loanRef: blocking.application_ref, status: blocking.loan_status }
        : { checking: false, hasActive: false, loanRef: null, status: null }
      );
    } else {
      setActiveLoanCheck({ checking: false, hasActive: false, loanRef: null, status: null });
    }

    if (guarantorsResult.status === 'fulfilled') {
      const guarantors = guarantorsResult.value || [];
      guarantor.setRegisteredList(guarantors);
      if (guarantors.length > 0) guarantor.pickRegistered(guarantors.find(g => g.is_primary) || guarantors[0]);
    }
    setLoadingGuarantors(false);
  };

  const clearMember = () => {
    topupRef.current = null;
    setTopup(null);
    setSelectedMember(null);
    setLimitReview(null);
    setGroupInfo(null);
    setValue('applicant', '');
    setActiveLoanCheck({ checking: false, hasActive: false, loanRef: null, status: null });
    guarantor.reset();
  };

  /* ── step validation ── */
  const validateStep = async (step) => {
    switch (step) {
      case 1:
        if (!selectedMember) { showToast('error', 'Please select a client to continue.'); return false; }
        if (activeLoanCheck.checking) { showToast('error', 'Checking client loan status, please wait…'); return false; }
        if (activeLoanCheck.hasActive && !orgAllowMultipleLoans) {
          showToast('error', `${selectedMember.full_name} already has an active loan (${activeLoanCheck.loanRef} — ${activeLoanCheck.status}). Your organization's policy doesn't allow multiple active loans — close it before applying.`);
          return false;
        }
        return true;
      case 2: {
        if (!selectedProduct) { showToast('error', 'Please select a loan product.'); return false; }
        const ok = await trigger(['loan_product', 'principal_amount']);
        if (!ok) return false;
        const amount = parseFloat(getValues('principal_amount'));
        if (!isNaN(amount)) {
          if (amount < parseFloat(selectedProduct.min_amount)) {
            showToast('error', `Minimum amount for this product is ${currencySymbol} ${fmt(selectedProduct.min_amount)}.`); return false;
          }
          if (amount > parseFloat(selectedProduct.max_amount)) {
            showToast('error', `Maximum amount for this product is ${currencySymbol} ${fmt(selectedProduct.max_amount)}.`); return false;
          }
          if (groupInfo?.max_loan != null && amount > parseFloat(groupInfo.max_loan)) {
            showToast('error', `${selectedMember.full_name}'s savings allow up to ${currencySymbol} ${fmt(groupInfo.max_loan)} (${groupInfo.multiplier}× savings).`); return false;
          }
          if (topup && amount <= topupBalance) {
            showToast('error', `A top-up must be more than the ${currencySymbol} ${fmt(topupBalance)} it clears on ${topup.loanRef}.`); return false;
          }
          if (Number(selectedMember?.loan_limit) > 0 && amount > parseFloat(selectedMember.loan_limit)) {
            showToast('error', `Amount exceeds client's loan limit of ${currencySymbol} ${fmt(selectedMember.loan_limit)}.`); return false;
          }
        }
        const missing = missingDetails(productSpec, productDetails);
        if (missing.length) { showToast('error', `Please fill in: ${missing.join(', ')}.`); return false; }
        return true;
      }
      case 3: {
        const problem = guarantor.problem({ groupGuaranteed: !!groupInfo?.group_guarantees });
        if (problem) { showToast('error', problem); return false; }
        return true;
      }
      default: return true;
    }
  };

  const handleNext = async (e) => {
    e.preventDefault();
    if (await validateStep(currentStep)) setCurrentStep(s => Math.min(s + 1, STEPS.length));
  };
  const handlePrevious = () => setCurrentStep(s => Math.max(s - 1, 1));

  /* ── submit ── */
  // Submitting asks first: a blank duration books the product's own, which staff have missed.
  const onSubmit = (data) => {
    setConfirmData(data);
  };

  const submitLoan = async (data) => {
    setLoading(true);
    try {
      const details = detailsPayload(productSpec, productDetails);
      const items = sentItems(productSpec, productDetails);
      let saved;
      setDetailErrors({});

      if (guarantor.hasFiles) {
        const formData = new FormData();
        formData.append('applicant',        data.applicant);
        formData.append('loan_product',     data.loan_product);
        formData.append('principal_amount', data.principal_amount);
        if (topup) { formData.append('topup_of', topup.loanId); formData.append('topup_payoff_mode', payoffMode); }
        guarantor.appendTo(formData);
        if (details.product_category) formData.append('product_category', details.product_category);
        if (details.custom_fields) formData.append('custom_fields', JSON.stringify(details.custom_fields));
        if (details.collateral)    formData.append('collateral',    JSON.stringify(details.collateral));
        if (details.payee)         formData.append('payee',         JSON.stringify(details.payee));
        if (affordability.override) formData.append('affordability_override', 'true');
        if (chosenOfficer) formData.append('assigned_officer', chosenOfficer.id);
        if (overrides.interest_rate  !== '') formData.append('interest_rate',  overrides.interest_rate);
        if (overrides.legal_fee_rate !== '') formData.append('legal_fee_rate', overrides.legal_fee_rate);
        if (overrides.processing_fee !== '') formData.append('processing_fee', overrides.processing_fee);
        if (overrides.term_override  !== '') formData.append('term_override',  overrides.term_override);
        if (overrides.cycle_override !== '') formData.append('cycle_override', overrides.cycle_override);
        if (overrides.term_override !== '' && overrides.term_unit_override) formData.append('term_unit_override', overrides.term_unit_override);
        if (sentFees.length) formData.append('extra_fees', JSON.stringify(sentFees));
        saved = await LoanService.addLoanApplication(formData);
      } else {
        saved = await LoanService.addLoanApplication({
          applicant:        data.applicant,
          loan_product:     data.loan_product,
          principal_amount: data.principal_amount,
          ...(topup && { topup_of: topup.loanId, topup_payoff_mode: payoffMode }),
          ...details,
          ...(affordability.override && { affordability_override: true }),
          ...(chosenOfficer && { assigned_officer: chosenOfficer.id }),
          ...guarantor.payload(),
          ...(overrides.interest_rate  !== '' && { interest_rate:  parseFloat(overrides.interest_rate)  }),
          ...(overrides.legal_fee_rate !== '' && { legal_fee_rate: parseFloat(overrides.legal_fee_rate) }),
          ...(overrides.processing_fee !== '' && { processing_fee: parseFloat(overrides.processing_fee) }),
          ...(overrides.term_override  !== '' && { term_override:  parseInt(overrides.term_override, 10) }),
          ...(overrides.cycle_override !== '' && { cycle_override: overrides.cycle_override }),
          ...(overrides.term_override !== '' && overrides.term_unit_override && { term_unit_override: overrides.term_unit_override }),
          ...(sentFees.length && { extra_fees: sentFees }),
        });
      }

      // The loan is in: a photo that won't upload mustn't read as a failed application.
      let failed = 0;
      for (const [i, item] of items.entries()) {
        const id = saved?.data?.collateral_ids?.[i];
        failed += id ? await uploadCollateralPhotos(saved.data.id, id, item.photos) : item.photos.length;
      }
      if (failed) {
        const them = failed > 1 ? 'them' : 'it';
        showToast('error', `The loan was submitted, but ${failed} photo${failed > 1 ? 's' : ''} didn't upload. Add ${them} under Collateral on the loan.`);
        setTimeout(() => navigate('/loan-applications'), 6000);
        return;
      }
      showToast('success', 'Loan application submitted successfully!');
      setTimeout(() => navigate('/loan-applications'), 2000);
    } catch (err) {
      const errData = err.response?.data;
      // Product field / collateral problems: show them on the fields and go back to that step.
      const fieldErrors = errData?.errors || {};
      if (fieldErrors.affordability) setAffordability({ message: [].concat(fieldErrors.affordability)[0], override: false });
      if (fieldErrors.guarantor || fieldErrors.guarantor_member) setCurrentStep(3);
      if (fieldErrors.custom_fields || fieldErrors.collateral || fieldErrors.payee || fieldErrors.product_category) {
        setDetailErrors({ custom_fields: fieldErrors.custom_fields, collateral: fieldErrors.collateral,
                          product_category: fieldErrors.product_category,
                          payee: [].concat(fieldErrors.payee || [])[0] });
        setCurrentStep(2);
      }
      console.error('Loan application failed:', err);
      showToast('error', apiErrorMessage(err, 'Failed to submit loan application.'));
    } finally {
      setLoading(false);
    }
  };

  const termAdjusted = overrides.term_override !== '';
  const durationLabel = termAdjusted
    ? termText(selectedProduct, overrides.term_override, overrides.term_unit_override)
    : fmtDuration(selectedProduct);

  const reviewData = currentStep === 4 ? getValues() : null;

  /* ══════════════════════════ RENDER ══════════════════════════ */
  return (
    <div className="min-h-screen bg-background p-6">

      {/* ── Toast ── */}
      {toast && (
        <div className="fixed top-4 right-4 z-[100] max-w-sm">
          <div className={cn(
            'flex items-center gap-3 rounded-2xl border px-4 py-3 text-xs font-semibold shadow-xl bg-card',
            toast.type === 'success' ? 'border-brand-secondary/50 text-brand-primary' : 'border-red-200 text-red-600',
          )}>
            {toast.type === 'success'
              ? <CheckCircle className="h-3.5 w-3.5 shrink-0 text-brand-secondary" />
              : <AlertCircle className="h-3.5 w-3.5 shrink-0" />}
            <span className="flex-1">{toast.message}</span>
            <button onClick={() => setToast(null)} className="opacity-40 hover:opacity-80 ml-2">
              <X className="h-3 w-3" />
            </button>
          </div>
        </div>
      )}

      <div className="max-w-3xl mx-auto space-y-5">

        {/* Page title */}
        <div>
          <h1 className="text-2xl font-bold text-foreground">{topup ? 'Top-up Application' : 'New Loan Application'}</h1>
        </div>

        {/* Step bar */}
        <Card className="border border-border shadow-sm">
          <CardContent className="pt-5 pb-4 px-6">
            <StepBar currentStep={currentStep} />
          </CardContent>
        </Card>

        {topup && (
          <div className="rounded-xl border border-brand-primary/20 bg-brand-primary/5 px-4 py-2.5 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-brand-primary dark:text-brand-secondary">
            <PlusCircle className="h-4 w-4 shrink-0" />
            <span>
              Top-up of <span className="font-mono font-bold">{topup.loanRef}</span>{!topup.options && <> clears <strong>{currencySymbol} {fmt(topupBalance)}</strong></>}
            </span>
            {loanDetails && (
              <span>Client gets <strong>{currencySymbol} {fmt(clientReceives)}</strong></span>
            )}
            {topup.options && (
              <select value={payoffMode} onChange={(e) => setPayoffMode(e.target.value)} aria-label="What the top-up clears"
                      className="rounded-lg border border-border bg-card px-2 py-1 text-xs text-foreground">
                <option value="principal">Clear principal ({fmt(topup.options.principal)})</option>
                <option value="arrears">Clear principal + arrears ({fmt(topup.options.arrears)})</option>
                <option value="full">Clear full balance ({fmt(topup.options.full)})</option>
              </select>
            )}
            <button type="button" onClick={waiveCharges} className="ml-auto font-semibold hover:underline">Waive charges</button>
          </div>
        )}

        {(doubleBalance || doubleProcessing) && (
          <div className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-2.5 text-xs text-amber-700 space-y-1">
            {doubleBalance && <p>The old balance is already taken off. Remove it from Additional charges or it is deducted twice.</p>}
            {doubleProcessing && <p>Processing fee is charged twice: this product already has one under Product charges. Clear one of them.</p>}
          </div>
        )}

        <form onSubmit={handleSubmit(onSubmit)} className="space-y-5">

          {/* ══ STEP 1 — Applicant ══ */}
          {currentStep === 1 && (
            <Card className="border border-border shadow-sm">
              <CardHeader className="rounded-t-xl bg-brand-primary px-6 py-3 mb-5 [&_*]:text-white [&_*]:border-white/40">
                <CardTitle className="flex items-center gap-2 text-base">
                  Select Applicant
                </CardTitle>
              </CardHeader>
              <CardContent className="space-y-4">

                <Field label="Search Client" icon={Search} required>
                  <Popover open={openMemberSearch} onOpenChange={setOpenMemberSearch}>
                    <PopoverTrigger asChild>
                      <Button
                        variant="outline"
                        role="combobox"
                        className="w-full justify-between h-10 rounded-xl border-border bg-muted font-normal text-sm hover:border-brand-primary/40 hover:bg-accent focus:ring-2 focus:ring-brand-primary/20"
                      >
                        {selectedMember ? (
                          <span className="flex items-center gap-2">
                            <User className="h-3.5 w-3.5 text-muted-foreground" />
                            <span className="font-mono text-xs text-brand-primary font-bold">{selectedMember.membership_number}</span>
                            <span className="text-muted-foreground">— {selectedMember.full_name}</span>
                          </span>
                        ) : (
                          <span className="text-muted-foreground">Search by membership ID or name…</span>
                        )}
                        <Search className="h-3.5 w-3.5 text-muted-foreground shrink-0" />
                      </Button>
                    </PopoverTrigger>
                    <PopoverContent className="w-[--radix-popover-trigger-width] p-0 rounded-xl" align="start">
                      <Command>
                        <CommandInput
                          placeholder="Type at least 2 characters…"
                          value={memberSearch}
                          onValueChange={v => { setMemberSearch(v); searchMembers(v); }}
                          className="text-sm"
                        />
                        <CommandEmpty className="py-4 text-center text-xs text-muted-foreground">No clients found.</CommandEmpty>
                        <CommandGroup className="max-h-56 overflow-auto">
                          {members.map(m => (
                            <CommandItem
                              key={m.id}
                              value={`${m.membership_number} ${m.full_name}`}
                              onSelect={() => handleMemberSelect(m)}
                              className="cursor-pointer px-4 py-2.5"
                            >
                              <div className="flex flex-col gap-0.5">
                                <span className="text-xs font-bold font-mono text-brand-primary uppercase">{m.membership_number}</span>
                                <span className="text-xs text-muted-foreground">{m.full_name}</span>
                              </div>
                            </CommandItem>
                          ))}
                        </CommandGroup>
                      </Command>
                    </PopoverContent>
                  </Popover>
                </Field>

                {/* Selected member card */}
                {selectedMember && (
                  <div className="rounded-xl border border-brand-primary/20 bg-brand-primary/5 p-4">
                    <div className="flex items-start justify-between">
                      <div className="space-y-3 flex-1">
                        <div className="flex items-center gap-2 flex-wrap">
                          <CheckCircle className="h-4 w-4 text-brand-primary shrink-0" />
                          <span className="text-sm font-bold text-brand-primary">Client Selected</span>
                          {loadingGuarantors && (
                            <span className="flex items-center gap-1 text-[10px] text-muted-foreground">
                              <Loader2 className="h-2.5 w-2.5 animate-spin" /> Loading guarantors…
                            </span>
                          )}
                          {!loadingGuarantors && guarantor.registered.length > 0 && (
                            <span className="inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-bold bg-brand-primary/10 text-brand-primary border border-brand-primary/20">
                              <Users className="h-2.5 w-2.5" />
                              {guarantor.registered.length} guarantor{guarantor.registered.length > 1 ? 's' : ''} on file
                            </span>
                          )}
                        </div>
                        <div className="grid grid-cols-2 gap-x-6 gap-y-2">
                          <ReviewRow label="Name"         value={selectedMember.full_name} />
                          <ReviewRow label="Membership #" value={selectedMember.membership_number} />
                          {selectedMember.credit_score != null && (
                            <ReviewRow label="Credit Score" value={`${selectedMember.credit_score}/100`} />
                          )}
                          {Number(selectedMember.loan_limit) > 0 && (
                            <ReviewRow label="Loan Limit" value={`${currencySymbol} ${fmt(selectedMember.loan_limit)}`} />
                          )}
                        </div>
                      </div>
                      <Button type="button" variant="ghost" size="sm" className="h-7 w-7 p-0 shrink-0" onClick={clearMember}>
                        <X className="h-3.5 w-3.5 text-muted-foreground" />
                      </Button>
                    </div>
                  </div>
                )}

                <ActivateClientInline member={selectedMember} onActivated={setSelectedMember} />

                {groupInfo?.in_group && (
                  <div className={cn(
                    "rounded-xl border px-4 py-3 text-xs",
                    groupInfo.blocked ? "border-destructive/30 bg-destructive/5 text-destructive"
                      : "border-brand-primary/25 bg-brand-primary/5 text-brand-primary dark:text-brand-secondary",
                  )}>
                    <p className="text-sm font-bold">Member of {groupInfo.group.name}</p>
                    {groupInfo.blocked ? <p className="mt-0.5">{groupInfo.blocked}</p> : (
                      <p className="mt-0.5">
                        Savings {currencySymbol} {fmt(groupInfo.savings)}
                        {groupInfo.max_loan != null && <> · can borrow up to <strong>{currencySymbol} {fmt(groupInfo.max_loan)}</strong> ({groupInfo.multiplier}× savings)</>}
                        .{groupInfo.group_guarantees && " The rest of the group will be added as guarantors."}
                      </p>
                    )}
                  </div>
                )}

                {/* Loan status indicators */}
                {activeLoanCheck.checking && (
                  <div className="flex items-center gap-2 rounded-xl border border-border bg-muted px-4 py-3">
                    <Loader2 className="h-3.5 w-3.5 animate-spin text-muted-foreground shrink-0" />
                    <p className="text-xs text-muted-foreground">Checking client loan status…</p>
                  </div>
                )}

                {!activeLoanCheck.checking && activeLoanCheck.hasActive && (
                  <div className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3.5 flex items-start gap-3">
                    <AlertCircle className="h-4 w-4 text-amber-500 shrink-0 mt-0.5" />
                    <div className="flex-1 min-w-0">
                      <p className="text-sm font-bold text-amber-700">Client has an active loan</p>
                      <p className="text-xs text-amber-600 mt-0.5">
                        <span className="font-mono font-bold">{activeLoanCheck.loanRef}</span>
                        {' '}is currently <strong>{activeLoanCheck.status}</strong>.
                      </p>
                    </div>
                  </div>
                )}

                {!activeLoanCheck.checking && !activeLoanCheck.hasActive && selectedMember && (
                  <div className="flex items-center gap-2 rounded-xl border border-brand-secondary/40 bg-brand-secondary/8 px-4 py-2.5">
                    <CheckCircle className="h-3.5 w-3.5 text-brand-primary shrink-0" />
                    <p className="text-xs text-brand-primary font-semibold">No active loans</p>
                  </div>
                )}

              </CardContent>
            </Card>
          )}

          {/* ══ STEP 2 — Loan Details ══ */}
          {currentStep === 2 && (
            <div className="space-y-5">
              <Card className="border border-border shadow-sm">
                <CardHeader className="rounded-t-xl bg-brand-primary px-6 py-3 mb-5 [&_*]:text-white [&_*]:border-white/40">
                  <CardTitle className="flex items-center gap-2 text-base">
                    Loan Details
                  </CardTitle>
                </CardHeader>
                <CardContent className="space-y-5">

                  <div className="grid gap-5 md:grid-cols-2">
                    <Field label="Loan Product" icon={Coins} required error={errors.loan_product?.message}>
                      <Controller
                        name="loan_product" control={control}
                        rules={{ required: 'Loan product is required' }}
                        render={({ field }) => (
                          <Select
                            onValueChange={(value) => { field.onChange(value); handleProductSelect(value); }}
                            value={field.value}
                          >
                            <SelectTrigger className="h-10 rounded-xl border-border bg-muted focus:ring-2 focus:ring-brand-primary/20">
                              <SelectValue placeholder="Select a product">{selectedProduct?.name}</SelectValue>
                            </SelectTrigger>
                            <SelectContent className="rounded-xl">
                              {loanProducts.map(p => (
                                <SelectItem key={p.id} value={p.id.toString()} className="text-sm">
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
                      icon={Coins} required
                      error={errors.principal_amount?.message}
                    >
                      <BrandInput amount
                        step="0.01" placeholder="e.g. 50,000"
                        {...register('principal_amount', {
                          required: 'Amount is required',
                          min: { value: 0.01, message: 'Must be greater than 0' },
                          validate: (val) => {
                            const v = parseFloat(val);
                            if (isNaN(v) || v <= 0) return 'Must be greater than 0';
                            if (selectedProduct) {
                              if (v < parseFloat(selectedProduct.min_amount))
                                return `Min amount is ${currencySymbol} ${fmt(selectedProduct.min_amount)}`;
                              if (v > parseFloat(selectedProduct.max_amount))
                                return `Max amount is ${currencySymbol} ${fmt(selectedProduct.max_amount)}`;
                            }
                            if (Number(selectedMember?.loan_limit) > 0 && v > parseFloat(selectedMember.loan_limit))
                              return `Exceeds client limit of ${currencySymbol} ${fmt(selectedMember.loan_limit)}`;
                            return true;
                          },
                        })}
                      />
                      {shortOfFunds && (
                        <p className="mt-1.5 flex items-start gap-1.5 text-xs font-medium text-amber-700 dark:text-amber-400">
                          <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                          <span>
                            Not enough funds: this pays out {currencySymbol} {fmt(clientReceives)} but only{' '}
                            {currencySymbol} {fmt(loanDetails.availableFunds)} is available. It can't be disbursed until
                            capital is recorded under Accounting → Cash &amp; Bank Accounts or repayments come in.
                          </span>
                        </p>
                      )}
                    </Field>

                    {officers && officers.length > 0 && (
                      <div className={cn(!(limitReview && limitReview.track_record?.installments_due > 0) && 'md:col-span-2')}>
                      <Field label="Assigned Staff" icon={Users}>
                        <Select value={officerId} onValueChange={setOfficerId}>
                          <SelectTrigger className="h-10 rounded-xl border-border bg-muted focus:ring-2 focus:ring-brand-primary/20">
                            <SelectValue />
                          </SelectTrigger>
                          <SelectContent className="rounded-xl">
                            <SelectItem value="auto" className="text-sm">Automatic</SelectItem>
                            {officers.map(o => (
                              <SelectItem key={o.id} value={String(o.id)} className="text-sm">
                                {o.name}{o.role_label ? ` · ${o.role_label}` : ''}
                              </SelectItem>
                            ))}
                          </SelectContent>
                        </Select>
                      </Field>
                      </div>
                    )}

                    {/* Repayment track record with this lender (see CreditScoreCard) — beside Assigned Staff. */}
                    {limitReview && limitReview.track_record?.installments_due > 0 && (
                      <Field label="Track Record" icon={Star}>
                        <div title={limitReview.reason} className="flex min-h-10 flex-col justify-center">
                          <p className="text-sm font-semibold text-foreground">
                            {limitReview.track_record.loans_repaid} repaid · {Math.round(limitReview.on_time_rate * 100)}% on time
                          </p>
                          {limitReview.action !== 'no_history' && limitReview.suggested_limit !== limitReview.current_limit && (
                            <p className="text-xs text-muted-foreground">
                              Suggested limit {currencySymbol} {fmt(limitReview.suggested_limit)}
                            </p>
                          )}
                        </div>
                      </Field>
                    )}
                  </div>


                  {/* Product info strip */}
                  {selectedProduct && (
                    <div className="grid grid-cols-2 gap-x-5 gap-y-3 border-t border-border pt-4 sm:grid-cols-4">
                      {[
                        ['Interest rate', `${selectedProduct.interest_rate}%${ratePeriodText(selectedProduct)}`],
                        ['Duration',      fmtDuration(selectedProduct)],
                        ['Min amount',    `${currencySymbol} ${fmt(selectedProduct.min_amount)}`],
                        ['Max amount',    `${currencySymbol} ${fmt(selectedProduct.max_amount)}`],
                      ].map(([label, value]) => (
                        <div key={label}>
                          <p className="text-xs text-muted-foreground">{label}</p>
                          <p className="text-sm font-semibold text-foreground mt-0.5">{value}</p>
                        </div>
                      ))}
                    </div>
                  )}

                  {/* Rate overrides accordion */}
                  {selectedProduct && (
                    <div className="rounded-xl border border-border overflow-hidden">
                      <button
                        type="button"
                        onClick={() => setOverridesOpen(o => !o)}
                        className={cn(
                          'w-full flex items-center justify-between px-4 py-3 text-sm font-medium transition-colors',
                          overridesOpen ? 'bg-brand-primary/5 border-b border-brand-primary/20' : 'bg-muted hover:bg-accent',
                        )}
                      >
                        <div className="flex items-center gap-2">
                          <span className={cn('font-bold text-sm', anyAdjusted ? 'text-brand-primary' : 'text-muted-foreground')}>
                            Rates & charges
                          </span>
                          {anyAdjusted && (
                            <span className="inline-flex items-center rounded-full px-2 py-0.5 text-[9px] font-bold bg-brand-primary/10 text-brand-primary border border-brand-primary/20 uppercase tracking-wider">
                              OVERRIDDEN
                            </span>
                          )}
                        </div>
                        <div className="flex items-center gap-2">
                          {anyAdjusted && (
                            <button
                              type="button"
                              onClick={e => { e.stopPropagation(); clearOverrides(); }}
                              className="text-[11px] font-bold text-muted-foreground hover:text-red-500 transition-colors px-1"
                            >
                              Reset
                            </button>
                          )}
                          {overridesOpen ? <ChevronUp className="h-4 w-4 text-muted-foreground" /> : <ChevronDown className="h-4 w-4 text-muted-foreground" />}
                        </div>
                      </button>

                      {overridesOpen && (
                        <div className="divide-y divide-border bg-card">
                          <div className="px-5 py-5 space-y-5">
                          {previewError && (
                            <p className="flex items-center gap-1.5 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs font-semibold text-red-600 dark:border-red-900/50 dark:bg-red-950/30">
                              <AlertCircle className="h-3.5 w-3.5 shrink-0" />{previewError}
                            </p>
                          )}
                          <p className="text-sm font-semibold text-foreground">Rates & duration</p>
                          {/* Fields share the row evenly, however many the product/org turns on. */}
                          <div className="grid gap-x-6 gap-y-6 [grid-template-columns:repeat(auto-fit,minmax(220px,1fr))]">
                            <Field
                              label={`Interest Rate (%${ratePeriodText(selectedProduct)})`} icon={ReceiptText}
                              hint={`Default ${selectedProduct.interest_rate}%${ratePeriodText(selectedProduct)}`
                                + (selectedProduct.min_interest_rate != null || selectedProduct.max_interest_rate != null
                                  ? ` · ${selectedProduct.min_interest_rate ?? '0'}–${selectedProduct.max_interest_rate ?? '∞'}%` : '')}
                            >
                              <div className="relative">
                                <BrandInput
                                  type="number" step="0.01" min="0"
                                  placeholder={`${selectedProduct.interest_rate}`}
                                  value={overrides.interest_rate}
                                  onChange={e => updateOverride('interest_rate', e.target.value)}
                                  className={cn('pr-8', overrides.interest_rate !== '' && 'border-brand-primary focus:ring-brand-primary/20')}
                                />
                                <span className="absolute right-3 top-1/2 -translate-y-1/2 text-xs text-muted-foreground pointer-events-none">%</span>
                              </div>
                            </Field>
                            <Field
                              label="Loan Duration" icon={ReceiptText}
                              hint={`Default ${selectedProduct.term_label}`
                                + (selectedProduct.min_term != null || selectedProduct.max_term != null
                                  ? ` · ${selectedProduct.min_term ?? 1}–${selectedProduct.max_term ?? '∞'}` : '')}
                            >
                              <TermInput
                                product={selectedProduct} boxClassName="rounded-xl bg-muted"
                                term={overrides.term_override} unit={overrides.term_unit_override}
                                onTerm={v => updateOverride('term_override', v)}
                                onUnit={v => updateOverride('term_unit_override', v)}
                              />
                            </Field>
                            {selectedProduct.other_cycles?.length > 0 && (
                              <Field label="Repayment Cycle" icon={ReceiptText}
                                     hint={`Default ${CYCLE_LABELS[selectedProduct.repayment_cycle] || selectedProduct.repayment_cycle}`}>
                                <select
                                  value={overrides.cycle_override}
                                  onChange={e => updateOverride('cycle_override', e.target.value)}
                                  className={cn('w-full h-10 rounded-md border border-border bg-card px-3 text-sm',
                                    overrides.cycle_override !== '' && 'border-brand-primary')}
                                >
                                  <option value="">{CYCLE_LABELS[selectedProduct.repayment_cycle] || 'Product default'}</option>
                                  {selectedProduct.other_cycles.map(c => <option key={c} value={c}>{CYCLE_LABELS[c] || c}</option>)}
                                </select>
                              </Field>
                            )}
                            {/* Lenders without a chattel fee never see it here. */}
                            {orgFeeToggles.legal_fee_enabled && (
                              <Field
                                label="Chattel Fee (%)" icon={FileText}
                                hint={`Default ${selectedProduct.legal_fee_rate ?? 0}%`}
                              >
                                <div className="relative">
                                  <BrandInput
                                    type="number" step="0.01" min="0"
                                    placeholder={`${selectedProduct.legal_fee_rate ?? 0}`}
                                    value={overrides.legal_fee_rate}
                                    onChange={e => updateOverride('legal_fee_rate', e.target.value)}
                                    className={cn('pr-8', overrides.legal_fee_rate !== '' && 'border-brand-primary focus:ring-brand-primary/20')}
                                  />
                                  <span className="absolute right-3 top-1/2 -translate-y-1/2 text-xs text-muted-foreground pointer-events-none">%</span>
                                </div>
                              </Field>
                            )}
                            {orgFeeToggles.processing_fee_enabled && (
                              <Field
                                label={`Processing Fee (${currencySymbol})`} icon={Coins}
                                hint={`Default ${productProcessingFeeLabel}`}
                              >
                                <BrandInput amount
                                  step="0.01" min="0"
                                  placeholder={productProcessingFeeLabel}
                                  value={overrides.processing_fee}
                                  onChange={e => updateOverride('processing_fee', e.target.value)}
                                  className={cn(overrides.processing_fee !== '' && 'border-brand-primary focus:ring-brand-primary/20')}
                                />
                              </Field>
                            )}
                          </div>
                          </div>

                          {(regFeeEntry || regFeeSkip) && (
                            <div className="px-5 py-5 space-y-3">
                              <div>
                                <p className="text-sm font-semibold text-foreground">Registration fee</p>
                                <p className="text-xs text-muted-foreground mt-0.5">
                                  {selectedMember?.full_name || 'This client'} pays it through their first loan (Settings → Financial). Charged once.
                                </p>
                              </div>
                              <div className="flex flex-wrap items-center gap-x-4 gap-y-2 rounded-lg border border-border px-3 py-3">
                                <div className="flex-1 min-w-[10rem]">
                                  <div className="flex items-center gap-2">
                                    <p className={cn('text-sm font-medium', regFeeSkip && 'text-muted-foreground')}>Registration fee (one-time)</p>
                                    {regFeeSkip && (
                                      <span className="rounded-full border border-border px-1.5 py-px text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">Not on this loan</span>
                                    )}
                                  </div>
                                  <p className="text-xs text-muted-foreground mt-0.5">
                                    {regFeeSkip
                                      ? 'Stays owing — the next loan picks it up, or record it on their profile.'
                                      : `${currencySymbol} ${fmt(regFeeEntry.amount)} · ${regFeeEntry.deduct ? 'deducted from payout' : regFeeEntry.placement === 'spread' ? 'spread across installments' : 'with the first installment'}`}
                                  </p>
                                </div>
                                <button type="button" onClick={() => setRegFeeSkip(v => !v)}
                                        className={cn('text-xs font-semibold', regFeeSkip ? 'text-muted-foreground hover:text-foreground' : 'text-brand-primary hover:underline')}>
                                  {regFeeSkip ? 'Add back' : 'Leave off this loan'}
                                </button>
                              </div>
                            </div>
                          )}

                          {selectedProduct.charges?.length > 0 && (
                            <div className="px-5 py-5">
                              <ProductChargeOverrides charges={selectedProduct.charges} values={chargeValues}
                                                      onChange={setChargeValues} currencySymbol={currencySymbol} compact />
                            </div>
                          )}

                          <div className="px-5 py-5">
                            <ExtraFeesEditor fees={extraFees} onChange={setExtraFees}
                                             currencySymbol={currencySymbol} canDeduct={canDeductFees} compact />
                          </div>

                          {/* Override comparison table */}
                          {hasOverrides && (
                            <div className="px-5 py-5">
                            <div className="rounded-xl border border-brand-primary/20 bg-card overflow-hidden text-xs">
                              <div className="grid grid-cols-3 text-center bg-brand-primary [&_*]:text-white">
                                <div className="px-3 py-2 border-r border-white/20">
                                  <p className="text-[9px] font-bold uppercase tracking-wider text-muted-foreground">Field</p>
                                </div>
                                <div className="px-3 py-2 border-r border-white/20">
                                  <p className="text-[9px] font-bold uppercase tracking-wider text-muted-foreground">Product default</p>
                                </div>
                                <div className="px-3 py-2">
                                  <p className="text-[9px] font-bold uppercase tracking-wider text-brand-primary">Applied to loan</p>
                                </div>
                              </div>
                              {[
                                { field: 'Interest Rate',   default: `${selectedProduct.interest_rate}%${ratePeriodText(selectedProduct)}`, applied: overrides.interest_rate  !== '' ? `${overrides.interest_rate}%${ratePeriodText(selectedProduct)}` : null },
                                ...(showChattel ? [{ field: 'Chattel Fee',    default: orgFeeToggles.legal_fee_enabled ? `${selectedProduct.legal_fee_rate ?? 0}%` : 'None',            applied: overrides.legal_fee_rate !== '' ? `${overrides.legal_fee_rate}%`                  : null }] : []),
                                ...(orgFeeToggles.processing_fee_enabled ? [{ field: 'Processing Fee', default: productProcessingFeeLabel, applied: overrides.processing_fee !== '' ? `${currencySymbol} ${overrides.processing_fee}` : null }] : []),
                              ].map(row => (
                                <div key={row.field} className="grid grid-cols-3 text-center border-t border-brand-primary/20">
                                  <div className="px-3 py-2.5 border-r border-brand-primary/20"><p className="font-semibold text-muted-foreground">{row.field}</p></div>
                                  <div className="px-3 py-2.5 border-r border-brand-primary/20 bg-muted"><p className="text-muted-foreground">{row.default}</p></div>
                                  <div className="px-3 py-2.5 bg-brand-primary/5">
                                    {row.applied
                                      ? <p className="font-bold text-brand-primary">{row.applied}</p>
                                      : <p className="text-muted-foreground italic">default</p>}
                                  </div>
                                </div>
                              ))}
                            </div>
                            </div>
                          )}
                        </div>
                      )}
                    </div>
                  )}

                </CardContent>
              </Card>

              {/* ── Loan Breakdown Card ── */}
              {loanDetails && (
                <Card className="border border-brand-primary/25 shadow-sm">
                  <CardHeader className="rounded-t-xl bg-brand-primary px-6 py-3 mb-5 [&_*]:text-white [&_*]:border-white/40">
                    <CardTitle className="flex items-center justify-between text-base">
                      <div className="flex items-center gap-2">
                        Loan Breakdown
                        {loanDetailsLoading && <Loader2 className="h-3.5 w-3.5 animate-spin text-muted-foreground" />}
                      </div>
                      {anyAdjusted && (
                        <span className="inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-[9px] font-bold bg-brand-primary/10 text-brand-primary border border-brand-primary/20 uppercase tracking-wider">
                          <SlidersHorizontal className="h-2.5 w-2.5" /> Adjusted rates
                        </span>
                      )}
                    </CardTitle>
                  </CardHeader>
                  <CardContent>
                    <div className="grid grid-cols-2 md:grid-cols-3 gap-3">
                      {[
                        {
                          label: 'Principal',
                          value: `${currencySymbol} ${fmt(loanDetails.principal)}`,
                          cls: 'bg-muted border-border',
                        },
                        {
                          // ── Amount actually disbursed — depends on the product's
                          // disbursement type (net of fees, or full principal) ──
                          label: 'Client Receives',
                          value: `${currencySymbol} ${fmt(clientReceives)}`,
                          cls: 'bg-brand-primary border-brand-primary col-span-2 md:col-span-1',
                          white: true,
                        },
                        ...(topup ? [{
                          label: `Clears ${topup.loanRef}`,
                          value: `− ${currencySymbol} ${fmt(topupBalance)}`,
                          cls: 'bg-muted border-border',
                        }] : []),
                        {
                          label: overrides.interest_rate !== '' ? `Interest (${loanDetails.interestRatePct}%${ratePeriodText(selectedProduct)} — adjusted)` : 'Interest',
                          value: `${currencySymbol} ${fmt(loanDetails.interest)}`,
                          cls: overrides.interest_rate !== '' ? 'bg-brand-primary/5 border-brand-primary/20' : 'bg-muted border-border',
                        },
                        ...(showChattel ? [{
                          label: overrides.legal_fee_rate !== ''
                            ? `Chattel Fee (${(loanDetails.legalFeeRate * 100).toFixed(0)}% — adjusted)`
                            : `Chattel Fee (${(loanDetails.legalFeeRate * 100).toFixed(0)}%)`,
                          value: `${currencySymbol} ${fmt(loanDetails.legalFee)}`,
                          cls: overrides.legal_fee_rate !== '' ? 'bg-brand-primary/5 border-brand-primary/20' : 'bg-muted border-border',
                        }] : []),
                        ...(orgFeeToggles.processing_fee_enabled ? [{
                          label: overrides.processing_fee !== '' ? 'Processing Fee (adjusted)' : 'Processing Fee',
                          value: `${currencySymbol} ${fmt(loanDetails.processingFee)}`,
                          cls: overrides.processing_fee !== '' ? 'bg-brand-primary/5 border-brand-primary/20' : 'bg-muted border-border',
                        }] : []),
                        ...(loanDetails.extraFees || []).map((f) => ({
                          label: `${f.name}${f.type === 'percent' ? ` (${Number(f.value)}%)` : ''}${f.deduct ? ' — deducted' : ''}`
                            + (f.override ? (Number(f.amount) === 0 ? ' (waived)' : ' (adjusted)') : ''),
                          value: `${currencySymbol} ${fmt(f.amount)}`,
                          cls: f.source === 'product' && !f.override ? 'bg-muted border-border' : 'bg-brand-primary/5 border-brand-primary/20',
                        })),
                        {
                          label: 'Installments',
                          value: `${loanDetails.installmentsCount}`,
                          cls: 'bg-muted border-border',
                        },
                        {
                          label: loanDetails.equalInstallments ? 'Per Installment' : loanDetails.declining ? '1st Installment (declining)' : '1st Installment',
                          value: `${currencySymbol} ${fmt(loanDetails.installmentAmount)}`,
                          cls: 'bg-muted border-border',
                        },
                        {
                          label: 'Total Repayment',
                          value: `${currencySymbol} ${fmt(loanDetails.total)}`,
                          cls: 'bg-brand-primary border-brand-primary col-span-2 md:col-span-3',
                          white: true,
                        },
                      ].map(({ label, value, cls, white }) => (
                        <div key={label} className={cn('rounded-xl border p-3', cls)}>
                          <p className={cn('text-[10px] font-bold uppercase tracking-wider', white ? 'text-white/60' : 'text-muted-foreground')}>{label}</p>
                          <p className={cn('text-base font-bold mt-0.5', white ? 'text-white' : 'text-foreground')}>{value}</p>
                        </div>
                      ))}
                    </div>

                    {loanDetails.declining && (
                      <p className="mt-2 text-[11px] text-muted-foreground">
                        Reducing-balance interest: each installment declines as the balance is paid down — the amount above is the first installment only.
                      </p>
                    )}
                    {!loanDetails.equalInstallments && !loanDetails.declining && (
                      <p className="mt-2 text-[11px] text-muted-foreground">
                        Flat interest. Installments differ slightly because of fees or rounding — the amount above is the first installment.
                      </p>
                    )}

                    {selectedProduct?.early_repayment_discount_enabled && (
                      <div className="mt-3 rounded-xl border border-brand-secondary/40 bg-brand-secondary/8 px-4 py-3 flex items-start gap-2">
                        <span className="text-brand-primary text-base shrink-0">⚡</span>
                        <p className="text-xs text-brand-primary/80 leading-relaxed">
                          <strong>Early repayment discount available.</strong> If fully repaid within{' '}
                          {selectedProduct.early_repayment_threshold_days} days, the rate drops to <strong>{selectedProduct.early_repayment_rate}%</strong>.
                        </p>
                      </div>
                    )}
                  </CardContent>
                </Card>
              )}

              {affordability.message && (
                <div className="rounded-xl border border-amber-300 bg-amber-50 px-4 py-3 text-xs text-amber-800 space-y-2 dark:bg-amber-500/10 dark:text-amber-300">
                  <p>{affordability.message}</p>
                  {hasPermission("loans.approve") && (
                    <label className="flex items-center gap-2 font-semibold">
                      <input type="checkbox" checked={affordability.override} className="h-4 w-4"
                        onChange={(e) => setAffordability((a) => ({ ...a, override: e.target.checked }))} />
                      Override affordability — the loan is flagged for review
                    </label>
                  )}
                </div>
              )}

              <ProductDetailsForm
                productId={selectedProduct?.id}
                amount={watchedAmount}
                value={productDetails}
                onChange={setProductDetails}
                onSpec={setProductSpec}
                errors={detailErrors}
              />
            </div>
          )}

          {/* ══ STEP 3 — Guarantor ══ */}
          {currentStep === 3 && (
            <Card className="border border-border shadow-sm">
              <CardHeader className="rounded-t-xl bg-brand-primary px-6 py-3 mb-5 [&_*]:text-white [&_*]:border-white/40">
                <CardTitle className="flex items-center gap-2 text-base">
                  Guarantor Details
                </CardTitle>
              </CardHeader>
              <CardContent className="space-y-5">

                <GuarantorSection g={guarantor} applicantId={selectedMember?.id} />
              </CardContent>
            </Card>
          )}

          {/* ══ STEP 4 — Review ══ */}
          {currentStep === 4 && reviewData && (
            <div className="space-y-4">

              {/* Applicant */}
              <Card className="border border-border shadow-sm">
                <CardHeader className="rounded-t-xl bg-brand-primary px-6 py-3 mb-5 [&_*]:text-white [&_*]:border-white/40">
                  <CardTitle className="flex items-center gap-2 text-sm font-bold text-muted-foreground">
                    Applicant
                  </CardTitle>
                </CardHeader>
                <CardContent>
                  <div className="grid grid-cols-2 gap-x-6 gap-y-3">
                    <ReviewRow label="Name"         value={selectedMember?.full_name} />
                    <ReviewRow label="Membership #" value={selectedMember?.membership_number} />
                  </div>
                </CardContent>
              </Card>

              {/* Loan Details */}
              <Card className="border border-border shadow-sm">
                <CardHeader className="rounded-t-xl bg-brand-primary px-6 py-3 mb-5 [&_*]:text-white [&_*]:border-white/40">
                  <CardTitle className="flex items-center justify-between text-sm font-bold text-muted-foreground">
                    <span className="flex items-center gap-2">
                      Loan Details
                    </span>
                    {anyAdjusted && (
                      <span className="inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[9px] font-bold bg-brand-primary/10 text-brand-primary border border-brand-primary/20 uppercase tracking-wider">
                        <SlidersHorizontal className="h-2.5 w-2.5" /> Custom rates applied
                      </span>
                    )}
                  </CardTitle>
                </CardHeader>
                <CardContent>
                  <div className="grid grid-cols-2 gap-x-6 gap-y-3">
                    <ReviewRow label="Product"   value={selectedProduct?.name} />
                    <ReviewRow label="Principal" value={`${currencySymbol} ${fmt(reviewData.principal_amount)}`} />
                    {officers && officers.length > 0 && (
                      <ReviewRow label="Assigned Staff"
                                 value={chosenOfficer ? chosenOfficer.name : 'Automatic'} />
                    )}

                    {/* Disbursement highlight */}
                    {loanDetails && (
                      <div className="col-span-2 rounded-xl border border-brand-primary/20 bg-brand-primary/5 px-4 py-3">
                        <p className="text-[10px] font-bold uppercase tracking-wider text-brand-primary/50 mb-1">
                          Client will receive
                        </p>
                        <p className="text-lg font-bold text-brand-primary">
                          {currencySymbol} {fmt(clientReceives)}
                        </p>
                        {topup && (
                          <p className="text-[10px] text-brand-primary/50 mt-0.5 font-mono">
                            {currencySymbol} {fmt(loanDetails.memberReceives)} − {currencySymbol} {fmt(topupBalance)} clears {topup.loanRef}
                          </p>
                        )}
                        {loanDetails.disbursementType !== 'full' && (
                          <p className="text-[10px] text-brand-primary/50 mt-0.5 font-mono">
                            {currencySymbol} {fmt(loanDetails.principal)}
                            {loanDetails.withholds.legal_fee && loanDetails.legalFee > 0 && ` − ${currencySymbol} ${fmt(loanDetails.legalFee)} chattel`}
                            {loanDetails.withholds.processing_fee && loanDetails.processingFee > 0 && ` − ${currencySymbol} ${fmt(loanDetails.processingFee)} processing`}
                            {loanDetails.withholds.interest && loanDetails.interest > 0 && ` − ${currencySymbol} ${fmt(loanDetails.interest)} interest`}
                            {(loanDetails.extraFees || []).filter((f) => f.deduct).map((f) => ` − ${currencySymbol} ${fmt(f.amount)} ${f.name.toLowerCase()}`).join('')}
                          </p>
                        )}
                      </div>
                    )}

                    <ReviewRow
                      label="Interest Rate"
                      value={`${loanDetails?.interestRatePct ?? selectedProduct?.interest_rate}%${ratePeriodText(selectedProduct)}`}
                      overridden={overrides.interest_rate !== ''}
                    />
                    <ReviewRow label="Duration" value={overrides.term_override !== '' && loanDetails?.termLabel ? `${loanDetails.termLabel} (adjusted)` : fmtDuration(selectedProduct)} />

                    {loanDetails && (
                      <>
                        <ReviewRow label="Interest"       value={`${currencySymbol} ${fmt(loanDetails.interest)}`}        overridden={overrides.interest_rate  !== ''} />
                        {showChattel && (
                          <ReviewRow label={`Chattel Fee (${(loanDetails.legalFeeRate * 100).toFixed(0)}%)`} value={`${currencySymbol} ${fmt(loanDetails.legalFee)}`} overridden={overrides.legal_fee_rate !== ''} />
                        )}
                        {orgFeeToggles.processing_fee_enabled && (
                          <ReviewRow label="Processing Fee" value={`${currencySymbol} ${fmt(loanDetails.processingFee)}`}   overridden={overrides.processing_fee !== ''} />
                        )}
                        {(loanDetails.extraFees || []).map((f) => (
                          <ReviewRow key={f.name} label={`${f.name}${f.deduct ? ' (deducted)' : ''}${f.override && Number(f.amount) === 0 ? ' (waived)' : ''}`}
                                     value={`${currencySymbol} ${fmt(f.amount)}`} overridden={f.source !== 'product' || !!f.override} />
                        ))}
                        <ReviewRow label="Installments"   value={`${loanDetails.installmentsCount}`} />
                        <ReviewRow label={loanDetails.equalInstallments ? 'Per Installment' : loanDetails.declining ? '1st Installment (declining)' : '1st Installment'} value={`${currencySymbol} ${fmt(loanDetails.installmentAmount)}`} />
                        {loanDetails.installmentSchedule.length > 0 && (
                          <div className="col-span-2 mt-1 overflow-hidden rounded-xl border border-border">
                            <p className="bg-brand-primary px-3 py-2 text-[10px] font-bold uppercase tracking-wider text-white">
                              Schedule if disbursed today
                            </p>
                            <table className="w-full text-xs">
                              <tbody>
                                {(loanDetails.installmentSchedule.length > 8
                                  ? [...loanDetails.installmentSchedule.slice(0, 5), null, ...loanDetails.installmentSchedule.slice(-2)]
                                  : loanDetails.installmentSchedule
                                ).map((row, i) => row ? (
                                  <tr key={row.number} className="border-t border-border">
                                    <td className="px-3 py-1 text-muted-foreground">{row.number}</td>
                                    <td className="px-3 py-1">{row.due_date}</td>
                                    <td className="px-3 py-1 text-right tabular-nums font-medium">{currencySymbol} {fmt(row.amount)}</td>
                                  </tr>
                                ) : (
                                  <tr key={`gap-${i}`} className="border-t border-border">
                                    <td colSpan={3} className="px-3 py-1 text-center text-muted-foreground">⋯</td>
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                          </div>
                        )}
                        <div className="col-span-2 mt-1 rounded-xl bg-brand-primary border border-brand-primary p-4">
                          <p className="text-[10px] font-bold uppercase tracking-wider text-white/60">Total Repayment</p>
                          <p className="text-xl font-bold text-white mt-0.5">{currencySymbol} {fmt(loanDetails.total)}</p>
                        </div>
                      </>
                    )}
                  </div>
                </CardContent>
              </Card>

              {/* Collateral */}
              {sentItems(productSpec, productDetails).length > 0 && (
                <Card className="border border-border shadow-sm">
                  <CardHeader className="rounded-t-xl bg-brand-primary px-6 py-3 mb-5 [&_*]:text-white [&_*]:border-white/40">
                    <CardTitle className="text-sm font-bold">Collateral</CardTitle>
                  </CardHeader>
                  <CardContent className="space-y-4">
                    {sentItems(productSpec, productDetails).map((c) => (
                      <div key={c.key} className="space-y-2">
                        <div className="grid grid-cols-2 gap-x-6 gap-y-3">
                          <ReviewRow label="Item" value={c.name} />
                          <ReviewRow label="Second-hand value" value={c.valuation ? `${currencySymbol} ${fmt(c.valuation)}` : ''} />
                          {c.make_model && <ReviewRow label="Brand / model" value={c.make_model} />}
                          {c.serial_number && <ReviewRow label="Serial no." value={c.serial_number} />}
                        </div>
                        <PhotoPicker files={c.photos} />
                      </div>
                    ))}
                  </CardContent>
                </Card>
              )}

              {/* Guarantor */}
              <Card className="border border-border shadow-sm">
                <CardHeader className="rounded-t-xl bg-brand-primary px-6 py-3 mb-5 [&_*]:text-white [&_*]:border-white/40">
                  <CardTitle className="flex items-center justify-between text-sm font-bold text-muted-foreground">
                    <span className="flex items-center gap-2">
                      Guarantor
                    </span>
                  </CardTitle>
                </CardHeader>
                <CardContent>
                  <GuarantorReview g={guarantor} Row={ReviewRow} onAdd={() => setCurrentStep(3)} />
                </CardContent>
              </Card>

            </div>
          )}

          {/* ── Navigation ── */}
          <div className="flex items-center justify-between pt-2">
            <Button
              type="button" variant="outline"
              onClick={() => navigate('/loan-applications')}
              disabled={loading}
              className="rounded-xl border-border text-muted-foreground hover:border-brand-primary/30 hover:text-brand-primary"
            >
              Cancel
            </Button>
            <div className="flex gap-3">
              {currentStep > 1 && (
                <Button
                  type="button" variant="outline"
                  onClick={handlePrevious} disabled={loading}
                  className="rounded-xl border-border text-muted-foreground hover:border-brand-primary/30 hover:text-brand-primary"
                >
                  <ChevronLeft className="mr-1.5 h-4 w-4" /> Back
                </Button>
              )}
              {currentStep < STEPS.length ? (
                <Button
                  type="button" onClick={handleNext}
                  className="bg-brand-primary text-white hover:bg-brand-accent rounded-xl font-bold"
                >
                  Next <ChevronRight className="ml-1.5 h-4 w-4" />
                </Button>
              ) : (
                <Button
                  type="submit" disabled={loading}
                  className="bg-brand-primary text-white font-bold hover:bg-brand-primary/90 rounded-xl min-w-[180px]"
                >
                  {loading
                    ? <><Loader2 className="mr-2 h-4 w-4 animate-spin" />Submitting…</>
                    : <><CheckCircle className="mr-2 h-4 w-4" />Submit Application</>}
                </Button>
              )}
            </div>
          </div>

        </form>

        <AlertDialog open={!!confirmData} onOpenChange={(open) => { if (!open) setConfirmData(null); }}>
          <AlertDialogContent>
            <AlertDialogHeader>
              <AlertDialogTitle>Book this loan for {durationLabel}?</AlertDialogTitle>
              <AlertDialogDescription>
                {termAdjusted
                  ? 'This is the duration you set for this loan.'
                  : "You didn't change the duration, so this loan uses the product's default."}
                {loanDetails && !loanDetailsLoading && ` ${loanDetails.installmentsCount} installments, total repayment ${currencySymbol} ${fmt(loanDetails.total)}.`}
              </AlertDialogDescription>
            </AlertDialogHeader>
            <AlertDialogFooter>
              <AlertDialogCancel onClick={() => { setCurrentStep(2); setOverridesOpen(true); }}>
                Change duration
              </AlertDialogCancel>
              <AlertDialogAction
                className="bg-brand-primary text-white hover:bg-brand-primary/90"
                onClick={() => { const data = confirmData; setConfirmData(null); submitLoan(data); }}
              >
                Yes, submit
              </AlertDialogAction>
            </AlertDialogFooter>
          </AlertDialogContent>
        </AlertDialog>
      </div>
    </div>
  );
};

export default AddLoanApplication;