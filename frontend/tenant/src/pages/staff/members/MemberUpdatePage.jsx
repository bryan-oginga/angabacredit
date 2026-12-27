import { apiErrorMessage } from "@/utils/apiError";
import { useEffect, useState } from "react";
import RegistrationFeePanel from "@/components/members/RegistrationFeePanel";
import MemberService from "@/services/api/MemberService";
import OrganizationSettingsService from "@/services/api/SettingsService";
import { useFeatures } from "@/contexts/features/FeaturesContext";
import { usePermissions } from "@/hooks/permissions/usePermissions";
import ReferralFields from "@/components/commissions/ReferralFields";
import NextOfKinFromClient from "@/components/members/NextOfKinFromClient";
import CollateralItemEditor, { emptyCollateralItem, itemFromApi, itemHasContent, saveCollateralItem, apiErrorText } from "@/components/collateral/CollateralItemEditor";
import useCollateralTypes, { typeLabel } from "@/hooks/useCollateralTypes";
import { useCurrency } from "@/hooks/useCurrency";
import useRegistrationSettings from "@/hooks/useRegistrationSettings";
import useAddressOptions from "@/hooks/useAddressOptions";
import AddressLevelInput from "@/components/members/AddressLevelInput";
import { useLocalization } from "@/contexts/localization/LocalizationContext";
import { TAX_ID_LABEL } from "@/utils/localization";
import { Link, useParams, useNavigate } from "react-router-dom";
import { Controller, useForm } from "react-hook-form";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { DatePicker } from "@/components/ui/date-picker";
import { Label } from "@/components/ui/label";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Avatar, AvatarFallback, AvatarImage } from "@/components/ui/avatar";
import { Switch } from "@/components/ui/switch";
import { Badge } from "@/components/ui/badge";
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import {
  User, Mail, Phone, Upload, CheckCircle, AlertCircle, Loader2, X, FileText, Image as ImageIcon, CreditCard, ShieldCheck, ExternalLink, Trash2, ChevronRight, ChevronLeft, Home, Signal, Smartphone, Globe, Wifi, WifiOff, Camera, Plus, Building2, Users, Star, Heart, ReceiptText, RefreshCw, Download, Printer,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { viewDocument, printDocument, downloadDocument } from "@/utils/documentViewer";
import { AmountInput } from "@/components/ui/amount-input";

// ─── Config ───────────────────────────────────────────────────────────────────

const STEPS = [
  { id: 1,  name: "Personal",    icon: User },
  { id: 2,  name: "Contact",     icon: Phone },
  { id: 3,  name: "Financial",   icon: CreditCard },
  { id: 4,  name: "Channels",    icon: Signal },
  { id: 5,  name: "Documents",   icon: Upload },
  { id: 6,  name: "Guarantors",  icon: Users },
  { id: 7,  name: "Next of Kin", icon: Heart },
  { id: 8,  name: "Collaterals", icon: Camera },
  { id: 9,  name: "KYC",         icon: ShieldCheck },
  { id: 10, name: "Fees",        icon: ReceiptText },
];

const ALL_CHANNELS = ["USSD", "MOBILE", "WEB"];
const CHANNEL_META = {
  USSD:   { label: "USSD",       desc: "Dial-up service (*xxx#)",      icon: Phone },
  MOBILE: { label: "Mobile App", desc: "Android & iOS",                icon: Smartphone },
  WEB:    { label: "Web Portal", desc: "Browser access",               icon: Globe },
};
const RELATIONSHIPS = ["Spouse", "Parent", "Child", "Sibling", "Friend", "Other"];
const GUARANTOR_RELATIONSHIPS = ["Spouse", "Parent", "Child", "Sibling", "Friend", "Colleague", "Other"];
const GUARANTOR_DOC_SLOTS = [
  { key: "id_document",        label: "National ID / Passport",         accept: ".pdf,.jpg,.jpeg,.png", icon: FileText },
  { key: "secondary_document", label: "Business / Household / Logbook", accept: ".pdf,.jpg,.jpeg,.png", icon: Building2 },
  { key: "other_document",     label: "Other Document",                  accept: ".pdf,.jpg,.jpeg,.png", icon: Upload },
];
const emptyNewGuarantor = () => ({
  full_name: "", phone_number: "", relationship: "", id_number: "", address: "",
  files: { id_document: null, secondary_document: null, other_document: null },
});
const emptyNewNextOfKin = () => ({
  first_name: "", middle_name: "", last_name: "", phone_number: "", alt_phone: "", relationship: "", address: "", photo: null,
});
// Text a blank box clears.
const CLEARABLE = ["address", "city", "town", "landmark", "business_name", "account_type", "alt_phone", "kra_pin_number",
  "district", "county", "sub_county", "parish", "village"];

// ─── Helpers ──────────────────────────────────────────────────────────────────

const seedChannels = (serverChannels = []) =>
  ALL_CHANNELS.map((key) => {
    const found = serverChannels.find((c) => c.channel === key);
    return { channel: key, is_enabled: found ? Boolean(found.is_enabled) : false, enabled_at: found?.enabled_at ?? null, disabled_at: found?.disabled_at ?? null };
  });

// ─── Shared sub-components ────────────────────────────────────────────────────

const SectionHeader = ({ icon: Icon, title, description }) => (
  <CardHeader className="pb-3">
    <CardTitle className="flex items-center gap-2.5 text-base font-semibold text-foreground">
      <Icon className="h-5 w-5 shrink-0 text-brand-primary dark:text-brand-secondary" />
      {title}
    </CardTitle>
    {description && <CardDescription className="text-muted-foreground text-sm">{description}</CardDescription>}
  </CardHeader>
);

const Field = ({ label, required, error, children, hint }) => (
  <div className="space-y-1.5">
    <Label className="text-sm font-medium text-muted-foreground">
      {label}{required && <span className="text-red-500 ml-0.5">*</span>}
    </Label>
    {children}
    {hint && !error && <p className="text-xs text-muted-foreground">{hint}</p>}
    {error && <p className="flex items-center gap-1 text-xs text-red-500"><AlertCircle className="h-3 w-3 shrink-0" />{error}</p>}
  </div>
);

// Every section is pre-filled from the saved member, so any tab can be
// opened directly — no need to walk through them in order.
const StepBar = ({ steps, currentStep, visited, onSelect, disabled }) => (
  <div className="flex items-center w-full">
    {steps.map((step, index) => {
      const Icon = step.icon; const isActive = currentStep === step.id; const isDone = !isActive && visited.has(step.id);
      return (
        <div key={step.id} className="flex items-center flex-1 min-w-0">
          <button type="button" onClick={() => onSelect(step.id)} disabled={disabled}
            aria-current={isActive ? "step" : undefined} title={step.name}
            className="group flex flex-col items-center min-w-0 flex-1 rounded-md focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-primary/40 disabled:cursor-not-allowed">
            <div className={cn("flex h-8 w-8 items-center justify-center rounded-full border-2 transition-all duration-200",
              isDone && "border-brand-primary bg-brand-primary text-white",
              isActive && "border-brand-primary bg-white text-brand-primary shadow-md",
              !isDone && !isActive && "border-border bg-card text-muted-foreground group-hover:border-brand-primary/50 group-hover:text-brand-primary")}>
              {isDone ? <CheckCircle className="h-4 w-4" /> : <Icon className="h-3.5 w-3.5" />}
            </div>
            <span className={cn("mt-1 text-[10px] font-medium text-center max-w-[52px] truncate leading-tight",
              isActive && "text-brand-primary", isDone && "text-brand-primary/70", !isDone && !isActive && "text-muted-foreground group-hover:text-brand-primary")}>
              {step.name}
            </span>
          </button>
          {index < steps.length - 1 && (
            <div className={cn("mb-4 h-[2px] flex-1 mx-0.5 transition-all duration-300", visited.has(step.id) && visited.has(step.id + 1) ? "bg-brand-primary" : "bg-muted")} />
          )}
        </div>
      );
    })}
  </div>
);

const FileUploadCard = ({ name, label, icon: Icon, currentUrl, newFile, newPreview, onFileChange, onRemove, accept, type = "document" }) => {
  // One tile per column, the same height whatever state it's in, so the three
  // columns line up: empty → dashed drop zone; a file on record or a newly
  // picked one → its preview with actions, and "Replace" to pick another.
  const isImage = type === "image";
  const hasFile = Boolean(newFile || currentUrl);
  const picker = (
    <input type="file" className="hidden" accept={accept}
      onChange={(e) => { if (e.target.files[0]) onFileChange(name, e.target.files[0]); e.target.value = ""; }} />
  );
  const formats = accept.replace(/\./g, "").toUpperCase().replace(/,/g, " · ");

  return (
    <div className="space-y-2">
      <Label className="text-sm font-medium text-muted-foreground flex items-center gap-1.5">
        <Icon className="h-3.5 w-3.5 text-muted-foreground" />{label}
      </Label>

      {!hasFile ? (
        <label className="flex flex-col items-center justify-center h-32 border-2 border-dashed border-border rounded-xl cursor-pointer hover:border-brand-primary/40 hover:bg-brand-primary/3 transition-colors group">
          <Upload className="h-6 w-6 text-muted-foreground group-hover:text-brand-primary mb-1.5 transition-colors" />
          <span className="text-xs font-medium text-muted-foreground group-hover:text-foreground">Upload file</span>
          <span className="text-[11px] text-muted-foreground mt-0.5">{formats}</span>
          {picker}
        </label>
      ) : (
        <div className={cn("flex items-center gap-3 h-32 rounded-xl border px-4",
          newFile ? "border-brand-primary/40 bg-brand-primary/5" : "border-border bg-card")}>
          {isImage ? (
            <Avatar className="h-16 w-16 shrink-0 ring-2 ring-border">
              <AvatarImage src={newPreview || currentUrl} className="object-cover" />
              <AvatarFallback className="bg-muted"><ImageIcon className="h-6 w-6 text-muted-foreground" /></AvatarFallback>
            </Avatar>
          ) : (
            <FileText className="h-9 w-9 shrink-0 text-brand-primary dark:text-brand-secondary" />
          )}

          <div className="min-w-0 flex-1">
            {newFile ? (
              <>
                <p className="flex items-center gap-1 text-xs font-medium text-brand-primary dark:text-brand-secondary">
                  <CheckCircle className="h-3.5 w-3.5 shrink-0" /> Ready to upload
                </p>
                <p className="truncate text-xs text-muted-foreground mt-0.5" title={newFile.name}>{newFile.name}</p>
                <button type="button" onClick={onRemove}
                  className="mt-2 inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-red-500 transition-colors">
                  <Trash2 className="h-3.5 w-3.5" /> Remove
                </button>
              </>
            ) : (
              <>
                <p className="text-xs font-medium text-foreground">{isImage ? "Current photo" : "Current document"}</p>
                <div className="flex items-center gap-3 mt-1.5">
                  <button type="button" onClick={() => viewDocument(currentUrl)} className="text-xs text-brand-primary dark:text-brand-secondary hover:underline flex items-center gap-1">View <ExternalLink className="h-3 w-3" /></button>
                  <button type="button" onClick={() => downloadDocument(currentUrl, `${label.replace(/\s+/g, "_")}`)} className="text-muted-foreground hover:text-brand-primary" title="Download"><Download className="h-3.5 w-3.5" /></button>
                  <button type="button" onClick={() => printDocument(currentUrl, label)} className="text-muted-foreground hover:text-brand-primary" title="Print"><Printer className="h-3.5 w-3.5" /></button>
                </div>
                <label className="mt-2 inline-flex cursor-pointer items-center gap-1 text-xs font-medium text-muted-foreground hover:text-brand-primary transition-colors">
                  <Upload className="h-3.5 w-3.5" /> Replace
                  {picker}
                </label>
              </>
            )}
          </div>
        </div>
      )}
    </div>
  );
};

const UploadedFileChip = ({ name, onRemove }) => (
  <div className="flex items-center gap-2 p-2.5 border rounded-lg bg-brand-primary/5 border-brand-primary/20">
    <CheckCircle className="h-3.5 w-3.5 text-brand-primary shrink-0" />
    <span className="text-xs font-medium text-brand-primary truncate flex-1">{name}</span>
    <button type="button" onClick={onRemove} className="text-muted-foreground hover:text-red-500 transition-colors shrink-0"><X className="h-3.5 w-3.5" /></button>
  </div>
);

// ─── Fee Toggle Card ──────────────────────────────────────────────────────────

const FeeToggleCard = ({ icon: Icon, title, description, badge, enabled, onToggle, enabledLabel, disabledLabel, enabledColor = "green", onText = "On", offText = "Off" }) => {
  const colorMap = {
    green: { ring: "border-brand-primary bg-card", icon: "", badge: "bg-transparent text-brand-primary border-brand-primary/30", track: "bg-brand-primary", label: "text-brand-primary" },
    amber: { ring: "border-brand-primary bg-card", icon: "", badge: "bg-transparent text-brand-primary border-brand-primary/30", track: "bg-brand-primary", label: "text-brand-primary" },
  };
  const colors = colorMap[enabledColor];
  return (
    <div onClick={onToggle}
      className={cn("relative flex items-center gap-4 rounded-2xl border-2 p-5 cursor-pointer transition-all duration-200 select-none",
        enabled ? colors.ring : "border-border bg-card hover:border-muted-foreground/40 hover:bg-accent")}>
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

export default function UpdateMember() {
  const { sym } = useCurrency();
  const { id }   = useParams();
  const { countryCode } = useLocalization();
  const { required, show, levels, accountTypes } = useRegistrationSettings();
  const navigate = useNavigate();
  const { label, isFeatureEnabled } = useFeatures();
  const memberLabel = label('member', 'Member');
  // Who brought them in (commissions). Only staff who manage commissions may change it.
  const commissionsOn = isFeatureEnabled('commissions');
  const { hasPermission } = usePermissions();
  const canSetReferral = commissionsOn && hasPermission('commissions.pay');
  const [referral, setReferral] = useState({ referredBy: null, referredByStaff: "" });

  const [loading,       setLoading]      = useState(true);
  const [submitting,    setSubmitting]   = useState(false);
  // Organisation-required details this client still lacks — activation is
  // blocked until this is empty (members.services.required_fields).
  const [missingDetails, setMissingDetails] = useState([]);
  const [member,        setMember]       = useState(null);
  const [toast,         setToast]        = useState(null);
  const [currentStep,   setCurrentStep]  = useState(1);
  const [visitedSteps,  setVisitedSteps] = useState(() => new Set([1]));
  const [isKycVerified, setIsKycVerified]= useState(false);
  const [channels,      setChannels]     = useState(() => seedChannels([]));

  // Fees
  const [registrationFeePaid, setRegistrationFeePaid] = useState(false);
  const [rolloverEligible,    setRolloverEligible]    = useState(false);
  const [smsOptOut,           setSmsOptOut]           = useState(false);
  const [registrationFee,     setRegistrationFee]     = useState(0);
  const [feeRequired,         setFeeRequired]         = useState(false);
  const [rolloverAllowed,     setRolloverAllowed]     = useState(false);
  // Fees is the last step; with no registration fee and no rollover there's
  // nothing in it, so it's left out rather than shown empty.
  const steps = feeRequired || rolloverAllowed ? STEPS : STEPS.filter(s => s.id !== 10);

  useEffect(() => {
    OrganizationSettingsService.getSettings()
      .then((settings) => {
        const fee = settings?.financial?.membership_registration_fee;
        if (fee != null) setRegistrationFee(Number(fee));
        setFeeRequired(Boolean(settings?.financial?.registration_fee_enabled) && Number(fee) > 0);
        setRolloverAllowed(Boolean(settings?.financial?.rollover_enabled));
      })
      .catch(() => {});
  }, []);

  const [personalFields, setPersonalFields] = useState({
    first_name: "", middle_name: "", last_name: "", phone: "", id_number: "",
  });

  const DOC_FILE_KEYS = [
    "profile_picture", "id_document_front", "id_document_back",
    "business_licence", "kra_pin", "financial_statement",
  ];
  const [files,        setFiles]        = useState(Object.fromEntries(DOC_FILE_KEYS.map(k => [k, null])));
  const [filePreviews, setFilePreviews] = useState(Object.fromEntries(DOC_FILE_KEYS.map(k => [k, null])));

  const [existingGuarantors,  setExistingGuarantors]  = useState([]);
  const [loadingGuarantors,   setLoadingGuarantors]   = useState(false);
  const [deletingGuarantorId, setDeletingGuarantorId] = useState(null);
  const [newGuarantors,       setNewGuarantors]       = useState([]);
  const [guarantorErrors,     setGuarantorErrors]     = useState([]);

  const [existingNextOfKin,  setExistingNextOfKin]  = useState([]);
  const [loadingNextOfKin,   setLoadingNextOfKin]   = useState(false);
  const [deletingNextOfKinId,setDeletingNextOfKinId]= useState(null);
  const [newNextOfKin,       setNewNextOfKin]       = useState([]);
  const [nextOfKinErrors,    setNextOfKinErrors]    = useState([]);

  // Collateral items on file (with id) and new ones; `_dirty` marks edited items to save.
  const [collateralItems,     setCollateralItems]     = useState([]);
  const [collateralLoaded,    setCollateralLoaded]    = useState(false);
  const [loadingCollaterals,  setLoadingCollaterals]  = useState(false);
  const [deletingPhotoId,     setDeletingPhotoId]     = useState(null);
  const [removingItem,        setRemovingItem]        = useState(null);
  const collateralTypes = useCollateralTypes();

  const { register, handleSubmit, setValue, formState: { errors }, trigger, control } = useForm();
  const addressLevels = levels.filter(l => show(l.key) || member?.[l.key]);
  const address = useAddressOptions({ country: countryCode, control, setValue, keys: addressLevels.map(l => l.key) });

  useEffect(() => { fetchMember(); }, [id]);

  const fetchMember = async () => {
    try {
      setLoading(true);
      const data = await MemberService.getMember(id);
      applyMemberToState(data);
    } catch (err) {
      showToast("error", apiErrorMessage(err, "Failed to load client details"));
    } finally {
      setLoading(false);
    }
  };

  const fetchGuarantors = async () => {
    try { setLoadingGuarantors(true); const data = await MemberService.listGuarantors(id); setExistingGuarantors(data || []); }
    catch {} finally { setLoadingGuarantors(false); }
  };

  const fetchNextOfKin = async () => {
    try { setLoadingNextOfKin(true); const data = await MemberService.listNextOfKin(id); setExistingNextOfKin(data || []); }
    catch {} finally { setLoadingNextOfKin(false); }
  };

  const fetchCollaterals = async () => {
    try {
      setLoadingCollaterals(true);
      const data = await MemberService.listCollateralItems(id);
      setCollateralItems((data || []).map(itemFromApi));
      setCollateralLoaded(true);
    }
    catch {} finally { setLoadingCollaterals(false); }
  };

  useEffect(() => {
    if (currentStep === 6 && existingGuarantors.length === 0 && !loadingGuarantors) fetchGuarantors();
    if (currentStep === 7 && existingNextOfKin.length === 0 && !loadingNextOfKin) fetchNextOfKin();
    if (currentStep === 8 && !collateralLoaded && !loadingCollaterals) fetchCollaterals();
  }, [currentStep]);

  const applyMemberToState = (data) => {
    setMember(data);
    setReferral({
      referredBy: data.referred_by_info || null,
      referredByStaff: data.referred_by_staff ? String(data.referred_by_staff) : "",
    });
    setIsKycVerified(data.is_kyc_verified != null ? Boolean(data.is_kyc_verified) : false);
    setRegistrationFeePaid(Boolean(data.registration_fee_paid));
    setRolloverEligible(Boolean(data.rollover_eligible));
    setSmsOptOut(Boolean(data.sms_promotions_opt_out));
    setPersonalFields({
      first_name:  data.first_name  || "",
      middle_name: data.middle_name || "",
      last_name:   data.last_name   || "",
      phone:       data.phone || data.member_phone || "",
      id_number:   data.id_number   || "",
    });
    setValue("email",        data.email        || "");
    setValue("date_of_birth", data.date_of_birth || "");
    setValue("gender",       data.gender       || "");
    CLEARABLE.forEach(key => setValue(key, data[key] || ""));
    setValue("loan_limit",   data.loan_limit   || 0);
    setValue("credit_score", data.credit_score ?? "");
    setValue("CRB_status",   data.CRB_status   || "");
    setMissingDetails(data.missing_details || []);
    setChannels(seedChannels(data.access_channels || []));
  };

  const showToast = (type, message) => { setToast({ type, message }); setTimeout(() => setToast(null), type === "error" ? 10000 : 5000); };
  const toggleChannel = (key) => setChannels(prev => prev.map(c => c.channel === key ? { ...c, is_enabled: !c.is_enabled } : c));

  const handleFileChange = (fieldName, file) => {
    if (!file) return;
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

  const handleDeleteExistingGuarantor = async (guarantorId) => {
    setDeletingGuarantorId(guarantorId);
    try { await MemberService.deleteGuarantor(id, guarantorId); setExistingGuarantors(prev => prev.filter(g => g.id !== guarantorId)); showToast("success", "Guarantor removed."); }
    catch (err) { showToast("error", apiErrorMessage(err, "Failed to remove guarantor.")); }
    finally { setDeletingGuarantorId(null); }
  };

  const handleSetPrimaryGuarantor = async (guarantorId) => {
    try { await MemberService.setPrimaryGuarantor(id, guarantorId); await fetchGuarantors(); showToast("success", "Primary guarantor updated."); }
    catch (err) { showToast("error", apiErrorMessage(err, "Failed to update primary guarantor.")); }
  };

  const addNewGuarantor = () => setNewGuarantors(prev => [...prev, emptyNewGuarantor()]);
  const removeNewGuarantor = (i) => setNewGuarantors(prev => prev.filter((_, idx) => idx !== i));
  const updateNewGuarantorField = (i, key, value) => setNewGuarantors(prev => prev.map((g, idx) => idx === i ? { ...g, [key]: value } : g));
  const handleNewGuarantorFile = (i, fileKey, e) => {
    const file = e.target.files[0]; if (!file) return;
    setNewGuarantors(prev => prev.map((g, idx) => idx === i ? { ...g, files: { ...g.files, [fileKey]: file } } : g));
  };
  const removeNewGuarantorFile = (i, fileKey) => setNewGuarantors(prev => prev.map((g, idx) => idx === i ? { ...g, files: { ...g.files, [fileKey]: null } } : g));

  const handleDeleteExistingNextOfKin = async (kinId) => {
    setDeletingNextOfKinId(kinId);
    try { await MemberService.deleteNextOfKin(id, kinId); setExistingNextOfKin(prev => prev.filter(k => k.id !== kinId)); showToast("success", "Next of kin removed."); }
    catch (err) { showToast("error", apiErrorMessage(err, "Failed to remove next of kin.")); }
    finally { setDeletingNextOfKinId(null); }
  };

  const handleSetPrimaryNextOfKin = async (kinId) => {
    try { await MemberService.setPrimaryNextOfKin(id, kinId); await fetchNextOfKin(); showToast("success", "Primary next of kin updated."); }
    catch (err) { showToast("error", apiErrorMessage(err, "Failed to update primary next of kin.")); }
  };

  // Edits to a next of kin already on file — saved right away. True if saved.
  const handleUpdateNextOfKin = async (kinId, key, value) => {
    const form = new FormData();
    form.append(key, value);
    try {
      const saved = await MemberService.updateNextOfKin(id, kinId, form);
      setExistingNextOfKin(prev => prev.map(k => k.id === kinId ? saved : k));
      showToast("success", "Next of kin updated.");
      return true;
    } catch (err) {
      showToast("error", apiErrorMessage(err, "Couldn't update the next of kin."));
      return false;
    }
  };

  const addNewNextOfKin = () => setNewNextOfKin(prev => [...prev, emptyNewNextOfKin()]);
  const removeNewNextOfKin = (i) => setNewNextOfKin(prev => prev.filter((_, idx) => idx !== i));
  const updateNewNextOfKinField = (i, key, value) => setNewNextOfKin(prev => prev.map((k, idx) => idx === i ? { ...k, [key]: value } : k));

  const addCollateralItem = () => setCollateralItems(prev => [...prev, emptyCollateralItem(collateralTypes.types[0]?.key || "other")]);
  const updateCollateralItem = (i, item) => setCollateralItems(prev => prev.map((g, idx) => idx === i ? { ...item, _dirty: true } : g));
  const removeCollateralItem = async (i) => {
    const item = collateralItems[i];
    if (!item.id) { setCollateralItems(prev => prev.filter((_, idx) => idx !== i)); return; }
    if (!window.confirm(`Remove "${item.name}" and its photos from this client?`)) return;
    setRemovingItem(item.id);
    try {
      await MemberService.deleteCollateralItem(item.id);
      setCollateralItems(prev => prev.filter(g => g.id !== item.id));
      showToast("success", "Collateral removed.");
    } catch (err) { showToast("error", apiErrorMessage(err, "Failed to remove the collateral.")); }
    finally { setRemovingItem(null); }
  };

  const handleDeleteExistingPhoto = async (photoId) => {
    setDeletingPhotoId(photoId);
    try {
      await MemberService.deleteCollateralPhoto(photoId);
      setCollateralItems(prev => prev.map(g => ({ ...g, existingPhotos: (g.existingPhotos || []).filter(p => p.id !== photoId) })));
      showToast("success", "Photo deleted.");
    } catch (err) { showToast("error", apiErrorMessage(err, "Failed to delete photo.")); }
    finally { setDeletingPhotoId(null); }
  };

  const validateStep = async (step) => {
    if (step === 1) {
      if (!personalFields.first_name.trim() || !personalFields.last_name.trim()) {
        showToast("error", "First name and last name are required."); return false;
      }
      return true;
    }
    if (step === 2) return await trigger(["email"]);
    if (step === 6) {
      const errs = newGuarantors.map(g => { const e = {}; if (!g.full_name.trim()) e.full_name = "Full name is required"; return e; });
      const hasErr = errs.some(e => Object.keys(e).length > 0);
      if (hasErr) { setGuarantorErrors(errs); return false; }
      setGuarantorErrors([]);
      return true;
    }
    if (step === 7) {
      const errs = newNextOfKin.map(k => {
        const e = {};
        if (!k.first_name.trim()) e.first_name = "First name is required";
        if (!k.last_name.trim()) e.last_name = "Last name is required";
        if (required("kin_alt_phone") && !k.alt_phone.trim()) e.alt_phone = "Second phone is required";
        if (required("kin_photo") && !k.photo && !k.photo_from_member) e.photo = "Add their photo";
        if (!k.phone_number.trim()) e.phone_number = "Phone number is required";
        return e;
      });
      const hasErr = errs.some(e => Object.keys(e).length > 0);
      if (hasErr) { setNextOfKinErrors(errs); return false; }
      setNextOfKinErrors([]);
      return true;
    }
    return true;
  };

  const goToStep = (step) => {
    setCurrentStep(step);
    setVisitedSteps(prev => (prev.has(step) ? prev : new Set(prev).add(step)));
  };

  // Validate the section being left, so a half-filled new guarantor/next of
  // kin can't be skipped past (and silently dropped at save) via the tabs.
  const handleSelectStep = async (step) => {
    if (step === currentStep) return;
    if (await validateStep(currentStep)) goToStep(step);
  };

  const handleNext = async (e) => {
    e.preventDefault();
    if (await validateStep(currentStep)) goToStep(Math.min(currentStep + 1, steps.length));
  };
  const handlePrevious = () => { setGuarantorErrors([]); setNextOfKinErrors([]); goToStep(Math.max(currentStep - 1, 1)); };

  // Save is available from any section — validate the open one first.
  const handleSave = async (e) => {
    e.preventDefault();
    if (await validateStep(currentStep)) handleSubmit(onSubmit)();
  };

  const onSubmit = async (data) => {
    setSubmitting(true);
    try {
      const formData = new FormData();
      const scalars = ["email", "loan_limit", "credit_score", "CRB_status"];
      scalars.forEach(key => { if (data[key] !== "" && data[key] !== null && data[key] !== undefined) formData.append(key, data[key]); });
      // Sent even when blank, so clearing a box actually clears it.
      CLEARABLE.forEach(key => formData.append(key, (data[key] ?? "").trim()));
      // Date and choice fields only when set — a blank isn't a valid date or gender.
      ["date_of_birth", "gender"].forEach(key => { if (data[key]) formData.append(key, data[key]); });
      ["first_name", "middle_name", "last_name", "phone", "id_number"].forEach(key => {
        const val = personalFields[key];
        if (val !== "" && val !== null && val !== undefined) formData.append(key, val);
      });
      formData.append("is_kyc_verified",       isKycVerified        ? "1" : "0");
      formData.append("rollover_eligible",     rolloverEligible     ? "1" : "0");
      formData.append("sms_promotions_opt_out", smsOptOut         ? "1" : "0");
      formData.append("access_channels", JSON.stringify(channels.map(c => ({ channel: c.channel, is_enabled: c.is_enabled }))));
      if (canSetReferral) {
        formData.append("referred_by", referral.referredBy?.id ?? "");
        formData.append("referred_by_staff", referral.referredByStaff || "");
      }
      DOC_FILE_KEYS.forEach(key => { if (files[key]) formData.append(key, files[key]); });

      const response = await MemberService.updateMember(id, formData);
      const updated  = response?.data ?? response;

      for (const g of newGuarantors.filter(g => g.full_name.trim())) {
        const gForm = new FormData();
        gForm.append("full_name",    g.full_name);
        gForm.append("phone_number", g.phone_number || "");
        gForm.append("relationship", g.relationship || "");
        gForm.append("id_number",    g.id_number    || "");
        gForm.append("address",      g.address      || "");
        if (g.files.id_document)        gForm.append("id_document",        g.files.id_document);
        if (g.files.secondary_document) gForm.append("secondary_document", g.files.secondary_document);
        if (g.files.other_document)     gForm.append("other_document",     g.files.other_document);
        await MemberService.addGuarantor(id, gForm);
      }

      for (const k of newNextOfKin.filter(k => k.first_name.trim())) {
        const kForm = new FormData();
        kForm.append("full_name", [k.first_name, k.middle_name, k.last_name].map(n => n.trim()).filter(Boolean).join(" "));
        ["phone_number", "alt_phone", "relationship", "address"].forEach(key => kForm.append(key, k[key].trim()));
        if (k.photo) kForm.append("photo", k.photo);
        else if (k.photo_from_member) kForm.append("photo_from_member", k.photo_from_member);
        await MemberService.addNextOfKin(id, kForm);
      }

      for (const [ci, item] of collateralItems.entries()) {
        if (!(item.id ? item._dirty : itemHasContent(item))) continue;
        try {
          // Keep the id as soon as the item exists, so a retry after a failed photo upload doesn't add it twice.
          const keep = (saved) => setCollateralItems(prev => prev.map((g, idx) => idx === ci ? { ...g, id: saved.id, _dirty: g.photos.length > 0 } : g));
          await saveCollateralItem(id, { ...item, name: item.name.trim() || typeLabel(collateralTypes.data, item.type) }, keep);
          setCollateralItems(prev => prev.map((g, idx) => idx === ci ? { ...g, photos: [], previews: [], _dirty: false } : g));
        } catch (colErr) {
          throw new Error(`Collateral "${item.name || typeLabel(collateralTypes.data, item.type)}": ${apiErrorText(colErr)}`);
        }
      }

      if (updated?.membership_number) { applyMemberToState(updated); } else { await fetchMember(); }
      setNewGuarantors([]); setNewNextOfKin([]); setCollateralLoaded(false); setCollateralItems([]);
      if (response?.pending_approval) {
        // Limit / credit score changes go to Approvals when the organisation
        // requires it — say so, or it looks like the new value didn't save.
        showToast("success", `${memberLabel} updated. The loan limit / credit score change was sent for approval — it shows here once another approver accepts it in Finance → Approvals.`);
        setTimeout(() => navigate("/members"), 6000);
      } else {
        showToast("success", `${memberLabel} updated successfully!`);
        setTimeout(() => navigate("/members"), 2000);
      }
    } catch (err) {
      const errData = err.response?.data;
      const msg = errData?.readable || errData?.errors?.email?.[0] || errData?.detail || errData?.message
        || apiErrorMessage(err, "Failed to update client");
      showToast("error", msg);
    } finally {
      setSubmitting(false);
    }
  };

  if (loading) {
    return <div className="flex items-center justify-center min-h-screen"><Loader2 className="h-8 w-8 animate-spin text-brand-primary" /></div>;
  }

  const stepProgress = (Math.min(visitedSteps.size, steps.length) / steps.length) * 100;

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
            <p className="text-xs font-semibold capitalize text-muted-foreground">Updating {memberLabel.toLowerCase()}</p>
            <h1 className="text-2xl font-bold text-foreground tracking-tight mt-0.5">
              {member.full_name
                || [member.first_name, member.middle_name, member.last_name].filter(Boolean).join(" ")
                || member.phone_number || member.phone
                || `${memberLabel} ${member.membership_number || ""}`.trim()}
            </h1>
            {member.membership_number && (
              <p className="text-sm text-muted-foreground mt-0.5">{memberLabel} no. {member.membership_number}</p>
            )}
          </div>
          <div className="text-right">
            <span className="text-3xl font-bold text-brand-primary">{Math.round(stepProgress)}%</span>
            <p className="text-xs text-muted-foreground">reviewed</p>
          </div>
        </div>

        <Card className="border border-border shadow-sm">
          <CardContent className="pt-5 pb-4 px-5">
            <StepBar steps={steps} currentStep={currentStep} visited={visitedSteps} onSelect={handleSelectStep} disabled={submitting} />
            <div className="mt-4 h-1 w-full bg-muted rounded-full overflow-hidden">
              <div className="h-full bg-gradient-to-r from-brand-primary to-brand-secondary rounded-full transition-all duration-500" style={{ width: `${stepProgress}%` }} />
            </div>
          </CardContent>
        </Card>

        <form onSubmit={handleSubmit(onSubmit)} className="space-y-4">

         {/* ══ STEP 1 – Personal ══ */}
          {currentStep === 1 && (
            <Card className="shadow-sm border-border">
              <SectionHeader icon={User} title="Personal Information" description="Edit client's name and phone number." />
              <CardContent className="space-y-4">
                <div className="grid gap-4 sm:grid-cols-2">
                  <div className="space-y-1.5">
                    <Label className="text-sm font-medium text-muted-foreground">First Name</Label>
                    <Input value={personalFields.first_name} onChange={e => setPersonalFields(p => ({ ...p, first_name: e.target.value }))} className="h-10" />
                  </div>
                  <div className="space-y-1.5">
                    <Label className="text-sm font-medium text-muted-foreground">Last Name</Label>
                    <Input value={personalFields.last_name} onChange={e => setPersonalFields(p => ({ ...p, last_name: e.target.value }))} className="h-10" />
                  </div>
                </div>
                <div className="grid gap-4 sm:grid-cols-2">
                  <div className="space-y-1.5">
                    <Label className="text-sm font-medium text-muted-foreground">Middle Name</Label>
                    <Input value={personalFields.middle_name} onChange={e => setPersonalFields(p => ({ ...p, middle_name: e.target.value }))} className="h-10" />
                  </div>
                  <div className="space-y-1.5">
                    <Label className="text-sm font-medium text-muted-foreground">Phone Number</Label>
                    <Input value={personalFields.phone} disabled className="h-10 bg-muted text-muted-foreground cursor-not-allowed" />
                    <p className="text-xs text-muted-foreground">To change it, open the <Link to={`/members/${id}/detail`} className="text-brand-primary underline">client's profile</Link> and use “Change Phone/Email”.</p>
                  </div>
                </div>
                <div className="grid gap-4 sm:grid-cols-2">
                  <div className="space-y-1.5">
                    <Label className="text-sm font-medium text-muted-foreground">ID / Passport Number</Label>
                    <Input value={personalFields.id_number} onChange={e => setPersonalFields(p => ({ ...p, id_number: e.target.value }))} className="h-10" />
                  </div>
                  <div className="space-y-1.5">
                    <Label className="text-sm font-medium text-muted-foreground">Membership No</Label>
                    <Input value={member.membership_number || ""} disabled className="h-10 bg-muted text-muted-foreground cursor-not-allowed" />
                  </div>
                </div>
                {/* Three to a row; a shorter last row stretches to fill it. */}
                <div className="flex flex-col gap-4 sm:flex-row sm:flex-wrap sm:[&>*]:grow sm:[&>*]:basis-[calc(33.333%-1rem)]">
                  <div className="space-y-1.5">
                    <Label className="text-sm font-medium text-muted-foreground">Date of Birth</Label>
                    <Controller name="date_of_birth" control={control} defaultValue=""
                      render={({ field }) => (
                        <DatePicker birthDate clearable={false} max={new Date().toISOString().slice(0, 10)} className="h-10 shadow-sm"
                          value={field.value} onChange={field.onChange} />
                      )} />
                  </div>
                  <div className="space-y-1.5">
                    <Label className="text-sm font-medium text-muted-foreground">Gender</Label>
                    <select className="flex h-10 w-full rounded-md border border-input bg-background px-3 text-sm" {...register("gender")}>
                      <option value="">Select…</option>
                      <option value="male">Male</option>
                      <option value="female">Female</option>
                      <option value="other">Other</option>
                    </select>
                  </div>
                  {((accountTypes.length > 0 && show("account_type")) || member.account_type) && (
                    <div className="space-y-1.5">
                      <Label className="text-sm font-medium text-muted-foreground">Account Type</Label>
                      <select className="flex h-10 w-full rounded-md border border-input bg-background px-3 text-sm" {...register("account_type")}>
                        <option value="">Select…</option>
                        {[...new Set([...accountTypes, member.account_type])].filter(Boolean).map(t => <option key={t} value={t}>{t}</option>)}
                      </select>
                    </div>
                  )}
                  {[["business_name", "Business Name", 200], ["alt_phone", "Second Phone Number", 20], ["kra_pin_number", TAX_ID_LABEL, 20]]
                    .filter(([key]) => show(key) || member[key]).map(([key, l, max]) => (
                      <div key={key} className="space-y-1.5">
                        <Label className="text-sm font-medium text-muted-foreground">{l}</Label>
                        <Input className="h-10" maxLength={max} {...register(key)} />
                      </div>
                    ))}
                </div>
              </CardContent>
            </Card>
          )}
                    {/* ══ STEP 2 – Contact & Location ══ */}
          {currentStep === 2 && (
            <div className="space-y-4">
              <Card className="shadow-sm border-border">
                <SectionHeader icon={Mail} title="Contact Details" />
                <CardContent className="space-y-4">
                  <Field label="Email Address">
                    <Input type="email" disabled {...register("email")} className="h-10 bg-muted text-muted-foreground cursor-not-allowed" />
                    <p className="text-xs text-muted-foreground mt-1">To change it, open the <Link to={`/members/${id}/detail`} className="text-brand-primary underline">client's profile</Link> and use “Change Phone/Email”.</p>
                  </Field>
                </CardContent>
              </Card>
              <Card className="shadow-sm border-border">
                <SectionHeader icon={Home} title="Location" />
                <CardContent className="space-y-4">
                  {missingDetails.length > 0 && (
                    <div className="flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2.5 text-xs text-amber-900 dark:border-amber-900/50 dark:bg-amber-950/30 dark:text-amber-200">
                      <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                      <span>Needed before this client can be activated: {missingDetails.join("; ")}.</span>
                    </div>
                  )}
                  {levels.length > 0 && (
                    <div className="grid gap-4 sm:grid-cols-2">
                      {addressLevels.map(l => (
                        <Field key={l.key} label={l.label}><AddressLevelInput level={l} address={address} className="h-10" field={register(l.key)} /></Field>
                      ))}
                      <Field label="Landmark"><Input className="h-10" {...register("landmark")} /></Field>
                    </div>
                  )}
                  <Field label="Home Address" hint="Plot, street, village or estate">
                    <Input className="h-10" {...register("address")} />
                  </Field>
                  {(levels.length === 0 || member.city || member.town) && (
                  <div className={cn("grid gap-4", levels.length === 0 ? "sm:grid-cols-3" : member.city && member.town && "sm:grid-cols-2")}>
                    {(levels.length === 0 || member.city) && <Field label="City"><Input className="h-10" {...register("city")} /></Field>}
                    {(levels.length === 0 || member.town) && <Field label="Town"><Input className="h-10" {...register("town")} /></Field>}
                    {levels.length === 0 && <Field label="Landmark"><Input className="h-10" {...register("landmark")} /></Field>}
                  </div>
                  )}
                </CardContent>
              </Card>
              {commissionsOn && (
                <Card className="shadow-sm border-border">
                  <SectionHeader icon={Users} title="Who Brought Them In" description="Used for commissions. A commission already earned isn't moved by changing this." />
                  <CardContent>
                    {canSetReferral ? (
                      <ReferralFields value={referral} onChange={setReferral} memberLabel={memberLabel} excludeId={Number(id)} />
                    ) : (
                      <div className="grid gap-4 text-sm sm:grid-cols-2">
                        <p><span className="text-muted-foreground">Referred by: </span>{member?.referred_by_info?.name || "Nobody"}</p>
                        <p><span className="text-muted-foreground">Brought in by: </span>{member?.referred_by_staff_info?.name || "Nobody"}</p>
                        <p className="text-xs text-muted-foreground sm:col-span-2">Only staff who manage commissions can change these.</p>
                      </div>
                    )}
                  </CardContent>
                </Card>
              )}
            </div>
          )}

          {/* ══ STEP 3 – Financial ══ */}
          {currentStep === 3 && (
            <Card className="shadow-sm border-border">
              <SectionHeader icon={CreditCard} title="Financial Profile" />
              <CardContent className="space-y-4">
                <div className="grid gap-4 sm:grid-cols-2">
                  <Field label={`Loan Limit (${sym})`}>
                    <div className="relative">
                      <span className="absolute left-3 top-1/2 -translate-y-1/2 text-xs font-semibold text-muted-foreground">{sym}</span>
                      <AmountInput placeholder="50,000" className="h-10 pl-10" {...register("loan_limit")} />
                    </div>
                  </Field>
                  <Field label="Credit Score" hint="0 – 100">
                    <Input type="number" min={0} max={100} placeholder="0–100" className="h-10" {...register("credit_score")} />
                  </Field>
                </div>
                <Field label="CRB Status">
                  <Select onValueChange={v => setValue("CRB_status", v)} defaultValue={member.CRB_status || ""}>
                    <SelectTrigger className="h-10"><SelectValue placeholder="Select status…" /></SelectTrigger>
                    <SelectContent>
                      <SelectItem value="Positive"> Positive</SelectItem>
                      <SelectItem value="Negative"> Negative</SelectItem>
                    </SelectContent>
                  </Select>
                </Field>
              </CardContent>
            </Card>
          )}

          {/* ══ STEP 4 – Channels ══ */}
          {currentStep === 4 && (
            <Card className="shadow-sm border-border">
              <SectionHeader icon={Signal} title="Access Channels" description="Enable or disable the platforms this client can access." />
              <CardContent className="space-y-3">
                {channels.map((ch) => {
                  const meta = CHANNEL_META[ch.channel]; const Icon = meta.icon; const enabled = ch.is_enabled;
                  return (
                    <div key={ch.channel} onClick={() => toggleChannel(ch.channel)}
                      className={cn("flex items-center justify-between rounded-xl border px-4 py-3.5 transition-all duration-150 cursor-pointer select-none",
                        enabled ? "border-brand-primary bg-brand-primary/5" : "border-border hover:border-muted-foreground/40 hover:bg-accent")}>
                      <div className="flex items-center gap-3">
                        <Icon className={cn("h-5 w-5 shrink-0 transition-colors", enabled ? "text-brand-primary dark:text-brand-secondary" : "text-muted-foreground")} />
                        <div>
                          <div className="flex items-center gap-2">
                            <p className="text-sm font-semibold text-foreground">{meta.label}</p>
                            {enabled && <Badge className="h-4 px-1.5 text-[10px] bg-brand-secondary text-brand-primary font-semibold border-0">Active</Badge>}
                          </div>
                          <p className="text-xs text-muted-foreground">{meta.desc}</p>
                          {enabled && ch.enabled_at && <p className="text-[10px] text-brand-primary/60 mt-0.5">Enabled {new Date(ch.enabled_at).toLocaleDateString()}</p>}
                        </div>
                      </div>
                      <button type="button" onClick={e => { e.stopPropagation(); toggleChannel(ch.channel); }}
                        className={cn("relative h-5 w-9 rounded-full transition-colors focus:outline-none shrink-0", enabled ? "bg-brand-secondary" : "bg-muted")}>
                        <span className={cn("absolute top-0.5 left-0.5 h-4 w-4 rounded-full bg-white shadow-sm transition-transform duration-200", enabled && "translate-x-4")} />
                      </button>
                    </div>
                  );
                })}
                <div className="mt-1 rounded-lg border border-border bg-muted p-3 flex items-center gap-3">
                  {channels.some(c => c.is_enabled) ? (
                    <><Wifi className="h-4 w-4 text-brand-primary shrink-0" />
                      <p className="text-xs text-muted-foreground"><span className="font-semibold text-brand-primary">{channels.filter(c => c.is_enabled).length} channel(s) enabled: </span>{channels.filter(c => c.is_enabled).map(c => CHANNEL_META[c.channel].label).join(", ")}</p></>
                  ) : (
                    <><WifiOff className="h-4 w-4 text-muted-foreground shrink-0" /><p className="text-xs text-muted-foreground italic">No channels enabled.</p></>
                  )}
                </div>
                <div className="flex items-center justify-between gap-3 rounded-xl border border-border px-4 py-3.5">
                  <div>
                    <p className="text-sm font-semibold text-foreground">Opted out of promotional SMS</p>
                    <p className="text-xs text-muted-foreground">Turn on if the client asked not to get offers. Loan reminders and notices still go out.</p>
                  </div>
                  <Switch checked={smsOptOut} onCheckedChange={setSmsOptOut} aria-label="Opted out of promotional SMS" />
                </div>
              </CardContent>
            </Card>
          )}

          {/* ══ STEP 5 – Documents ══ */}
          {currentStep === 5 && (
            <div className="space-y-4">
              <Card className="shadow-sm border-border">
                <SectionHeader icon={Upload} title="Personal Documents" description="Upload replacements — existing files remain until overwritten." />
                <CardContent>
                  <div className="grid gap-6 md:grid-cols-3">
                    <FileUploadCard name="profile_picture" label="Profile Photo" icon={ImageIcon} type="image"
                      currentUrl={member.profile_picture} newFile={files.profile_picture} newPreview={filePreviews.profile_picture}
                      onFileChange={handleFileChange} onRemove={() => removeFile("profile_picture")} accept=".jpg,.jpeg,.png" />
                    <FileUploadCard name="id_document_front" label="ID Front" icon={FileText}
                      currentUrl={member.id_document_front} newFile={files.id_document_front} newPreview={filePreviews.id_document_front}
                      onFileChange={handleFileChange} onRemove={() => removeFile("id_document_front")} accept=".pdf,.jpg,.jpeg,.png" />
                    <FileUploadCard name="id_document_back" label="ID Back" icon={FileText}
                      currentUrl={member.id_document_back} newFile={files.id_document_back} newPreview={filePreviews.id_document_back}
                      onFileChange={handleFileChange} onRemove={() => removeFile("id_document_back")} accept=".pdf,.jpg,.jpeg,.png" />
                  </div>
                </CardContent>
              </Card>
              <Card className="shadow-sm border-border">
                <SectionHeader icon={Building2} title="Business Documents" description="Upload or replace business-related documents." />
                <CardContent>
                  <div className="grid gap-6 md:grid-cols-3">
                    <FileUploadCard name="kra_pin" label={`${TAX_ID_LABEL} Certificate`} icon={ShieldCheck}
                      currentUrl={member.kra_pin} newFile={files.kra_pin} newPreview={filePreviews.kra_pin}
                      onFileChange={handleFileChange} onRemove={() => removeFile("kra_pin")} accept=".pdf,.jpg,.jpeg,.png" />
                    <FileUploadCard name="business_licence" label="Business Registration" icon={FileText}
                      currentUrl={member.business_licence} newFile={files.business_licence} newPreview={filePreviews.business_licence}
                      onFileChange={handleFileChange} onRemove={() => removeFile("business_licence")} accept=".pdf,.jpg,.jpeg,.png" />
                    <FileUploadCard name="financial_statement" label="Financial Document" icon={FileText}
                      currentUrl={member.financial_statement} newFile={files.financial_statement} newPreview={filePreviews.financial_statement}
                      onFileChange={handleFileChange} onRemove={() => removeFile("financial_statement")} accept=".pdf" />
                  </div>
                </CardContent>
              </Card>
            </div>
          )}

          {/* ══ STEP 6 – Guarantors ══ */}
          {currentStep === 6 && (
            <div className="space-y-4">
              {loadingGuarantors ? (
                <Card className="shadow-sm border-border">
                  <CardContent className="flex items-center justify-center py-10">
                    <Loader2 className="h-6 w-6 animate-spin text-brand-primary" />
                    <span className="ml-2 text-sm text-muted-foreground">Loading guarantors…</span>
                  </CardContent>
                </Card>
              ) : existingGuarantors.length > 0 ? (
                <Card className="shadow-sm border-border">
                  <SectionHeader icon={Users} title="Existing Guarantors" description="Guarantors already on file. Set primary or remove." />
                  <CardContent className="space-y-3">
                    {existingGuarantors.map((g) => (
                      <div key={g.id} className={cn("rounded-xl border p-4 relative", g.is_primary ? "border-brand-primary/30 bg-brand-primary/3" : "border-border")}>
                        {g.is_primary && (
                          <div className="absolute top-3 right-10 flex items-center gap-1 rounded-full bg-brand-primary px-2 py-0.5">
                            <Star className="h-2.5 w-2.5 text-brand-secondary" /><span className="text-[10px] font-semibold text-white">Primary</span>
                          </div>
                        )}
                        <button type="button" onClick={() => handleDeleteExistingGuarantor(g.id)} disabled={deletingGuarantorId === g.id}
                          className="absolute top-3 right-3 text-muted-foreground hover:text-red-500 transition-colors disabled:opacity-40">
                          {deletingGuarantorId === g.id ? <Loader2 className="h-4 w-4 animate-spin" /> : <X className="h-4 w-4" />}
                        </button>
                        <div className="grid grid-cols-2 gap-x-4 gap-y-1 text-sm">
                          <div><span className="text-muted-foreground text-xs">Name</span><p className="font-medium text-foreground">{g.full_name}</p></div>
                          <div><span className="text-muted-foreground text-xs">Phone</span><p className="font-medium text-foreground">{g.phone_number || "—"}</p></div>
                          <div><span className="text-muted-foreground text-xs">Relationship</span><p className="font-medium text-foreground">{g.relationship || "—"}</p></div>
                          <div><span className="text-muted-foreground text-xs">ID No.</span><p className="font-medium text-foreground">{g.id_number || "—"}</p></div>
                        </div>
                        {(g.id_document_url || g.secondary_document_url || g.other_document_url) && (
                          <div className="flex flex-wrap items-center gap-3 mt-3 pt-3 border-t border-border">
                            {[
                              { label: "ID Document", url: g.id_document_url },
                              { label: "Secondary Document", url: g.secondary_document_url },
                              { label: "Other Document", url: g.other_document_url },
                            ].filter(d => d.url).map(d => (
                              <div key={d.label} className="flex items-center gap-1.5 text-xs">
                                <FileText className="h-3 w-3 text-brand-primary/60" />
                                <button type="button" onClick={() => viewDocument(d.url)} className="text-brand-primary hover:underline">{d.label}</button>
                                <button type="button" onClick={() => downloadDocument(d.url, `${g.full_name}_${d.label.replace(/\s+/g, "_")}`)}
                                  className="text-muted-foreground hover:text-brand-primary" title="Download">
                                  <Download className="h-3 w-3" />
                                </button>
                                <button type="button" onClick={() => printDocument(d.url, `${g.full_name} — ${d.label}`)}
                                  className="text-muted-foreground hover:text-brand-primary" title="Print">
                                  <Printer className="h-3 w-3" />
                                </button>
                              </div>
                            ))}
                          </div>
                        )}
                        {!g.is_primary && (
                          <Button type="button" variant="outline" size="sm" onClick={() => handleSetPrimaryGuarantor(g.id)}
                            className="mt-3 h-7 text-xs border-brand-primary/30 text-brand-primary hover:bg-brand-primary/5">
                            <Star className="h-3 w-3 mr-1.5" /> Set as Primary
                          </Button>
                        )}
                      </div>
                    ))}
                  </CardContent>
                </Card>
              ) : null}
              <Card className="shadow-sm border-border">
                <SectionHeader icon={Plus} title="Add New Guarantors" description="Add guarantors with their details and supporting documents." />
                <CardContent className="space-y-4">
                  {newGuarantors.map((g, gi) => (
                    <div key={gi} className="rounded-xl border border-border p-4 space-y-4 relative">
                      <button type="button" onClick={() => removeNewGuarantor(gi)} className="absolute top-3 right-3 text-muted-foreground hover:text-red-500 transition-colors"><X className="h-4 w-4" /></button>
                      <p className="text-xs font-semibold text-muted-foreground capitalize tracking-wide">New Guarantor #{gi + 1}</p>
                      <NextOfKinFromClient excludeId={Number(id)} onFill={(c) =>
                      ["full_name", "phone_number", "id_number", "address"].forEach(k => updateNewGuarantorField(gi, k, c[k] || ""))} />
                      <div className="grid gap-3 sm:grid-cols-2">
                        <div className="space-y-1.5">
                          <Label className="text-sm font-medium text-muted-foreground">Full Name <span className="text-red-500">*</span></Label>
                          <Input className={cn("h-9", guarantorErrors[gi]?.full_name && "border-red-400")} value={g.full_name}
                            onChange={e => updateNewGuarantorField(gi, "full_name", e.target.value)} />
                          {guarantorErrors[gi]?.full_name && <p className="flex items-center gap-1 text-xs text-red-500"><AlertCircle className="h-3 w-3 shrink-0" />{guarantorErrors[gi].full_name}</p>}
                        </div>
                        <div className="space-y-1.5">
                          <Label className="text-sm font-medium text-muted-foreground">Phone Number</Label>
                          <Input type="tel" placeholder="Phone number" className="h-9" value={g.phone_number}
                            onChange={e => updateNewGuarantorField(gi, "phone_number", e.target.value)} />
                        </div>
                        <div className="space-y-1.5">
                          <Label className="text-sm font-medium text-muted-foreground">Relationship</Label>
                          <select className="h-9 w-full rounded-md border border-input bg-white px-3 text-sm focus:outline-none focus:ring-2 focus:ring-brand-primary/30 text-muted-foreground"
                            value={g.relationship} onChange={e => updateNewGuarantorField(gi, "relationship", e.target.value)}>
                            <option value="">Select…</option>
                            {GUARANTOR_RELATIONSHIPS.map(r => <option key={r} value={r}>{r}</option>)}
                          </select>
                        </div>
                        <div className="space-y-1.5">
                          <Label className="text-sm font-medium text-muted-foreground">ID / Passport No.</Label>
                          <Input className="h-9" value={g.id_number}
                            onChange={e => updateNewGuarantorField(gi, "id_number", e.target.value)} />
                        </div>
                      </div>
                      <div className="space-y-1.5">
                        <Label className="text-sm font-medium text-muted-foreground">Address</Label>
                        <Input className="h-9" value={g.address}
                          onChange={e => updateNewGuarantorField(gi, "address", e.target.value)} />
                      </div>
                      <div>
                        <p className="text-xs font-semibold text-muted-foreground capitalize tracking-wide mb-2.5">Documents</p>
                        <div className="grid gap-3 md:grid-cols-3">
                          {GUARANTOR_DOC_SLOTS.map(slot => (
                            <div key={slot.key} className="space-y-1.5">
                              <Label className="text-xs font-medium text-muted-foreground">{slot.label}</Label>
                              {g.files[slot.key]
                                ? <UploadedFileChip name={g.files[slot.key].name} onRemove={() => removeNewGuarantorFile(gi, slot.key)} />
                                : (
                                  <label className="flex flex-col items-center justify-center h-24 border-2 border-dashed border-border rounded-xl cursor-pointer hover:border-brand-primary/40 hover:bg-brand-primary/3 transition-colors group">
                                    <slot.icon className="h-5 w-5 text-muted-foreground group-hover:text-brand-primary/30 mb-1 transition-colors" />
                                    <span className="text-[11px] text-muted-foreground group-hover:text-muted-foreground">Upload</span>
                                    <input type="file" className="hidden" accept={slot.accept} onChange={e => handleNewGuarantorFile(gi, slot.key, e)} />
                                  </label>
                                )}
                            </div>
                          ))}
                        </div>
                      </div>
                    </div>
                  ))}
                  <Button type="button" variant="outline" onClick={addNewGuarantor}
                    className="w-full h-10 border-dashed border-border text-muted-foreground hover:border-brand-primary/40 hover:text-brand-primary hover:bg-brand-primary/5">
                    <Plus className="h-4 w-4 mr-2" /> Add Guarantor
                  </Button>
                </CardContent>
              </Card>
            </div>
          )}

          {/* ══ STEP 7 – Next of Kin ══ */}
          {currentStep === 7 && (
            <div className="space-y-4">
              {loadingNextOfKin ? (
                <Card className="shadow-sm border-border">
                  <CardContent className="flex items-center justify-center py-10">
                    <Loader2 className="h-6 w-6 animate-spin text-brand-primary" />
                    <span className="ml-2 text-sm text-muted-foreground">Loading next of kin…</span>
                  </CardContent>
                </Card>
              ) : existingNextOfKin.length > 0 ? (
                <Card className="shadow-sm border-border">
                  <SectionHeader icon={Heart} title="Existing Next of Kin" description="Changes here save as you go." />
                  <CardContent className="space-y-3">
                    {existingNextOfKin.map((k) => (
                      <div key={k.id} className={cn("rounded-xl border p-4 space-y-4", k.is_primary ? "border-brand-primary/30" : "border-border")}>
                        <div className="flex items-center gap-3">
                          <p className="min-w-0 flex-1 truncate text-sm font-semibold text-foreground">{k.full_name}</p>
                          {k.is_primary ? (
                            <span className="flex items-center gap-1 rounded-full bg-brand-primary px-2 py-0.5 text-[10px] font-semibold text-white">
                              <Star className="h-2.5 w-2.5 text-brand-secondary" /> Primary
                            </span>
                          ) : (
                            <Button type="button" variant="outline" size="sm" onClick={() => handleSetPrimaryNextOfKin(k.id)}
                              className="h-7 text-xs border-brand-primary/30 text-brand-primary hover:bg-brand-primary/5">
                              <Star className="h-3 w-3 mr-1.5" /> Set as Primary
                            </Button>
                          )}
                          <button type="button" aria-label="Remove next of kin" onClick={() => handleDeleteExistingNextOfKin(k.id)} disabled={deletingNextOfKinId === k.id}
                            className="text-muted-foreground hover:text-red-500 transition-colors disabled:opacity-40">
                            {deletingNextOfKinId === k.id ? <Loader2 className="h-4 w-4 animate-spin" /> : <X className="h-4 w-4" />}
                          </button>
                        </div>
                        <div className="grid gap-4 sm:grid-cols-2">
                          {[["full_name", "Full Name", 150, true], ["phone_number", "Phone Number", 20, true],
                            ["alt_phone", "Second Phone Number", 20, false], ["address", "Address", 255, false]]
                            .filter(([key]) => key !== "alt_phone" || show("kin_alt_phone") || k.alt_phone).map(([key, l, max, must]) => (
                              <Field key={key} label={l} required={must}>
                                <Input key={k[key] || ""} type={key.includes("phone") ? "tel" : "text"} maxLength={max} className="h-10" defaultValue={k[key] || ""}
                                  onBlur={async e => {
                                    const el = e.target, v = el.value.trim(), saved = k[key] || "";
                                    if (v === saved) return;
                                    if ((must && !v) || !(await handleUpdateNextOfKin(k.id, key, v))) el.value = saved;
                                  }} />
                              </Field>
                            ))}
                          <Field label="Relationship">
                            <select className="flex h-10 w-full rounded-md border border-input bg-background px-3 text-sm shadow-sm"
                              value={k.relationship || ""} onChange={e => handleUpdateNextOfKin(k.id, "relationship", e.target.value)}>
                              {!k.relationship && <option value="">Select…</option>}
                              {[...new Set([...RELATIONSHIPS, k.relationship])].filter(Boolean).map(r => <option key={r} value={r}>{r}</option>)}
                            </select>
                          </Field>
                          {(show("kin_photo") || k.photo) && (
                            <Field label="Photo">
                              <div className="flex gap-2">
                                <label className="flex h-10 flex-1 cursor-pointer items-center gap-2 rounded-md border border-input px-3 text-sm shadow-sm hover:bg-muted">
                                  <Camera className="h-4 w-4 shrink-0 text-brand-primary dark:text-brand-secondary" /> {k.photo ? "Replace photo" : "Add photo"}
                                  <input type="file" accept="image/*" className="hidden"
                                    onChange={e => { const f = e.target.files?.[0]; e.target.value = ""; if (f) handleUpdateNextOfKin(k.id, "photo", f); }} />
                                </label>
                                {k.photo && <Button type="button" variant="outline" className="h-10" onClick={() => viewDocument(k.photo)}>View</Button>}
                              </div>
                            </Field>
                          )}
                        </div>
                      </div>
                    ))}
                  </CardContent>
                </Card>
              ) : (
                <Card className="shadow-sm border-border">
                  <CardContent className="flex flex-col items-center justify-center py-8 text-muted-foreground">
                    <Heart className="h-8 w-8 mb-2 text-muted-foreground" /><p className="text-sm">No next of kin on file yet.</p>
                  </CardContent>
                </Card>
              )}
              <Card className="shadow-sm border-border">
                <SectionHeader icon={Plus} title="Add New Next of Kin" description="Add contacts who should be reached in an emergency." />
                <CardContent className="space-y-4">
                  {newNextOfKin.map((k, ki) => (
                    <div key={ki} className="rounded-xl border border-border p-4 space-y-4 relative">
                      <button type="button" onClick={() => removeNewNextOfKin(ki)} className="absolute top-3 right-3 text-muted-foreground hover:text-red-500 transition-colors"><X className="h-4 w-4" /></button>
                      <p className="text-xs font-semibold text-muted-foreground capitalize tracking-wide">New Next of Kin #{ki + 1}</p>
                      <NextOfKinFromClient excludeId={Number(id)} onFill={(c) => {
                        setNewNextOfKin(prev => prev.map((row, idx) => idx !== ki ? row : {
                          ...row,
                          ...Object.fromEntries(["first_name", "middle_name", "last_name", "phone_number", "alt_phone", "address"].map(f => [f, c[f] || ""])),
                          photo_from_member: c.has_photo ? c.member_id : null,
                        }));
                      }} />
                      <div className="grid gap-4 sm:grid-cols-2">
                        {[["first_name", "First Name", true], ["last_name", "Last Name", true], ["middle_name", "Middle Name", false],
                          ["alt_phone", "Second Phone Number", required("kin_alt_phone")]]
                          .filter(([key]) => key !== "alt_phone" || show("kin_alt_phone")).map(([key, l, must]) => (
                            <div key={key} className="space-y-1.5">
                              <Label className="text-sm font-medium text-muted-foreground">{l} {must && <span className="text-red-500">*</span>}</Label>
                              <Input className={cn("h-10", nextOfKinErrors[ki]?.[key] && "border-red-400")} value={k[key]} maxLength={key === "alt_phone" ? 20 : 48}
                                onChange={e => updateNewNextOfKinField(ki, key, e.target.value)} />
                              {nextOfKinErrors[ki]?.[key] && <p className="flex items-center gap-1 text-xs text-red-500"><AlertCircle className="h-3 w-3 shrink-0" />{nextOfKinErrors[ki][key]}</p>}
                            </div>
                          ))}
                        <div className="space-y-1.5">
                          <Label className="text-sm font-medium text-muted-foreground">Phone Number <span className="text-red-500">*</span></Label>
                          <Input type="tel" placeholder="Phone number" className={cn("h-10", nextOfKinErrors[ki]?.phone_number && "border-red-400")} value={k.phone_number}
                            onChange={e => updateNewNextOfKinField(ki, "phone_number", e.target.value)} />
                          {nextOfKinErrors[ki]?.phone_number && <p className="flex items-center gap-1 text-xs text-red-500"><AlertCircle className="h-3 w-3 shrink-0" />{nextOfKinErrors[ki].phone_number}</p>}
                        </div>
                        <div className="space-y-1.5">
                          <Label className="text-sm font-medium text-muted-foreground">Relationship</Label>
                          <select className="flex h-10 w-full rounded-md border border-input bg-background px-3 text-sm shadow-sm"
                            value={k.relationship} onChange={e => updateNewNextOfKinField(ki, "relationship", e.target.value)}>
                            <option value="">Select…</option>
                            {RELATIONSHIPS.map(r => <option key={r} value={r}>{r}</option>)}
                          </select>
                        </div>
                        <div className="space-y-1.5">
                          <Label className="text-sm font-medium text-muted-foreground">Address</Label>
                          <Input className="h-10" value={k.address}
                            onChange={e => updateNewNextOfKinField(ki, "address", e.target.value)} />
                        </div>
                        {show("kin_photo") && (
                          <div className="space-y-1.5">
                            <Label className="text-sm font-medium text-muted-foreground">Photo {required("kin_photo") && <span className="text-red-500">*</span>}</Label>
                            <label className="flex h-10 cursor-pointer items-center gap-1.5 rounded-md border border-input px-3 text-sm shadow-sm hover:bg-muted">
                              <Camera className="h-4 w-4 shrink-0 text-brand-primary dark:text-brand-secondary" />
                              <span className="truncate">{k.photo ? k.photo.name : k.photo_from_member ? "Their client photo (click to replace)" : "Add photo"}</span>
                              <input type="file" accept="image/*" className="hidden"
                                onChange={e => { const f = e.target.files?.[0]; if (f) updateNewNextOfKinField(ki, "photo", f); }} />
                            </label>
                            {nextOfKinErrors[ki]?.photo && <p className="flex items-center gap-1 text-xs text-red-500"><AlertCircle className="h-3 w-3 shrink-0" />{nextOfKinErrors[ki].photo}</p>}
                          </div>
                        )}
                      </div>
                    </div>
                  ))}
                  <Button type="button" variant="outline" onClick={addNewNextOfKin}
                    className="w-full h-10 border-dashed border-border text-muted-foreground hover:border-brand-primary/40 hover:text-brand-primary hover:bg-brand-primary/5">
                    <Plus className="h-4 w-4 mr-2" /> Add Next of Kin
                  </Button>
                </CardContent>
              </Card>
            </div>
          )}

          {/* ══ STEP 8 – Collaterals ══ */}
          {currentStep === 8 && (
            <Card className="shadow-sm border-border">
              <SectionHeader icon={Camera} title="Collaterals" description="What the client offers as security: value, status, details and photos. Changes save with Update." />
              <CardContent className="space-y-4">
                {loadingCollaterals ? (
                  <div className="flex items-center justify-center py-10"><Loader2 className="h-6 w-6 animate-spin text-brand-primary" /><span className="ml-2 text-sm text-muted-foreground">Loading collateral…</span></div>
                ) : collateralItems.length === 0 ? (
                  <div className="flex flex-col items-center justify-center py-8 rounded-xl border-2 border-dashed border-border text-muted-foreground">
                    <Camera className="h-8 w-8 mb-2 text-muted-foreground" /><p className="text-sm">No collateral on file yet.</p>
                  </div>
                ) : collateralItems.map((item, gi) => (
                  <CollateralItemEditor key={item.id || `new-${gi}`} value={item} typesData={collateralTypes.data}
                    title={item.id ? `${item.name || "Item"}${removingItem === item.id ? " · removing…" : ""}` : `New item #${gi + 1}`}
                    onChange={(next) => updateCollateralItem(gi, next)} onRemove={() => removeCollateralItem(gi)}
                    onDeleteExistingPhoto={handleDeleteExistingPhoto} deletingPhotoId={deletingPhotoId}
                    onPrintPhoto={printDocument} />
                ))}
                <Button type="button" variant="outline" onClick={addCollateralItem} disabled={collateralTypes.loading || loadingCollaterals}
                  className="w-full h-10 border-dashed border-border text-muted-foreground hover:border-brand-primary/40 hover:text-brand-primary hover:bg-brand-primary/5">
                  <Plus className="h-4 w-4 mr-2" /> Add Collateral
                </Button>
              </CardContent>
            </Card>
          )}

          {/* ══ STEP 9 – KYC ══ */}
          {currentStep === 9 && (
            <Card className="shadow-sm border-border">
              <SectionHeader icon={ShieldCheck} title="KYC Verification" description="Verify this client's identity and document status." />
              <CardContent className="space-y-4">
                <div className={cn("flex items-center justify-between rounded-xl border p-4 transition-all",
                  isKycVerified ? "border-brand-primary/30 bg-brand-primary/5" : "border-border")}>
                  <div>
                    <p className="text-sm font-semibold text-foreground">KYC Verified</p>
                    <p className="text-xs text-muted-foreground mt-0.5">{memberLabel} has completed identity &amp; document verification</p>
                  </div>
                  <Switch checked={isKycVerified} onCheckedChange={setIsKycVerified} className="data-[state=checked]:bg-brand-secondary" />
                </div>
                {isKycVerified ? (
                  <Alert className="border-brand-primary/20 bg-brand-primary/5">
                    <CheckCircle className="h-4 w-4 text-brand-primary" />
                    <AlertDescription className="text-brand-primary text-sm">KYC verified — this client is eligible for activation and loan services.</AlertDescription>
                  </Alert>
                ) : (
                  <Alert className="border-amber-200 bg-amber-50">
                    <AlertCircle className="h-4 w-4 text-amber-500" />
                    <AlertDescription className="text-amber-700 text-sm">KYC not verified — client cannot be fully activated until verification is complete.</AlertDescription>
                  </Alert>
                )}
              </CardContent>
            </Card>
          )}

          {/* ══ STEP 10 – Fees ══ */}
          {currentStep === 10 && steps.length === STEPS.length && (
            <div className="space-y-4">
              <Card className="shadow-sm border-border">
                <SectionHeader
                  icon={ReceiptText}
                  title="Membership Fees & Eligibility"
                  description={feeRequired && rolloverAllowed
                    ? "Record the registration fee and set loan rollover eligibility for this client."
                    : feeRequired ? "Record the registration fee for this client. Payments are booked as income."
                    : "Update loan rollover eligibility for this client."}
                />
                <CardContent className="space-y-4">
                  {feeRequired && member?.id && (
                    <RegistrationFeePanel memberId={member.id} sym={sym} memberLabel={memberLabel}
                      canReceive={hasPermission('members.registration_fee')}
                      onChanged={(f) => setRegistrationFeePaid(f.state === "paid")} />
                  )}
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

          {/* ── Navigation ── */}
          <div className="flex items-center justify-between pt-1">
            <Button type="button" variant="ghost" onClick={() => navigate("/members")} disabled={submitting} className="text-muted-foreground">Cancel</Button>
            <div className="flex gap-2.5">
              {currentStep > 1 && (
                <Button type="button" variant="outline" onClick={handlePrevious} disabled={submitting} className="h-10">
                  <ChevronLeft className="mr-1 h-4 w-4" /> Back
                </Button>
              )}
              {currentStep < steps.length && (
                <Button type="button" variant="outline" onClick={handleNext} disabled={submitting} className="h-10">
                  Next <ChevronRight className="ml-1 h-4 w-4" />
                </Button>
              )}
              <Button type="button" onClick={handleSave} disabled={submitting}
                className="h-10 bg-brand-primary text-white font-bold hover:bg-brand-primary/90 px-8 shadow-md shadow-brand-primary/20">
                {submitting ? <><Loader2 className="mr-2 h-4 w-4 animate-spin" /> Saving…</> : <><CheckCircle className="mr-2 h-4 w-4" /> Save Changes</>}
              </Button>
            </div>
          </div>

        </form>
      </div>
    </div>
  );
}