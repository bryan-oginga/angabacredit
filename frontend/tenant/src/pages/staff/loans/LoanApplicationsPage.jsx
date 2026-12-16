import { Fragment, useEffect, useState, useMemo, useRef } from "react";
import LoanService from "@/services/api/LoanService";
import { Button } from "@/components/ui/button";
import { useNavigate, useSearchParams } from "react-router-dom";
import {
  Eye, Trash2, Plus, AlertTriangle, Loader2,
  ChevronLeft, ChevronRight,
  FileText, MoreHorizontal, Activity, Clock, CheckCircle2, Files,
} from "lucide-react";
import {
  DropdownMenu, DropdownMenuTrigger, DropdownMenuContent, DropdownMenuItem, DropdownMenuSeparator,
} from "@/components/ui/dropdown-menu";
import { Card, CardHeader, CardTitle, CardContent } from "@/components/ui/card";
import { useLocalization } from "@/contexts/localization/LocalizationContext";
import { formatDate } from "@/utils/localization";
import { cn } from "@/lib/utils";
import LoanStatusPill from "@/components/loans/LoanStatusPill";
import ExportMenu from "@/components/common/ExportMenu";
import { ColumnPicker, useColumnChoice } from "@/pages/staff/reports/ColumnPicker";
import { StatCard, StatGrid, SearchField, FilterSelect, ClearFilters, ListTitle } from "@/components/common/ListToolbar";
import { downloadBlob, today } from "@/lib/csv";

// ── Status helpers ─────────────────────────────────────────────────────────────
const normalizeStatus = (s) => (s === "Disbursed" ? "Active" : s);


// Filters that cover several statuses.
const STATUS_GROUPS = { Pending_Disbursement: ["Approved", "Disbursing", "Disbursement_Failed"] };
const ALL_STATUSES = ["Pending", "Pending_Disbursement", "Approved", "Active", "Due_Today", "Overdue", "Closed", "Rejected", "Disbursement_Failed", "Written_Off"];
// Due today / overdue come from the server (display_status); the stored status otherwise.
const statusOf = (a) => a.display_status || normalizeStatus(a.loan_status);

// ── Confirmation Modal ─────────────────────────────────────────────────────────
function ConfirmModal({ open, title, description, confirmLabel = "Confirm", confirmClass = "", onConfirm, onCancel, loading }) {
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

// ── Constants ──────────────────────────────────────────────────────────────────
const PER_PAGE = 15;

// ── Main Component ─────────────────────────────────────────────────────────────
const TYPE_LABELS = { new: "New / repeat", topup: "Top-ups", rollover: "Rollovers" };
const loanType = (a) => (a.topup_of ? "topup" : a.rolled_over_from ? "rollover" : "new");

// Columns the table can show. The Columns menu adds the ones left out of DEFAULT_COLUMNS.
const LIST_COLUMNS = [
  { key: "ref", label: "Ref" },
  { key: "borrower", label: "Borrower" },
  { key: "product", label: "Product" },
  { key: "principal", label: "Principal" },
  { key: "principal_outstanding", label: "Principal Outstanding" },
  { key: "interest_outstanding", label: "Interest Outstanding" },
  { key: "outstanding", label: "Outstanding" },
  { key: "rate", label: "Rate %" },
  { key: "status", label: "Status" },
  { key: "applied", label: "Applied" },
  { key: "due_date", label: "Due Date" },
];
const DEFAULT_COLUMNS = ["ref", "borrower", "product", "principal", "outstanding", "rate", "status", "applied", "due_date"];

// Lists opened from a dashboard card (?card=…). The server picks the loans by the same rule
// as the card's figure; `amount` heads a column for the part of each loan the card counts.
const DASHBOARD_CARDS = {
  approved_today: { title: "Loans approved today" },
  due_today:      { title: "Loans due today", amount: "Due Today" },
  running:        { title: "Active balances: every running loan" },
  overdue:        { title: "Overdue loans" },
  arrears:        { title: "Loans in arrears", amount: "Arrears" },
  par30:          { title: "Loans more than 30 days late" },
};

export default function LoanApplicationsPage() {
  const [loanApplications, setLoanApplications] = useState([]);
  const [loading,          setLoading]           = useState(true);
  const [error,            setError]             = useState(null);
  const [deleteModal,      setDeleteModal]        = useState({ open: false, loan: null });
  const [deleting,         setDeleting]           = useState(false);
  const [toast,            setToast]              = useState(null);

  const [search,       setSearch]       = useState("");
  const [statusFilter, setStatusFilter] = useState("All");
  // The organisation's own sub-statuses; the filter only shows when it has some.
  const [subStatuses, setSubStatuses] = useState([]);
  const [subFilter,   setSubFilter]   = useState("All");
  const [managerFilter, setManagerFilter] = useState("All");
  // Loan type: a top-up (clears an earlier loan, pays out the difference) or a rollover.
  const [typeFilter, setTypeFilter] = useState("All");
  // The page lives in the URL (?page=N), so links, Back and refresh keep it.
  const [params, setParams] = useSearchParams();
  const page = Math.max(1, Number(params.get("page")) || 1);
  const card = DASHBOARD_CARDS[params.get("card")] ? params.get("card") : null;
  const setPage = (next) => setParams((prev) => {
    const p = new URLSearchParams(prev);
    const value = typeof next === "function" ? next(page) : next;
    if (value > 1) p.set("page", String(value)); else p.delete("page");
    return p;
  }, { replace: true });

  const navigate           = useNavigate();
  const localization        = useLocalization();
  const { currencySymbol } = localization;
  const fmtDate             = (v) => formatDate(v, localization);

  const showToast = (type, message) => {
    setToast({ type, message });
    setTimeout(() => setToast(null), type === "error" ? 10000 : 4000);
  };

  useEffect(() => {
    let stale = false;
    setLoading(true);
    (async () => {
      try {
        const data = await LoanService.listLoanApplications(card ? { card } : {});
        if (stale) return;
        setLoanApplications(data);
        LoanService.listSubStatuses().then((d) => setSubStatuses(d?.results || [])).catch(() => {});
      } catch (err) {
        if (!stale) setError(err);
      } finally {
        if (!stale) setLoading(false);
      }
    })();
    return () => { stale = true; };
  }, [card]);

  const filtered = useMemo(() => {
    let list = loanApplications;
    if (statusFilter !== "All") {
      list = list.filter((a) => (STATUS_GROUPS[statusFilter] || [statusFilter]).includes(statusOf(a)));
    }
    if (subFilter === "none") {
      list = list.filter((a) => !a.sub_status);
    } else if (subFilter !== "All") {
      list = list.filter((a) => String(a.sub_status?.id) === subFilter);
    }
    if (managerFilter === "none") {
      list = list.filter((a) => !a.account_manager);
    } else if (managerFilter !== "All") {
      list = list.filter((a) => String(a.account_manager?.id) === managerFilter);
    }
    if (typeFilter !== "All") list = list.filter((a) => loanType(a) === typeFilter);
    if (search.trim()) {
      const q = search.toLowerCase();
      list = list.filter((a) =>
        (a.application_ref || "").toLowerCase().includes(q) ||
        (a.applicant?.phone || "").includes(q) ||
        (a.applicant?.full_name || a.applicant?.name || "").toLowerCase().includes(q) ||
        (a.loan_product?.name || "").toLowerCase().includes(q) ||
        // Collateral numbers (reg, logbook, chassis, IMEI) and the loan's own field values.
        (a.search_refs || "").toLowerCase().includes(q)
      );
    }
    return list;
  }, [loanApplications, search, statusFilter, subFilter, managerFilter, typeFilter]);

  // Account managers who look after at least one client on this list.
  const managers = useMemo(() => {
    const seen = new Map();
    loanApplications.forEach((a) => a.account_manager && seen.set(a.account_manager.id, a.account_manager.full_name));
    return [...seen].map(([id, name]) => ({ value: String(id), label: name })).sort((x, y) => x.label.localeCompare(y.label));
  }, [loanApplications]);

  // Summary cards: counts per status and what's still owed on running loans.
  const summary = useMemo(() => {
    const by = (st) => loanApplications.filter((a) => statusOf(a) === st);
    const active = [...by("Active"), ...by("Due_Today")];
    const overdue = by("Overdue");
    const owed = [...active, ...overdue].reduce((t, a) => t + Number(a.outstanding_balance || 0), 0);
    return { total: loanApplications.length, active: active.length, pending: by("Pending").length,
             overdue: overdue.length, dueToday: by("Due_Today").length, closed: by("Closed").length, owed };
  }, [loanApplications]);

  // Back to page 1 when a filter changes — not on first load, which would drop ?page=N.
  const filtersSeen = useRef(false);
  useEffect(() => {
    if (!filtersSeen.current) { filtersSeen.current = true; return; }
    setPage(1);
  }, [search, statusFilter, subFilter, managerFilter, typeFilter]); // eslint-disable-line react-hooks/exhaustive-deps

  // Totals across every filtered loan (all pages), for the table's last row.
  // Written-off (defaulted) loans are kept out, or they swamp the running book; listing
  // only those totals them.
  const writtenOff = useMemo(() => filtered.filter((a) => a.loan_status === "Written_Off"), [filtered]);
  const totalled = useMemo(() => (writtenOff.length === filtered.length
    ? filtered : filtered.filter((a) => a.loan_status !== "Written_Off")), [filtered, writtenOff]);
  const leftOut = filtered.length - totalled.length;
  const leftOutOwed = leftOut ? writtenOff.reduce((t, a) => t + Number(a.outstanding_balance || 0), 0) : 0;
  const totals = useMemo(() => totalled.reduce((t, a) => ({
    principal_outstanding: t.principal_outstanding + Number(a.principal_outstanding || 0),
    interest_outstanding: t.interest_outstanding + Number(a.interest_outstanding || 0),
    principal: t.principal + Number(a.principal_amount || 0),
    outstanding: t.outstanding + Number(a.outstanding_balance || 0),
    card_amount: t.card_amount + Number(a.card_amount || 0),
  }), { card_amount: 0, principal: 0, principal_outstanding: 0, interest_outstanding: 0, outstanding: 0 }), [totalled]);

  const colChoice = useColumnChoice("loan-applications", LIST_COLUMNS, DEFAULT_COLUMNS);
  const cardAmount = card && DASHBOARD_CARDS[card].amount;
  const shownColumns = cardAmount ? [...colChoice.columns, { key: "card_amount", label: cardAmount }] : colChoice.columns;
  // The totals row's label spans the columns before the first money column.
  const firstTotal = shownColumns.findIndex((c) => c.key in totals);
  const labelSpan = firstTotal < 0 ? shownColumns.length : firstTotal;

  const totalPages = Math.max(1, Math.ceil(filtered.length / PER_PAGE));
  const paginated  = useMemo(() => {
    const start = (page - 1) * PER_PAGE;
    return filtered.slice(start, start + PER_PAGE);
  }, [filtered, page]);

  const DELETABLE_STATUSES = ["Pending", "pending"];
  const canDelete = (loan) => DELETABLE_STATUSES.includes(loan.loan_status);

  const handleView = (id) => navigate(`/loan-applications/${id}`);

  // ── Navigate to the single-loan statement page ────────────────────────────
  const handleStatement = (loan) => {
    navigate(`/loan-applications/${loan.id}/statement`, {
      state: {
        applicantName: loan.applicant?.full_name || loan.applicant?.name || "Client",
        loanRef: loan.application_ref,
      },
    });
  };

  const openDeleteModal = (loan) => {
    if (!canDelete(loan)) {
      showToast("error", `Cannot delete a ${normalizeStatus(loan.loan_status)} loan. Only Pending applications can be deleted.`);
      return;
    }
    setDeleteModal({ open: true, loan });
  };

  const handleConfirmDelete = async () => {
    if (!deleteModal.loan) return;
    setDeleting(true);
    try {
      await LoanService.deleteLoanApplication(deleteModal.loan.id);
      setLoanApplications((prev) => prev.filter((a) => a.id !== deleteModal.loan.id));
      showToast("success", `Loan ${deleteModal.loan.application_ref} deleted.`);
      setDeleteModal({ open: false, loan: null });
    } catch (err) {
      const msg = err.response?.data?.readable || err.response?.data?.message || "Failed to delete loan application.";
      showToast("error", msg);
    } finally {
      setDeleting(false);
    }
  };

  // The backend builds the file from the rows filtered here (every page of them).
  const handleExport = async (type) => {
    const isFiltered = card || statusFilter !== "All" || subFilter !== "All" || managerFilter !== "All" || typeFilter !== "All" || search.trim();
    const notes = card ? [DASHBOARD_CARDS[card].title] : [];
    if (statusFilter !== "All") notes.push(`Status: ${statusFilter.replace(/_/g, " ")}`);
    if (subFilter === "none") notes.push("No sub-status");
    else if (subFilter !== "All") notes.push(`Sub-status: ${subStatuses.find((s) => String(s.id) === subFilter)?.name || subFilter}`);
    if (managerFilter === "none") notes.push("No account manager");
    else if (managerFilter !== "All") notes.push(`Account manager: ${managers.find((m) => m.value === managerFilter)?.label || ""}`);
    if (typeFilter !== "All") notes.push(`Type: ${TYPE_LABELS[typeFilter]}`);
    if (search.trim()) notes.push(`Search: "${search.trim()}"`);
    const blob = await LoanService.exportLoanApplications({
      type,
      ids: isFiltered ? filtered.map((a) => a.id) : undefined,
      filters: notes.length ? `Filters: ${notes.join(" · ")}` : "",
    });
    downloadBlob(blob, `loan-applications-${today()}.${type}`);
  };

  const money = (v) => `${currencySymbol} ${Number(v ?? 0).toLocaleString()}`;
  const cell = (key, app) => {
    switch (key) {
      case "ref": return (
        <td className="p-3 font-mono text-xs font-semibold text-foreground whitespace-nowrap">
          {app.application_ref}
          {loanType(app) !== "new" && (
            <span className="ml-1.5 rounded-full border border-brand-primary/25 px-1.5 py-0.5 font-sans text-[9px] font-bold capitalize text-brand-primary dark:border-brand-secondary/30 dark:text-brand-secondary">
              {loanType(app) === "topup" ? "Top-up" : "Rollover"}
            </span>
          )}
        </td>
      );
      case "borrower": return (
        <td className="p-3 whitespace-nowrap">
          <p className="font-medium text-foreground">
            {app.applicant?.full_name || app.applicant?.name || "—"}
            {app.applicant?.do_not_lend && (
              <span className="ml-1.5 rounded-full border border-red-200 bg-red-50 px-1.5 py-0.5 text-[9px] font-bold text-red-700 dark:border-red-900 dark:bg-red-950/40 dark:text-red-300">
                DO NOT LEND
              </span>
            )}
          </p>
          {app.applicant?.phone && <p className="text-xs text-muted-foreground">{app.applicant.phone}</p>}
        </td>
      );
      case "product": return (
        <td className="p-3 text-muted-foreground max-w-[150px]">
          <div className="flex items-center gap-1.5 flex-nowrap">
            <span className="truncate text-sm" title={app.loan_product?.name}
                  style={{ maxWidth: app.rolled_over_from ? "80px" : "140px" }}>
              {app.loan_product?.name || "—"}
            </span>
            {app.rolled_over_from && (
              <span className="inline-flex shrink-0 items-center rounded-full bg-amber-100 border border-amber-200 px-1.5 py-0.5 text-[9px] font-bold text-amber-700 whitespace-nowrap">
                ↩ R/O
              </span>
            )}
          </div>
        </td>
      );
      case "principal": return <td className="p-3 whitespace-nowrap">{money(app.principal_amount)}</td>;
      case "principal_outstanding":
      case "interest_outstanding": return (
        <td className="p-3 whitespace-nowrap">
          {app[key] == null ? <span className="text-muted-foreground">—</span> : money(app[key])}
        </td>
      );
      case "outstanding": return <td className="p-3 whitespace-nowrap">{money(app.outstanding_balance)}</td>;
      case "card_amount": return <td className="p-3 whitespace-nowrap font-semibold">{money(app.card_amount)}</td>;
      case "rate": return <td className="p-3">{app.interest_rate}%</td>;
      case "status": return <td className="p-3"><LoanStatusPill status={statusOf(app)} subStatus={app.sub_status} /></td>;
      case "applied": return <td className="p-3 text-muted-foreground whitespace-nowrap text-xs">{fmtDate(app.application_date)}</td>;
      case "due_date": return <td className="p-3 text-muted-foreground whitespace-nowrap text-xs">{fmtDate(app.due_date)}</td>;
      default: return <td />;
    }
  };

  if (loading) return (
    <div className="flex items-center justify-center min-h-[60vh]">
      <Loader2 className="h-8 w-8 animate-spin text-brand-primary" />
    </div>
  );

  if (error) return (
    <div className="p-6 text-red-500">Error loading loan applications: {error.message}</div>
  );

  return (
    <div className="mx-auto w-full max-w-[1250px] px-6 py-8 lg:px-10">

      {/* Toast */}
      {toast && (
        <div className={cn(
          "fixed top-4 right-4 z-[100] max-w-sm rounded-xl border px-4 py-3 shadow-lg flex items-center gap-2 text-sm font-medium animate-in slide-in-from-top-2",
          toast.type === "success"
            ? "bg-emerald-50 border-emerald-200 text-emerald-800"
            : "bg-red-50 border-red-200 text-red-800",
        )}>
          {toast.message}
        </div>
      )}

      {/* Delete modal */}
      <ConfirmModal
        open={deleteModal.open}
        title="Delete Loan Application"
        description={
          deleteModal.loan
            ? `Are you sure you want to delete loan application ${deleteModal.loan.application_ref}? This action cannot be undone.`
            : ""
        }
        confirmLabel="Delete"
        confirmClass="bg-red-600 text-white hover:bg-red-700"
        onConfirm={handleConfirmDelete}
        onCancel={() => setDeleteModal({ open: false, loan: null })}
        loading={deleting}
      />

      {card ? (
        <div className="mb-6 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-border bg-card px-4 py-3 shadow-sm">
          <div>
            <p className="text-xs text-muted-foreground">From the dashboard</p>
            <p className="text-base font-semibold text-foreground">{DASHBOARD_CARDS[card].title}</p>
          </div>
          <Button variant="outline" className="h-9" onClick={() => setParams({})}>Show all loans</Button>
        </div>
      ) : (
      <StatGrid className="mb-6 md:grid-cols-3 xl:grid-cols-6">
        {[
          { key: "All",     label: "All loans",       value: summary.total,   icon: Files,         tone: "default" },
          { key: "Active",  label: "Active",          value: summary.active,  icon: Activity,      tone: "green",
            sub: `${currencySymbol} ${Math.round(summary.owed).toLocaleString()} outstanding` },
          { key: "Pending", label: "Pending approval", value: summary.pending, icon: Clock,        tone: "amber" },
          { key: "Due_Today", label: "Due today",     value: summary.dueToday, icon: Clock,        tone: "amber" },
          { key: "Overdue", label: "Overdue",         value: summary.overdue, icon: AlertTriangle, tone: "red" },
          { key: "Closed",  label: "Closed",          value: summary.closed,  icon: CheckCircle2,  tone: "muted" },
        ].map((c) => (
          <StatCard key={c.key} label={c.label} value={loading ? "–" : c.value.toLocaleString()} sub={c.sub}
                    icon={c.icon} tone={c.tone} active={statusFilter === c.key && c.key !== "All"}
                    onClick={() => setStatusFilter(statusFilter === c.key ? "All" : c.key)} />
        ))}
      </StatGrid>
      )}

      <Card className="shadow-sm">
        {/* ── Card Header ── */}
        <CardHeader className="pb-4">
          <div className="flex flex-wrap items-center gap-2">
            <ListTitle count={filtered.length}>Loan Applications</ListTitle>
            <SearchField value={search} onChange={setSearch} placeholder="Search ref, client, phone, reg no…" />
            <FilterSelect label="Status" value={statusFilter} onChange={setStatusFilter}
              options={[{ value: "All", label: "All" }, ...ALL_STATUSES.map((st) => ({ value: st, label: st.replace("_", " ") }))]} />
            {subStatuses.length > 0 && (
              <FilterSelect label="Sub-status" value={subFilter} onChange={setSubFilter}
                options={[{ value: "All", label: "All" }, { value: "none", label: "None" },
                          ...subStatuses.map((st) => ({ value: String(st.id), label: st.name }))]} />
            )}
            <FilterSelect label="Type" value={typeFilter} onChange={setTypeFilter}
              options={[{ value: "All", label: "All" }, ...Object.entries(TYPE_LABELS).map(([value, label]) => ({ value, label }))]} />
            {managers.length > 0 && (
              <FilterSelect label="Account manager" value={managerFilter} onChange={setManagerFilter}
                options={[{ value: "All", label: "All" }, { value: "none", label: "None" }, ...managers]} />
            )}
            <ClearFilters show={statusFilter !== "All" || subFilter !== "All" || managerFilter !== "All" || typeFilter !== "All" || !!search}
                          onClear={() => { setStatusFilter("All"); setSubFilter("All"); setManagerFilter("All"); setTypeFilter("All"); setSearch(""); }} />

            <div className="ml-auto flex items-center gap-2">
              <ColumnPicker {...colChoice.pickerProps} />
              <ExportMenu onExport={handleExport} disabled={filtered.length === 0}
                          onError={() => showToast("error", "Export failed. Please try again.")} />
              <Button onClick={() => navigate("/loan-applications/add")}
                      className="h-9 bg-brand-primary px-3.5 text-white shadow-sm hover:bg-brand-primary/90">
                <Plus className="mr-1 h-4 w-4" /> New Application
              </Button>
            </div>
          </div>
        </CardHeader>

        <CardContent className="pt-0">
          {filtered.length === 0 ? (
            <div className="flex flex-col items-center justify-center py-16 text-muted-foreground">
              <p className="text-sm font-medium">
                {loanApplications.length === 0 ? (card ? "No loans here right now" : "No loan applications yet") : "No results match your search"}
              </p>
              <p className="text-xs mt-1">
                {loanApplications.length === 0
                  ? (card ? "Nothing makes up this figure at the moment" : 'Click "New Application" to get started')
                  : "Try adjusting your search or filter"}
              </p>
            </div>
          ) : (
            <>
              <div className="overflow-x-auto rounded-xl">
                <table className="w-full text-sm">
                  <thead className="bg-brand-primary sticky top-0 z-10">
                    <tr>
                      {[...shownColumns.map((c) => c.label), "Actions"].map((h) => (
                        <th
                          key={h}
                          className="p-3 text-left text-xs font-semibold text-white capitalize tracking-wide whitespace-nowrap"
                        >
                          {h}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {paginated.map((app) => {
                      const deleteAllowed = canDelete(app);
                      return (
                        <tr key={app.id} onClick={() => handleView(app.id)}
                            className="border-t hover:bg-accent transition-colors cursor-pointer">
                          {shownColumns.map((c) => <Fragment key={c.key}>{cell(c.key, app)}</Fragment>)}
                          {/* Actions */}
                          <td className="p-3" onClick={(e) => e.stopPropagation()}>
                            <div className="flex items-center gap-0.5">
                              <Button variant="ghost" size="icon" onClick={() => handleView(app.id)}
                                      className="h-10 w-10 [&_svg]:size-5 text-brand-primary dark:text-brand-secondary"
                                      aria-label="View" title="View">
                                <Eye className="h-5 w-5" />
                              </Button>
                              <DropdownMenu>
                                <DropdownMenuTrigger asChild>
                                  <Button variant="ghost" size="icon" className="h-10 w-10 [&_svg]:size-5 text-muted-foreground" aria-label="More actions">
                                    <MoreHorizontal className="h-5 w-5" />
                                  </Button>
                                </DropdownMenuTrigger>
                                <DropdownMenuContent align="end" className="w-48">
                                  <DropdownMenuItem onClick={() => handleStatement(app)} className="gap-2">
                                    <FileText className="h-4 w-4" /> Client statement
                                  </DropdownMenuItem>
                                  <DropdownMenuSeparator />
                                  <DropdownMenuItem
                                    onClick={() => openDeleteModal(app)}
                                    disabled={!deleteAllowed}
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
                  <tfoot>
                    <tr className="border-t-2 border-brand-primary/30 bg-muted/50 font-semibold text-foreground">
                      {labelSpan > 0 && (
                        <td colSpan={labelSpan} className="p-3 whitespace-nowrap text-xs capitalize tracking-wide">
                          Total · {totalled.length.toLocaleString()} {totalled.length === 1 ? "loan" : "loans"}
                          {leftOut > 0 && (
                            <span className="block text-[11px] font-normal normal-case tracking-normal text-muted-foreground">
                              Excludes {leftOut.toLocaleString()} written off ({currencySymbol} {Math.round(leftOutOwed).toLocaleString()})
                            </span>
                          )}
                        </td>
                      )}
                      {shownColumns.slice(labelSpan).map((c) => (
                        <td key={c.key} className="p-3 whitespace-nowrap">
                          {c.key in totals ? `${currencySymbol} ${Math.round(totals[c.key]).toLocaleString()}` : null}
                        </td>
                      ))}
                      <td />
                    </tr>
                  </tfoot>
                </table>
              </div>

              {/* ── Pagination ── */}
              {totalPages > 1 && (
                <div className="flex items-center justify-between pt-4">
                  <p className="text-xs text-muted-foreground">
                    Showing {(page - 1) * PER_PAGE + 1}–{Math.min(page * PER_PAGE, filtered.length)} of {filtered.length}
                  </p>
                  <div className="flex items-center gap-2">
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => setPage((p) => Math.max(1, p - 1))}
                      disabled={page === 1}
                      className="h-8 hover:bg-brand-primary/10 hover:text-brand-primary"
                    >
                      <ChevronLeft className="h-4 w-4 mr-1" />
                      Previous
                    </Button>
                    <span className="text-xs text-muted-foreground px-2">
                      Page {page} of {totalPages}
                    </span>
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                      disabled={page === totalPages}
                      className="h-8 hover:bg-brand-primary/10 hover:text-brand-primary"
                    >
                      Next
                      <ChevronRight className="h-4 w-4 ml-1" />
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