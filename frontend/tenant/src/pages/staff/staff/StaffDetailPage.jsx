import { apiErrorMessage } from "@/utils/apiError";
import React, { useState, useEffect } from "react";
import { useCurrency } from "@/hooks/useCurrency";
import { useNavigate, useParams } from "react-router-dom";
import StaffService from "@/services/api/StaffService";
import OfficerTargetDialog from "@/components/staff/OfficerTargetDialog";
import { usePermissions } from "@/hooks/permissions/usePermissions";
import { useFeatures } from "@/contexts/features/FeaturesContext";
import LoanService from "@/services/api/LoanService";
import MemberService from "@/services/api/MemberService";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Avatar, AvatarFallback, AvatarImage } from "@/components/ui/avatar";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import {
  User,
  Users,
  Mail,
  Phone,
  Briefcase,
  Building,
  Shield,
  ShieldCheck,
  Calendar,
  Edit,
  Trash2,
  ArrowLeft,
  Loader2,
  CheckCircle2,
  AlertCircle,
  UserCog,
  Ban,
  IdCard,
  Clock,
  Mail as MailIcon,
  TrendingUp,
  Wallet,
  AlertTriangle,
  MoreVertical,
  UserMinus,
  UserCheck,
  Target,
  MapPin,
  CalendarDays,
  FileText,
  KeyRound,
  Lock,
  ExternalLink,
  BadgeCheck,
  BadgeX,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { DetailTabs, useTabParam } from "@/components/detail/DetailTabs";
import WorkingHoursCard from "./WorkingHoursCard";

const ROLE_CONFIG = {
  business_admin: { label: "Business Admin", className: "bg-brand-primary/10 text-brand-primary border-brand-primary/20", icon: Shield },
  credit_admin: { label: "Credit Admin", className: "bg-emerald-100 text-emerald-700 border-emerald-200", icon: ShieldCheck },
  branch_manager: { label: "Branch Manager", className: "bg-blue-100 text-blue-700 border-blue-200", icon: Building },
  loan_officer:   { label: "Loan Officer",   className: "bg-green-100 text-green-700 border-green-200", icon: Briefcase },
  agent:          { label: "Field Agent",    className: "bg-brand-primary/10 text-brand-primary border-brand-primary/20", icon: MapPin },
  auditor:        { label: "Auditor",        className: "bg-orange-100 text-orange-700 border-orange-200", icon: UserCog },
  investor:       { label: "Investor",       className: "bg-teal-100 text-teal-700 border-teal-200", icon: User },
};

const LOAN_STATUS_BADGE = {
  Pending:   "bg-amber-100 text-amber-700 border-amber-200",
  Approved:  "bg-blue-100 text-blue-700 border-blue-200",
  Disbursing:"bg-blue-100 text-blue-700 border-blue-200",
  Disbursed: "bg-brand-primary/10 text-brand-primary border-brand-primary/20",
  Active:    "bg-brand-primary/10 text-brand-primary border-brand-primary/20",
  Rejected:  "bg-red-100 text-red-700 border-red-200",
  Closed:    "bg-muted text-muted-foreground border-border",
  Disbursement_Failed: "bg-red-100 text-red-700 border-red-200",
};

const apiError = (err, fallback) => err?.response?.data?.detail
  || Object.values(err?.response?.data || {}).flat().find((v) => typeof v === "string")
  || fallback;

function fmtDate(dt, opts) {
  if (!dt) return "—";
  try {
    return new Date(dt).toLocaleDateString("en-US", opts || { month: "short", day: "numeric", year: "numeric" });
  } catch {
    return "—";
  }
}

function formatMoney(amount, sym = "USh") {
  if (amount === null || amount === undefined) return "—";
  const n = Number(amount);
  if (Number.isNaN(n)) return "—";
  return `${sym} ${n.toLocaleString("en-US", { minimumFractionDigits: 0, maximumFractionDigits: 0 })}`;
}

const isPdfUrl = (url) => /\.pdf($|\?)/i.test(url || "");

function ageFrom(dob) {
  if (!dob) return null;
  const birth = new Date(dob);
  const now = new Date();
  let age = now.getFullYear() - birth.getFullYear();
  const m = now.getMonth() - birth.getMonth();
  if (m < 0 || (m === 0 && now.getDate() < birth.getDate())) age -= 1;
  return age;
}

// Shown wherever a detail is missing — reads better than a bare dash.
const NotSet = () => <span className="text-xs italic text-muted-foreground">Not set</span>;

function DetailField({ label, icon: Icon, children }) {
  return (
    <div className="space-y-1">
      <p className="text-xs font-medium text-muted-foreground capitalize tracking-wide">{label}</p>
      <div className="flex items-center gap-2">
        <Icon className="h-4 w-4 shrink-0 text-muted-foreground" />
        <div className="text-sm text-foreground">{children}</div>
      </div>
    </div>
  );
}

function IdDocument({ label, url }) {
  if (!url) {
    return (
      <div className="flex aspect-[1.6] flex-col items-center justify-center gap-1 rounded-lg border border-dashed border-border bg-muted/30 text-muted-foreground">
        <IdCard className="h-6 w-6" />
        <span className="text-xs">{label} not uploaded</span>
      </div>
    );
  }
  return (
    <a
      href={url}
      target="_blank"
      rel="noreferrer"
      className="group relative block aspect-[1.6] overflow-hidden rounded-lg border border-border bg-muted"
    >
      {isPdfUrl(url) ? (
        <div className="flex h-full flex-col items-center justify-center gap-1 text-muted-foreground">
          <FileText className="h-7 w-7" />
          <span className="text-xs">PDF</span>
        </div>
      ) : (
        <img src={url} alt={label} className="h-full w-full object-cover" />
      )}
      <span className="absolute inset-x-0 bottom-0 flex items-center justify-between bg-black/55 px-2 py-1 text-[11px] font-medium text-white">
        {label}
        <ExternalLink className="h-3 w-3 opacity-70 group-hover:opacity-100" />
      </span>
    </a>
  );
}

function StatBlock({ label, value, icon: Icon, tone = "default" }) {
  const toneClass = {
    default: "text-foreground",
    danger: "text-red-600",
    brand: "text-brand-primary",
  }[tone];
  return (
    <div className="flex items-center gap-3 rounded-lg border border-border bg-card px-4 py-3">
      <Icon className="h-4 w-4 shrink-0 text-brand-primary" />
      <div className="min-w-0">
        <p className="text-xs font-medium text-muted-foreground capitalize tracking-wide">{label}</p>
        <p className={cn("text-lg font-bold tabular-nums", toneClass)}>{value}</p>
      </div>
    </div>
  );
}

function CollectionTargetBlock({ cp, fmt, onEdit }) {
  const rate = Number(cp.collection_rate ?? 0);
  const pct = Math.min(rate, 100);
  const barColor = rate >= 100 ? "bg-brand-primary" : rate >= 50 ? "bg-amber-500" : "bg-red-500";
  const monthLabel = cp.month
    ? new Date(`${cp.month}-01T00:00:00`).toLocaleDateString("en-US", { month: "long", year: "numeric" })
    : "";
  const source = cp.target_source === "personal" ? "Own target"
    : cp.target_source === "none" ? "No target set" : "Share of the organisation target";

  const stats = [
    { label: "Target",             value: fmt(cp.target_amount) },
    { label: "Collected",          value: fmt(cp.collected_amount), tone: "text-brand-primary dark:text-brand-secondary" },
    { label: "Pending",            value: fmt(cp.pending_amount),   tone: "text-amber-600 dark:text-amber-400" },
    { label: "Expected this month", value: fmt(cp.expected) },
    { label: "Paid of expected",   value: fmt(cp.expected_paid),    tone: "text-brand-primary dark:text-brand-secondary" },
    { label: "Collection rate",    value: `${Number(cp.expected_rate ?? 0).toFixed(1)}%` },
  ];

  return (
    <div className="overflow-hidden rounded-xl border border-border bg-card shadow-sm">
      {/* Header */}
      <div className="flex items-center justify-between gap-3 bg-brand-primary px-5 py-3">
        <div className="flex items-center gap-2">
          <Target className="h-4 w-4 text-white/80" />
          <p className="text-sm font-semibold text-white">Collection target · {monthLabel}</p>
        </div>
        <div className="flex items-center gap-2">
          {onEdit && (
            <button type="button" onClick={onEdit}
                    className="inline-flex h-7 items-center gap-1 rounded-md border border-white/25 px-2.5 text-xs font-semibold text-white transition-colors hover:bg-white/10">
              <Target className="h-3 w-3" /> Set target
            </button>
          )}
          <span className="rounded-md bg-white px-2 py-0.5 text-xs font-bold tabular-nums text-brand-primary">
            {rate.toFixed(0)}%
          </span>
        </div>
      </div>

      {/* Progress */}
      <div className="space-y-2 px-5 pb-4 pt-5">
        <div className="flex items-end justify-between gap-3">
          <div>
            <p className="text-2xl font-bold tabular-nums leading-none text-foreground">{fmt(cp.collected_amount)}</p>
            <p className="mt-1 text-xs text-muted-foreground">collected of {fmt(cp.target_amount)}</p>
          </div>
          <span className="rounded-full bg-muted px-2.5 py-0.5 text-[11px] font-medium text-muted-foreground">{source}</span>
        </div>
        <div className="h-2 w-full overflow-hidden rounded-full bg-muted">
          <div className={cn("h-full rounded-full transition-all", barColor)} style={{ width: `${pct}%` }} />
        </div>
      </div>

      {/* Figures */}
      <div className="grid grid-cols-2 gap-px border-y border-border bg-border sm:grid-cols-3">
        {stats.map((s) => (
          <div key={s.label} className="bg-card px-5 py-3">
            <p className="text-[11px] font-medium text-muted-foreground">{s.label}</p>
            <p className={cn("mt-0.5 text-sm font-bold tabular-nums", s.tone || "text-foreground")}>{s.value}</p>
          </div>
        ))}
      </div>

      <div className="flex items-center justify-between gap-3 px-5 py-3 text-sm">
        <span className="text-muted-foreground">New clients (first loan) this month</span>
        <span className="font-bold tabular-nums text-foreground">
          {cp.new_clients ?? 0}
          {cp.new_clients_target != null && <span className="font-normal text-muted-foreground"> of {cp.new_clients_target}</span>}
        </span>
      </div>

      {/* Trend */}
      {cp.trend?.length > 0 && (
        <div className="border-t border-border px-5 py-4">
          <p className="mb-3 text-[11px] font-semibold capitalize text-muted-foreground">Last 6 months</p>
          <div className="grid grid-cols-6 gap-3">
            {cp.trend.map((t) => {
              const tRate = Number(t.collection_rate ?? 0);
              const tColor = tRate >= 100 ? "bg-brand-primary" : tRate >= 50 ? "bg-amber-500" : tRate > 0 ? "bg-red-500" : "bg-transparent";
              const tLabel = new Date(`${t.month}-01T00:00:00`).toLocaleDateString("en-US", { month: "short" });
              return (
                <div key={t.month} className="flex flex-col items-center gap-1.5">
                  <span className="text-[10px] font-semibold tabular-nums text-muted-foreground">{tRate > 0 ? `${tRate.toFixed(0)}%` : "–"}</span>
                  <div className="flex h-16 w-full max-w-[44px] items-end overflow-hidden rounded-md bg-muted/60">
                    <div className={cn("w-full rounded-md transition-all", tColor)} style={{ height: `${tRate > 0 ? Math.max(Math.min(tRate, 100), 6) : 0}%` }} />
                  </div>
                  <span className="text-[11px] font-medium text-muted-foreground">{tLabel}</span>
                </div>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}

export default function StaffDetailPage() {
  const { sym } = useCurrency();
  const fmtMoney = (amount) => formatMoney(amount, sym);
  const { id } = useParams();
  const navigate = useNavigate();

  const [staff, setStaff] = useState(null);
  const [loading, setLoading] = useState(true);
  const [deleteDialog, setDeleteDialog] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [resendDialog, setResendDialog] = useState(false);
  const [resending, setResending] = useState(false);
  const [suspendDialog, setSuspendDialog] = useState(false);
  const [suspending, setSuspending] = useState(false);
  const [togglingLogin, setTogglingLogin] = useState(false);
  const [permOptions, setPermOptions] = useState(null);
  const { isFeatureEnabled } = useFeatures();
  const [tab, setTab] = useTabParam("overview");
  const [toast, setToast] = useState(null);

  const [performance, setPerformance] = useState(null);
  const [targetDialog, setTargetDialog] = useState(false);
  const { hasPermission } = usePermissions();
  const canSetTargets = hasPermission("targets.change");
  const [clients, setClients] = useState(null);   // { results, count } — clients this staff member looks after
  const [performanceLoading, setPerformanceLoading] = useState(false);
  const [officers, setOfficers] = useState([]);
  const [reassignLoading, setReassignLoading] = useState(null); // loan id being actioned

  const showToast = (type, message) => {
    setToast({ type, message });
    setTimeout(() => setToast(null), type === "error" ? 10000 : 5000);
  };

  useEffect(() => {
    loadStaffData();
  }, [id]);

  // Clients this staff member is account manager for.
  useEffect(() => {
    if (!staff?.tenant_user_id) return;
    MemberService.listMembers({ account_manager: staff.tenant_user_id, page_size: 50 })
      .then((d) => setClients({ results: d?.results ?? d ?? [], count: d?.count ?? (d?.results ?? d ?? []).length }))
      .catch(() => setClients({ results: [], count: 0 }));
  }, [staff?.tenant_user_id]);

  useEffect(() => {
    StaffService.getPermissionOptions()
      .then(setPermOptions)
      .catch((err) => console.error("Could not load permission options", err));
  }, []);

  useEffect(() => {
    // Any staff member can have a target, so every role loads performance.
    if (staff?.role && staff.role !== "member") loadPerformance();
    if (staff?.role && staff.role !== "member") {   // loans can be assigned to any staff member
      StaffService.getLoanOfficers()
        .then((data) => setOfficers(data?.results ?? data ?? []))
        .catch(() => {});
    }
  }, [staff?.role]);

  const loadStaffData = async () => {
    setLoading(true);
    try {
      const data = await StaffService.getStaff(id);
      setStaff(data);
    } catch (err) {
      console.error("Failed to load staff data:", err);
      showToast("error", apiErrorMessage(err, "Failed to load staff details"));
      setTimeout(() => navigate("/staff"), 2000);
    } finally {
      setLoading(false);
    }
  };

  const loadPerformance = async () => {
    setPerformanceLoading(true);
    try {
      const data = await StaffService.getPerformance(id);
      setPerformance(data);
    } catch (err) {
      console.error("Failed to load staff performance:", err);
    } finally {
      setPerformanceLoading(false);
    }
  };

  const handleDelete = async () => {
    setDeleting(true);
    try {
      const res = await StaffService.deleteStaff(id);
      showToast("success", res?.detail || "Staff member deleted successfully");
      setTimeout(() => navigate("/staff"), 1500);
    } catch (err) {
      console.error("Failed to delete staff:", err);
      showToast("error", apiError(err, "Failed to delete staff member"));
      setDeleteDialog(false);
    } finally {
      setDeleting(false);
    }
  };

  const handleResendCredentials = async () => {
    setResending(true);
    try {
      await StaffService.resendCredentials(id);
      showToast("success", `New credentials sent to ${staff.first_name}.`);
      setResendDialog(false);
    } catch (err) {
      console.error("Failed to resend credentials:", err);
      showToast("error", apiError(err, "Failed to resend credentials"));
    } finally {
      setResending(false);
    }
  };

  const handleToggleSuspend = async () => {
    const suspend = !staff.is_suspended;
    setSuspending(true);
    try {
      const updated = await StaffService.toggleSuspend(id, { is_suspended: suspend });
      setStaff((prev) => ({ ...prev, ...updated }));
      showToast("success", suspend
        ? `${staff.first_name} has been suspended and can no longer log in.`
        : `${staff.first_name} has been reactivated.`);
      setSuspendDialog(false);
    } catch (err) {
      console.error("Failed to change suspension:", err);
      const data = err?.response?.data;
      showToast("error", [].concat(data?.is_suspended || [])[0] || apiError(err, "Failed to update account status"));
    } finally {
      setSuspending(false);
    }
  };

  // Sign-in only (web and app). Unlike suspension the account stays active:
  // loans, payroll and commissions carry on.
  const handleToggleLogin = async () => {
    const enable = staff.login_enabled === false;
    setTogglingLogin(true);
    try {
      const updated = await StaffService.toggleSuspend(id, { login_enabled: enable });
      setStaff((prev) => ({ ...prev, ...updated }));
      showToast("success", enable
        ? `${staff.first_name} can sign in again.`
        : `${staff.first_name} can no longer sign in to the web or the app. Their account is otherwise unchanged.`);
    } catch (err) {
      console.error("Failed to change sign-in:", err);
      const data = err?.response?.data;
      showToast("error", [].concat(data?.login_enabled || [])[0] || apiError(err, "Failed to change sign-in"));
    } finally {
      setTogglingLogin(false);
    }
  };

  const handleUnassign = async (loanId) => {
    setReassignLoading(loanId);
    try {
      await LoanService.assignOfficer(loanId, null);
      showToast("success", "Loan unassigned.");
      loadPerformance();
    } catch (err) {
      console.error("Failed to unassign loan:", err);
      showToast("error", apiErrorMessage(err, "Failed to unassign loan"));
    } finally {
      setReassignLoading(null);
    }
  };

  const handleReassign = async (loanId, officerId) => {
    setReassignLoading(loanId);
    try {
      await LoanService.assignOfficer(loanId, officerId);
      showToast("success", "Loan reassigned.");
      loadPerformance();
    } catch (err) {
      console.error("Failed to reassign loan:", err);
      showToast("error", apiErrorMessage(err, "Failed to reassign loan"));
    } finally {
      setReassignLoading(null);
    }
  };

  const getStatusBadge = (isSuspended) => (
    isSuspended
      ? <span className="text-sm font-semibold text-red-600">Suspended</span>
      : <span className="text-sm font-semibold text-brand-primary">Active</span>
  );

  if (loading) {
    return (
      <div className="flex h-[60vh] flex-col items-center justify-center">
        <Loader2 className="h-8 w-8 animate-spin text-brand-primary mb-3" />
        <span className="text-sm text-muted-foreground">Loading staff details...</span>
      </div>
    );
  }

  if (!staff) {
    return (
      <div className="flex h-[60vh] flex-col items-center justify-center">
        <AlertCircle className="h-12 w-12 text-muted-foreground mb-3" />
        <p className="text-muted-foreground">Staff member not found</p>
      </div>
    );
  }

  // Every loan officer gets the tab, so an admin can give them a target even before there is one.
  const hasTarget = Boolean(performance?.collection_performance);

  return (
    <div className="min-h-screen bg-background p-6">
      {/* Toast */}
      {toast && (
        <div className="fixed top-4 right-4 z-[100] animate-in slide-in-from-top-5">
          <Alert className={cn(
            "flex items-center gap-3 shadow-lg border-l-4",
            toast.type === "success"
              ? "bg-card border-l-brand-primary"
              : "bg-card border-l-red-500"
          )}>
            {toast.type === "success" ? (
              <CheckCircle2 className="h-5 w-5 text-brand-primary" />
            ) : (
              <AlertCircle className="h-5 w-5 text-red-600" />
            )}
            <AlertDescription>{toast.message}</AlertDescription>
          </Alert>
        </div>
      )}

      <div className="max-w-4xl mx-auto space-y-6">
        {/* Header: back, who this is, actions */}
        <div className="space-y-3">
          <Button variant="ghost" size="sm" className="-ml-2 text-muted-foreground" onClick={() => navigate("/staff")}>
            <ArrowLeft className="h-4 w-4 mr-1.5" /> Staff
          </Button>
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div className="flex min-w-0 items-center gap-4">
              <Avatar className="h-14 w-14 shrink-0">
                <AvatarImage src={staff.profile_picture} />
                <AvatarFallback className="bg-muted text-brand-primary dark:text-brand-secondary">
                  <User className="h-6 w-6" />
                </AvatarFallback>
              </Avatar>
              <div className="min-w-0">
                <div>
                  {/* Same as the client and profile pages: a verified tick for an
                      active account; a suspended one just says so. */}
                  <h2 className="flex items-center gap-1.5 text-xl font-bold text-foreground">
                    {staff.full_name || `${staff.first_name ?? ""} ${staff.middle_name ?? ""} ${staff.last_name ?? ""}`}
                    {staff.is_suspended
                      ? <BadgeX className="h-6 w-6 shrink-0 fill-red-600 text-white" aria-label="Suspended" />
                      : <BadgeCheck className="h-6 w-6 shrink-0 fill-brand-primary text-white" aria-label="Active" />}
                    {!staff.is_suspended && staff.login_enabled === false && (
                      <span className="inline-flex items-center gap-1 text-xs font-semibold text-amber-700 dark:text-amber-400">
                        <Lock className="h-3.5 w-3.5" /> Sign-in off
                      </span>
                    )}
                  </h2>
                  <p className="text-muted-foreground mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
                    <span className="font-semibold text-brand-primary">
                      {ROLE_CONFIG[staff.role]?.label || staff.role_display || "—"}
                    </span>
                    {staff.branch_name && (
                      <span className="inline-flex items-center gap-1">
                        <Building className="h-3.5 w-3.5" />{staff.branch_name}
                      </span>
                    )}
                    {staff.employee_id && (
                      <span className="inline-flex items-center gap-1 font-mono text-xs">
                        <IdCard className="h-3.5 w-3.5" />{staff.employee_id}
                      </span>
                    )}
                  </p>
                </div>
              </div>
            </div>
            {staff.can_manage === false ? (
              <p className="flex items-center gap-2 text-xs text-muted-foreground">
                <Lock className="h-3.5 w-3.5" />
                View only. Changing another admin needs the "Manage other admins" right.
              </p>
            ) : (
            <div className="flex items-center gap-2">
              <Button variant="outline" onClick={() => setResendDialog(true)} className="h-9">
                <MailIcon className="h-4 w-4 mr-2" /> Resend credentials
              </Button>
              <Button onClick={() => navigate(`/staff/${id}/update`)}
                className="h-9 bg-brand-primary hover:bg-brand-primary/90 text-white">
                <Edit className="h-4 w-4 mr-2" /> Edit
              </Button>
              <DropdownMenu>
                <DropdownMenuTrigger asChild>
                  <Button variant="outline" size="icon" className="h-9 w-9" aria-label="More actions">
                    <MoreVertical className="h-4 w-4" />
                  </Button>
                </DropdownMenuTrigger>
                <DropdownMenuContent align="end" className="w-48">
                  <DropdownMenuItem onClick={handleToggleLogin} disabled={togglingLogin}
                    className={staff.login_enabled === false ? "text-brand-primary" : "text-amber-700 dark:text-amber-400"}>
                    {staff.login_enabled === false ? <KeyRound className="h-4 w-4 mr-2" /> : <Lock className="h-4 w-4 mr-2" />}
                    {staff.login_enabled === false ? "Allow sign-in" : "Turn off sign-in"}
                  </DropdownMenuItem>
                  <DropdownMenuItem onClick={() => setSuspendDialog(true)}
                    className={staff.is_suspended ? "text-brand-primary" : "text-amber-700 dark:text-amber-400"}>
                    {staff.is_suspended ? <UserCheck className="h-4 w-4 mr-2" /> : <Ban className="h-4 w-4 mr-2" />}
                    {staff.is_suspended ? "Reactivate" : "Suspend"}
                  </DropdownMenuItem>
                  <DropdownMenuItem onClick={() => setDeleteDialog(true)} className="text-red-600 focus:text-red-700">
                    <Trash2 className="h-4 w-4 mr-2" /> Delete
                  </DropdownMenuItem>
                </DropdownMenuContent>
              </DropdownMenu>
            </div>
            )}
          </div>
        </div>

        <DetailTabs
          value={tab}
          onChange={setTab}
          tabs={[
            { key: "overview", label: "Overview", icon: User },
            { key: "identity", label: "Identity", icon: IdCard },
            { key: "clients", label: "Clients", icon: Users, count: clients?.count },
            hasTarget && { key: "targets", label: "Targets", icon: Target },
            staff.role === "loan_officer" && { key: "performance", label: "Performance", icon: TrendingUp },
            { key: "permissions", label: "Permissions", icon: KeyRound },
          ]}
        />

        {tab === "overview" && (
          <div className="space-y-6">
          {/* Contact Information */}
          <Card className="overflow-hidden border-border shadow-sm">
            <CardHeader className="bg-brand-primary px-5 py-3">
              <CardTitle className="flex items-center gap-2 text-sm font-semibold text-white">
                <Phone className="h-4 w-4 text-white/80" />
                Contact Information
              </CardTitle>
            </CardHeader>
            <CardContent className="pt-4 space-y-4">
              <div className="space-y-1">
                <p className="text-xs font-medium text-muted-foreground capitalize tracking-wide">
                  Phone Number
                </p>
                <div className="flex items-center gap-2">
                  <Phone className="h-4 w-4 text-muted-foreground" />
                  <p className="text-sm text-foreground font-medium">
                    {staff.phone_number || <NotSet />}
                  </p>
                </div>
              </div>

              <div className="space-y-1">
                <p className="text-xs font-medium text-muted-foreground capitalize tracking-wide">
                  Email Address
                </p>
                <div className="flex items-center gap-2">
                  <Mail className="h-4 w-4 text-muted-foreground" />
                  <p className="text-sm text-foreground">{staff.email || <NotSet />}</p>
                </div>
              </div>

              <div className="grid grid-cols-2 gap-4">
                {[["Town", staff.town], ["District", staff.district], ["County / Municipality", staff.county],
                  ["Sub-county / Division", staff.sub_county], ["Parish / Ward", staff.parish], ["Village / Cell", staff.village]]
                  .filter(([label, v]) => v || label === "Town" && !staff.district)
                  .map(([label, v]) => (
                    <DetailField key={label} label={label} icon={MapPin}>{v || <NotSet />}</DetailField>
                  ))}
                <DetailField label="Landmark" icon={MapPin}>
                  {staff.landmark || <NotSet />}
                </DetailField>
              </div>
            </CardContent>
          </Card>

          {/* Role & Department */}
          <Card className="overflow-hidden border-border shadow-sm">
            <CardHeader className="bg-brand-primary px-5 py-3">
              <CardTitle className="flex items-center gap-2 text-sm font-semibold text-white">
                <Building className="h-4 w-4 text-white/80" />
                Role & Department
              </CardTitle>
            </CardHeader>
            <CardContent className="pt-4 space-y-4">
              <div className="space-y-1">
                <p className="text-xs font-medium text-muted-foreground capitalize tracking-wide">
                  Job Title
                </p>
                <div className="flex items-center gap-2">
                  <Briefcase className="h-4 w-4 text-muted-foreground" />
                  <p className="text-sm text-foreground font-medium">
                    {staff.job_title || <NotSet />}
                  </p>
                </div>
              </div>

              <div className="space-y-1">
                <p className="text-xs font-medium text-muted-foreground capitalize tracking-wide">
                  Department
                </p>
                <div className="flex items-center gap-2">
                  <Building className="h-4 w-4 text-muted-foreground" />
                  <p className="text-sm text-foreground">{staff.department || <NotSet />}</p>
                </div>
              </div>

              {staff.branch_name && (
                <div className="space-y-1">
                  <p className="text-xs font-medium text-muted-foreground capitalize tracking-wide">
                    Branch
                  </p>
                  <div className="flex items-center gap-2">
                    <Building className="h-4 w-4 text-muted-foreground" />
                    <p className="text-sm text-foreground">{staff.branch_name}</p>
                  </div>
                </div>
              )}
            </CardContent>
          </Card>

          <WorkingHoursCard staff={staff} staffId={id} canEdit={staff.can_manage !== false}
            onSaved={(updated) => setStaff((prev) => ({ ...prev, ...updated }))} showToast={showToast} />

          </div>
        )}

        {tab === "identity" && (
          <div className="space-y-6">
          {/* Identity & ID documents */}
          <Card className="overflow-hidden border-border shadow-sm">
            <CardHeader className="bg-brand-primary px-5 py-3">
              <CardTitle className="flex items-center gap-2 text-sm font-semibold text-white">
                <IdCard className="h-4 w-4 text-white/80" />
                Identity
              </CardTitle>
            </CardHeader>
            <CardContent className="pt-4">
              <div className="grid gap-6 md:grid-cols-[1fr_2fr]">
                <div className="space-y-4">
                  <DetailField label="National ID / Passport" icon={IdCard}>
                    {staff.id_number ? <span className="font-mono font-medium">{staff.id_number}</span> : <NotSet />}
                  </DetailField>
                  <DetailField label="Date of Birth" icon={CalendarDays}>
                    {staff.date_of_birth
                      ? <>{fmtDate(staff.date_of_birth)} <span className="text-muted-foreground">· {ageFrom(staff.date_of_birth)} yrs</span></>
                      : <NotSet />}
                  </DetailField>
                </div>
                <div className="grid grid-cols-2 gap-3">
                  <IdDocument label="ID front" url={staff.id_document_front} />
                  <IdDocument label="ID back" url={staff.id_document_back} />
                </div>
              </div>
            </CardContent>
          </Card>

          </div>
        )}

        {tab === "permissions" && (
          <div className="space-y-6">
          {/* Permissions */}
          <Card className="overflow-hidden border-border shadow-sm">
            <CardHeader className="flex-row items-center justify-between space-y-0 bg-brand-primary px-5 py-2.5">
              <div className="flex flex-1 items-center gap-2">
                <KeyRound className="h-4 w-4 text-white/80" />
                <span className="text-sm font-semibold text-white">Permissions</span>
                {staff.role !== "business_admin" && permOptions && (
                  <span className="text-xs text-white/70">
                    · {permOptions.modules.filter((m) => (staff.permissions?.[m.key] || []).length).length} of {permOptions.modules.length} areas
                  </span>
                )}
              </div>
              {staff.can_manage !== false && (
              <Button variant="ghost" size="sm" className="h-8 text-xs text-white hover:bg-white/10 hover:text-white" onClick={() => navigate(`/staff/${id}/update`)}>
                <Edit className="h-3.5 w-3.5 mr-1.5" /> Change
              </Button>
              )}
            </CardHeader>
            <>
            <CardContent className="pt-4">
              {staff.role === "business_admin" ? (
                <div className="space-y-3">
                  <p className="flex items-center gap-2 text-sm text-muted-foreground">
                    <Shield className="h-4 w-4 text-brand-primary dark:text-brand-secondary" />
                    Full access to every area, including staff and settings, except any admin right switched off below.
                  </p>
                  {(permOptions?.admin_rights || []).length > 0 && (
                    <div className="rounded-lg border border-border divide-y divide-border">
                      {permOptions.admin_rights.filter((r) => !r.feature || isFeatureEnabled(r.feature)).map((r) => {
                        const allowed = !(staff.admin_restrictions || []).includes(r.key);
                        return (
                          <div key={r.key} className="flex items-center justify-between gap-3 px-3 py-2.5">
                            <div className="min-w-0">
                              <p className="text-sm font-medium text-foreground">{r.label}</p>
                              <p className="text-xs text-muted-foreground">{r.description}</p>
                            </div>
                            <span className={cn("shrink-0 inline-flex items-center gap-1 text-xs font-semibold",
                              allowed ? "text-brand-primary dark:text-brand-secondary" : "text-muted-foreground")}>
                              {allowed ? <CheckCircle2 className="h-3.5 w-3.5" /> : <Lock className="h-3.5 w-3.5" />}
                              {allowed ? "Allowed" : "Off"}
                            </span>
                          </div>
                        );
                      })}
                    </div>
                  )}
                </div>
              ) : !permOptions ? (
                <Loader2 className="h-4 w-4 animate-spin text-muted-foreground" />
              ) : (
                <div className="grid gap-2 sm:grid-cols-2">
                  {permOptions.modules.map((m) => {
                    const granted = staff.permissions?.[m.key] || [];
                    const none = granted.length === 0;
                    return (
                      <div
                        key={m.key}
                        className={cn(
                          "rounded-lg border px-3 py-2.5",
                          none ? "border-dashed border-border" : "border-border bg-muted/30",
                        )}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <p className={cn("text-sm font-medium", none ? "text-muted-foreground" : "text-foreground")}>
                            {m.label}
                          </p>
                          {none ? (
                            <Lock className="h-3.5 w-3.5 text-muted-foreground" />
                          ) : granted.length === m.actions.length ? (
                            <Badge className="bg-brand-primary/10 text-brand-primary border-brand-primary/20 text-[10px]">Full</Badge>
                          ) : null}
                        </div>
                        {!none && granted.length < m.actions.length && (
                          <div className="mt-1.5 flex flex-wrap gap-1">
                            {m.actions.filter((a) => granted.includes(a.key)).map((a) => (
                              <span key={a.key} className="rounded bg-background px-1.5 py-0.5 text-[11px] text-muted-foreground ring-1 ring-border">
                                {a.label}
                              </span>
                            ))}
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}
            </CardContent>
            </>
          </Card>

          </div>
        )}

        {tab === "clients" && (
          <Card className="overflow-hidden border-border shadow-sm">
            {!clients ? (
              <div className="flex justify-center py-10"><Loader2 className="h-5 w-5 animate-spin text-brand-primary" /></div>
            ) : clients.results.length === 0 ? (
              <div className="flex flex-col items-center gap-2 py-10 text-center">
                <Users className="h-7 w-7 text-brand-primary dark:text-brand-secondary" />
                <p className="text-sm text-muted-foreground">No clients assigned to {staff.first_name || "this staff member"} yet.</p>
              </div>
            ) : (
              <>
                <div className="overflow-x-auto">
                  <Table>
                    <TableHeader>
                      <TableRow className="bg-brand-primary hover:bg-brand-primary">
                        <TableHead className="text-white">Client</TableHead>
                        <TableHead className="text-white">Phone</TableHead>
                        <TableHead className="text-white">Branch</TableHead>
                        <TableHead className="text-white">Status</TableHead>
                        <TableHead className="text-white">Joined</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {clients.results.map((m) => (
                        <TableRow key={m.id} className="cursor-pointer hover:bg-accent" onClick={() => navigate(`/members/${m.id}/detail`)}>
                          <TableCell>
                            <p className="font-medium text-brand-primary dark:text-brand-secondary">{m.full_name || "—"}</p>
                            {m.membership_number && <p className="font-mono text-[11px] text-muted-foreground">{m.membership_number}</p>}
                          </TableCell>
                          <TableCell className="text-sm">{m.phone_number || "—"}</TableCell>
                          <TableCell className="text-sm">{m.branch_name || "—"}</TableCell>
                          <TableCell>
                            <span className={cn("text-xs font-medium", m.is_activated ? "text-brand-primary dark:text-brand-secondary" : "text-muted-foreground")}>
                              {m.is_activated ? "Active" : "Not activated"}
                            </span>
                          </TableCell>
                          <TableCell className="text-xs text-muted-foreground">{fmtDate(m.created_at)}</TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </div>
                {clients.count > clients.results.length && (
                  <p className="border-t border-border px-4 py-2.5 text-xs text-muted-foreground">
                    Showing {clients.results.length} of {clients.count} clients.
                  </p>
                )}
              </>
            )}
          </Card>
        )}

        {tab === "targets" && hasTarget && (
          <CollectionTargetBlock
            cp={performance.collection_performance}
            fmt={fmtMoney}
            onEdit={canSetTargets ? () => setTargetDialog(true) : undefined}
          />
        )}
        {hasTarget && (
          <OfficerTargetDialog
            open={targetDialog}
            onOpenChange={setTargetDialog}
            officerId={performance.tenant_user_id}
            officerName={performance.full_name}
            month={performance.collection_performance.month}
            onSaved={() => loadPerformance()}
          />
        )}

        {tab === "performance" && staff.role === "loan_officer" && (
          <Card className="overflow-hidden border-border shadow-sm">
            <CardHeader className="bg-brand-primary px-5 py-3">
              <CardTitle className="flex items-center gap-2 text-sm font-semibold text-white">
                <TrendingUp className="h-4 w-4 text-white/80" />
                Loan Assignment Performance
              </CardTitle>
            </CardHeader>
            <CardContent className="pt-4 space-y-5">
              {performanceLoading ? (
                <div className="flex items-center justify-center py-8">
                  <Loader2 className="h-5 w-5 animate-spin text-brand-primary" />
                </div>
              ) : (
                <>
                  <div className="grid gap-3 grid-cols-2 md:grid-cols-4">
                    <StatBlock label="Total Assigned" value={performance?.stats?.total_assigned ?? 0} icon={Briefcase} tone="brand" />
                    <StatBlock label="Active" value={performance?.stats?.active ?? 0} icon={TrendingUp} />
                    <StatBlock label="Overdue" value={performance?.stats?.overdue ?? 0} icon={AlertTriangle} tone={performance?.stats?.overdue ? "danger" : "default"} />
                    <StatBlock label="Outstanding" value={fmtMoney(performance?.stats?.total_outstanding)} icon={Wallet} />
                  </div>

                  {!performance?.loans?.length ? (
                    <div className="flex flex-col items-center justify-center py-8 text-center">
                      <Briefcase className="h-8 w-8 text-muted-foreground mb-2" />
                      <p className="text-sm text-muted-foreground">No loans assigned to this officer yet.</p>
                    </div>
                  ) : (
                    <div className="overflow-x-auto rounded-lg border border-border">
                      <Table>
                        <TableHeader>
                          <TableRow className="hover:bg-transparent">
                            <TableHead className="text-xs px-3 py-2">Ref</TableHead>
                            <TableHead className="text-xs px-3 py-2">Client</TableHead>
                            <TableHead className="text-xs px-3 py-2">Status</TableHead>
                            <TableHead className="text-xs px-3 py-2 text-right">Principal</TableHead>
                            <TableHead className="text-xs px-3 py-2 text-right">Outstanding</TableHead>
                            <TableHead className="text-xs px-3 py-2">Applied</TableHead>
                            <TableHead className="text-xs px-3 py-2 text-right w-[60px]">Actions</TableHead>
                          </TableRow>
                        </TableHeader>
                        <TableBody>
                          {performance.loans.map((loan) => (
                            <TableRow key={loan.id} className="hover:bg-accent">
                              <TableCell className="px-3 py-2 font-mono text-xs">
                                <button
                                  className="text-brand-primary hover:underline"
                                  onClick={() => navigate(`/loan-applications/${loan.id}`)}
                                >
                                  {loan.application_ref || loan.id}
                                </button>
                              </TableCell>
                              <TableCell className="px-3 py-2 text-sm">{loan.applicant_name || "—"}</TableCell>
                              <TableCell className="px-3 py-2">
                                <Badge className={cn("text-xs", LOAN_STATUS_BADGE[loan.loan_status] || "bg-muted text-muted-foreground border-border")}>
                                  {loan.is_overdue ? "Overdue" : loan.loan_status?.replace(/_/g, " ")}
                                </Badge>
                              </TableCell>
                              <TableCell className="px-3 py-2 text-right text-sm tabular-nums">{fmtMoney(loan.principal_amount)}</TableCell>
                              <TableCell className="px-3 py-2 text-right text-sm tabular-nums">{fmtMoney(loan.outstanding_balance)}</TableCell>
                              <TableCell className="px-3 py-2 text-xs text-muted-foreground">{fmtDate(loan.application_date)}</TableCell>
                              <TableCell className="px-3 py-2">
                                <DropdownMenu>
                                  <DropdownMenuTrigger asChild>
                                    <Button variant="ghost" size="icon" className="h-7 w-7" disabled={reassignLoading === loan.id}>
                                      {reassignLoading === loan.id ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <MoreVertical className="h-3.5 w-3.5" />}
                                    </Button>
                                  </DropdownMenuTrigger>
                                  <DropdownMenuContent align="end" className="w-56">
                                    {officers
                                      .filter((o) => String(o.id) !== String(performance.tenant_user_id))
                                      .map((o) => (
                                        <DropdownMenuItem
                                          key={o.id}
                                          className="cursor-pointer"
                                          onClick={() => handleReassign(loan.id, o.id)}
                                        >
                                          <UserCheck className="h-4 w-4 mr-2 text-blue-600" />
                                          Reassign to {o.name}
                                        </DropdownMenuItem>
                                      ))}
                                    <DropdownMenuItem
                                      className="cursor-pointer text-red-600 focus:text-red-600"
                                      onClick={() => handleUnassign(loan.id)}
                                    >
                                      <UserMinus className="h-4 w-4 mr-2" />
                                      Unassign
                                    </DropdownMenuItem>
                                  </DropdownMenuContent>
                                </DropdownMenu>
                              </TableCell>
                            </TableRow>
                          ))}
                        </TableBody>
                      </Table>
                    </div>
                  )}
                </>
              )}
            </CardContent>
          </Card>
        )}
      </div>

      {/* Delete Confirmation Dialog */}
      <Dialog open={deleteDialog} onOpenChange={setDeleteDialog}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2 text-red-600">
              <AlertCircle className="h-5 w-5" />
              Delete Staff Member
            </DialogTitle>
            <DialogDescription>
              Are you sure you want to delete{" "}
              <strong>
                {staff.first_name} {staff.last_name}
              </strong>
              ? This action cannot be undone.
            </DialogDescription>
          </DialogHeader>

          <Alert className="bg-red-50 border-red-200">
            <AlertCircle className="h-4 w-4 text-red-600" />
            <AlertDescription className="text-red-800 text-sm">
              All data associated with this staff member will be permanently deleted.
            </AlertDescription>
          </Alert>

          <DialogFooter>
            <Button
              variant="outline"
              onClick={() => setDeleteDialog(false)}
              disabled={deleting}
            >
              Cancel
            </Button>
            <Button
              variant="destructive"
              onClick={handleDelete}
              disabled={deleting}
            >
              {deleting ? (
                <>
                  <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                  Deleting...
                </>
              ) : (
                <>
                  <Trash2 className="mr-2 h-4 w-4" />
                  Delete Staff
                </>
              )}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Suspend / Reactivate Dialog */}
      <Dialog open={suspendDialog} onOpenChange={(open) => !suspending && setSuspendDialog(open)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2">
              {staff.is_suspended
                ? <UserCheck className="h-5 w-5 text-brand-primary" />
                : <Ban className="h-5 w-5 text-amber-600" />}
              {staff.is_suspended ? "Reactivate account" : "Suspend account"}
            </DialogTitle>
            <DialogDescription>
              {staff.is_suspended ? (
                <><strong>{staff.first_name} {staff.last_name}</strong> will be able to log in again with their existing password and permissions.</>
              ) : (
                <><strong>{staff.first_name} {staff.last_name}</strong> will be logged out and blocked from signing in until reactivated. Nothing is deleted — their records, loans and permissions stay as they are.</>
              )}
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" onClick={() => setSuspendDialog(false)} disabled={suspending}>
              Cancel
            </Button>
            <Button
              onClick={handleToggleSuspend}
              disabled={suspending}
              className={staff.is_suspended
                ? "bg-brand-primary hover:bg-brand-primary/90 text-white"
                : "bg-amber-600 hover:bg-amber-700 text-white"}
            >
              {suspending ? (
                <><Loader2 className="mr-2 h-4 w-4 animate-spin" />Saving...</>
              ) : staff.is_suspended ? (
                <><UserCheck className="mr-2 h-4 w-4" />Reactivate</>
              ) : (
                <><Ban className="mr-2 h-4 w-4" />Suspend</>
              )}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Resend Credentials Dialog */}
      <Dialog open={resendDialog} onOpenChange={(open) => !resending && setResendDialog(open)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2">
              <MailIcon className="h-5 w-5 text-muted-foreground" />
              Resend Credentials
            </DialogTitle>
            <DialogDescription>
              Generate a new temporary password and send login credentials to{" "}
              <strong>{staff.first_name} {staff.last_name}</strong> via email and SMS.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" onClick={() => setResendDialog(false)} disabled={resending}>
              Cancel
            </Button>
            <Button
              onClick={handleResendCredentials}
              disabled={resending}
              className="bg-brand-primary hover:bg-brand-primary/90 text-white"
            >
              {resending ? (
                <><Loader2 className="mr-2 h-4 w-4 animate-spin" />Sending...</>
              ) : (
                <><MailIcon className="mr-2 h-4 w-4" />Send Credentials</>
              )}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
