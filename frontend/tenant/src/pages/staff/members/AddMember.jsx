import { apiErrorMessage } from "@/utils/apiError";
import { usePermissions } from "@/hooks/permissions/usePermissions";
import NextOfKinFromClient from "@/components/members/NextOfKinFromClient";
import RegistrationFeeChoice, { REG_FEE_INITIAL } from "@/components/members/RegistrationFeeChoice";
import React, { useState, useEffect } from "react";
import { Controller, useForm, useFieldArray } from "react-hook-form";
import { useNavigate } from "react-router-dom";
import { useLocalization } from "@/contexts/localization/LocalizationContext";
import { getPhoneProfile, normalizePhone as normPhone, TAX_ID_LABEL } from "@/utils/localization";
import useRegistrationSettings from "@/hooks/useRegistrationSettings";
import useAddressOptions from "@/hooks/useAddressOptions";
import AddressLevelInput from "@/components/members/AddressLevelInput";
import { useCurrency } from "@/hooks/useCurrency";
import MemberService from "@/services/api/MemberService";
import { useAuth } from "@/hooks/auth/useAuth";
import PinPickerDialog from "@/components/location/PinPickerDialog";
import { googleMapsUrl } from "@/components/location/pins";
import OrganizationSettingsService from "@/services/api/SettingsService";
import { useFeatures } from "@/contexts/features/FeaturesContext";
import ReferralFields from "@/components/commissions/ReferralFields";
import CollateralItemEditor, { emptyCollateralItem, itemHasContent, saveCollateralItem, apiErrorText } from "@/components/collateral/CollateralItemEditor";
import useCollateralTypes, { typeLabel } from "@/hooks/useCollateralTypes";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { DatePicker } from "@/components/ui/date-picker";
import { Label } from "@/components/ui/label";
import { Alert, AlertDescription } from "@/components/ui/alert";
import {
  MapPinHouse, Store, User, Phone, Upload, CheckCircle, AlertCircle, Loader2, X, FileText, CreditCard, Trash2, Home, ChevronRight, ChevronLeft, Smartphone, Globe, Signal, Briefcase, Heart, Plus, Star, Camera, Building2, ShieldCheck, Users, ReceiptText, ToggleLeft, ToggleRight, RefreshCw,
} from "lucide-react";
import { cn } from "@/lib/utils";
import PhotoPicker from "@/components/common/PhotoPicker";
import { AmountInput } from "@/components/ui/amount-input";

// ─── Constants ────────────────────────────────────────────────────────────────

const STEPS = [
  { id: 1,  name: "Personal",    icon: User },
  { id: 2,  name: "Contact",     icon: Phone },
  { id: 3,  name: "Financial",   icon: CreditCard },
  { id: 4,  name: "Employment",  icon: Briefcase },
  { id: 5,  name: "Next of Kin", icon: Heart },
  { id: 6,  name: "Guarantors",  icon: Users },
  { id: 7,  name: "Channels",    icon: Signal },
  { id: 8,  name: "Documents",   icon: Upload },
  { id: 9,  name: "Collaterals", icon: Camera },
  { id: 10, name: "Fees",        icon: ReceiptText },
  { id: 11, name: "KYC",         icon: ShieldCheck },
];

// Steps an organisation can leave out (Settings → Clients → Client registration).
const HIDEABLE_STEPS = { 3: "step_financial", 6: "step_guarantors", 9: "step_collateral" };

const CHANNELS = [
  { key: "USSD",   label: "USSD",       desc: "Dial-up service (*xxx#)", icon: Phone },
  { key: "MOBILE", label: "Mobile App", desc: "Android & iOS app",       icon: Smartphone },
  { key: "WEB",    label: "Web Portal", desc: "Browser portal",          icon: Globe },
];

const EMPLOYMENT_TYPES = [
  { value: "employed",      label: "Employed" },
  { value: "self_employed", label: "Self-Employed" },
  { value: "farmer",        label: "Farmer" },
  { value: "unemployed",    label: "Unemployed" },
];

const RELATIONSHIPS = ["Spouse", "Parent", "Child", "Sibling", "Friend", "Other"];
const GUARANTOR_RELATIONSHIPS = ["Spouse", "Parent", "Child", "Sibling", "Friend", "Colleague", "Other"];

const GUARANTOR_DOC_SLOTS = [
  { key: "id_document",        label: "National ID / Passport",         accept: ".pdf,.jpg,.jpeg,.png", icon: FileText },
  { key: "secondary_document", label: "Business / Household / Logbook", accept: ".pdf,.jpg,.jpeg,.png", icon: Building2 },
  { key: "other_document",     label: "Other Document",                  accept: ".pdf,.jpg,.jpeg,.png", icon: Upload },
];

const emptyGuarantor = () => ({
  full_name: "", phone_number: "", relationship: "", id_number: "", address: "",
  files: { id_document: null, secondary_document: null, other_document: null },
});

const toTitleCase = (str) =>
  str.replace(/\b\w/g, (c) => c.toUpperCase());

// ─── Shared UI ────────────────────────────────────────────────────────────────

const StepBar = ({ steps, currentStep }) => (
  <div className="flex items-center w-full">
    {steps.map((step, index) => {
      const Icon = step.icon; const isActive = currentStep === index + 1; const isDone = currentStep > index + 1;
      return (
        <React.Fragment key={step.id}>
          <div className="flex flex-col items-center min-w-0">
            <div className={cn("flex h-8 w-8 items-center justify-center rounded-full border-2 transition-all duration-200",
              isDone && "border-brand-primary bg-brand-primary text-white",
              isActive && "border-brand-primary bg-white text-brand-primary shadow-md shadow-brand-primary/20",
              !isDone && !isActive && "border-border bg-card text-muted-foreground")}>
              {isDone ? <CheckCircle className="h-4 w-4" /> : <Icon className="h-3.5 w-3.5" />}
            </div>
            <span className={cn("mt-1 text-center text-[10px] font-medium leading-tight max-w-[52px] truncate",
              isActive && "text-brand-primary", isDone && "text-brand-primary/70", !isDone && !isActive && "text-muted-foreground")}>
              {step.name}
            </span>
          </div>
          {index < steps.length - 1 && (
            <div className={cn("mb-4 h-[2px] flex-1 mx-0.5 transition-all duration-300", isDone ? "bg-brand-primary" : "bg-muted")} />
          )}
        </React.Fragment>
      );
    })}
  </div>
);

const Field = ({ label, required, error, children, hint }) => (
  <div className="space-y-1.5">
    <Label className="text-sm font-medium text-muted-foreground">
      {label} {required && <span className="text-red-500">*</span>}
    </Label>
    {children}
    {hint && !error && <p className="text-xs text-muted-foreground">{hint}</p>}
    {error && <p className="flex items-center gap-1 text-xs text-red-500"><AlertCircle className="h-3 w-3 shrink-0" /> {error}</p>}
  </div>
);

const SectionHeader = ({ icon: Icon, title, description, right }) => (
  <CardHeader className="pb-4">
    <CardTitle className="flex items-center gap-2.5 text-base font-semibold text-foreground">
      <Icon className="h-5 w-5 shrink-0 text-brand-primary dark:text-brand-secondary" />
      <span className="flex-1">{title}</span>
      {right}
    </CardTitle>
    {description && <CardDescription className="text-muted-foreground text-sm">{description}</CardDescription>}
  </CardHeader>
);

const UploadZone = ({ label, accept, icon: Icon, onChange }) => (
  <label className="flex flex-col items-center justify-center h-28 border-2 border-dashed border-border rounded-xl cursor-pointer hover:border-brand-primary/40 hover:bg-brand-primary/3 transition-colors group">
    <Icon className="h-6 w-6 text-muted-foreground group-hover:text-brand-primary/30 mb-1.5 transition-colors" />
    <span className="text-xs font-medium text-muted-foreground group-hover:text-foreground">Click to upload</span>
    <span className="text-[11px] text-muted-foreground mt-0.5">{label}</span>
    <input type="file" className="hidden" accept={accept} onChange={onChange} />
  </label>
);

const UploadedFileChip = ({ name, onRemove }) => (
  <div className="flex items-center gap-2 p-2.5 border rounded-lg bg-brand-primary/5 border-brand-primary/20">
    <CheckCircle className="h-3.5 w-3.5 text-brand-primary shrink-0" />
    <span className="text-xs font-medium text-brand-primary truncate flex-1">{name}</span>
    <button type="button" onClick={onRemove} className="text-muted-foreground hover:text-red-500 transition-colors shrink-0">
      <X className="h-3.5 w-3.5" />
    </button>
  </div>
);

// ─── Fee Toggle Card ──────────────────────────────────────────────────────────

const FeeToggleCard = ({ icon: Icon, title, description, badge, enabled, onToggle, enabledLabel, disabledLabel, enabledColor = "green", onText = "On", offText = "Off", accentColor }) => {
  const colorMap = {
    green: { ring: "border-brand-primary bg-card", icon: "", badge: "bg-transparent text-brand-primary border-brand-primary/30", track: "bg-brand-primary", label: "text-brand-primary" },
    amber: { ring: "border-brand-primary bg-card", icon: "", badge: "bg-transparent text-brand-primary border-brand-primary/30", track: "bg-brand-primary", label: "text-brand-primary" },
  };
  const colors = colorMap[enabledColor];

  return (
    <div
      onClick={onToggle}
      className={cn(
        "relative flex items-center gap-4 rounded-2xl border-2 p-5 cursor-pointer transition-all duration-200 select-none",
        enabled ? colors.ring : "border-border bg-card hover:border-muted-foreground/40 hover:bg-accent"
      )}
    >

      {/* Text */}
      <div className="flex-1 min-w-0">
        <div className="flex items-center gap-2 flex-wrap">
          <p className="text-sm font-semibold text-foreground">{title}</p>
          {badge && (
            <span className={cn("text-[11px] font-bold px-2 py-0.5 rounded-full border", enabled ? colors.badge : "bg-muted text-muted-foreground border-border")}>
              {badge}
            </span>
          )}
        </div>
        <p className="text-xs text-muted-foreground mt-0.5 leading-relaxed">{description}</p>
        <p className={cn("text-xs font-semibold mt-2", enabled ? colors.label : "text-muted-foreground")}>
          {enabled ? enabledLabel : disabledLabel}
        </p>
      </div>

      {/* Toggle */}
      <div className="flex shrink-0 items-center gap-2.5">
        <span className={cn("text-xs font-semibold", enabled ? colors.label : "text-muted-foreground")}>
          {enabled ? onText : offText}
        </span>
        <button
          type="button"
          role="switch"
          aria-checked={enabled}
          aria-label={title}
          onClick={e => { e.stopPropagation(); onToggle(); }}
          className={cn("relative h-7 w-12 rounded-full border-2 transition-colors duration-200 focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-primary/40",
            enabled ? "border-brand-primary bg-brand-primary" : "border-gray-300 bg-gray-200 dark:border-gray-600 dark:bg-gray-700")}
        >
          <span className={cn("absolute top-0.5 left-0.5 h-5 w-5 rounded-full bg-white shadow transition-transform duration-200",
            enabled && "translate-x-5")} />
        </button>
      </div>
    </div>
  );
};

// ─── Main Component ───────────────────────────────────────────────────────────

const AddMember = () => {
  const navigate       = useNavigate();
  const { label, isFeatureEnabled } = useFeatures();
  const memberLabel    = label('member', 'Member');
  // Who brought them in (commissions). "auto" = whoever registers them, unless a business admin.
  const commissionsOn  = isFeatureEnabled('commissions');
  const [referral, setReferral] = useState({ referredBy: null, referredByStaff: "auto" });
  const localization   = useLocalization();
  const { sym }        = useCurrency();
  const phoneProfile   = getPhoneProfile(localization.phoneCountryCode);
  const normalizePhone = (v) => normPhone(v, localization.phoneCountryCode);

  const { register, handleSubmit, formState: { errors }, reset, trigger, setError, setValue, control } =
    useForm({ defaultValues: { next_of_kin: [] } });

  const { fields: nokFields, append: appendNok, remove: removeNok } = useFieldArray({ control, name: "next_of_kin" });

  // Wraps register's onChange to auto-title-case name inputs
  const nameInput = (fieldName, options = {}) => {
    const { onChange, ...rest } = register(fieldName, options);
    return {
      ...rest,
      onChange: (e) => {
        e.target.value = toTitleCase(e.target.value);
        onChange(e);
      },
    };
  };

  const [loading,        setLoading]        = useState(false);
  const [toast,          setToast]          = useState(null);
  const [currentStep,    setCurrentStep]    = useState(1);

  // Staff who can't edit client details (field agents by default) register
  // the person only — the financial profile, collateral photos and fees are
  // the approver's call, and the server ignores them from these users anyway.
  const { hasPermission } = usePermissions();
  const canEditDetails = hasPermission("members.change");
  // Settings → Financial switches: is there a registration fee / rollover to record?
  const [feeRequired,          setFeeRequired]          = useState(false);
  const [rolloverAllowed,      setRolloverAllowed]      = useState(false);
  // What the form asks for (Settings → Clients → Client registration). Field agents may skip
  // required details here; the client can't be activated until they're filled in.
  const { user: authUser } = useAuth();
  const { required, show, levels, employmentTypes, accountTypes } = useRegistrationSettings();
  const req = (k) => authUser?.role !== "agent" && required(k);
  // Countries with address levels (Uganda: district to cell) get a Residential step
  // in place of Contact; email and ID move to the first step.
  const residential = levels.length > 0;
  const address = useAddressOptions({
    country: localization.countryCode, control, setValue, keys: levels.map((l) => l.key).filter(show),
  });
  // Fees is only there when there's a fee (or rollover) to record; KYC comes last.
  const steps  = (canEditDetails ? STEPS : STEPS.filter(s => ![3, 9, 10, 11].includes(s.id)))
    .filter(s => !HIDEABLE_STEPS[s.id] || show(HIDEABLE_STEPS[s.id]))
    .filter(s => s.id !== 10 || feeRequired || rolloverAllowed)
    .map(s => (s.id === 2 && residential ? { ...s, name: "Residential", icon: Home } : s))
    .map(s => (s.id === 10 && !feeRequired ? { ...s, name: "Eligibility" } : s));
  const stepId = steps[currentStep - 1]?.id;
  const [employmentType, setEmploymentType] = useState(null);

  // Fees state
  const [regFee,               setRegFee]               = useState(REG_FEE_INITIAL);
  const [feeCollection,        setFeeCollection]        = useState("upfront");
  const registrationFeePaid = regFee.choice === "paid";
  const [rolloverEligible,     setRolloverEligible]     = useState(false);
  const [kycVerified,          setKycVerified]          = useState(false);
  const [registrationFee,      setRegistrationFee]      = useState(0);
  const [feeAfterKyc,          setFeeAfterKyc]          = useState(false);
  const feeLaterNote = feeAfterKyc
    ? "Taken after KYC is verified — record it from the client's profile."
    : !hasPermission("members.registration_fee")
      ? "Recorded from the client's profile by whoever receives registration fees."
      : "";

  useEffect(() => {
    OrganizationSettingsService.getSettings()
      .then((settings) => {
        const fee = settings?.financial?.membership_registration_fee;
        if (fee != null) setRegistrationFee(Number(fee));
        setFeeRequired(Boolean(settings?.financial?.registration_fee_enabled) && Number(fee) > 0);
        setFeeCollection(settings?.financial?.registration_fee_collection || "upfront");
        setFeeAfterKyc(Boolean(settings?.financial?.registration_fee_after_kyc));
        setRolloverAllowed(Boolean(settings?.financial?.rollover_enabled));
      })
      .catch(() => {});
  }, []);

  const [files, setFiles] = useState({
    identification_document: null, financial_statement: null, profile_picture: null,
    business_licence: null, kra_pin: null, business_other: null,
    id_document_front: null, id_document_back: null, house_photo: null,
  });
  const [filePreviews, setFilePreviews] = useState({
    identification_document: null, financial_statement: null, profile_picture: null,
    business_licence: null, kra_pin: null, business_other: null,
    id_document_front: null, id_document_back: null, house_photo: null,
  });

  const [kinPhotos, setKinPhotos] = useState({});                       // next of kin uid → File
  const [kinFromClient, setKinFromClient] = useState({});               // next of kin uid → client id whose photo to copy
  const [pins, setPins] = useState({ home: null, business: null });   // { latitude, longitude }
  const [pinning, setPinning] = useState(null);                         // "home" | "business"

  const [guarantors,       setGuarantors]       = useState([]);
  const [channels,         setChannels]         = useState(() => CHANNELS.map(c => ({ channel: c.key, is_enabled: c.key === "MOBILE" })));
  const [collateralItems,  setCollateralItems]  = useState([]);
  const collateralTypes = useCollateralTypes();

  const showToast = (type, message) => { setToast({ type, message }); setTimeout(() => setToast(null), type === "error" ? 10000 : 5000); };
  const toggleChannel = (key) => setChannels(prev => prev.map(c => c.channel === key ? { ...c, is_enabled: !c.is_enabled } : c));

  const handleFileChange = (fieldName, e) => {
    const file = e.target.files[0]; if (!file) return;
    setFiles(prev => ({ ...prev, [fieldName]: file }));
    if (file.type.startsWith("image/")) {
      const reader = new FileReader();
      reader.onloadend = () => setFilePreviews(prev => ({ ...prev, [fieldName]: reader.result }));
      reader.readAsDataURL(file);
    } else {
      setFilePreviews(prev => ({ ...prev, [fieldName]: file.name }));
    }
  };
  const removeFile = (fieldName) => {
    setFiles(prev => ({ ...prev, [fieldName]: null }));
    setFilePreviews(prev => ({ ...prev, [fieldName]: null }));
  };

  const addGuarantor = () => setGuarantors(prev => [...prev, emptyGuarantor()]);
  const removeGuarantor = (i) => setGuarantors(prev => prev.filter((_, idx) => idx !== i));
  const updateGuarantorField = (i, key, value) =>
    setGuarantors(prev => prev.map((g, idx) => idx === i ? { ...g, [key]: value } : g));
  const handleGuarantorFile = (i, fileKey, e) => {
    const file = e.target.files[0]; if (!file) return;
    setGuarantors(prev => prev.map((g, idx) =>
      idx === i ? { ...g, files: { ...g.files, [fileKey]: file } } : g));
  };
  const removeGuarantorFile = (i, fileKey) =>
    setGuarantors(prev => prev.map((g, idx) =>
      idx === i ? { ...g, files: { ...g.files, [fileKey]: null } } : g));

  const addCollateralItem = () => setCollateralItems(prev => [...prev, emptyCollateralItem(collateralTypes.types[0]?.key || "other")]);
  const removeCollateralItem = (i) => setCollateralItems(prev => prev.filter((_, idx) => idx !== i));
  const updateCollateralItem = (i, item) => setCollateralItems(prev => prev.map((g, idx) => idx === i ? item : g));

  const [stepErrors, setStepErrors] = useState({});
  const [guarantorErrors, setGuarantorErrors] = useState([]);
  const clearStepErrors = () => { setStepErrors({}); setGuarantorErrors([]); };

  const validateStep = async (step) => {
    clearStepErrors();
    if (step === 1) {
      const ok = await trigger(["first_name", "last_name", "phone_number", "alt_phone", "date_of_birth", "gender", "kra_pin_number",
        "business_name", "account_type", ...(residential ? ["email", "id_number"] : [])]);
      const errs = req("profile_photo") && !files.profile_picture ? { profile_picture: "Add the client's photo." } : {};
      setStepErrors(errs);
      return ok && Object.keys(errs).length === 0;
    }
    if (step === 2) {
      const ok = await trigger(["address", "landmark",
        ...(residential ? levels.map((l) => l.key) : ["phone_number", "email", "id_number", "city", "town"])]);
      const errs = {};
      if (req("home_pin") && !pins.home) errs.home_pin = "Drop the home location pin.";
      if (req("business_pin") && !pins.business) errs.business_pin = "Drop the business location pin.";
      if (req("house_photo") && !files.house_photo) errs.house_photo = "Add a photo of the house / premises.";
      setStepErrors(errs);
      return ok && Object.keys(errs).length === 0;
    }
    if (step === 8) {
      const errs = {};
      if (req("id_front") && !files.id_document_front) errs.id_document_front = "Upload the front of the ID.";
      if (req("id_back") && !files.id_document_back) errs.id_document_back = "Upload the back of the ID.";
      setStepErrors(errs);
      return Object.keys(errs).length === 0;
    }
    if (step === 4) {
      if (!employmentType) { setStepErrors({ employment_type: "Please select an employment type to continue." }); return false; }
      return true;
    }
    if (step === 5) {
      const ok = await trigger(nokFields.flatMap((_, i) =>
        ["first_name", "last_name", "phone_number", "alt_phone", "relationship"].map(k => `next_of_kin.${i}.${k}`)));
      const errs = {};
      if (req("kin_photo")) nokFields.forEach(f => { if (!kinPhotos[f.uid] && !kinFromClient[f.uid]) errs[`kin_${f.uid}`] = "Add their photo."; });
      setStepErrors(errs);
      return ok && Object.keys(errs).length === 0;
    }
    if (step === 6) {
      const errs = guarantors.map(g => { const e = {}; if (!g.full_name.trim()) e.full_name = "Full name is required"; return e; });
      const hasErr = errs.some(e => Object.keys(e).length > 0);
      if (hasErr) { setGuarantorErrors(errs); return false; }
      return true;
    }
    return true;
  };

  const handleNext = async (e) => {
    e.preventDefault();
    if (await validateStep(stepId)) setCurrentStep(p => Math.min(p + 1, steps.length));
  };
  const handlePrevious = () => { clearStepErrors(); setCurrentStep(p => Math.max(p - 1, 1)); };

  const onSubmit = async (data) => {
    setLoading(true);
    try {
      const formData = new FormData();
      ["first_name","middle_name","last_name","email","id_number","credit_score","loan_limit","city","town","landmark",
       "district","county","sub_county","parish","village","address","date_of_birth","gender","business_name","kra_pin_number","account_type"]
        .forEach(k => { if (data[k] !== undefined && data[k] !== "" && data[k] !== null) formData.append(k, data[k]); });
      formData.append("phone_number", normalizePhone(data.phone_number));
      if (data.alt_phone) formData.append("alt_phone", normalizePhone(data.alt_phone));
      ["home", "business"].forEach((k) => {
        if (pins[k]) {
          formData.append(`${k}_latitude`, pins[k].latitude);
          formData.append(`${k}_longitude`, pins[k].longitude);
        }
      });

      if (employmentType) {
        formData.append("employment", JSON.stringify({
          employment_type: employmentType,
          employer_name: data.employer_name || "",
          monthly_income: data.monthly_income || null,
        }));
      }
      if (data.next_of_kin?.length) {
        formData.append("next_of_kin", JSON.stringify(
          data.next_of_kin.map(k => ({
            full_name: [k.first_name, k.middle_name, k.last_name].map(n => (n || "").trim()).filter(Boolean).join(" "),
            relationship: k.relationship, address: k.address || "", is_primary: k.is_primary,
            phone_number: normalizePhone(k.phone_number),
            alt_phone: k.alt_phone ? normalizePhone(k.alt_phone) : "",
            ...(!kinPhotos[k.uid] && kinFromClient[k.uid] ? { photo_from_member: kinFromClient[k.uid] } : {}),
          }))
        ));
        data.next_of_kin.forEach((k, i) => { if (kinPhotos[k.uid]) formData.append(`next_of_kin_${i}_photo`, kinPhotos[k.uid]); });
      }
      formData.append("access_channels", JSON.stringify(channels.map(c => ({ channel: c.channel, is_enabled: c.is_enabled }))));
      if (referral.referredBy) formData.append("referred_by", referral.referredBy.id);
      if (referral.referredByStaff !== "auto") formData.append("referred_by_staff", referral.referredByStaff || "");
      Object.entries(files).forEach(([k, f]) => { if (f) formData.append(k, f); });

      // Fees
      if (canEditDetails) {
        formData.append("registration_fee_paid", registrationFeePaid ? "1" : "0");
        if (feeRequired) {
          formData.append("registration_fee_mode", regFee.choice === "loan" || feeCollection === "loan" ? "loan" : "upfront");
          if (registrationFeePaid) {
            formData.append("registration_fee_method", regFee.method);
            formData.append("registration_fee_receipt", regFee.receipt.trim());
          }
        }
        formData.append("rollover_eligible",     rolloverEligible    ? "1" : "0");
        formData.append("is_kyc_verified",       kycVerified         ? "1" : "0");
      }

      if (guarantors.length) {
        formData.append("guarantors", JSON.stringify(
          guarantors.map((g, i) => ({
            full_name: g.full_name, phone_number: g.phone_number || "",
            relationship: g.relationship, id_number: g.id_number, address: g.address, is_primary: i === 0,
          }))
        ));
      }

      const member = await MemberService.addMember(formData);

      if (canEditDetails && member.guarantors?.length) {
        for (let i = 0; i < member.guarantors.length; i++) {
          const gId = member.guarantors[i]?.id; const gFiles = guarantors[i]?.files;
          if (!gId || !gFiles) continue;
          if (!Object.values(gFiles).some(Boolean)) continue;
          const gForm = new FormData();
          if (gFiles.id_document)        gForm.append("id_document",        gFiles.id_document);
          if (gFiles.secondary_document) gForm.append("secondary_document", gFiles.secondary_document);
          if (gFiles.other_document)     gForm.append("other_document",     gFiles.other_document);
          await MemberService.updateGuarantor(member.id, gId, gForm);
        }
      }
      // Collateral goes on after the client exists; a failure here doesn't undo the registration.
      const collateralFailures = [];
      for (const item of (canEditDetails ? collateralItems : []).filter(itemHasContent)) {
        try {
          await saveCollateralItem(member.id, { ...item, name: item.name.trim() || typeLabel(collateralTypes.data, item.type) });
        } catch (colErr) {
          collateralFailures.push(`${item.name || typeLabel(collateralTypes.data, item.type)}: ${apiErrorText(colErr)}`);
        }
      }
      if (collateralFailures.length) {
        showToast("error", `Client registered, but some collateral wasn't saved — add it from the profile. ${collateralFailures.join(" · ")}`);
      }

      showToast("success", member.is_activated || canEditDetails
        ? `${member.full_name} registered successfully!`
        : `${member.full_name} registered — waiting for approval.`);
      reset();
      setFiles(Object.fromEntries(Object.keys(files).map(k => [k, null])));
      setFilePreviews(Object.fromEntries(Object.keys(filePreviews).map(k => [k, null])));
      setChannels(CHANNELS.map(c => ({ channel: c.key, is_enabled: false })));
      setEmploymentType(null); setCollateralItems([]); setGuarantors([]); setPins({ home: null, business: null }); setKinPhotos({});
      setRegFee(REG_FEE_INITIAL); setRolloverEligible(false);
      setCurrentStep(1);
      setTimeout(() => navigate("/members"), 2000);
    } catch (err) {
      const errData = err.response?.data;
      if (errData?.errors) {
        const fieldMap = { phone_number:"phone_number", alt_phone:"alt_phone", email:"email", id_number:"id_number", first_name:"first_name", last_name:"last_name" };
        let hasFieldError = false;
        Object.entries(fieldMap).forEach(([apiKey, formKey]) => {
          const msg = errData.errors[apiKey]?.[0];
          if (msg) { setError(formKey, { type:"server", message:msg }); hasFieldError = true; }
        });
        if (errData.errors.phone_number || errData.errors.alt_phone) setCurrentStep(1);
        if (hasFieldError) { showToast("error", errData.readable || "Please fix the highlighted fields."); return; }
      }
      const required = errData?.errors?.required_details?.[0];
      if (required) { showToast("error", required); return; }
      showToast("error", apiErrorMessage(err, `Failed to register ${memberLabel}.`));
    } finally {
      setLoading(false);
    }
  };

  const stepProgress = ((currentStep - 1) / (steps.length - 1)) * 100;

  // Beside the last address level (village) where addresses have levels, else beside the town.
  const landmarkField = () => show("landmark") && (
    <Field label="Landmark" required={req("landmark")} error={errors.landmark?.message}>
      <Input className={cn("h-10", errors.landmark && "border-red-400")}
        {...register("landmark", { required: req("landmark") && "Landmark is required" })} />
    </Field>
  );
  // On the Contact step, or the first step where that one is Residential.
  const emailAndId = (
    <div className="grid gap-4 sm:grid-cols-2">
      {show("email") && (
        <Field label="Email Address" required={req("email")} error={errors.email?.message}>
          <Input type="email" className={cn("h-10", errors.email && "border-red-400")}
            {...register("email", { required: req("email") && "Email is required" })} />
        </Field>
      )}
      <Field label="National ID" required={req("id_number")} error={errors.id_number?.message}>
        <Input className={cn("h-10", errors.id_number && "border-red-400")}
          {...register("id_number", { required: req("id_number") && "National ID is required" })} />
      </Field>
    </div>
  );

  return (
    <div className="min-h-screen bg-background p-6">
      {toast && (
        <div className="fixed top-4 right-4 z-[100] animate-in slide-in-from-top-2">
          <Alert className={cn("flex items-center gap-3 shadow-xl max-w-sm border",
            toast.type === "success" ? "bg-emerald-50 border-emerald-200" : "bg-red-50 border-red-200")}>
            {toast.type === "success" ? <CheckCircle className="h-4 w-4 text-emerald-600 shrink-0" /> : <AlertCircle className="h-4 w-4 text-red-600 shrink-0" />}
            <AlertDescription className={cn("text-sm font-medium", toast.type === "success" ? "text-emerald-800" : "text-red-800")}>{toast.message}</AlertDescription>
            <Button variant="ghost" size="sm" onClick={() => setToast(null)} className="ml-auto h-6 w-6 p-0 shrink-0"><X className="h-3.5 w-3.5" /></Button>
          </Alert>
        </div>
      )}

<div className="max-w-4xl mx-auto space-y-5">
        <div className="flex items-start justify-between">
          <div>
            <h1 className="text-2xl font-bold text-foreground tracking-tight">Register {memberLabel}</h1>
            <p className="text-sm text-muted-foreground mt-0.5">Step {currentStep} of {steps.length} — {steps[currentStep - 1].name}</p>
          </div>
          <div className="text-right">
            <span className="text-3xl font-bold text-brand-primary">{Math.round(stepProgress)}%</span>
            <p className="text-xs text-muted-foreground">complete</p>
          </div>
        </div>

        <Card className="border border-border shadow-sm">
          <CardContent className="pt-5 pb-4 px-5">
            <StepBar steps={steps} currentStep={currentStep} />
            <div className="mt-4 h-1 w-full bg-muted rounded-full overflow-hidden">
              <div className="h-full bg-gradient-to-r from-brand-primary to-brand-secondary rounded-full transition-all duration-500" style={{ width: `${stepProgress}%` }} />
            </div>
          </CardContent>
        </Card>

        <form onSubmit={handleSubmit(onSubmit)} className="space-y-4">

          {/* ══ STEP 1 ══ */}
          {stepId === 1 && (
            <Card className="shadow-sm border-border">
              <SectionHeader icon={User} title="Personal Information" description="Enter the client's legal name as it appears on their ID." />
                <CardContent className="space-y-4">
                  <div className="grid gap-4 sm:grid-cols-2">
                    <Field label="First Name" required error={errors.first_name?.message}>
                      <Input {...nameInput("first_name", { required: "First name is required" })}
                        className={cn("h-10", errors.first_name && "border-red-400")} />
                    </Field>
                    <Field label="Last Name" required error={errors.last_name?.message}>
                      <Input {...nameInput("last_name", { required: "Last name is required" })}
                        className={cn("h-10", errors.last_name && "border-red-400")} />
                    </Field>
                  </div>
                  {/* Middle Name + Phone on same row */}
                  <div className="grid gap-4 sm:grid-cols-2">
                    <Field label="Middle Name" hint="Optional">
                      <Input placeholder="Middle name (optional)" className="h-10" {...nameInput("middle_name")} />
                    </Field>
                    <Field label="Phone Number" required error={errors.phone_number?.message}>
                      <Input type="tel" placeholder={phoneProfile.placeholder}
                        {...register("phone_number", { required: "Phone number is required", pattern: { value: phoneProfile.regex, message: "Enter a valid phone number" } })}
                        className={cn("h-10", errors.phone_number && "border-red-400")} />
                    </Field>
                  </div>
                  <div className="grid gap-4 sm:grid-cols-2">
                    {show("alt_phone") && (
                      <Field label="Second Phone Number" required={req("alt_phone")} error={errors.alt_phone?.message}>
                        <Input type="tel" placeholder={phoneProfile.placeholder} className={cn("h-10", errors.alt_phone && "border-red-400")}
                          {...register("alt_phone", { required: req("alt_phone") && "Second phone number is required", pattern: { value: phoneProfile.regex, message: "Enter a valid phone number" } })} />
                      </Field>
                    )}
                    {show("date_of_birth") && (
                      <Field label="Date of Birth" required={req("date_of_birth")} error={errors.date_of_birth?.message}>
                        <Controller name="date_of_birth" control={control} defaultValue=""
                          rules={{ required: req("date_of_birth") && "Date of birth is required" }}
                          render={({ field }) => (
                            <DatePicker birthDate max={new Date().toISOString().slice(0, 10)} value={field.value} onChange={field.onChange}
                              className={cn("h-10 shadow-sm", errors.date_of_birth && "border-red-400")} />
                          )} />
                      </Field>
                    )}
                    {show("gender") && (
                      <Field label="Gender" required={req("gender")} error={errors.gender?.message}>
                        <select className={cn("flex h-10 w-full rounded-md border border-input bg-background px-3 text-sm", errors.gender && "border-red-400")}
                          {...register("gender", { required: req("gender") && "Gender is required" })}>
                          <option value="">Select…</option>
                          <option value="male">Male</option>
                          <option value="female">Female</option>
                          <option value="other">Other</option>
                        </select>
                      </Field>
                    )}
                    {show("kra_pin_number") && (
                      <Field label={TAX_ID_LABEL} required={req("kra_pin_number")} error={errors.kra_pin_number?.message}>
                        <Input className={cn("h-10 uppercase", errors.kra_pin_number && "border-red-400")}
                          {...register("kra_pin_number", { required: req("kra_pin_number") && `${TAX_ID_LABEL} is required` })} />
                      </Field>
                    )}
                    {show("business_name") && (
                      <Field label="Business Name" required={req("business_name")} error={errors.business_name?.message}>
                        <Input className={cn("h-10", errors.business_name && "border-red-400")}
                          {...register("business_name", { required: req("business_name") && "Business name is required" })} />
                      </Field>
                    )}
                    {show("profile_photo") && (
                      <Field label="Client Photo" required={req("profile_photo")} error={!files.profile_picture && stepErrors.profile_picture}>
                        <PhotoPicker file={files.profile_picture}
                          onPick={e => handleFileChange("profile_picture", e)} onRemove={() => removeFile("profile_picture")} />
                      </Field>
                    )}
                    {accountTypes.length > 0 && show("account_type") && (
                      <Field label="Client Type" required={req("account_type")} error={errors.account_type?.message}>
                        <select className={cn("flex h-10 w-full rounded-md border border-input bg-background px-3 text-sm", errors.account_type && "border-red-400")}
                          {...register("account_type", { required: req("account_type") && "Client type is required" })}>
                          <option value="">Select…</option>
                          {accountTypes.map((t) => <option key={t} value={t}>{t}</option>)}
                        </select>
                      </Field>
                    )}
                  </div>
                  {residential && emailAndId}
                </CardContent>
            </Card>
          )}

          {/* ══ STEP 2 ══ */}
          {stepId === 2 && (
            <div className="space-y-4">
              {!residential && (
                <Card className="shadow-sm border-border">
                  <SectionHeader icon={Phone} title="Contact Details" description="Primary contact information." />
                  <CardContent className="space-y-4">
                    <Field label="Phone Number" required error={errors.phone_number?.message}>
                      <Input type="tel" placeholder={phoneProfile.placeholder}
                        {...register("phone_number", { required: "Phone number is required", pattern: { value: phoneProfile.regex, message: "Enter a valid phone number" } })}
                        className={cn("h-10", errors.phone_number && "border-red-400")} />
                    </Field>
                    {emailAndId}
                  </CardContent>
                </Card>
              )}
              <Card className="shadow-sm border-border">
                <SectionHeader icon={Home} title={residential ? "Residential Details" : "Location"} description={`${memberLabel}'s physical address.`} />
                <CardContent className="space-y-4">
                  {residential && (
                    <div className="grid gap-4 sm:grid-cols-2">
                      {levels.filter((l) => show(l.key)).map((l) => (
                        <Field key={l.key} label={l.label} required={req(l.key)} error={errors[l.key]?.message}>
                          <AddressLevelInput level={l} address={address} className={cn("h-10", errors[l.key] && "border-red-400")}
                            field={nameInput(l.key, { required: req(l.key) && `${l.label} is required` })} />
                        </Field>
                      ))}
                      {landmarkField()}
                    </div>
                  )}
                  {show("home_address") && (
                    <Field label="Home Address" required={req("home_address")} error={errors.address?.message}>
                      <Input placeholder={residential ? "Plot or house no., road (if any)" : "Estate or village, road, plot or house no."}
                        className={cn("h-10", errors.address && "border-red-400")}
                        {...register("address", { required: req("home_address") && "Home address is required" })} />
                    </Field>
                  )}
                  {!residential && (
                  <div className="grid gap-4 sm:grid-cols-3">
                    {show("home_address") && (
                      <>
                        <Field label="City" required={req("home_address")} error={errors.city?.message}>
                          <Input className={cn("h-10", errors.city && "border-red-400")}
                            {...register("city", { required: req("home_address") && "City is required" })} />
                        </Field>
                        <Field label="Town" required={req("home_address")} error={errors.town?.message}>
                          <Input className={cn("h-10", errors.town && "border-red-400")}
                            {...register("town", { required: req("home_address") && "Town is required" })} />
                        </Field>
                      </>
                    )}
                    {landmarkField()}
                  </div>
                  )}
                  <div className="grid gap-4 sm:grid-cols-3">
                    {[["home", "Home location pin", "home_pin", MapPinHouse], ["business", "Business location pin", "business_pin", Store]].filter(([, , key]) => show(key)).map(([k, l, key, Icon]) => (
                      <Field key={k} label={l} required={req(key)} error={stepErrors[key]}>
                        <div className="flex items-center gap-2">
                          <Button type="button" variant="outline" className={cn("h-10 justify-start gap-2 px-3 font-normal [&_svg]:size-5", pins[k] ? "shrink-0" : "w-full")} onClick={() => setPinning(k)}>
                            <Icon className="h-5 w-5 text-brand-primary dark:text-brand-secondary" />
                            {pins[k] ? "Change pin" : "Drop pin"}
                          </Button>
                          {pins[k] && (
                            <a href={googleMapsUrl(pins[k].latitude, pins[k].longitude)} target="_blank" rel="noreferrer"
                              className="text-xs font-mono text-brand-primary dark:text-brand-secondary hover:underline truncate">
                              {pins[k].latitude}, {pins[k].longitude}
                            </a>
                          )}
                        </div>
                      </Field>
                    ))}
                    {show("house_photo") && (
                    <Field label="House / premises photo" required={req("house_photo")} error={stepErrors.house_photo}>
                      <PhotoPicker file={files.house_photo} icon={Home}
                        onPick={e => handleFileChange("house_photo", e)} onRemove={() => removeFile("house_photo")} />
                    </Field>
                    )}
                  </div>
                  <PinPickerDialog
                    open={pinning !== null} onClose={() => setPinning(null)}
                    title={pinning === "business" ? "Business location" : "Home location"}
                    initial={pinning ? pins[pinning] : null}
                    onSave={async (lat, lng) => setPins((p) => ({ ...p, [pinning]: lat == null ? null : { latitude: lat, longitude: lng } }))}
                  />
                </CardContent>
              </Card>
              {commissionsOn && (
                <Card className="shadow-sm border-border">
                  <SectionHeader icon={Users} title="Who Brought Them In" description="Optional. Used for commissions." />
                  <CardContent>
                    <ReferralFields value={referral} onChange={setReferral} memberLabel={memberLabel} allowAuto />
                  </CardContent>
                </Card>
              )}
            </div>
          )}

          {/* ══ STEP 3 ══ */}
          {stepId === 3 && (
            <Card className="shadow-sm border-border">
              <SectionHeader icon={CreditCard} title="Financial Profile" description="Optional — can be updated later after KYC verification." />
              <CardContent className="space-y-4">
                <div className="grid gap-4 sm:grid-cols-2">
                  <Field label={`Loan Limit (${sym})`} hint="Maximum loan amount">
                    <div className="relative">
                      <span className="absolute left-3 top-1/2 -translate-y-1/2 text-xs font-semibold text-muted-foreground">{sym}</span>
                      <AmountInput placeholder="50,000" className="h-10 pl-10" {...register("loan_limit")} />
                    </div>
                  </Field>
                  <Field label="Credit Score" hint="0 – 100">
                    <Input type="number" placeholder="0–100" min={0} max={100} className="h-10" {...register("credit_score")} />
                  </Field>
                </div>
                <div className="rounded-xl border border-amber-100 bg-amber-50 p-3.5 flex gap-2.5">
                  <AlertCircle className="h-4 w-4 text-amber-500 shrink-0 mt-0.5" />
                  <p className="text-xs text-amber-700">Financial details are optional during onboarding. You can update them after KYC verification.</p>
                </div>
              </CardContent>
            </Card>
          )}

          {/* ══ STEP 4 ══ */}
          {stepId === 4 && (
            <Card className="shadow-sm border-border">
              <SectionHeader icon={Briefcase} title="Employment Information" description="Helps assess creditworthiness and loan eligibility." />
              <CardContent className="space-y-5">
                <div>
                  <Label className="text-sm font-medium text-muted-foreground mb-2 block">Employment Type</Label>
                  <div className="grid grid-cols-2 gap-2.5">
                    {EMPLOYMENT_TYPES.filter(et => !employmentTypes || employmentTypes.includes(et.value)).map(et => (
                      <button key={et.value} type="button" onClick={() => setEmploymentType(et.value)}
                        className={cn("flex items-center gap-3 rounded-xl border-2 px-4 py-3 text-left transition-all duration-150",
                          employmentType === et.value ? "border-brand-primary bg-brand-primary/5 text-brand-primary" : "border-border text-muted-foreground hover:border-muted-foreground/40 hover:bg-accent")}>
                        <span className="text-sm font-medium">{et.label}</span>
                        {employmentType === et.value && <CheckCircle className="h-4 w-4 ml-auto shrink-0" />}
                      </button>
                    ))}
                  </div>
                </div>
                {(employmentType === "employed" || employmentType === "self_employed") && (
                  <div className="grid gap-4 sm:grid-cols-2 pt-1">
                    <Field label="Employer / Business Name"><Input className="h-10" {...register("employer_name")} /></Field>
                    <Field label={`Monthly Income (${sym})`} hint="Gross monthly income">
                      <div className="relative">
                        <span className="absolute left-3 top-1/2 -translate-y-1/2 text-xs font-semibold text-muted-foreground">{sym}</span>
                        <AmountInput placeholder="50,000" className="h-10 pl-10" {...register("monthly_income")} />
                      </div>
                    </Field>
                  </div>
                )}
                {employmentType === "farmer" && (
                  <Field label={`Estimated Monthly Income (${sym})`} hint="Average monthly farm income">
                    <div className="relative">
                      <span className="absolute left-3 top-1/2 -translate-y-1/2 text-xs font-semibold text-muted-foreground">{sym}</span>
                      <AmountInput placeholder="20,000" className="h-10 pl-10" {...register("monthly_income")} />
                    </div>
                  </Field>
                )}
                {!employmentType && (
                  <p className={cn("text-xs text-center py-2 italic", stepErrors.employment_type ? "text-red-500 font-medium" : "text-muted-foreground")}>
                    {stepErrors.employment_type || "Select an employment type above to continue."}
                  </p>
                )}
              </CardContent>
            </Card>
          )}

          {/* ══ STEP 5 ══ */}
          {stepId === 5 && (
            <Card className="shadow-sm border-border">
              <SectionHeader icon={Heart} title="Next of Kin" description="Add emergency contacts and beneficiaries. The first entry will be primary." />
              <CardContent className="space-y-4">
                {nokFields.length === 0 && (
                  <div className="flex flex-col items-center justify-center py-8 rounded-xl border-2 border-dashed border-border text-muted-foreground">
                    <Heart className="h-8 w-8 mb-2 text-muted-foreground" />
                    <p className="text-sm font-medium">No next of kin added yet</p>
                    <p className="text-xs mt-0.5">Click below to add an emergency contact</p>
                  </div>
                )}
                {nokFields.map((field, index) => (
                  <div key={field.id} className={cn("rounded-xl border p-4 space-y-3 relative",
                    index === 0 ? "border-brand-primary/30 bg-brand-primary/3" : "border-border")}>
                    {index === 0 && nokFields.length > 0 && (
                      <div className="absolute top-3 right-10 flex items-center gap-1 rounded-full bg-brand-primary px-2 py-0.5">
                        <Star className="h-2.5 w-2.5 text-brand-secondary" /><span className="text-[10px] font-semibold text-white">Primary</span>
                      </div>
                    )}
                    <button type="button" onClick={() => removeNok(index)} className="absolute top-3 right-3 text-muted-foreground hover:text-red-500 transition-colors"><X className="h-4 w-4" /></button>
                    <p className="text-xs font-semibold text-muted-foreground capitalize tracking-wide">Contact #{index + 1}</p>
                    <NextOfKinFromClient onFill={(c) => {
                      ["first_name", "middle_name", "last_name", "phone_number", "alt_phone", "address"].forEach(k =>
                        setValue(`next_of_kin.${index}.${k}`, c[k] || "", { shouldValidate: !!c[k], shouldDirty: true }));
                      setKinFromClient(p => ({ ...p, [field.uid]: c.has_photo ? c.member_id : null }));
                    }} />
                    <div className="grid gap-3 sm:grid-cols-3">
                      {[["first_name", "First Name"], ["last_name", "Last Name"], ["middle_name", "Middle Name", "Optional"]].map(([k, l, ph]) => (
                        <Field key={k} label={l} required={k !== "middle_name"} error={errors.next_of_kin?.[index]?.[k]?.message}>
                          <Input placeholder={ph} maxLength={48} className={cn("h-9", errors.next_of_kin?.[index]?.[k] && "border-red-400")}
                            {...nameInput(`next_of_kin.${index}.${k}`, k === "middle_name" ? {} : { validate: v => !!v?.trim() || `${l} is required` })} />
                        </Field>
                      ))}
                    </div>
                    <div className="grid gap-3 sm:grid-cols-2">
                      <Field label="Relationship" required>
                        <select className="h-9 w-full rounded-md border border-input bg-white px-3 text-sm focus:outline-none focus:ring-2 focus:ring-brand-primary/30 text-muted-foreground"
                          {...register(`next_of_kin.${index}.relationship`, { required: true })}>
                          <option value="">Select…</option>
                          {RELATIONSHIPS.map(r => <option key={r} value={r}>{r}</option>)}
                        </select>
                      </Field>
                      <Field label="Phone Number" required error={errors.next_of_kin?.[index]?.phone_number?.message}>
                        <Input type="tel" placeholder={phoneProfile.placeholder}
                          className={cn("h-9", errors.next_of_kin?.[index]?.phone_number && "border-red-400")}
                          {...register(`next_of_kin.${index}.phone_number`, { required: "Phone is required", pattern: { value: phoneProfile.regex, message: "Enter a valid phone number" } })} />
                      </Field>
                      {show("kin_alt_phone") && (
                        <Field label="Second Phone Number" required={req("kin_alt_phone")} error={errors.next_of_kin?.[index]?.alt_phone?.message}>
                          <Input type="tel" placeholder={phoneProfile.placeholder}
                            className={cn("h-9", errors.next_of_kin?.[index]?.alt_phone && "border-red-400")}
                            {...register(`next_of_kin.${index}.alt_phone`, { required: req("kin_alt_phone") && "Second phone is required", pattern: { value: phoneProfile.regex, message: "Enter a valid phone number" } })} />
                        </Field>
                      )}
                      <Field label="Address"><Input className="h-9" {...register(`next_of_kin.${index}.address`)} /></Field>
                      {show("kin_photo") && (
                        <Field label="Photo" required={req("kin_photo")} error={!kinPhotos[field.uid] && !kinFromClient[field.uid] && stepErrors[`kin_${field.uid}`]}>
                          <PhotoPicker file={kinPhotos[field.uid]}
                            text={kinFromClient[field.uid] ? "Using their client photo. Upload to replace" : undefined}
                            onPick={e => { const f = e.target.files[0]; if (f) setKinPhotos(p => ({ ...p, [field.uid]: f })); }}
                            onRemove={() => setKinPhotos(p => ({ ...p, [field.uid]: null }))} />
                        </Field>
                      )}
                    </div>
                  </div>
                ))}
                {nokFields.length < 3 && (
                  <Button type="button" variant="outline"
                    onClick={() => appendNok({ uid: `${Date.now()}`, first_name:"", middle_name:"", last_name:"", relationship:"", phone_number:"", alt_phone:"", address:"", is_primary: nokFields.length === 0 })}
                    className="w-full h-10 border-dashed border-border text-muted-foreground hover:border-brand-primary/40 hover:text-brand-primary hover:bg-brand-primary/5">
                    <Plus className="h-4 w-4 mr-2" /> Add Next of Kin
                  </Button>
                )}
              </CardContent>
            </Card>
          )}

          {/* ══ STEP 6 – Guarantors ══ */}
          {stepId === 6 && (
            <Card className="shadow-sm border-border">
              <SectionHeader icon={Users} title="Guarantors" description="Optional — add one or more guarantors with their details and supporting documents." />
              <CardContent className="space-y-4">
                {guarantors.length === 0 && (
                  <div className="flex flex-col items-center justify-center py-8 rounded-xl border-2 border-dashed border-border text-muted-foreground">
                    <Users className="h-8 w-8 mb-2 text-muted-foreground" />
                    <p className="text-sm font-medium">No guarantors added yet</p>
                    <p className="text-xs mt-0.5">Click below to add a guarantor</p>
                  </div>
                )}
                {guarantors.map((g, gi) => (
                  <div key={gi} className={cn("rounded-xl border p-4 space-y-4 relative",
                    gi === 0 ? "border-brand-primary/30 bg-brand-primary/3" : "border-border")}>
                    {gi === 0 && guarantors.length > 0 && (
                      <div className="absolute top-3 right-10 flex items-center gap-1 rounded-full bg-brand-primary px-2 py-0.5">
                        <Star className="h-2.5 w-2.5 text-brand-secondary" /><span className="text-[10px] font-semibold text-white">Primary</span>
                      </div>
                    )}
                    <button type="button" onClick={() => removeGuarantor(gi)} className="absolute top-3 right-3 text-muted-foreground hover:text-red-500 transition-colors"><X className="h-4 w-4" /></button>
                    <p className="text-xs font-semibold text-muted-foreground capitalize tracking-wide">Guarantor #{gi + 1}</p>
                    <NextOfKinFromClient onFill={(c) =>
                      ["full_name", "phone_number", "id_number", "address"].forEach(k => updateGuarantorField(gi, k, c[k] || ""))} />
                    <div className="grid gap-3 sm:grid-cols-2">
                      <div className="space-y-1.5">
                        <Label className="text-sm font-medium text-muted-foreground">Full Name <span className="text-red-500">*</span></Label>
                        <Input className={cn("h-9", guarantorErrors[gi]?.full_name && "border-red-400")} value={g.full_name}
                          onChange={e => updateGuarantorField(gi, "full_name", toTitleCase(e.target.value))} />
                        {guarantorErrors[gi]?.full_name && (<p className="flex items-center gap-1 text-xs text-red-500"><AlertCircle className="h-3 w-3 shrink-0" />{guarantorErrors[gi].full_name}</p>)}
                      </div>
                      <div className="space-y-1.5">
                        <Label className="text-sm font-medium text-muted-foreground">Phone Number</Label>
                        <Input type="tel" placeholder={phoneProfile.placeholder} className="h-9" value={g.phone_number}
                          onChange={e => updateGuarantorField(gi, "phone_number", e.target.value)} />
                      </div>
                      <div className="space-y-1.5">
                        <Label className="text-sm font-medium text-muted-foreground">Relationship</Label>
                        <select className="h-9 w-full rounded-md border border-input bg-white px-3 text-sm focus:outline-none focus:ring-2 focus:ring-brand-primary/30 text-muted-foreground"
                          value={g.relationship} onChange={e => updateGuarantorField(gi, "relationship", e.target.value)}>
                          <option value="">Select…</option>
                          {GUARANTOR_RELATIONSHIPS.map(r => <option key={r} value={r}>{r}</option>)}
                        </select>
                      </div>
                      <div className="space-y-1.5">
                        <Label className="text-sm font-medium text-muted-foreground">ID / Passport No.</Label>
                        <Input className="h-9" value={g.id_number}
                          onChange={e => updateGuarantorField(gi, "id_number", e.target.value)} />
                      </div>
                    </div>
                    <div className="space-y-1.5">
                      <Label className="text-sm font-medium text-muted-foreground">Address</Label>
                      <Input className="h-9" value={g.address}
                        onChange={e => updateGuarantorField(gi, "address", e.target.value)} />
                    </div>
                    {canEditDetails && <div>
                      <p className="text-xs font-semibold text-muted-foreground capitalize tracking-wide mb-2.5">Documents</p>
                      <div className="grid gap-3 md:grid-cols-3">
                        {GUARANTOR_DOC_SLOTS.map(slot => (
                          <div key={slot.key} className="space-y-1.5">
                            <Label className="text-xs font-medium text-muted-foreground">{slot.label}</Label>
                            {g.files[slot.key]
                              ? <UploadedFileChip name={g.files[slot.key].name} onRemove={() => removeGuarantorFile(gi, slot.key)} />
                              : (
                                <label className="flex flex-col items-center justify-center h-24 border-2 border-dashed border-border rounded-xl cursor-pointer hover:border-brand-primary/40 hover:bg-brand-primary/3 transition-colors group">
                                  <slot.icon className="h-5 w-5 text-muted-foreground group-hover:text-brand-primary/30 mb-1 transition-colors" />
                                  <span className="text-[11px] text-muted-foreground group-hover:text-muted-foreground">Upload</span>
                                  <input type="file" className="hidden" accept={slot.accept} onChange={e => handleGuarantorFile(gi, slot.key, e)} />
                                </label>
                              )}
                          </div>
                        ))}
                      </div>
                    </div>}
                  </div>
                ))}
                <Button type="button" variant="outline" onClick={addGuarantor}
                  className="w-full h-10 border-dashed border-border text-muted-foreground hover:border-brand-primary/40 hover:text-brand-primary hover:bg-brand-primary/5">
                  <Plus className="h-4 w-4 mr-2" /> Add Guarantor
                </Button>
              </CardContent>
            </Card>
          )}

          {/* ══ STEP 7 – Channels ══ */}
          {stepId === 7 && (
            <Card className="shadow-sm border-border">
              <SectionHeader icon={Signal} title="Access Channels" description="Toggle the platforms this client can use to access their account." />
              <CardContent className="space-y-3">
                {CHANNELS.map((ch) => {
                  const Icon = ch.icon; const state = channels.find(c => c.channel === ch.key); const enabled = state?.is_enabled;
                  return (
                    <div key={ch.key} onClick={() => toggleChannel(ch.key)}
                      className={cn("flex items-center justify-between rounded-xl border px-4 py-3.5 transition-all duration-150 cursor-pointer",
                        enabled ? "border-brand-primary bg-brand-primary/5" : "border-border hover:border-muted-foreground/40")}>
                      <div className="flex items-center gap-3">
                        <Icon className={cn("h-5 w-5 shrink-0 transition-colors", enabled ? "text-brand-primary dark:text-brand-secondary" : "text-muted-foreground")} />
                        <div><p className="text-sm font-semibold text-foreground">{ch.label}</p><p className="text-xs text-muted-foreground">{ch.desc}</p></div>
                      </div>
                      <button type="button" onClick={e => { e.stopPropagation(); toggleChannel(ch.key); }}
                        className={cn("relative h-5 w-9 rounded-full transition-colors focus:outline-none shrink-0", enabled ? "bg-brand-secondary" : "bg-muted")}>
                        <span className={cn("absolute top-0.5 left-0.5 h-4 w-4 rounded-full bg-white shadow-sm transition-transform duration-200", enabled && "translate-x-4")} />
                      </button>
                    </div>
                  );
                })}
                {channels.some(c => c.is_enabled) ? (
                  <div className="mt-1 rounded-lg border border-brand-primary/20 bg-brand-primary/5 px-4 py-2.5 flex items-center gap-2">
                    <CheckCircle className="h-4 w-4 text-brand-primary shrink-0" />
                    <p className="text-xs text-brand-primary font-medium">Enabled: {channels.filter(c => c.is_enabled).map(c => CHANNELS.find(ch => ch.key === c.channel)?.label).join(", ")}</p>
                  </div>
                ) : (
                  <p className="text-center text-xs text-muted-foreground italic pt-1">No channels enabled — toggle at least one to grant access.</p>
                )}
              </CardContent>
            </Card>
          )}

          {/* ══ STEP 8 – Documents ══ */}
          {stepId === 8 && (
            <div className="space-y-4">
              {(show("id_front") || show("id_back")) && (
              <Card className="shadow-sm border-border">
                <SectionHeader icon={Upload} title="Personal Documents" description="Both sides of the client's ID." />
                <CardContent>
                  <div className="grid gap-5 md:grid-cols-2">
                    {[["id_document_front", "ID — front", "id_front"], ["id_document_back", "ID — back", "id_back"]].filter(([, , key]) => show(key)).map(([k, l, key]) => (
                      <div key={k} className="space-y-2">
                        <Label className="text-sm font-medium text-muted-foreground">{l} {req(key) && <span className="text-red-500">*</span>}</Label>
                        {files[k]
                          ? <UploadedFileChip name={files[k].name} onRemove={() => removeFile(k)} />
                          : <UploadZone label="JPG, PNG, PDF" accept=".pdf,.jpg,.jpeg,.png" icon={FileText} onChange={e => handleFileChange(k, e)} />}
                        {stepErrors[k] && <p className="flex items-center gap-1 text-xs text-red-500"><AlertCircle className="h-3 w-3 shrink-0" /> {stepErrors[k]}</p>}
                      </div>
                    ))}
                  </div>
                </CardContent>
              </Card>
              )}
              <Card className="shadow-sm border-border">
                <SectionHeader icon={Building2} title="Business Documents" description="Business licence, tax certificate, and any other business records. All optional." />
                <CardContent>
                  <div className="grid gap-5 md:grid-cols-3">
                    <div className="space-y-2">
                      <Label className="text-sm font-medium text-muted-foreground">Business Licence</Label>
                      {files.business_licence
                        ? <UploadedFileChip name={files.business_licence.name} onRemove={() => removeFile("business_licence")} />
                        : <UploadZone label="PDF, JPG, PNG" accept=".pdf,.jpg,.jpeg,.png" icon={FileText} onChange={e => handleFileChange("business_licence", e)} />}
                    </div>
                    {show("kra_pin_number") && (
                    <div className="space-y-2">
                      <Label className="text-sm font-medium text-muted-foreground">{TAX_ID_LABEL} Certificate</Label>
                      {files.kra_pin
                        ? <UploadedFileChip name={files.kra_pin.name} onRemove={() => removeFile("kra_pin")} />
                        : <UploadZone label="PDF, JPG, PNG" accept=".pdf,.jpg,.jpeg,.png" icon={ShieldCheck} onChange={e => handleFileChange("kra_pin", e)} />}
                    </div>
                    )}
                    <div className="space-y-2">
                      <Label className="text-sm font-medium text-muted-foreground">Other Document</Label>
                      {files.business_other
                        ? <UploadedFileChip name={files.business_other.name} onRemove={() => removeFile("business_other")} />
                        : <UploadZone label="PDF, JPG, PNG" accept=".pdf,.jpg,.jpeg,.png" icon={Upload} onChange={e => handleFileChange("business_other", e)} />}
                    </div>
                  </div>
                </CardContent>
              </Card>
            </div>
          )}

          {/* ══ STEP 9 – Collaterals ══ */}
          {stepId === 9 && (
            <Card className="shadow-sm border-border">
              <SectionHeader icon={Camera} title="Collaterals" description="What the client can offer as security: its value, status, details and photos. Optional." />
              <CardContent className="space-y-4">
                {collateralItems.length === 0 && (
                  <div className="flex flex-col items-center justify-center py-10 rounded-xl border-2 border-dashed border-border text-muted-foreground">
                    <Camera className="h-9 w-9 mb-2 text-muted-foreground" />
                    <p className="text-sm font-medium">No collateral yet</p>
                    <p className="text-xs mt-0.5 text-muted-foreground">Add an item. The fields change with its type (logbook, title deed, electronics…)</p>
                  </div>
                )}
                {collateralItems.map((item, gi) => (
                  <CollateralItemEditor key={gi} title={`Item #${gi + 1}`} value={item} typesData={collateralTypes.data}
                    onChange={(next) => updateCollateralItem(gi, next)} onRemove={() => removeCollateralItem(gi)} />
                ))}
                <Button type="button" variant="outline" onClick={addCollateralItem} disabled={collateralTypes.loading}
                  className="w-full h-10 border-dashed border-border text-muted-foreground hover:border-brand-primary/40 hover:text-brand-primary hover:bg-brand-primary/5">
                  <Plus className="h-4 w-4 mr-2" /> Add Collateral
                </Button>
                <div className="rounded-xl border border-blue-100 bg-blue-50 p-3.5 flex gap-2.5">
                  <AlertCircle className="h-4 w-4 text-blue-400 shrink-0 mt-0.5" />
                  <p className="text-xs text-blue-600">Collateral is optional. You can also add it later from the client's profile. Admins set up types and their fields in Settings → Collateral types.</p>
                </div>
              </CardContent>
            </Card>
          )}

          {/* ══ STEP 10 – Fees ══ */}
          {stepId === 10 && (
            <div className="space-y-4">
              <Card className="shadow-sm border-border">
                <SectionHeader
                  icon={ReceiptText}
                  title={!feeRequired ? "Eligibility" : rolloverAllowed ? "Registration Fee & Eligibility" : "Registration Fee"}
                  description={`Record the client's ${[feeRequired && "registration fee payment", rolloverAllowed && "loan rollover eligibility"].filter(Boolean).join(" and ")}.`}
                />
                <CardContent className="space-y-4">

                  {/* Registration Fee — only when Settings → Financial charges one */}
                  {feeRequired && (
                    <RegistrationFeeChoice amount={registrationFee} sym={sym} collection={feeCollection}
                      value={regFee} onChange={setRegFee} memberLabel={memberLabel} laterNote={feeLaterNote} />
                  )}

                  {/* Rollover Eligibility — only when Settings → Financial allows rollover */}
                  {rolloverAllowed && <FeeToggleCard
                    icon={RefreshCw}
                    title="Loan Rollover Eligibility"
                    description="Allow this client to roll over outstanding loan balances into a new loan cycle without full repayment first."
                    enabled={rolloverEligible}
                    onToggle={() => setRolloverEligible(p => !p)}
                    enabledLabel="✓ Rollover enabled — client can carry forward loan balances"
                    disabledLabel="Rollover disabled — full repayment required before new loan"
                    enabledColor="amber"
                  />}

                </CardContent>
              </Card>
            </div>
          )}

          {/* ══ STEP 11 – KYC ══ */}
          {stepId === 11 && (
            <div className="space-y-4">
              <Card className="shadow-sm border-border">
                <SectionHeader icon={ShieldCheck} title="KYC Verification" description="Confirm the client's documents, then register." />
                <CardContent className="space-y-4">
                  <FeeToggleCard
                    icon={ShieldCheck}
                    title="KYC Verified"
                    description="Mark this client's identification and supporting documents as verified now, instead of returning to their profile later to activate KYC."
                    enabled={kycVerified}
                    onToggle={() => setKycVerified(p => !p)}
                    enabledLabel="✓ KYC verified — documents have been checked"
                    disabledLabel="KYC not yet verified — can be marked later from the client's profile"
                    enabledColor="green"
                  />

                  {/* Summary */}
                  <div className="rounded-xl border border-border bg-muted p-4 space-y-2">
                    <p className="text-xs font-semibold text-muted-foreground capitalize tracking-wide">Summary</p>
                    {feeRequired && <div className="flex items-center justify-between">
                      <span className="text-sm text-muted-foreground">Registration / Acquisition Fee</span>
                      <span className={cn("text-sm font-semibold", registrationFeePaid ? "text-brand-primary" : "text-foreground")}>
                        {registrationFeePaid ? "Paid" : regFee.choice === "loan" || feeCollection === "loan" ? "With first loan" : "Unpaid"}
                      </span>
                    </div>}
                    {rolloverAllowed && <div className="flex items-center justify-between">
                      <span className="text-sm text-muted-foreground">Loan Rollover</span>
                      <span className={cn("text-sm font-semibold", rolloverEligible ? "text-brand-primary" : "text-muted-foreground")}>
                        {rolloverEligible ? "Eligible" : "Not Eligible"}
                      </span>
                    </div>}
                    <div className="flex items-center justify-between">
                      <span className="text-sm text-muted-foreground">KYC Verification</span>
                      <span className={cn("text-sm font-semibold", kycVerified ? "text-brand-primary" : "text-muted-foreground")}>
                        {kycVerified ? "Verified" : "Not Verified"}
                      </span>
                    </div>
                    {feeRequired && !registrationFeePaid && regFee.choice !== "loan" && feeCollection !== "loan" && (
                      <div className="pt-2 flex items-start gap-2 rounded-lg border border-border p-2.5">
                        <AlertCircle className="h-3.5 w-3.5 text-brand-primary shrink-0 mt-0.5" />
                        <p className="text-xs text-foreground">{memberLabel} can't be activated until the registration fee is paid. Record it later from their profile.</p>
                      </div>
                    )}
                  </div>
                </CardContent>
              </Card>
            </div>
          )}

          {/* ── Navigation ── */}
          <div className="flex items-center justify-between pt-1">
            <Button type="button" variant="ghost" onClick={() => navigate("/members")} disabled={loading} className="text-muted-foreground">Cancel</Button>
            <div className="flex gap-2.5">
              {currentStep > 1 && (
                <Button type="button" variant="outline" onClick={handlePrevious} disabled={loading} className="h-10">
                  <ChevronLeft className="mr-1 h-4 w-4" /> Back
                </Button>
              )}
              {currentStep < steps.length ? (
                <Button type="button" onClick={handleNext} className="h-10 bg-brand-primary text-white hover:bg-brand-primary/90 px-6">
                  Continue <ChevronRight className="ml-1 h-4 w-4" />
                </Button>
              ) : (
                <Button type="submit" disabled={loading}
                  className="h-10 bg-brand-primary text-white font-bold hover:bg-brand-primary/90 px-8 shadow-md shadow-brand-primary/20">
                  {loading ? <><Loader2 className="mr-2 h-4 w-4 animate-spin" /> Registering…</> : <><CheckCircle className="mr-2 h-4 w-4" /> Register {memberLabel}</>}
                </Button>
              )}
            </div>
          </div>

        </form>
      </div>
    </div>
  );
};

export default AddMember;