import React, { useEffect, useState, useMemo, useRef } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import MemberService from "@/services/api/MemberService";
import StaffService from "@/services/api/StaffService";
import { useFeatures } from "@/contexts/features/FeaturesContext";
import { usePermissions } from "@/hooks/permissions/usePermissions";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Avatar, AvatarFallback, AvatarImage } from "@/components/ui/avatar";
import {
  Loader2, Eye, UserCheck, Search,
  AlertCircle, AlertTriangle, Check, Clock,
  Activity, CircleSlash, RefreshCw, CheckCircle2,
  Trash2, Users, UserPlus,
  ChevronLeft, ChevronRight,
  ChevronUp, ChevronDown, ChevronsUpDown,
  User, FileSpreadsheet, Link2,
  Mail, Smartphone, ShieldAlert, FileText, SquarePen, MoreHorizontal, ShieldCheck, Hourglass, MessageSquare,
} from "lucide-react";
import {
  DropdownMenu, DropdownMenuTrigger, DropdownMenuContent, DropdownMenuItem, DropdownMenuSeparator,
} from "@/components/ui/dropdown-menu";
import { cn } from "@/lib/utils";
import OrganizationSettingsService from "@/services/api/SettingsService";
import BulkUploadMembersDialog from "./BulkUploadMembersDialog";
import RegistrationLinkDialog from "./RegistrationLinkDialog";
import BulkActivateDialog from "./BulkActivateDialog";
import ExportMenu from "@/components/common/ExportMenu";
import { StatCard, StatGrid, SearchField, FilterSelect, ClearFilters, ListTitle } from "@/components/common/ListToolbar";
import { downloadBlob, today } from "@/lib/csv";

const SOURCE_OPTIONS = [
  { value: "All",         label: "All sources" },
  { value: "WEB_SELF",    label: "Web sign-ups" },
  { value: "USSD_SELF",   label: "USSD sign-ups" },
  { value: "BULK_IMPORT", label: "Bulk upload" },
  { value: "STAFF",       label: "Added by staff" },
];
const SOURCE_TAGS = { WEB_SELF: "Web sign-up", USSD_SELF: "USSD sign-up", MOBILE_SELF: "App sign-up", BULK_IMPORT: "Bulk upload", AGENT: "Field agent" };

// ── Minimal text-only status indicators ──────────────────────────────────────
const Dot = ({ color }) => (
  <span className={cn("inline-block h-1.5 w-1.5 rounded-full shrink-0", color)} />
);

const StatusChip = ({ children, dotColor, textColor }) => (
  <span className={cn("inline-flex items-center gap-1.5 text-xs font-medium", textColor)}>
    <Dot color={dotColor} />
    {children}
  </span>
);

// ── Confirm Modal ─────────────────────────────────────────────────────────────
function ConfirmModal({ open, title, description, confirmLabel = "Confirm", confirmClass = "", onConfirm, onCancel, loading, error }) {
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center">
      <div className="absolute inset-0 bg-black/40 backdrop-blur-sm" onClick={onCancel} />
      <div className="relative bg-card rounded-2xl shadow-2xl max-w-sm w-full mx-4 p-6 space-y-4 animate-in zoom-in-95 duration-200">
        <div className="flex items-center gap-3">
          <AlertTriangle className="shrink-0 h-5 w-5 text-red-600" />
          <h2 className="text-base font-semibold text-foreground">{title}</h2>
        </div>
        <p className="text-sm text-muted-foreground leading-relaxed">{description}</p>
        {error && (
          <div role="alert" className="flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 px-3 py-2.5 text-sm text-red-700">
            <AlertCircle className="h-4 w-4 shrink-0 mt-0.5" />
            <p className="leading-relaxed break-words min-w-0">{error}</p>
          </div>
        )}
        <div className="flex gap-2.5 justify-end pt-1">
          <Button variant="outline" onClick={onCancel} disabled={loading} className="h-9">Cancel</Button>
          <Button onClick={onConfirm} disabled={loading}
            className={cn("h-9 min-w-[90px]", confirmClass || "bg-red-600 text-white hover:bg-red-700")}>
            {loading ? <Loader2 className="h-4 w-4 animate-spin" /> : confirmLabel}
          </Button>
        </div>
      </div>
    </div>
  );
}

// ── Activation Modal ──────────────────────────────────────────────────────────
// Paying the registration fee through their first loan — can be activated with it owing.
const feeViaLoan = (m, collection) => collection === "loan" || (collection === "either" && m?.registration_fee_mode === "loan");

function ActivationModal({ open, member, onConfirm, onCancel, loading, error, feeRequired, feeCollection, kycRequired }) {
  const { label } = useFeatures();
  const memberLabel = label('member', 'Member');
  if (!open || !member) return null;
  // Settings → Financial → registration fee switch; off = no fee to pay.
  const feePaid     = !feeRequired || Boolean(member.registration_fee_paid) || feeViaLoan(member, feeCollection);
  // Settings → Clients → KYC before activation; off = not needed.
  const kycDone     = !kycRequired || Boolean(member.is_kyc_verified);
  const canActivate = feePaid && kycDone;
  const blockers    = [
    !feePaid && "Registration fee is unpaid. Record it on their profile (Edit → Fees).",
    !kycDone && "KYC is not yet verified.",
  ].filter(Boolean);

  const initials = member.full_name?.split(" ").map(n => n[0]).join("").toUpperCase().slice(0, 2) || "M";

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center">
      <div className="absolute inset-0 bg-black/40 backdrop-blur-sm" onClick={onCancel} />
      <div className="relative bg-card rounded-2xl shadow-2xl max-w-sm w-full mx-4 overflow-hidden animate-in zoom-in-95 duration-200">
        {/* Brand header strip — no tinted icon bubble */}
        <div className="h-1 bg-brand-primary" />
        <div className="p-6 space-y-5">
          <div className="flex items-center gap-2.5">
            {canActivate
              ? <UserCheck className="h-5 w-5 text-brand-primary" strokeWidth={2.25} />
              : <ShieldAlert className="h-5 w-5 text-foreground" strokeWidth={2.25} />}
            <h2 className="text-base font-semibold text-foreground">
              {canActivate ? `Activate ${memberLabel}` : "Cannot activate yet"}
            </h2>
          </div>

          <div className="flex items-center gap-3">
            <div className="h-10 w-10 rounded-full bg-brand-primary flex items-center justify-center text-xs font-bold text-white shrink-0">
              {initials}
            </div>
            <div className="min-w-0">
              <p className="text-sm font-semibold text-foreground truncate">{member.full_name}</p>
              <p className="text-xs font-mono text-muted-foreground">{member.membership_number}</p>
            </div>
          </div>

          {!canActivate ? (
            <ul className="space-y-2 border-l-2 border-brand-primary pl-3">
              {blockers.map((b, i) => (
                <li key={i} className="text-sm text-foreground">{b}</li>
              ))}
            </ul>
          ) : (
            <div className="space-y-2">
              <p className="text-xs font-medium capitalize tracking-wide text-muted-foreground">Login details will be sent to</p>
              {member.email && (
                <div className="flex items-center gap-2.5 text-sm text-foreground">
                  <Mail className="h-4 w-4 text-brand-primary shrink-0" />
                  <span className="truncate">{member.email}</span>
                </div>
              )}
              {member.phone_number && (
                <div className="flex items-center gap-2.5 text-sm text-foreground">
                  <Smartphone className="h-4 w-4 text-brand-primary shrink-0" />
                  <span>{member.phone_number}</span>
                </div>
              )}
            </div>
          )}

          {/* Shown inside the dialog — a toast would sit behind the blurred overlay. */}
          {error && (
            <div role="alert" className="flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 px-3 py-2.5 text-sm text-red-700">
              <AlertCircle className="h-4 w-4 shrink-0 mt-0.5" />
              <p className="leading-relaxed break-words min-w-0">{error}</p>
            </div>
          )}

          <div className="flex gap-2.5 justify-end pt-1">
            <Button variant="outline" onClick={onCancel} disabled={loading} className="h-9">
              {canActivate ? "Cancel" : "Close"}
            </Button>
            {canActivate && (
              <Button onClick={onConfirm} disabled={loading} className="h-9 min-w-[110px] bg-brand-primary text-white hover:bg-brand-primary/90">
                {loading ? <Loader2 className="h-4 w-4 animate-spin" /> : <><UserCheck className="h-4 w-4 mr-1.5" />Activate</>}
              </Button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}

// ── Toast ─────────────────────────────────────────────────────────────────────
function Toast({ toast }) {
  if (!toast) return null;
  return (
    <div className={cn(
      "fixed top-4 right-4 z-[100] max-w-sm rounded-xl border px-4 py-3 shadow-lg flex items-center gap-2 text-sm font-medium animate-in slide-in-from-top-2",
      toast.type === "success" ? "bg-emerald-50 border-emerald-200 text-emerald-800" : "bg-red-50 border-red-200 text-red-800",
    )}>
      {toast.message}
    </div>
  );
}

// ── Sortable TH ───────────────────────────────────────────────────────────────
function SortTh({ label, field, sortField, sortDir, onSort }) {
  return (
    <th
      onClick={() => onSort(field)}
      className="p-3 text-left text-xs font-semibold text-white capitalize tracking-wide whitespace-nowrap cursor-pointer select-none hover:text-brand-secondary transition-colors"
    >
      <span className="inline-flex items-center gap-1">
        {label}
        {sortField === field
          ? sortDir === "asc" ? <ChevronUp className="h-3 w-3 text-brand-secondary" /> : <ChevronDown className="h-3 w-3 text-brand-secondary" />
          : <ChevronsUpDown className="h-3 w-3 opacity-50" />}
      </span>
    </th>
  );
}

// ── useTableSort ──────────────────────────────────────────────────────────────
function useTableSort(data) {
  const [sortField, setSortField] = useState(null);
  const [sortDir,   setSortDir]   = useState("asc");
  const handleSort = (field) => {
    if (sortField === field) setSortDir(d => d === "asc" ? "desc" : "asc");
    else { setSortField(field); setSortDir("asc"); }
  };
  const sorted = useMemo(() => {
    if (!sortField) return data;
    return [...data].sort((a, b) => {
      const av = a[sortField] ?? ""; const bv = b[sortField] ?? "";
      const cmp = typeof av === "number" ? av - bv : String(av).localeCompare(String(bv));
      return sortDir === "asc" ? cmp : -cmp;
    });
  }, [data, sortField, sortDir]);
  return { sorted, sortField, sortDir, handleSort };
}

// ── Main ──────────────────────────────────────────────────────────────────────
export default function MembersList() {
  const [members,         setMembers]         = useState([]);
  const [count,           setCount]           = useState(0);
  const [hasNext,         setHasNext]         = useState(false);
  const [hasPrev,         setHasPrev]         = useState(false);
  const [stats,           setStats]           = useState(null);
  const [loading,         setLoading]         = useState(true);
  const [error,           setError]           = useState(null);
  const [search,          setSearch]          = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  // Dashboard cards link here with ?status=Active|Inactive or ?reactivated=month.
  const [urlParams] = useSearchParams();
  const [filterStatus,    setFilterStatus]    = useState(() =>
    (["Active", "Inactive"].includes(urlParams.get("status")) ? urlParams.get("status") : "All"));
  const [filterReactivated, setFilterReactivated] = useState(() => (urlParams.get("reactivated") === "month" ? "month" : "All"));
  const [filterKYC,       setFilterKYC]       = useState("All");
  const [filterSource,    setFilterSource]    = useState("All");
  const [filterManager,   setFilterManager]   = useState("All");
  const [managers,        setManagers]        = useState([]);
  const [toActivate,      setToActivate]      = useState(0);       // migrated clients waiting
  const [activateAllOpen, setActivateAllOpen] = useState(false);
  const [bulkOpen,        setBulkOpen]        = useState(false);
  const [linkOpen,        setLinkOpen]        = useState(false);
  const [page,            setPage]            = useState(1);
  // Same rules as the server: the fee only counts when switched on with an amount above 0,
  // KYC only when "KYC before activation" is on.
  const [feeRequired,     setFeeRequired]     = useState(false);
  const [kycRequired,     setKycRequired]     = useState(true);
  const [feeCollection,   setFeeCollection]   = useState("upfront");

  useEffect(() => {
    OrganizationSettingsService.getSettings()
      .then((s) => {
        setFeeRequired(Boolean(s?.financial?.registration_fee_enabled) && Number(s?.financial?.membership_registration_fee) > 0);
        setFeeCollection(s?.financial?.registration_fee_collection || "upfront");
        setKycRequired(s?.governance?.kyc_required_for_activation ?? true);
      })
      .catch(() => {});
  }, []);
  const [toast,           setToast]           = useState(null);
  const [deleteModal,     setDeleteModal]     = useState({ open: false, member: null });
  const [deleting,        setDeleting]        = useState(false);
  const [deleteError,     setDeleteError]     = useState(null);
  const [activationModal, setActivationModal] = useState({ open: false, member: null });
  const [activating,      setActivating]      = useState(false);
  const [activationError, setActivationError] = useState(null);

  const navigate = useNavigate();
  const pageSize = 20; // matches backend DEFAULT_PAGINATION_CLASS PAGE_SIZE

  const { label } = useFeatures();
  const memberLabel    = label('member', 'Member');
  const membersLabel   = label('members', 'Members');
  const memberLabelLc   = memberLabel.toLowerCase();
  const membersLabelLc  = membersLabel.toLowerCase();
  const { canAddMember, hasPermission } = usePermissions();
  const canActivateMembers = hasPermission("members.activate");
  const canSendSms = hasPermission("messaging.send");
  const canAdd = canAddMember();

  const showToast = (type, message) => { setToast({ type, message }); setTimeout(() => setToast(null), type === "error" ? 10000 : 4000); };

  // Debounce free-text search before it hits the API. 350ms was too tight
  // for normal typing pace — most people leave gaps longer than that
  // between letters while composing a name, so it was firing (and
  // re-rendering the list) after almost every keystroke instead of once
  // the name was actually typed.
  useEffect(() => {
    const t = setTimeout(() => setDebouncedSearch(search), 500);
    return () => clearTimeout(t);
  }, [search]);

  useEffect(() => { fetchMembers(); }, [page, debouncedSearch, filterStatus, filterKYC, filterSource, filterManager, filterReactivated]);
  useEffect(() => {
    StaffService.getLoanOfficers({ scope: "staff" })
      .then((d) => setManagers((d?.results ?? d ?? []).map((m) => ({ value: String(m.id), label: m.name || m.full_name }))))
      .catch(() => setManagers([]));
  }, []);
  const mayActivate = hasPermission("members.activate");
  useEffect(() => {
    if (mayActivate) MemberService.bulkActivateCount().then(setToActivate).catch(() => setToActivate(0));
  }, [mayActivate, activateAllOpen]);
  useEffect(() => { fetchStats(); }, [filterStatus, filterKYC]);

  const buildParams = () => {
    const params = { page, ordering: "-created_at" };
    if (debouncedSearch) params.search = debouncedSearch;
    if (filterStatus !== "All") params.is_activated = filterStatus === "Active";
    if (filterKYC !== "All") params.is_kyc_verified = filterKYC === "Verified";
    if (filterSource !== "All") params.registration_source = filterSource;
    if (filterManager !== "All") params.account_manager = filterManager;
    if (filterReactivated !== "All") params.reactivated = filterReactivated;
    return params;
  };

  // Even with the debounce, a slow response to an earlier keystroke can
  // still land after a faster response to a later one and flash stale
  // results back onto the screen — cancel the previous request whenever
  // a new one starts so only the latest ever gets applied.
  const fetchAbortRef = useRef(null);

  // silent: refresh in place without the full-page loader — which unmounts
  // everything, including an open dialog (e.g. the bulk-upload result).
  const fetchMembers = async ({ silent = false } = {}) => {
    fetchAbortRef.current?.abort();
    const controller = new AbortController();
    fetchAbortRef.current = controller;

    if (!silent) setLoading(true);
    setError(null);
    try {
      const res = await MemberService.listMembers(buildParams(), controller.signal);
      setMembers(res.results || []);
      setCount(res.count ?? (res.results || []).length);
      setHasNext(Boolean(res.next));
      setHasPrev(Boolean(res.previous));
    } catch (err) {
      if (err?.code === "ERR_CANCELED") return; // superseded by a newer search
      setError(`Failed to load ${membersLabelLc}.`);
    }
    finally {
      if (fetchAbortRef.current === controller) setLoading(false);
    }
  };

  // Whole filtered list (every page), built by the backend.
  const handleExport = async (type) => {
    const { page: _page, ...params } = buildParams();
    const blob = await MemberService.exportMembers(params, type);
    downloadBlob(blob, `${membersLabelLc}-${today()}.${type}`);
  };

  const fetchStats = async () => {
    try {
      const res = await MemberService.getMemberStats();
      setStats({
        total:             res.total,
        active:            res.active,
        kycVerified:       res.kyc_verified,
        pendingActivation: res.pending_activation,
      });
    } catch { /* stat tiles are non-critical; leave last-known values on failure */ }
  };

  const handleConfirmDelete = async () => {
    if (!deleteModal.member) return;
    setDeleting(true);
    setDeleteError(null);
    try {
      await MemberService.deleteMember(deleteModal.member.id);
      const m = deleteModal.member;
      showToast("success", `${m.full_name} permanently deleted.`);
      setDeleteModal({ open: false, member: null });
      fetchMembers();
      fetchStats();
    } catch (err) {
      const data = err.response?.data;
      setDeleteError(data?.readable || data?.error || data?.detail || "Failed to delete. Please try again.");
    } finally { setDeleting(false); }
  };

  const handleConfirmActivation = async () => {
    if (!activationModal.member) return;
    setActivating(true);
    setActivationError(null);
    try {
      await MemberService.activateMember(activationModal.member.id);
      const m = activationModal.member;
      setMembers(prev => prev.map(x => x.id === m.id ? { ...x, is_activated: true } : x));
      showToast("success", `${m.full_name} activated.`);
      setActivationModal({ open: false, member: null });
      fetchStats();
    } catch (err) {
      const data = err.response?.data;
      setActivationError(data?.readable || data?.error || data?.detail || "Failed to activate. Please try again.");
    } finally { setActivating(false); }
  };

  // ── Navigate to full client statement (all loans) ─────────────────────────
  const handleStatement = (member) => {
    navigate(`/members/${member.id}/statement`, {
      state: { memberName: member.full_name || memberLabel },
    });
  };

  // Search/status/KYC filtering and ordering now happen server-side (see
  // buildParams/fetchMembers) so every page reflects the true dataset —
  // `members` here is already just the current backend page. Column-header
  // clicks still re-sort within that page for quick eyeballing.
  const { sorted: visible, sortField, sortDir, handleSort } = useTableSort(members);
  const totalPages = Math.max(1, Math.ceil(count / pageSize));

  if (loading) return (
    <div className="flex items-center justify-center min-h-[60vh]">
      <Loader2 className="h-8 w-8 animate-spin text-brand-primary" />
    </div>
  );

  if (error) return (
    <div className="flex flex-col items-center justify-center min-h-[60vh] gap-3 p-6">
      <p className="text-red-500 text-sm">{error}</p>
      <Button onClick={fetchMembers} variant="outline" className="flex items-center gap-2">
        <RefreshCw className="h-4 w-4" /> Retry
      </Button>
    </div>
  );

  return (
    <div className="py-6 px-6 lg:px-10 max-w-full mx-auto">

      <Toast toast={toast} />

      <ConfirmModal
        open={deleteModal.open}
        title={`Permanently Delete ${memberLabel}`}
        description={deleteModal.member ? `${deleteModal.member.full_name} will be permanently deleted — this cannot be undone, there is no way to recover or restore this record afterward. ${membersLabel} with active loans, or any loan repayment/guarantee history, cannot be deleted at all.` : ""}
        confirmLabel="Delete Forever"
        confirmClass="bg-red-600 text-white hover:bg-red-700"
        onConfirm={handleConfirmDelete}
        onCancel={() => { setDeleteModal({ open: false, member: null }); setDeleteError(null); }}
        loading={deleting}
        error={deleteError}
      />

      <ActivationModal
        open={activationModal.open}
        member={activationModal.member}
        onConfirm={handleConfirmActivation}
        onCancel={() => { setActivationModal({ open: false, member: null }); setActivationError(null); }}
        loading={activating}
        error={activationError}
        feeRequired={feeRequired}
        feeCollection={feeCollection}
        kycRequired={kycRequired}
      />

      <BulkUploadMembersDialog
        open={bulkOpen}
        onOpenChange={setBulkOpen}
        onImported={(n) => { showToast("success", `${n} ${n === 1 ? memberLabelLc : membersLabelLc} imported.`); fetchMembers({ silent: true }); fetchStats(); }}
      />

      <RegistrationLinkDialog open={linkOpen} onOpenChange={setLinkOpen} />

      {/* Stat Cards: also quick filters */}
      {stats && (
        <StatGrid className="mb-5 xl:grid-cols-4">
          {[
            { key: "total",   label: `All ${membersLabelLc}`, value: stats.total,             icon: Users,       tone: "default",
              active: false, apply: () => { setFilterStatus("All"); setFilterKYC("All"); } },
            { key: "active",  label: "Active",              value: stats.active,            icon: UserCheck,   tone: "green",
              active: filterStatus === "Active", apply: () => setFilterStatus(filterStatus === "Active" ? "All" : "Active") },
            { key: "kyc",     label: "KYC verified",        value: stats.kycVerified,       icon: ShieldCheck, tone: "brand",
              active: filterKYC === "Verified", apply: () => setFilterKYC(filterKYC === "Verified" ? "All" : "Verified") },
            { key: "pending", label: "Pending activation",  value: stats.pendingActivation, icon: Hourglass,   tone: "amber",
              active: filterStatus === "Inactive", apply: () => setFilterStatus(filterStatus === "Inactive" ? "All" : "Inactive") },
          ].map((c) => (
            <StatCard key={c.key} label={c.label} value={(c.value ?? 0).toLocaleString()} icon={c.icon} tone={c.tone}
                      active={c.active} onClick={() => { c.apply(); setPage(1); }} />
          ))}
        </StatGrid>
      )}

      {activateAllOpen && (
        <BulkActivateDialog waiting={toActivate} canVerifyKyc={hasPermission("members.change")}
          onClose={(n) => { setActivateAllOpen(false); if (n) { fetchMembers(); fetchStats(); } }} />
      )}

      <Card className="shadow-sm">
        <CardHeader className="pb-4">
          <div className="flex flex-wrap items-center gap-2">
            <ListTitle count={count}>{membersLabel}</ListTitle>
            <SearchField value={search} onChange={(v) => { setSearch(v); setPage(1); }}
                         placeholder="Search name, phone, number…" />
            <FilterSelect label="Status" value={filterStatus} onChange={(v) => { setFilterStatus(v); setPage(1); }}
              options={["All", "Active", "Inactive"].map((v) => ({ value: v, label: v }))} />
            <FilterSelect label="KYC" value={filterKYC} onChange={(v) => { setFilterKYC(v); setPage(1); }}
              options={["All", "Verified", "Pending"].map((v) => ({ value: v, label: v }))} />
            <FilterSelect label="Source" value={filterSource} onChange={(v) => { setFilterSource(v); setPage(1); }}
              options={SOURCE_OPTIONS.map((o) => ({ value: o.value, label: o.value === "All" ? "All" : o.label }))} />
            {managers.length > 0 && (
              <FilterSelect label="Account manager" value={filterManager} onChange={(v) => { setFilterManager(v); setPage(1); }}
                options={[{ value: "All", label: "All" }, { value: "none", label: "None" }, ...managers]} />
            )}
            <FilterSelect label="Reactivated" value={filterReactivated} onChange={(v) => { setFilterReactivated(v); setPage(1); }}
              options={[{ value: "All", label: "All" }, { value: "month", label: "This month" }]} />
            <ClearFilters show={filterReactivated !== "All" || filterStatus !== "All" || filterKYC !== "All" || filterSource !== "All" || filterManager !== "All" || !!search}
                          onClear={() => { setFilterReactivated("All"); setFilterStatus("All"); setFilterKYC("All"); setFilterSource("All"); setFilterManager("All"); setSearch(""); setPage(1); }} />

            <div className="ml-auto flex items-center gap-2">
              <ExportMenu onExport={handleExport} disabled={count === 0}
                          onError={() => showToast("error", `Couldn't export ${membersLabelLc}. Please try again.`)} />
              {toActivate > 0 && (
                <Button variant="outline" onClick={() => setActivateAllOpen(true)} className="h-9 px-3">
                  Activate {toActivate} migrated
                </Button>
              )}
              {canSendSms && (
                <Button variant="outline" onClick={() => navigate("/messages/send")} className="h-9 gap-1.5 px-3">
                  <MessageSquare className="h-4 w-4 text-brand-primary dark:text-brand-secondary" /> Send SMS
                </Button>
              )}
              {canAdd && (
                <DropdownMenu>
                  <DropdownMenuTrigger asChild>
                    <Button variant="outline" className="h-9 w-9 p-0" aria-label="More ways to add" title="More ways to add">
                      <MoreHorizontal className="h-4 w-4" />
                    </Button>
                  </DropdownMenuTrigger>
                  <DropdownMenuContent align="end" className="w-56 rounded-xl p-1.5">
                    <DropdownMenuItem onSelect={() => setLinkOpen(true)} className="cursor-pointer gap-2.5 rounded-lg px-2 py-2">
                      <Link2 className="h-4 w-4 text-brand-primary dark:text-brand-secondary" /> Registration link
                    </DropdownMenuItem>
                    <DropdownMenuItem onSelect={() => setBulkOpen(true)} className="cursor-pointer gap-2.5 rounded-lg px-2 py-2">
                      <FileSpreadsheet className="h-4 w-4 text-brand-primary dark:text-brand-secondary" /> Bulk upload
                    </DropdownMenuItem>
                  </DropdownMenuContent>
                </DropdownMenu>
              )}
              <Button onClick={() => navigate("/members/add")}
                      className="h-9 bg-brand-primary px-3.5 text-white shadow-sm hover:bg-brand-primary/90">
                <UserPlus className="mr-1 h-4 w-4" /> Add {memberLabel}
              </Button>
            </div>
          </div>
        </CardHeader>

        <CardContent className="pt-0">
          {visible.length === 0 ? (
            <div className="flex flex-col items-center justify-center py-16 text-muted-foreground">
              <Users className="h-8 w-8 mb-2 text-muted-foreground" />
              <p className="text-sm font-medium">No {membersLabelLc} found</p>
              <p className="text-xs mt-1">
                {search || filterStatus !== "All" || filterKYC !== "All" || filterSource !== "All" ? "Try adjusting your filters" : `Click "Add ${memberLabel}" to get started`}
              </p>
            </div>
          ) : (
            <>
              <div className="overflow-x-auto rounded-xl border">
                <table className="w-full text-sm">
                  <thead className="bg-brand-primary sticky top-0 z-10">
                    <tr>
                      <SortTh label={memberLabel}  field="full_name"             sortField={sortField} sortDir={sortDir} onSort={handleSort} />
                      <SortTh label="Membership #" field="membership_number"     sortField={sortField} sortDir={sortDir} onSort={handleSort} />
                      <SortTh label="Contact"      field="email"                 sortField={sortField} sortDir={sortDir} onSort={handleSort} />
                      <SortTh label="KYC"          field="is_kyc_verified"       sortField={sortField} sortDir={sortDir} onSort={handleSort} />
                      <SortTh label="Status"       field="is_activated"          sortField={sortField} sortDir={sortDir} onSort={handleSort} />
                      <SortTh label="Fee"          field="registration_fee_paid" sortField={sortField} sortDir={sortDir} onSort={handleSort} />
                      <SortTh label="Loan Limit"   field="loan_limit"            sortField={sortField} sortDir={sortDir} onSort={handleSort} />
                      <SortTh label="Joined"       field="created_at"            sortField={sortField} sortDir={sortDir} onSort={handleSort} />
                      <th className="p-3 text-left text-xs font-semibold text-white capitalize tracking-wide whitespace-nowrap">Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {visible.map((m) => {
                      const feePaid  = Boolean(m.registration_fee_paid);
                      const kycDone  = Boolean(m.is_kyc_verified);
                      const viaLoan  = !feePaid && feeViaLoan(m, feeCollection);
                      const ready    = (!feeRequired || feePaid || viaLoan) && (!kycRequired || kycDone);

                      return (
                        <tr key={m.id} onClick={() => navigate(`/members/${m.id}/detail/`)}
                            className="border-t hover:bg-accent transition-colors cursor-pointer">

                          {/* Client */}
                          <td className="p-3">
                            <div className="flex items-center gap-2.5">
                              <Avatar className="h-8 w-8 shrink-0">
                                {m.profile_picture && <AvatarImage src={m.profile_picture} alt="" className="object-cover" />}
                                <AvatarFallback className="bg-transparent text-brand-primary dark:text-brand-secondary">
                                  <User className="h-5 w-5" />
                                </AvatarFallback>
                              </Avatar>
                              <div className="min-w-0">
                                <span className="font-medium text-foreground text-sm whitespace-nowrap">{m.full_name}</span>
                                {m.do_not_lend && (
                                  <span className="ml-1.5 rounded-full border border-red-200 bg-red-50 px-1.5 py-0.5 text-[9px] font-bold text-red-700 dark:border-red-900 dark:bg-red-950/40 dark:text-red-300">
                                    DO NOT LEND
                                  </span>
                                )}
                                {SOURCE_TAGS[m.registration_source] && (
                                  <p className="text-[11px] text-muted-foreground whitespace-nowrap truncate max-w-[220px]" title={m.referrer_details ? `Referred by: ${m.referrer_details}` : undefined}>
                                    {SOURCE_TAGS[m.registration_source]}
                                    {m.registration_source === "AGENT" && m.registered_by_name && <>: {m.registered_by_name}</>}
                                    {m.referrer_details && <> · Ref: {m.referrer_details}</>}
                                  </p>
                                )}
                              </div>
                            </div>
                          </td>

                          {/* Membership # */}
                          <td className="p-3 font-mono text-xs font-semibold text-muted-foreground whitespace-nowrap">
                            {m.membership_number || "—"}
                          </td>

                          {/* Contact */}
                          <td className="p-3">
                            {m.phone_number && (
                              <p className="text-xs text-foreground whitespace-nowrap">{m.phone_number}</p>
                            )}
                            {m.email && (
                              <p className="text-[11px] text-muted-foreground truncate max-w-[180px] mt-0.5">{m.email}</p>
                            )}
                            {!m.phone_number && !m.email && <span className="text-xs text-muted-foreground">—</span>}
                          </td>

                          {/* KYC */}
                          <td className="p-3">
                            {kycDone
                              ? <StatusChip dotColor="bg-emerald-500" textColor="text-muted-foreground"><Check className="h-3 w-3 text-emerald-500" />Verified</StatusChip>
                              : <StatusChip dotColor="bg-amber-400"   textColor="text-muted-foreground"><Clock className="h-3 w-3"  />Pending</StatusChip>}
                          </td>

                          {/* Status */}
                          <td className="p-3">
                            {m.is_activated
                              ? <StatusChip dotColor="bg-emerald-500" textColor="text-muted-foreground">Active</StatusChip>
                              : <StatusChip dotColor="bg-muted-foreground" textColor="text-muted-foreground">Inactive</StatusChip>}
                          </td>

                          {/* Fee */}
                          <td className="p-3">
                            {!feeRequired && !feePaid
                              ? <span className="text-xs text-muted-foreground">No fee</span>
                              : feePaid
                              ? <StatusChip dotColor="bg-emerald-500" textColor="text-muted-foreground">Paid</StatusChip>
                              : viaLoan
                              ? <StatusChip dotColor="bg-amber-400"   textColor="text-muted-foreground">With loan</StatusChip>
                              : <StatusChip dotColor="bg-red-400"     textColor="text-muted-foreground">Unpaid</StatusChip>}
                          </td>

                          {/* Loan Limit */}
                          <td className="p-3 whitespace-nowrap text-sm font-semibold text-foreground tabular-nums">
                            {m.currency_symbol} {Number(m.loan_limit || 0).toLocaleString()}
                          </td>

                          {/* Joined */}
                          <td className="p-3 whitespace-nowrap text-xs text-muted-foreground">
                            {m.created_at ? new Date(m.created_at).toLocaleDateString() : "—"}
                          </td>

                          {/* Actions */}
                          <td className="p-3" onClick={(e) => e.stopPropagation()}>
                            <div className="flex items-center gap-0.5">
                              <Button variant="ghost" size="icon" onClick={() => navigate(`/members/${m.id}/detail/`)}
                                      className="h-10 w-10 [&_svg]:size-5 text-brand-primary dark:text-brand-secondary"
                                      aria-label="View" title="View">
                                <Eye className="h-5 w-5" />
                              </Button>
                              <Button variant="ghost" size="icon" onClick={() => navigate(`/members/${m.id}/update/`)}
                                      className="h-10 w-10 [&_svg]:size-5 text-brand-primary dark:text-brand-secondary"
                                      aria-label="Edit" title="Edit">
                                <SquarePen className="h-5 w-5" />
                              </Button>
                              <DropdownMenu>
                                <DropdownMenuTrigger asChild>
                                  <Button variant="ghost" size="icon" className="relative h-10 w-10 [&_svg]:size-5 text-muted-foreground" aria-label="More actions">
                                    <MoreHorizontal className="h-5 w-5" />
                                    {!m.is_activated && canActivateMembers && (
                                      <span className="absolute top-1 right-1 h-1.5 w-1.5 rounded-full bg-brand-secondary" />
                                    )}
                                  </Button>
                                </DropdownMenuTrigger>
                                <DropdownMenuContent align="end" className="w-52">
                                  {!m.is_activated && canActivateMembers && (
                                    <>
                                      <DropdownMenuItem
                                        onClick={() => { setActivationError(null); setActivationModal({ open: true, member: m }); }}
                                        className="gap-2 font-medium text-brand-primary"
                                      >
                                        <UserCheck className="h-4 w-4" />
                                        {ready ? `Activate ${memberLabelLc}` : "Activate (requirements pending)"}
                                      </DropdownMenuItem>
                                      <DropdownMenuSeparator />
                                    </>
                                  )}
                                  <DropdownMenuItem onClick={() => handleStatement(m)} className="gap-2">
                                    <FileText className="h-4 w-4" /> Statement
                                  </DropdownMenuItem>
                                  {canSendSms && (
                                    <DropdownMenuItem className="gap-2"
                                      onClick={() => navigate("/messages/send", { state: {
                                        audience: "selected", filters: { member_ids: [m.id] },
                                        names: [m.full_name || [m.first_name, m.last_name].filter(Boolean).join(" ")],
                                      } })}>
                                      <MessageSquare className="h-4 w-4" /> Send SMS
                                    </DropdownMenuItem>
                                  )}
                                  <DropdownMenuSeparator />
                                  <DropdownMenuItem
                                    onClick={() => { setDeleteError(null); setDeleteModal({ open: true, member: m }); }}
                                    className="gap-2 text-red-600 focus:bg-red-50 focus:text-red-700"
                                  >
                                    <Trash2 className="h-4 w-4" /> Delete
                                  </DropdownMenuItem>
                                </DropdownMenuContent>
                              </DropdownMenu>
                            </div>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>

              {count > 0 && (
                <div className="flex items-center justify-between mt-4">
                  <p className="text-xs text-muted-foreground">
                    {(page - 1) * pageSize + 1}–{Math.min(page * pageSize, count)} of {count} {membersLabelLc}
                  </p>
                  <div className="flex items-center gap-2">
                    <Button variant="outline" className="h-8 px-3 text-xs gap-1" onClick={() => setPage(p => Math.max(1, p - 1))} disabled={!hasPrev || loading}>
                      <ChevronLeft className="h-3.5 w-3.5" /> Prev
                    </Button>
                    <span className="text-xs text-muted-foreground px-1">{page} / {totalPages}</span>
                    <Button variant="outline" className="h-8 px-3 text-xs gap-1" onClick={() => setPage(p => p + 1)} disabled={!hasNext || loading}>
                      Next <ChevronRight className="h-3.5 w-3.5" />
                    </Button>
                  </div>
                </div>
              )}
            </>
          )}
        </CardContent>
      </Card>
    </div>
  );
}