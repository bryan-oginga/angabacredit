import { useEffect, useState } from "react";
import RegistrationFeePanel from "@/components/members/RegistrationFeePanel";
import { usePhoneExample } from "@/hooks/usePhoneExample";
import { useParams, useNavigate } from "react-router-dom";
import MemberService from "@/services/api/MemberService";
import BranchService from "@/services/api/BranchService";
import { useFeatures } from "@/contexts/features/FeaturesContext";
import { useAuth } from "@/hooks/auth/useAuth";
import OrganizationSettingsService from "@/services/api/SettingsService";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Avatar, AvatarFallback, AvatarImage } from "@/components/ui/avatar";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import {
  Table, TableBody, TableCell, TableHead, TableHeader, TableRow,
} from "@/components/ui/table";
import {
  ArrowLeft, Loader2, Phone, Mail, MapPin, Wallet, TrendingUp,
  FileText, ExternalLink, Coins, Building2, CheckCircle,
  Signal, Smartphone, Globe, Code2, Lock, KeyRound, Send,
  AlertCircle, Wifi, WifiOff, ChevronRight,
  XCircle, Pencil, SlidersHorizontal, ScrollText,
  UserX, RotateCcw, Download, Printer, User as UserIcon, DatabaseZap, Eye, BadgeCheck, BadgeX,
  LayoutGrid, MessageSquare, FolderOpen, Users, HeartHandshake, ChevronDown,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { DetailTabs, useTabParam } from "@/components/detail/DetailTabs";
import LoanStatusPill from "@/components/loans/LoanStatusPill";
import { viewDocument, printDocument, downloadDocument } from "@/utils/documentViewer";
import { usePermissions } from "@/hooks/permissions/usePermissions";
import { useLocalization } from "@/contexts/localization/LocalizationContext";
import { clientArea, TAX_ID_LABEL } from "@/utils/localization";
import { formatDate } from "@/utils/localization";
import { DocumentsCard, NotesCard, SourceRecordDialog } from "@/pages/staff/loans/LoanRecordsSections";
import LocationCard from "./LocationCard";
import EmployerCard from "./EmployerCard";
import CreditScoreCard from "./CreditScoreCard";
import AccountManagerCard from "./AccountManagerCard";
import { DoNotLendBanner, DoNotLendButton } from "./DoNotLend";
import MemberAccountsTab from "./MemberAccountsTab";

// ─── Brand tokens ─────────────────────────────────────────────────────────────
// Primary: var(--brand-primary)   Accent: var(--brand-secondary)   Surface: slate-50 / white

// ─── Channel meta ─────────────────────────────────────────────────────────────
const CHANNEL_META = {
  USSD:   { label: "USSD",   icon: Phone },
  MOBILE: { label: "Mobile", icon: Smartphone },
  WEB:    { label: "Web",    icon: Globe },
  API:    { label: "API",    icon: Code2 },
};


// ─── Password Reset Modal ─────────────────────────────────────────────────────
function PasswordResetModal({ member }) {
  const { label } = useFeatures();
  const memberLabelLc = label('member', 'Member').toLowerCase();
  const [mode, setMode]           = useState(null); // null | 'send'
  const [loading, setLoading]     = useState(false);
  const [result, setResult]       = useState(null); // { type, msg }
  const [open, setOpen]           = useState(false);

  const reset = () => { setMode(null); setResult(null); };

  const handleSendReset = async () => {
    setLoading(true);
    try {
      const res = await MemberService.resendCredentials(member.id);
      setResult({ type: "success", msg: res?.message || "A new password has been sent." });
    } catch (e) {
      setResult({ type: "error", msg: e.response?.data?.error || "Failed to send a new password." });
    } finally { setLoading(false); }
  };

  return (
    <Dialog open={open} onOpenChange={(v) => { setOpen(v); if (!v) reset(); }}>
      <DialogTrigger asChild>
        <Button
          variant="outline"
          size="sm"
          className="h-8 gap-1.5 border-brand-primary/20 text-brand-primary hover:bg-brand-primary/5 hover:border-brand-primary/40 text-xs font-semibold"
        >
          <KeyRound className="h-3.5 w-3.5" /> Password
        </Button>
      </DialogTrigger>

      <DialogContent className="max-w-sm p-0 overflow-hidden rounded-2xl">
        {/* Header */}
        <div className="bg-brand-primary px-6 py-5">
          <DialogHeader>
            <DialogTitle className="text-white flex items-center gap-2.5 text-base">
              <Lock className="h-4 w-4 text-brand-secondary" />
              Security Management
            </DialogTitle>
            <DialogDescription className="text-white/60 text-xs mt-1">
              {member.full_name} · {member.membership_number}
            </DialogDescription>
          </DialogHeader>
        </div>

        <div className="p-5 space-y-4">
          {/* Result alert */}
          {result && (
            <div className={cn(
              "flex items-start gap-2.5 rounded-xl p-3 text-xs font-medium",
              result.type === "success"
                ? "bg-brand-secondary/15 text-brand-primary border border-brand-secondary/30"
                : "bg-red-50 text-red-700 border border-red-200",
            )}>
              {result.type === "success"
                ? <CheckCircle className="h-3.5 w-3.5 shrink-0 mt-0.5" />
                : <AlertCircle className="h-3.5 w-3.5 shrink-0 mt-0.5" />}
              {result.msg}
            </div>
          )}

          {/* Mode picker */}
          {!mode && (
            <div className="space-y-2.5">
              <p className="text-xs font-semibold text-muted-foreground capitalize tracking-wide">Choose action</p>
              <button
                onClick={() => setMode("send")}
                className="w-full flex items-center gap-3 rounded-xl border border-border px-4 py-3.5 text-left hover:border-brand-primary/30 hover:bg-brand-primary/3 transition-all group"
              >
                <Send className="shrink-0 h-4 w-4 text-brand-primary" />
                <div className="flex-1">
                  <p className="text-sm font-semibold text-foreground">Send new password</p>
                  <p className="text-xs text-muted-foreground mt-0.5">Generates a new password and sends it to this {memberLabelLc} by SMS/email, for the app and web portal</p>
                </div>
                <ChevronRight className="h-4 w-4 text-muted-foreground group-hover:text-brand-primary transition-colors" />
              </button>
            </div>
          )}

          {mode === "send" && (
            <div className="space-y-3">
              <button onClick={() => { setMode(null); setResult(null); }} className="flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground">
                <ArrowLeft className="h-3 w-3" /> Back
              </button>
              <div className="rounded-xl border border-border bg-muted p-3.5 space-y-1">
                <p className="text-xs font-semibold text-muted-foreground">New password will be sent to:</p>
                {member.phone && <p className="text-xs text-muted-foreground flex items-center gap-1.5"><Phone className="h-3 w-3" />{member.phone}</p>}
                {member.email && <p className="text-xs text-muted-foreground flex items-center gap-1.5"><Mail className="h-3 w-3" />{member.email}</p>}
              </div>
              <Button
                onClick={handleSendReset}
                disabled={loading}
                className="w-full h-9 bg-brand-primary text-white font-bold hover:bg-brand-primary/90 text-sm"
              >
                {loading
                  ? <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  : <><Send className="h-3.5 w-3.5 mr-1.5" />Send New Password</>}
              </Button>
            </div>
          )}
        </div>
      </DialogContent>
    </Dialog>
  );
}

// ─── Deactivate / Reactivate modal ─────────────────────────────────────────────
function ActivationStatusModal({ member, onSuccess }) {
  const { label } = useFeatures();
  const memberLabel = label('member', 'Member');
  const [open, setOpen]       = useState(false);
  const [loading, setLoading] = useState(false);
  const [result, setResult]   = useState(null); // { type, msg }

  const canReactivate = !member.is_activated && !!member.deactivated_at;
  const mode = member.is_activated ? "deactivate" : (canReactivate ? "reactivate" : null);

  if (!mode) return null; // never-activated member — use the Activate flow on the list page

  // Admin fixes a wrong number/email without a code (audit-logged server-side).
  const handleAdminChange = async () => {
    const what = field === "phone_number" ? "phone number" : "email address";
    if (!window.confirm(`Change ${member.full_name}'s ${what} to ${value} without a verification code? This is recorded in the audit log.`)) return;
    setLoading(true);
    try {
      const res = await MemberService.adminContactChange(member.id, field, value, "Corrected by admin");
      setResult({ type: "success", msg: res.message || "Updated." });
      setStage("done");
      onSuccess?.();
    } catch (e) {
      setResult({ type: "error", msg: e.response?.data?.error || "Failed to update." });
    } finally {
      setLoading(false);
    }
  };

  const handleConfirm = async () => {
    setLoading(true);
    try {
      if (mode === "deactivate") {
        await MemberService.deactivateMember(member.id);
        setResult({ type: "success", msg: `${memberLabel} deactivated. Their login access has been revoked.` });
      } else {
        await MemberService.reactivateMember(member.id);
        setResult({ type: "success", msg: `${memberLabel} reactivated. Fresh login credentials sent to ${member.email || "their email"} and phone.` });
      }
      onSuccess?.();
    } catch (e) {
      setResult({ type: "error", msg: e.response?.data?.error || `Failed to ${mode} member.` });
    } finally {
      setLoading(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={(v) => { setOpen(v); if (!v) setResult(null); }}>
      <DialogTrigger asChild>
        {mode === "deactivate" ? (
          <Button
            size="sm"
            variant="outline"
            className="h-8 gap-1.5 border-red-200 text-red-600 hover:bg-red-50 hover:border-red-300 text-xs font-semibold"
          >
            <UserX className="h-3.5 w-3.5" /> Deactivate
          </Button>
        ) : (
          <Button
            size="sm"
            variant="outline"
            className="h-8 gap-1.5 border-brand-primary/20 text-brand-primary hover:bg-brand-primary/5 hover:border-brand-primary/40 text-xs font-semibold"
          >
            <RotateCcw className="h-3.5 w-3.5" /> Reactivate
          </Button>
        )}
      </DialogTrigger>

      <DialogContent className="max-w-sm p-0 overflow-hidden rounded-2xl">
        <div className={cn("px-6 py-5", mode === "deactivate" ? "bg-red-600" : "bg-brand-primary")}>
          <DialogHeader>
            <DialogTitle className="text-white flex items-center gap-2.5 text-base">
              <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-white/10">
                {mode === "deactivate" ? <UserX className="h-4 w-4" /> : <RotateCcw className="h-4 w-4" />}
              </div>
              {mode === "deactivate" ? `Deactivate ${memberLabel}` : `Reactivate ${memberLabel}`}
            </DialogTitle>
            <DialogDescription className="text-white/60 text-xs mt-1">
              {member.full_name} · {member.membership_number}
            </DialogDescription>
          </DialogHeader>
        </div>

        <div className="p-5 space-y-4">
          {result && (
            <div className={cn(
              "flex items-start gap-2.5 rounded-xl p-3 text-xs font-medium",
              result.type === "success"
                ? "bg-brand-secondary/15 text-brand-primary border border-brand-secondary/30"
                : "bg-red-50 text-red-700 border border-red-200",
            )}>
              {result.type === "success"
                ? <CheckCircle className="h-3.5 w-3.5 shrink-0 mt-0.5" />
                : <AlertCircle className="h-3.5 w-3.5 shrink-0 mt-0.5" />}
              {result.msg}
            </div>
          )}

          {!result && mode === "deactivate" && (
            <p className="text-xs text-muted-foreground">
              This revokes {member.full_name}'s portal, mobile, and USSD login access.
              Their financial history and records are kept — this can be reversed at any time.
            </p>
          )}
          {!result && mode === "reactivate" && (
            <p className="text-xs text-muted-foreground">
              This restores login access for {member.full_name} and sends them a fresh
              welcome email and SMS with new login credentials.
            </p>
          )}

          {!result && (
            <Button
              onClick={handleConfirm}
              disabled={loading}
              className={cn(
                "w-full h-9 text-sm font-semibold",
                mode === "deactivate"
                  ? "bg-red-600 text-white hover:bg-red-700"
                  : "bg-brand-primary text-white hover:bg-brand-primary/90",
              )}
            >
              {loading
                ? <Loader2 className="h-3.5 w-3.5 animate-spin" />
                : mode === "deactivate" ? "Confirm Deactivation" : "Confirm Reactivation"}
            </Button>
          )}
        </div>
      </DialogContent>
    </Dialog>
  );
}

// ─── Change phone/email modal (OTP-verified) ───────────────────────────────────
function ContactChangeModal({ member, onSuccess }) {
  const phoneExample = usePhoneExample();
  const { user } = useAuth();
  const isAdmin = user?.role === "business_admin";
  const [open, setOpen]               = useState(false);
  const [field, setField]             = useState(null);   // "phone_number" | "email"
  const [value, setValue]             = useState("");
  const [code, setCode]               = useState("");
  const [stage, setStage]             = useState("pick"); // pick | enter-value | enter-code | done
  const [loading, setLoading]         = useState(false);
  const [result, setResult]           = useState(null);
  const [maskedTarget, setMaskedTarget] = useState("");

  const reset = () => {
    setField(null); setValue(""); setCode(""); setStage("pick");
    setResult(null); setMaskedTarget("");
  };

  const handleRequest = async () => {
    setLoading(true);
    try {
      const res = await MemberService.requestContactChange(member.id, field, value);
      if (res.applied) {
        // First email on file — saved straight away, no code step.
        setResult({ type: "success", msg: res.message || "Email address added." });
        setStage("done");
        onSuccess?.();
        return;
      }
      setMaskedTarget(res.masked_target);
      setStage("enter-code");
    } catch (e) {
      setResult({ type: "error", msg: e.response?.data?.error || "Failed to send verification code." });
    } finally {
      setLoading(false);
    }
  };

  const handleConfirm = async () => {
    setLoading(true);
    try {
      await MemberService.confirmContactChange(member.id, field, code);
      setResult({ type: "success", msg: "Updated and verified." });
      onSuccess?.();
    } catch (e) {
      setResult({ type: "error", msg: e.response?.data?.error || "Incorrect code." });
    } finally {
      setLoading(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={(v) => { setOpen(v); if (!v) reset(); }}>
      <DialogTrigger asChild>
        <Button
          size="sm"
          variant="outline"
          className="h-8 gap-1.5 border-brand-primary/20 text-brand-primary hover:bg-brand-primary/5 hover:border-brand-primary/40 text-xs font-semibold"
        >
          <Smartphone className="h-3.5 w-3.5" /> Change Phone/Email
        </Button>
      </DialogTrigger>

      <DialogContent className="max-w-sm p-0 overflow-hidden rounded-2xl">
        <div className="bg-brand-primary px-6 py-5">
          <DialogHeader>
            <DialogTitle className="text-white flex items-center gap-2.5 text-base">
              <Smartphone className="h-4 w-4 text-brand-secondary" />
              Change Phone or Email
            </DialogTitle>
            <DialogDescription className="text-white/60 text-xs mt-1">
              {member.full_name} · {member.membership_number}
            </DialogDescription>
          </DialogHeader>
        </div>

        <div className="p-5 space-y-4">
          {result && (
            <div className={cn(
              "flex items-start gap-2.5 rounded-xl p-3 text-xs font-medium",
              result.type === "success"
                ? "bg-brand-secondary/15 text-brand-primary border border-brand-secondary/30"
                : "bg-red-50 text-red-700 border border-red-200",
            )}>
              {result.type === "success"
                ? <CheckCircle className="h-3.5 w-3.5 shrink-0 mt-0.5" />
                : <AlertCircle className="h-3.5 w-3.5 shrink-0 mt-0.5" />}
              {result.msg}
            </div>
          )}

          {stage === "pick" && !result && (
            <div className="space-y-2.5">
              <p className="text-xs font-semibold text-muted-foreground capitalize tracking-wide">What's changing?</p>
              <button
                onClick={() => { setField("phone_number"); setStage("enter-value"); }}
                className="w-full flex items-center gap-3 rounded-xl border border-border px-4 py-3.5 text-left hover:border-brand-primary/30 hover:bg-brand-primary/3 transition-all group"
              >
                <Phone className="shrink-0 h-4 w-4 text-brand-primary" />
                <div className="flex-1">
                  <p className="text-sm font-semibold text-foreground">Phone Number</p>
                  <p className="text-xs text-muted-foreground mt-0.5">Current: {member.phone || "—"}</p>
                </div>
                <ChevronRight className="h-4 w-4 text-muted-foreground group-hover:text-brand-primary transition-colors" />
              </button>
              <button
                onClick={() => { setField("email"); setStage("enter-value"); }}
                className="w-full flex items-center gap-3 rounded-xl border border-border px-4 py-3.5 text-left hover:border-brand-primary/30 hover:bg-brand-primary/3 transition-all group"
              >
                <Mail className="shrink-0 h-4 w-4 text-brand-primary" />
                <div className="flex-1">
                  <p className="text-sm font-semibold text-foreground">Email Address</p>
                  <p className="text-xs text-muted-foreground mt-0.5">Current: {member.email || "—"}</p>
                </div>
                <ChevronRight className="h-4 w-4 text-muted-foreground group-hover:text-brand-primary transition-colors" />
              </button>
            </div>
          )}

          {stage === "enter-value" && (
            <div className="space-y-3">
              <button onClick={() => { setStage("pick"); setResult(null); }} className="flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground">
                <ArrowLeft className="h-3 w-3" /> Back
              </button>
              <div className="space-y-1.5">
                <Label className="text-xs font-semibold text-muted-foreground">
                  New {field === "phone_number" ? "Phone Number" : "Email Address"}
                </Label>
                <Input
                  type={field === "email" ? "email" : "tel"}
                  value={value}
                  onChange={e => setValue(e.target.value)}
                  placeholder={field === "phone_number" ? phoneExample : "name@example.com"}
                  className="h-9 text-sm"
                />
              </div>
              <Button
                onClick={handleRequest}
                disabled={loading || !value}
                className="w-full h-9 bg-brand-primary text-white hover:bg-brand-primary/90 text-sm font-semibold"
              >
                {loading
                  ? <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  : (field === "email" && !member.email ? "Save Email" : "Send Verification Code")}
              </Button>
              {isAdmin && !(field === "email" && !member.email) && (
                <Button
                  variant="outline"
                  onClick={handleAdminChange}
                  disabled={loading || !value}
                  className="w-full h-9 border-brand-primary/30 text-brand-primary hover:bg-brand-primary/5 text-sm font-semibold"
                >
                  Change Without Code (Admin)
                </Button>
              )}
              <p className="text-[11px] text-muted-foreground">
                {field === "email" && !member.email
                  ? "No email on file yet, so it's saved straight away. Later changes need a code sent to the new address."
                  : `A code will be sent to the new ${field === "phone_number" ? "number" : "address"} to confirm it.${isAdmin ? " As admin you can also correct it without a code, e.g. when it was typed wrong." : ""}`}
              </p>
            </div>
          )}

          {stage === "enter-code" && (
            <div className="space-y-3">
              <button onClick={() => { setStage("enter-value"); setResult(null); }} className="flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground">
                <ArrowLeft className="h-3 w-3" /> Back
              </button>
              <p className="text-xs text-muted-foreground">
                Code sent to <strong>{maskedTarget}</strong>. Enter it below to confirm.
              </p>
              <div className="space-y-1.5">
                <Label className="text-xs font-semibold text-muted-foreground">Verification Code</Label>
                <Input
                  value={code}
                  onChange={e => setCode(e.target.value)}
                  placeholder="6-digit code"
                  maxLength={6}
                  className="h-9 text-sm tracking-widest"
                />
              </div>
              <Button
                onClick={handleConfirm}
                disabled={loading || code.length !== 6}
                className="w-full h-9 bg-brand-primary text-white hover:bg-brand-primary/90 text-sm font-semibold"
              >
                {loading ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : "Confirm"}
              </Button>
            </div>
          )}
        </div>
      </DialogContent>
    </Dialog>
  );
}

// ─── Per-member overdue strategy card ─────────────────────────────────────────
// Only relevant when the organization delegates overdue handling to individual
// members (governance.overdue_strategy === "per_member"). Otherwise this org-wide
// setting governs every member uniformly and there is nothing to override here.
// Select needs a string value, so "no override" (null) travels as "review".
const OVERDUE_STRATEGY_OPTIONS = [
  { value: "penalty",  label: "Apply penalty automatically", desc: "Overdue installments get the automatic penalty." },
  { value: "rollover", label: "Flag for rollover, no penalty", desc: "No penalty; staff restructure overdue loans from Arrears." },
  { value: "review",   label: "Manual review (default)",      desc: "Overdue loans are flagged and admins decide case by case." },
];

// At maturity: the client's own choice sits between each loan's and each product's.
const MATURITY_OPTIONS = [
  { value: "default",          label: "Product default",                desc: "Each loan follows its product's 'At maturity' setting." },
  { value: "flag",             label: "Flag for review",                desc: "Unpaid loans are flagged at maturity so staff decide." },
  { value: "penalty",          label: "Charge a penalty",               desc: "One penalty (the product's amount) is added at maturity." },
  { value: "rollover",         label: "Roll over",                      desc: "The unpaid balance moves to a new loan at maturity." },
  { value: "rollover_penalty", label: "Charge a penalty and roll over", desc: "The penalty is added, then the balance rolls into a new loan." },
  { value: "cycle", label: "Roll into the next period (penalty if interest unpaid)", desc: "Same loan: principal carries forward with new interest; one penalty if interest is unpaid after grace." },
  { value: "cycle_carry", label: "Roll into the next period (no penalty)", desc: "Same loan: principal and unpaid interest carry forward. No penalty." },
  { value: "write_off",        label: "Write off",                      desc: "Unpaid loans are written off at maturity.", perm: "loans.write_off" },
  { value: "none",             label: "Nothing automatic",              desc: "No automatic action for this client's loans." },
];

function OverdueRow({ title, desc, value, options, onChange, saving, disabled, result }) {
  return (
    <div className="flex flex-col gap-3 px-4 py-3.5 sm:flex-row sm:items-center sm:justify-between">
      <div className="min-w-0">
        <p className="text-sm font-semibold text-foreground">{title}</p>
        <p className="text-xs text-muted-foreground">
          {desc}
          {result && (
            <span className={cn("ml-2 font-semibold", result.type === "success" ? "text-brand-primary" : "text-red-600")}>{result.msg}</span>
          )}
        </p>
      </div>
      <Select value={value} onValueChange={onChange} disabled={saving || disabled}>
        <SelectTrigger className="h-9 w-full text-sm sm:w-72"><SelectValue /></SelectTrigger>
        <SelectContent>
          {options.map((opt) => <SelectItem key={opt.value} value={opt.value}>{opt.label}</SelectItem>)}
        </SelectContent>
      </Select>
    </div>
  );
}

function OverdueStrategyCard({ member, onUpdated }) {
  const { hasPermission } = usePermissions();
  const canEdit = hasPermission("members.change");
  const [orgStrategy, setOrgStrategy] = useState(null);
  const [saving, setSaving]           = useState(null);   // "late" | "maturity"
  const [result, setResult]           = useState({});      // { late?: {type,msg}, maturity?: {...} }
  const [open, setOpen]               = useState(false);   // collapsed by default

  useEffect(() => {
    let cancelled = false;
    OrganizationSettingsService.getSettings()
      .then((data) => { if (!cancelled) setOrgStrategy(data?.governance?.overdue_strategy || null); })
      .catch(() => { if (!cancelled) setOrgStrategy(null); });
    return () => { cancelled = true; };
  }, []);

  const late = member.overdue_strategy || "review";
  const lateOpt = OVERDUE_STRATEGY_OPTIONS.find((o) => o.value === late) || OVERDUE_STRATEGY_OPTIONS[2];
  const maturity = member.maturity_action || "default";
  const maturityOptions = MATURITY_OPTIONS.filter((o) => !o.perm || hasPermission(o.perm) || o.value === maturity);
  const maturityOpt = MATURITY_OPTIONS.find((o) => o.value === maturity) || MATURITY_OPTIONS[0];

  const chooseLate = async (value) => {
    if (value === late || saving) return;
    setSaving("late"); setResult({});
    try {
      const apiValue = value === "review" ? null : value;
      const res = await MemberService.setOverdueStrategy(member.id, apiValue);
      onUpdated?.({ ...member, overdue_strategy: res?.data?.overdue_strategy ?? apiValue });
      setResult({ late: { type: "success", msg: "Saved" } });
    } catch (e) {
      setResult({ late: { type: "error", msg: e.response?.data?.error || "Could not save" } });
    } finally { setSaving(null); }
  };

  const chooseMaturity = async (value) => {
    if (value === maturity || saving) return;
    setSaving("maturity"); setResult({});
    const apiValue = value === "default" ? "" : value;
    try {
      await MemberService.updateMember(member.id, { maturity_action: apiValue });
      onUpdated?.({ ...member, maturity_action: apiValue });
      setResult({ maturity: { type: "success", msg: "Saved" } });
    } catch (e) {
      const d = e.response?.data;
      setResult({ maturity: { type: "error", msg: d?.maturity_action?.[0] || d?.detail || "Could not save" } });
    } finally { setSaving(null); }
  };

  return (
    <Card className="border-border shadow-sm rounded-2xl overflow-hidden">
      <button type="button" onClick={() => setOpen((o) => !o)} aria-expanded={open}
              className={`flex w-full items-center gap-2 px-4 py-3 bg-muted/70 text-left ${open ? "border-b border-border" : ""}`}>
        <SlidersHorizontal className="h-3.5 w-3.5 text-brand-primary" />
        <p className="text-xs font-bold text-muted-foreground capitalize tracking-wide">Overdue loans</p>
        <ChevronDown className={`ml-auto h-4 w-4 text-muted-foreground transition-transform ${open ? "rotate-180" : ""}`} />
      </button>
      {open && (
      <CardContent className="p-0 divide-y divide-border">
        {orgStrategy === "per_member" && (
          <OverdueRow title="When an installment is late" desc={lateOpt.desc} value={late}
            options={OVERDUE_STRATEGY_OPTIONS} onChange={chooseLate} saving={saving === "late"} disabled={!canEdit}
            result={result.late} />
        )}
        <OverdueRow title="When the loan matures unpaid" desc={maturityOpt.desc} value={maturity}
          options={maturityOptions} onChange={chooseMaturity} saving={saving === "maturity"} disabled={!canEdit}
          result={result.maturity} />
      </CardContent>
      )}
    </Card>
  );
}

// ─── Move Branch modal ────────────────────────────────────────────────────────
// Moving a member between branches is business_admin-only (matches the
// backend's AssignMemberBranchAPIView restriction) and only meaningful when
// 'multi_branch' is enabled — otherwise there's only one implicit branch.
function BranchMoveModal({ member, onUpdated }) {
  const { isFeatureEnabled } = useFeatures();
  const { user } = useAuth();
  const [open, setOpen]         = useState(false);
  const [branches, setBranches] = useState([]);
  const [selected, setSelected] = useState(member.branch_id ? String(member.branch_id) : "");
  const [saving, setSaving]     = useState(false);
  const [result, setResult]     = useState(null);

  const canManage = isFeatureEnabled("multi_branch") && user?.role === "business_admin";

  useEffect(() => {
    if (!canManage || !open) return;
    BranchService.listBranches()
      .then((data) => setBranches(data?.results ?? data ?? []))
      .catch(() => setBranches([]));
  }, [canManage, open]);

  if (!canManage) return null;

  const save = async () => {
    if (!selected || String(member.branch_id) === selected) return;
    setSaving(true);
    setResult(null);
    try {
      const res = await MemberService.assignBranch(member.id, selected);
      onUpdated?.({ ...member, branch_id: res.branch_id, branch_name: res.branch_name });
      setResult({ type: "success", msg: `Moved to ${res.branch_name}.` });
    } catch (e) {
      setResult({ type: "error", msg: e.response?.data?.detail || "Failed to reassign branch." });
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={(v) => {
      setOpen(v);
      if (!v) { setResult(null); setSelected(member.branch_id ? String(member.branch_id) : ""); }
    }}>
      <DialogTrigger asChild>
        <Button
          size="sm"
          variant="outline"
          className="h-8 gap-1.5 border-brand-primary/20 text-brand-primary hover:bg-brand-primary/5 hover:border-brand-primary/40 text-xs font-semibold"
        >
          <Building2 className="h-3.5 w-3.5" /> Move Branch
        </Button>
      </DialogTrigger>

      <DialogContent className="max-w-sm p-0 overflow-hidden rounded-2xl">
        <div className="bg-brand-primary px-6 py-5">
          <DialogHeader>
            <DialogTitle className="text-white text-base">Move Branch</DialogTitle>
            <DialogDescription className="text-white/60 text-xs mt-1">
              {member.full_name} · {member.membership_number}
            </DialogDescription>
          </DialogHeader>
        </div>
      <div className="p-5 space-y-4">
        <p className="text-xs text-muted-foreground leading-relaxed">
          Current branch: <strong className="text-foreground">{member.branch_name || "Main Branch"}</strong>.
          Moving {member.first_name} affects which branch manager/loan officer can see them.
        </p>

        {result && (
          <div className={cn(
            "flex items-start gap-2 rounded-xl px-3 py-2.5 text-xs font-medium",
            result.type === "success"
              ? "bg-brand-secondary/15 text-brand-primary border border-brand-secondary/30"
              : "bg-red-50 text-red-700 border border-red-200",
          )}>
            {result.type === "success"
              ? <CheckCircle className="h-3.5 w-3.5 shrink-0 mt-0.5" />
              : <AlertCircle className="h-3.5 w-3.5 shrink-0 mt-0.5" />}
            {result.msg}
          </div>
        )}

        <Select value={selected} onValueChange={setSelected}>
          <SelectTrigger className="h-9 text-sm">
            <SelectValue placeholder="Select branch" />
          </SelectTrigger>
          <SelectContent>
            {branches.map((b) => (
              <SelectItem key={b.id} value={String(b.id)}>{b.name}</SelectItem>
            ))}
          </SelectContent>
        </Select>
        <Button
          disabled={saving || !selected || String(member.branch_id) === selected}
          onClick={save}
          className="w-full h-9 bg-brand-primary text-white hover:bg-brand-primary/90 text-sm font-semibold"
        >
          {saving ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : "Move"}
        </Button>
      </div>
      </DialogContent>
    </Dialog>
  );
}

// ─── Main Component ───────────────────────────────────────────────────────────
export default function MemberDetail() {
  const { member_id } = useParams();
  const [tab, setTab] = useTabParam("overview");
  const navigate      = useNavigate();
  const { label }     = useFeatures();
  const memberLabel   = label('member', 'Member');
  const membersLabel  = label('members', 'Members');

  const [member,  setMember]  = useState(null);
  const [loading, setLoading] = useState(true);
  const [error,   setError]   = useState(null);
  const [sourceOpen, setSourceOpen] = useState(false);
  const { hasPermission } = usePermissions();
  const localization = useLocalization();
  const fmtDate = (d) => formatDate(d, localization);
  const fmtAmount = (n) => `${localization?.currencySymbol || "UGX"} ${Number(n || 0)
    .toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

  useEffect(() => { loadMember(); }, [member_id]);

  const loadMember = async () => {
    try {
      setLoading(true);
      setMember(await MemberService.getMemberDetail(member_id));
    } catch {
      setError("Unable to load client details.");
    } finally {
      setLoading(false);
    }
  };

  if (loading) return (
    <div className="min-h-screen flex flex-col items-center justify-center gap-3 bg-background">
      <Loader2 className="h-8 w-8 animate-spin text-brand-primary" />
      <p className="text-sm text-muted-foreground font-medium">Loading client…</p>
    </div>
  );

  if (error) return (
    <div className="min-h-screen flex items-center justify-center bg-background p-6">
      <Alert variant="destructive" className="max-w-sm"><AlertDescription>{error}</AlertDescription></Alert>
    </div>
  );

  if (!member) return null;

  const outstandingBalance = (member.loans || []).reduce(
    (sum, loan) => sum + Number(loan.outstanding_balance || 0),
    0,
  );
  const enabledChs  = (member.access_channels || []).filter(c => c.is_enabled);
  const allChannels = ["USSD","MOBILE","WEB","API"].map(key => ({
    key,
    ...CHANNEL_META[key],
    enabled: (member.access_channels || []).find(c => c.channel === key)?.is_enabled ?? false,
  }));

  return (
    <div className="min-h-screen bg-background">

      {/* ── Top nav ───────────────────────────────────────────────────── */}
      <div className="sticky top-0 z-20 bg-background/80 backdrop-blur-md border-b border-border">
        <div className="max-w-6xl mx-auto px-5 h-14 flex items-center justify-between">
          <button
            onClick={() => navigate("/members")}
            className="flex items-center gap-1.5 text-sm font-medium text-muted-foreground hover:text-brand-primary transition-colors"
          >
            <ArrowLeft className="h-4 w-4" /> {membersLabel}
          </button>
          <div className="flex items-center gap-2">
            <PasswordResetModal member={member} />
            <ContactChangeModal member={member} onSuccess={loadMember} />
            <BranchMoveModal member={member} onUpdated={setMember} />
            <ActivationStatusModal member={member} onSuccess={loadMember} />
            <DoNotLendButton member={member} onChanged={loadMember} />
            <Button
              size="sm"
              variant="outline"
              onClick={() => navigate(`/members/${member_id}/statement`, {
                state: { memberName: member.full_name || `${member.first_name} ${member.last_name}` }
              })}
              className="h-8 gap-1.5 border-brand-primary/20 text-brand-primary hover:bg-brand-primary/5 hover:border-brand-primary/40 text-xs font-semibold"
            >
              <ScrollText className="h-3.5 w-3.5" /> Statement
            </Button>
            <Button
              size="sm"
              onClick={() => navigate(`/members/${member_id}/update`)}
              className="h-8 gap-1.5 bg-brand-primary text-white hover:bg-brand-primary/90 text-xs font-semibold"
            >
              <Pencil className="h-3.5 w-3.5" /> Edit {memberLabel}
            </Button>
          </div>
        </div>
      </div>

      <div className="max-w-6xl mx-auto px-5 py-6 space-y-5">
        <DoNotLendBanner member={member} />

        {/* ── HERO ──────────────────────────────────────────────────────── */}
        <div className="relative rounded-2xl overflow-hidden border border-brand-primary/15 shadow-sm">
          {/* Background */}
          <div className="absolute inset-0 bg-brand-primary">
            {/* subtle grid pattern */}
            <div className="absolute inset-0 opacity-10"
              style={{ backgroundImage: "radial-gradient(circle at 1px 1px, rgba(154,209,71,0.6) 1px, transparent 0)", backgroundSize: "24px 24px" }} />
          </div>

          <div className="relative px-6 py-6 flex flex-col sm:flex-row items-start sm:items-center gap-5">
            {/* Avatar */}
            <Avatar className="h-20 w-20 border-[3px] border-white/20 shadow-xl shrink-0">
              <AvatarImage src={member.profile_picture} />
              <AvatarFallback className="bg-white/10 text-white font-bold text-2xl backdrop-blur-sm">
                <UserIcon className="h-10 w-10" />
              </AvatarFallback>
            </Avatar>

            {/* Name + badges */}
            <div className="flex-1 min-w-0">
              <div className="flex flex-wrap items-center gap-2 mb-1">
                <h1 className="flex items-center gap-1.5 text-xl font-bold text-white tracking-tight min-w-0">
                  <span className="truncate">{member.full_name || `${member.first_name} ${member.last_name}`}</span>
                  {/* Verified tick for an active account, a red ✕ badge for an inactive one */}
                  {member.is_activated
                    ? <BadgeCheck className="h-5 w-5 shrink-0 fill-white text-brand-primary" aria-label="Active" />
                    : <BadgeX className="h-5 w-5 shrink-0 fill-red-500 text-white" aria-label="Inactive" />}
                </h1>
                {member.legacy_position === "defaulted" && (
                  <span className="inline-flex items-center rounded-full bg-red-500/25 border border-red-300/50 px-2 py-0.5 text-[10px] font-bold text-white capitalize tracking-wide"
                        title="Defaulted in the system this client was migrated from">
                    Defaulted before
                  </span>
                )}
                {member.is_kyc_verified && (
                  <span className="inline-flex items-center gap-1 rounded-full bg-brand-secondary/20 border border-brand-secondary/40 px-2 py-0.5 text-[10px] font-bold text-brand-secondary capitalize tracking-wide">
                    <CheckCircle className="h-2.5 w-2.5" /> KYC
                  </span>
                )}
              </div>
              <p className="flex items-center gap-1.5 text-sm text-white/80">
                <Building2 className="h-3.5 w-3.5 text-white/60" />{member.branch_name || "Main Branch"}
              </p>
              <p className="mt-1 text-white/50 text-xs font-mono">{member.membership_number}</p>
            </div>

            {/* 4 quick stats */}
            <div className="grid grid-cols-2 gap-3 shrink-0">
              {[
                { label: "Balance",      value: `${member.currency_symbol} ${outstandingBalance.toLocaleString()}`, icon: Wallet,     green: outstandingBalance <= 0 },
                { label: "Loan Limit",   value: `${member.currency_symbol} ${Number(member.loan_limit||0).toLocaleString()}`,      icon: Coins },
                { label: "Credit Score", value: `${member.credit_score||0}/100`,                             icon: TrendingUp },
                // Running loans only — closed, rejected, written-off and pending ones aren't active
                // (it counted every loan ever taken: 7 "active" for a client with one open loan).
                { label: "Active Loans", value: (member.loans || []).filter((l) => ["active", "disbursed"].includes(String(l.loan_status || "").toLowerCase())).length, icon: FileText },
              ].map(s => (
                <div key={s.label} className="rounded-xl bg-white/8 border border-white/10 px-3 py-2.5 backdrop-blur-sm">
                  <p className="text-[10px] text-white/50 font-semibold capitalize tracking-wide">{s.label}</p>
                  <p className={cn("text-sm font-bold mt-0.5", s.green ? "text-brand-secondary" : "text-white")}>
                    {s.value}
                  </p>
                </div>
              ))}
            </div>
          </div>
        </div>

        {/* ── Tabs: one full-width column per tab, so sections never sit side by side ── */}
        <DetailTabs
          value={tab}
          onChange={setTab}
          tabs={[
            { key: "overview", label: "Overview", icon: LayoutGrid },
            { key: "loans", label: "Loans", icon: Wallet, count: member.loans?.length },
            { key: "accounts", label: "Accounts", icon: Coins },
            { key: "guarantors", label: "Guarantors", icon: Users, count: member.guarantors?.length },
            { key: "kin", label: "Next of kin", icon: HeartHandshake, count: member.next_of_kin?.length },
            { key: "notes", label: "Notes", icon: MessageSquare },
            { key: "documents", label: "Documents", icon: FolderOpen },
          ]}
        />

        {tab === "overview" && (
          <div className="space-y-4">
            {/* Contact, personal and location in one card */}
            <Card className="border-border shadow-sm rounded-2xl overflow-hidden">
              <div className="flex items-center gap-2 px-4 py-3 border-b border-border bg-muted/70">
                <UserIcon className="h-3.5 w-3.5 text-brand-primary" />
                <p className="text-xs font-bold text-muted-foreground capitalize tracking-wide">Profile</p>
              </div>
              <CardContent className="p-0 grid sm:grid-cols-2 lg:grid-cols-4 [&>*]:border-b [&>*]:border-border">
                {[
                  [Phone, "Phone", member.phone || member.member_phone],
                  [Mail, "Email", member.email || member.member_email],
                  member.alt_phone && [Phone, "Other phone", member.alt_phone],
                  [UserIcon, "ID number", member.id_number],
                  [UserIcon, "Date of birth", member.date_of_birth && fmtDate(member.date_of_birth)],
                  [UserIcon, "Gender", member.gender && member.gender[0].toUpperCase() + member.gender.slice(1)],
                  [UserIcon, TAX_ID_LABEL, member.kra_pin_number],
                  [Building2, "Business", member.business_name],
                  member.account_type && [UserIcon, "Client type", member.account_type],
                  [MapPin, "Location", clientArea(member)],
                  // Who brought them in (commissions)
                  member.referred_by_info && [Users, "Referred by", `${member.referred_by_info.name} (${member.referred_by_info.code})`],
                  member.referred_by_staff_info && [Users, "Brought in by", member.referred_by_staff_info.name],
                ].filter(Boolean).map(([Icon, l, v]) => (
                  <Tile key={l} icon={Icon} label={l} value={v} />
                ))}
              </CardContent>
            </Card>

          {/* Credit score + repayment track record + loan limit */}
          <CreditScoreCard member={member} canEdit={hasPermission("members.change")} onApplied={loadMember} />

            {!member.is_activated && member.missing_details?.length > 0 && (
              <div className="rounded-2xl border border-amber-300 bg-amber-50 dark:bg-amber-950/30 px-4 py-3 text-sm">
                <p className="font-semibold text-amber-800 dark:text-amber-300">Complete these details before activating</p>
                <p className="text-amber-800/90 dark:text-amber-200/90 mt-0.5">{member.missing_details.join(" · ")}</p>
              </div>
            )}

            <LocationCard member={member} canEdit={hasPermission("members.change")} onSaved={loadMember} />

            <div className={cn("grid gap-4 lg:grid-cols-2", member.registration_fee && "xl:grid-cols-3")}>
              <EmployerCard member={member} canEdit={hasPermission("members.change")} onSaved={loadMember} />
              <AccountManagerCard member={member} canEdit={hasPermission("members.change")} onSaved={loadMember} />
              {/* Registration fee — only when Settings → Financial charges one */}
              {member.registration_fee && (
                <RegistrationFeePanel memberId={member.id} sym={member.currency_symbol} memberLabel={memberLabel}
                  canEdit={hasPermission("members.change")} canReceive={hasPermission("members.registration_fee")}
                  onChanged={loadMember} />
              )}
            </div>

          {/* Migrated client */}
          {member.external_ref && (
            <Card className="border-border shadow-sm rounded-2xl overflow-hidden">
              <div className="flex items-center justify-between gap-2 px-4 py-3 border-b border-border bg-muted/70">
                <div className="flex items-center gap-2">
                  <DatabaseZap className="h-3.5 w-3.5 text-brand-primary" />
                  <p className="text-xs font-bold text-muted-foreground capitalize tracking-wide">Imported from Loandisk</p>
                </div>
                <Button variant="outline" size="sm" className="h-7 text-[11px]" onClick={() => setSourceOpen(true)}>Original record</Button>
              </div>
              <CardContent className="p-0">
                <Tile icon={DatabaseZap} label="Loandisk borrower id" value={member.external_ref} />
                {Object.entries(member.extra_fields || {}).map(([k, v]) => (
                  <div key={k}>
                    <div className="h-px bg-border mx-4" />
                    <Tile icon={DatabaseZap} label={k} value={String(v)} />
                  </div>
                ))}
              </CardContent>
              <SourceRecordDialog open={sourceOpen} onClose={() => setSourceOpen(false)} kind="member" id={member.id}
                title={`Original Loandisk record — ${member.full_name}`} />
            </Card>
          )}

            <OverdueStrategyCard member={member} onUpdated={setMember} />
          </div>
        )}

        {tab === "loans" && (
        <Card className="border-border shadow-sm rounded-2xl overflow-hidden">
          {member.loans?.length ? (
            <div className="overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow className="bg-brand-primary hover:bg-brand-primary border-b-0">
                    {["Reference", "Principal", "Outstanding", "Status"].map((h, i) => (
                      <TableHead key={h} className={cn("text-[10px] font-bold text-white capitalize tracking-wide h-10", i === 0 && "pl-5")}>{h}</TableHead>
                    ))}
                    <TableHead className="text-[10px] font-bold text-white capitalize tracking-wide h-10 text-right pr-5">Action</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {member.loans.map(loan => {
                    const outstanding = Number(loan.outstanding_balance || 0);
                    const openLoan = () => navigate(`/members/${member_id}/loans/${loan.id}/loan-detail`);
                    return (
                      <TableRow
                        key={loan.id}
                        className="cursor-pointer hover:bg-brand-primary/5 transition-colors"
                        onClick={openLoan}
                      >
                        <TableCell className="py-3 pl-5">
                          <span className="font-mono text-xs font-semibold text-brand-primary">{loan.application_ref}</span>
                        </TableCell>
                        <TableCell className="text-sm font-semibold text-foreground py-3">
                          {member.currency_symbol} {Number(loan.principal_amount||0).toLocaleString()}
                        </TableCell>
                        <TableCell className={cn("text-sm font-semibold py-3", outstanding > 0 ? "text-red-600" : "text-brand-primary")}>
                          {member.currency_symbol} {outstanding.toLocaleString()}
                        </TableCell>
                        <TableCell className="py-3">
                          <LoanStatusPill status={loan.display_status || loan.loan_status} subStatus={loan.sub_status} />
                        </TableCell>
                        <TableCell className="py-3 pr-5 text-right">
                          <Button
                            variant="ghost"
                            size="icon"
                            className="h-8 w-8 text-brand-primary dark:text-brand-secondary"
                            onClick={(e) => { e.stopPropagation(); openLoan(); }}
                            aria-label="View loan"
                            title="View loan"
                          >
                            <Eye className="h-4 w-4" />
                          </Button>
                        </TableCell>
                      </TableRow>
                    );
                  })}
                </TableBody>
              </Table>
            </div>
          ) : (
            <div className="py-12 flex flex-col items-center gap-2 text-center">
              <FileText className="mb-1 h-5 w-5 text-muted-foreground" />
              <p className="text-sm font-semibold text-muted-foreground">No loan history</p>
              <p className="text-xs text-muted-foreground">This client hasn't taken any loans yet.</p>
            </div>
          )}
        </Card>
        )}

        {tab === "guarantors" && (
          <PeopleList
            people={member.guarantors}
            icon={Users}
            empty="No guarantors on file."
            canEdit={hasPermission("members.change")}
            onAdd={() => navigate(`/members/${member_id}/update`)}
            fields={(g) => [
              [Phone, "Phone", g.phone_number],
              [UserIcon, "Relationship", g.relationship && humanize(g.relationship)],
              [UserIcon, "ID number", g.id_number],
              [MapPin, "Address", g.address],
            ]}
            docs={(g) => [
              { label: "ID document", url: g.id_document_url },
              { label: "Secondary document", url: g.secondary_document_url },
              { label: "Other document", url: g.other_document_url },
            ].filter((d) => d.url)}
          />
        )}

        {tab === "kin" && (
          <PeopleList
            people={member.next_of_kin}
            icon={HeartHandshake}
            empty="No next of kin on file."
            canEdit={hasPermission("members.change")}
            onAdd={() => navigate(`/members/${member_id}/update`)}
            fields={(k) => [
              [Phone, "Phone", k.phone_number],
              k.alt_phone && [Phone, "Second phone", k.alt_phone],
              [UserIcon, "Relationship", k.relationship && humanize(k.relationship)],
              [MapPin, "Address", k.address],
            ].filter(Boolean)}
            docs={(k) => (k.photo ? [{ label: "Photo", url: k.photo }] : [])}
          />
        )}

        {tab === "accounts" && (
          <MemberAccountsTab memberId={member.id} fmt={fmtAmount} fmtDate={fmtDate}
            canMove={hasPermission("reconciliation.reconcile")} />
        )}

        {tab === "notes" && (
          <NotesCard memberId={member.id} canEdit={hasPermission("members.change")} fmt={fmtAmount} fmtDate={fmtDate} />
        )}

        {tab === "documents" && (
          <div className="space-y-4">
            {/* KYC documents from registration */}
            <Card className="border-border shadow-sm rounded-2xl overflow-hidden">
              <div className="flex items-center gap-2 px-4 py-3 border-b border-border bg-muted/70">
                <FileText className="h-3.5 w-3.5 text-brand-primary" />
                <p className="text-xs font-bold text-muted-foreground capitalize tracking-wide">KYC documents</p>
              </div>
              <CardContent className="p-3 grid grid-cols-3 gap-2.5">
                {[
                  // Older clients have one ID upload (identification_document) — show it as the front.
                  { label: "ID Front",      url: member.id_document_front || member.identification_document },
                  { label: "ID Back",       url: member.id_document_back },
                  { label: "Profile Photo", url: member.profile_picture },
                ].map(doc => {
                  const url = doc.url;
                  return (
                    <div
                      key={doc.label}
                      className={cn(
                        "group flex flex-col items-center justify-center gap-1.5 rounded-xl border py-4 transition-all text-center",
                        url
                          ? "border-brand-primary/20 bg-brand-primary/3 hover:bg-brand-primary/8"
                          : "border-border bg-muted opacity-50",
                      )}
                    >
                      <FileText className={cn("h-5 w-5", url ? "text-brand-primary" : "text-muted-foreground")} />
                      <span className="text-[10px] font-semibold text-muted-foreground leading-tight">{doc.label}</span>
                      {url ? (
                        <div className="flex items-center gap-2 mt-0.5">
                          <button
                            type="button"
                            onClick={() => viewDocument(url)}
                            className="text-[10px] text-brand-primary flex items-center gap-0.5 hover:underline"
                            title="View"
                          >
                            <ExternalLink className="h-2.5 w-2.5" />View
                          </button>
                          <button
                            type="button"
                            onClick={() => downloadDocument(url, `${(member.full_name || "client").replace(/\s+/g, "_")}_${doc.label.replace(/\s+/g, "_")}`)}
                            className="text-[10px] text-muted-foreground hover:text-brand-primary flex items-center gap-0.5"
                            title="Download"
                          >
                            <Download className="h-2.5 w-2.5" />
                          </button>
                          <button
                            type="button"
                            onClick={() => printDocument(url, doc.label)}
                            className="text-[10px] text-muted-foreground hover:text-brand-primary flex items-center gap-0.5"
                            title="Print"
                          >
                            <Printer className="h-2.5 w-2.5" />
                          </button>
                        </div>
                      ) : (
                        <span className="text-[10px] text-muted-foreground">Not uploaded</span>
                      )}
                    </div>
                  );
                })}
              </CardContent>
            </Card>
            <DocumentsCard memberId={member.id} canEdit={hasPermission("members.change")} fmtDate={fmtDate} />
          </div>
        )}


      </div>
    </div>
  );
}

// ─── Guarantors / next of kin ─────────────────────────────────────────────────
const humanize = (v) => String(v).replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase());

function PeopleList({ people = [], icon: Icon, empty, canEdit, onAdd, fields, docs }) {
  if (!people?.length) {
    return (
      <Card className="border-border shadow-sm rounded-2xl">
        <CardContent className="py-12 flex flex-col items-center gap-3 text-center">
          <Icon className="h-6 w-6 text-muted-foreground" />
          <p className="text-sm text-muted-foreground">{empty}</p>
          {canEdit && (
            <Button size="sm" variant="outline" className="h-8 text-xs" onClick={onAdd}>
              <Pencil className="h-3.5 w-3.5 mr-1.5" /> Add in Edit client
            </Button>
          )}
        </CardContent>
      </Card>
    );
  }
  return (
    <div className="space-y-4">
      {people.map((p) => {
        const files = docs ? docs(p) : [];
        return (
          <Card key={p.id} className="border-border shadow-sm rounded-2xl overflow-hidden">
            <div className="flex items-center gap-2 px-4 py-3 border-b border-border bg-muted/70">
              <Icon className="h-3.5 w-3.5 text-brand-primary" />
              <p className="text-sm font-bold text-foreground">{p.full_name}</p>
              {p.is_primary && <span className="text-[11px] font-semibold text-brand-primary">· Primary</span>}
            </div>
            <CardContent className="p-0 grid sm:grid-cols-2 lg:grid-cols-4">
              {fields(p).map(([FIcon, l, v]) => <Tile key={l} icon={FIcon} label={l} value={v} />)}
            </CardContent>
            {files.length > 0 && (
              <div className="flex flex-wrap gap-4 px-4 py-3 border-t border-border">
                {files.map((d) => (
                  <div key={d.label} className="flex items-center gap-2 text-xs">
                    <button type="button" onClick={() => viewDocument(d.url)} className="flex items-center gap-1 text-brand-primary hover:underline">
                      <FileText className="h-3.5 w-3.5" />{d.label}
                    </button>
                    <button type="button" onClick={() => downloadDocument(d.url, `${p.full_name}_${d.label.replace(/\s+/g, "_")}`)}
                      className="text-muted-foreground hover:text-brand-primary" title="Download">
                      <Download className="h-3.5 w-3.5" />
                    </button>
                    <button type="button" onClick={() => printDocument(d.url, `${p.full_name} — ${d.label}`)}
                      className="text-muted-foreground hover:text-brand-primary" title="Print">
                      <Printer className="h-3.5 w-3.5" />
                    </button>
                  </div>
                ))}
              </div>
            )}
          </Card>
        );
      })}
    </div>
  );
}

// ─── Tile row ─────────────────────────────────────────────────────────────────
function Tile({ icon: Icon, label, value }) {
  return (
    <div className="flex items-center gap-3 px-4 py-3">
      <Icon className="h-3.5 w-3.5 text-muted-foreground shrink-0" />
      <div className="flex-1 min-w-0">
        <p className="text-[10px] font-semibold text-muted-foreground capitalize tracking-wide">{label}</p>
        <p className="text-sm font-semibold text-foreground truncate mt-0.5">{value || <span className="text-muted-foreground font-normal italic text-xs">Not set</span>}</p>
      </div>
    </div>
  );
}