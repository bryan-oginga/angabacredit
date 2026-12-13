import { useEffect, useState } from "react";
import ExpenseService from "@/services/api/ExpenseService";
import { useCurrency } from "@/hooks/useCurrency";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { usePermissions } from '@/hooks/permissions/usePermissions';
import {
  Select, SelectTrigger, SelectValue, SelectContent, SelectItem,
} from "@/components/ui/select";
import {
  Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter,
} from "@/components/ui/dialog";
import {
  Table, TableBody, TableCell, TableHead, TableHeader, TableRow,
} from "@/components/ui/table";
import {
  Plus, Search, AlertCircle, CheckCircle, Clock,
  ReceiptText, FileText, X, Loader2, Pencil, Trash2,
  ChevronLeft, ChevronRight,
} from "lucide-react";
import ExportButtons from "@/components/common/ExportButtons";
import { HEAD_ROW } from "@/pages/staff/reports/ReportUI";
import { DatePicker, MonthPicker } from "@/components/ui/date-picker";
import { AmountInput } from "@/components/ui/amount-input";
import { useBranchFilter } from "@/contexts/branchFilter/BranchFilterContext";
import { useFeatures } from "@/contexts/features/FeaturesContext";

// Local calendar date, NOT toISOString() (which is always UTC) — using UTC
// here silently defaults the expense date to the wrong day whenever the
// browser's local date and UTC disagree (any time near local midnight).
const todayISO = () => {
  const d = new Date();
  const y   = d.getFullYear();
  const m   = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
};

/* ------------------------------------------------------------------ */
/*  Upload zone (mirrors AddMember.jsx pattern)                        */
/* ------------------------------------------------------------------ */
const UploadZone = ({ accept, onChange }) => (
  <label className="flex flex-col items-center justify-center h-20 border-2 border-dashed border-border rounded-xl cursor-pointer hover:border-brand-primary/40 hover:bg-brand-primary/3 transition-colors group">
    <FileText className="h-5 w-5 text-muted-foreground/30 group-hover:text-brand-primary/30 mb-1 transition-colors" />
    <span className="text-xs font-medium text-muted-foreground group-hover:text-foreground">Click to upload receipt</span>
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

/* ------------------------------------------------------------------ */
/*  Confirm modal (delete)                                              */
/* ------------------------------------------------------------------ */
function ConfirmModal({ open, title, description, confirmLabel = "Confirm", onConfirm, onCancel, loading }) {
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center">
      <div className="absolute inset-0 bg-black/40 backdrop-blur-sm" onClick={onCancel} />
      <div className="relative bg-card rounded-2xl shadow-2xl max-w-sm w-full mx-4 p-6 space-y-4">
        <div className="flex items-center gap-3">
          <AlertCircle className="shrink-0 h-5 w-5 text-red-600" />
          <h2 className="text-base font-semibold text-foreground">{title}</h2>
        </div>
        <p className="text-sm text-muted-foreground leading-relaxed">{description}</p>
        <div className="flex gap-2.5 justify-end pt-1">
          <Button variant="outline" onClick={onCancel} disabled={loading} className="h-9">Cancel</Button>
          <Button onClick={onConfirm} disabled={loading} className="h-9 min-w-[90px] bg-red-600 text-white hover:bg-red-700">
            {loading ? <Loader2 className="h-4 w-4 animate-spin" /> : confirmLabel}
          </Button>
        </div>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ */
/*  Record / Edit Expense dialog                                       */
/* ------------------------------------------------------------------ */
function RecordExpenseDialog({ open, onOpenChange, categories, onCategoryAdded, onSubmit, expense, showBranch }) {
  const isEdit = Boolean(expense);
  const { branches } = useBranchFilter();
  const [branchId, setBranchId] = useState("");
  const [defaultBranch, setDefaultBranch] = useState(null);
  const [categoryId, setCategoryId] = useState("");
  const [newCategory, setNewCategory] = useState("");
  const [addingCategory, setAddingCategory] = useState(false);
  const [amount, setAmount] = useState("");
  const [description, setDescription] = useState("");
  const [incurredOn, setIncurredOn] = useState(todayISO);
  const [receipt, setReceipt] = useState(null);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => {
    if (open) {
      setCategoryId(expense ? String(expense.category) : "");
      setNewCategory("");
      setAddingCategory(false);
      setAmount(expense ? String(expense.amount) : "");
      setDescription(expense?.description || "");
      setIncurredOn(expense?.incurred_on || todayISO());
      setReceipt(null);
      setError(null);
      setBranchId(expense?.branch ? String(expense.branch) : "");
      // Every expense belongs to a branch: ask the server which one a new
      // expense goes to (own branch → branch being viewed → Main Branch).
      if (showBranch) {
        ExpenseService.getDefaultBranch()
          .then((d) => {
            setDefaultBranch(d);
            if (!expense?.branch) setBranchId(String(d.id));
          })
          .catch(() => setDefaultBranch(null));
      }
    }
  }, [open, expense, showBranch]);

  const branchLocked = defaultBranch?.locked || branches.length === 0;
  const branchLabel = branches.find((b) => String(b.id) === branchId)?.name
    || (isEdit ? expense?.branch_name : defaultBranch?.name) || "Main Branch";

  const handleAddCategory = async () => {
    if (!newCategory.trim()) return;
    try {
      const cat = await ExpenseService.addCategory({ name: newCategory.trim() });
      onCategoryAdded(cat);
      setCategoryId(String(cat.id));
      setNewCategory("");
      setAddingCategory(false);
    } catch (err) {
      setError("Failed to add category. Please try again.");
    }
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError(null);

    if (!categoryId) {
      setError("Select an expense category.");
      return;
    }
    const parsedAmount = parseFloat(amount);
    if (!amount || isNaN(parsedAmount) || parsedAmount <= 0) {
      setError("Enter a valid amount greater than 0.");
      return;
    }
    if (!incurredOn) {
      setError("Select the date the expense was incurred.");
      return;
    }

    const formData = new FormData();
    formData.append("category", categoryId);
    formData.append("amount", parsedAmount);
    formData.append("description", description);
    formData.append("incurred_on", incurredOn);
    if (receipt) formData.append("receipt", receipt);
    if (showBranch && !branchLocked && branchId) formData.append("branch", branchId);

    setSubmitting(true);
    try {
      await onSubmit(formData);
      onOpenChange(false);
    } catch (err) {
      setError(err?.response?.data?.detail || `Failed to ${isEdit ? "update" : "record"} expense. Please try again.`);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{isEdit ? "Edit Expense" : "Record Expense"}</DialogTitle>
          <DialogDescription>
            {isEdit ? "Update this expense entry." : "Log an operating expense — rent, salaries, utilities, and more."}
          </DialogDescription>
        </DialogHeader>

        <form onSubmit={handleSubmit} className="space-y-4">
          <div className="space-y-2">
            <Label>Category</Label>
            {addingCategory ? (
              <div className="flex items-center gap-2">
                <Input
                  placeholder="New category name"
                  value={newCategory}
                  onChange={(e) => setNewCategory(e.target.value)}
                  autoFocus
                />
                <Button type="button" size="sm" onClick={handleAddCategory}>Add</Button>
                <Button type="button" size="sm" variant="ghost" onClick={() => setAddingCategory(false)}>Cancel</Button>
              </div>
            ) : (
              <div className="flex items-center gap-2">
                <Select value={categoryId} onValueChange={setCategoryId}>
                  <SelectTrigger className="flex-1">
                    <SelectValue placeholder="Select a category" />
                  </SelectTrigger>
                  <SelectContent>
                    {categories.map((c) => (
                      <SelectItem key={c.id} value={String(c.id)}>{c.name}</SelectItem>
                    ))}
                  </SelectContent>
                </Select>
                <Button type="button" size="sm" variant="outline" onClick={() => setAddingCategory(true)}>
                  New
                </Button>
              </div>
            )}
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-2">
              <Label htmlFor="expense-amount">Amount</Label>
              <AmountInput
                id="expense-amount"
               
                step="0.01"
                min="0.01"
                placeholder="0.00"
                value={amount}
                onChange={(e) => setAmount(e.target.value)}
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="expense-date">Date incurred</Label>
              <DatePicker value={incurredOn} onChange={setIncurredOn} placeholder="Pick a date" />
            </div>
          </div>

          {showBranch && (
            <div className="space-y-2">
              <Label>Branch</Label>
              {branchLocked ? (
                <p className="h-9 flex items-center rounded-md border border-border bg-muted/40 px-3 text-sm">{branchLabel}</p>
              ) : (
                <Select value={branchId} onValueChange={setBranchId}>
                  <SelectTrigger><SelectValue placeholder="Select a branch" /></SelectTrigger>
                  <SelectContent>
                    {branches.filter((b) => b.is_active || String(b.id) === branchId).map((b) => (
                      <SelectItem key={b.id} value={String(b.id)}>{b.name}</SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              )}
            </div>
          )}

          <div className="space-y-2">
            <Label htmlFor="expense-description">Description (optional)</Label>
            <Input
              id="expense-description"
              type="text"
              placeholder="e.g. July office rent"
              value={description}
              onChange={(e) => setDescription(e.target.value)}
            />
          </div>

          <div className="space-y-2">
            <Label>Receipt (optional)</Label>
            {receipt ? (
              <UploadedFileChip name={receipt.name} onRemove={() => setReceipt(null)} />
            ) : (
              <>
                {isEdit && expense?.receipt && (
                  <a href={expense.receipt} target="_blank" rel="noopener noreferrer" className="text-xs text-brand-primary hover:underline flex items-center gap-1 mb-1.5">
                    <FileText className="h-3 w-3" /> Current receipt on file — view
                  </a>
                )}
                <UploadZone accept=".pdf,.jpg,.jpeg,.png" onChange={(e) => setReceipt(e.target.files?.[0] || null)} />
              </>
            )}
          </div>

          {error && (
            <div className="flex items-center gap-2 rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">
              <AlertCircle className="h-4 w-4 shrink-0" />
              <span>{error}</span>
            </div>
          )}

          <DialogFooter>
            <Button type="button" variant="ghost" onClick={() => onOpenChange(false)} disabled={submitting}>
              Cancel
            </Button>
            <Button type="submit" disabled={submitting}>
              {submitting ? "Saving…" : isEdit ? "Save Changes" : "Record Expense"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

/* ------------------------------------------------------------------ */
/*  PDF Export (client-side via jsPDF + autoTable)                     */
/* ------------------------------------------------------------------ */
const exportExpensesToPDF = async (rows, currencySymbol, showBranch) => {
  const { default: jsPDF } = await import("jspdf");
  const { default: autoTable } = await import("jspdf-autotable");

  const doc = new jsPDF({ orientation: "landscape", unit: "mm", format: "a4" });

  doc.setFontSize(14);
  doc.setTextColor(25, 67, 53);
  doc.text("Expenses Report", 14, 16);
  doc.setFontSize(9);
  doc.setTextColor(100);
  doc.text(`Generated: ${new Date().toLocaleDateString("en-KE", { day: "numeric", month: "long", year: "numeric" })}`, 14, 22);
  doc.text(`Total records: ${rows.length}`, 14, 27);

  const columns = [
    { header: "Date",         dataKey: "date" },
    { header: "Category",     dataKey: "category" },
    ...(showBranch ? [{ header: "Branch", dataKey: "branch" }] : []),
    { header: "Amount",       dataKey: "amount" },
    { header: "Description",  dataKey: "description" },
    { header: "Recorded By",  dataKey: "recordedBy" },
    { header: "Status",       dataKey: "status" },
  ];

  const body = rows.map((e) => ({
    date:        new Date(e.incurred_on).toLocaleDateString("en-KE", { day: "numeric", month: "short", year: "numeric" }),
    category:    e.category_name || "—",
    branch:      e.branch_name || "Main Branch",
    amount:      `${currencySymbol} ${Number(e.amount).toLocaleString()}`,
    description: e.description || "—",
    recordedBy:  e.recorded_by || "—",
    status:      e.approved ? "Approved" : "Pending",
  }));

  autoTable(doc, {
    startY: 32,
    columns,
    body,
    headStyles: { fillColor: [25, 67, 53], textColor: 255, fontStyle: "bold", fontSize: 8 },
    bodyStyles: { fontSize: 8, textColor: 50 },
    alternateRowStyles: { fillColor: [245, 247, 250] },
    margin: { left: 14, right: 14 },
  });

  doc.save(`expenses-${new Date().toISOString().slice(0, 10)}.pdf`);
};

/* ------------------------------------------------------------------ */
/*  Page                                                                */
/* ------------------------------------------------------------------ */
export default function ExpensesPage() {
  const { fmt, sym: currencySymbol } = useCurrency();
  const { hasPermission } = usePermissions();
  const canManageExpenses = hasPermission("expenses.add");
  const { isFeatureEnabled } = useFeatures();
  const showBranch = isFeatureEnabled("multi_branch");

  const [expenses,        setExpenses]        = useState([]);
  const [categories,      setCategories]      = useState([]);
  const [loading,         setLoading]         = useState(true);
  const [error,           setError]           = useState(null);
  const [search,          setSearch]          = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  const [monthFilter,     setMonthFilter]     = useState("");
  const [dialogOpen,      setDialogOpen]      = useState(false);
  const [editingExpense,  setEditingExpense]  = useState(null);
  const [approvingId,     setApprovingId]     = useState(null);
  const [deleteModal,     setDeleteModal]     = useState({ open: false, expense: null });
  const [deleting,        setDeleting]        = useState(false);
  const [exporting,       setExporting]       = useState(false);
  const [toast,           setToast]           = useState(null);

  const [page,     setPage]     = useState(1);
  const [count,    setCount]    = useState(0);
  const [hasNext,  setHasNext]  = useState(false);
  const [hasPrev,  setHasPrev]  = useState(false);
  const pageSize = 20; // matches backend DEFAULT_PAGINATION_CLASS PAGE_SIZE

  const [stats, setStats] = useState({ total_amount: 0, entries: 0, pending_approval: 0 });

  const showToast = (type, message) => { setToast({ type, message }); setTimeout(() => setToast(null), type === "error" ? 10000 : 4000); };

  // Debounce free-text search before it hits the API.
  useEffect(() => {
    const t = setTimeout(() => setDebouncedSearch(search), 350);
    return () => clearTimeout(t);
  }, [search]);

  useEffect(() => { ExpenseService.listCategories().then(setCategories).catch(() => {}); }, []);

  useEffect(() => { setPage(1); }, [debouncedSearch, monthFilter]);

  const buildParams = () => {
    const params = { page };
    if (debouncedSearch) params.search = debouncedSearch;
    if (monthFilter) params.month = monthFilter;
    return params;
  };

  const fetchData = async () => {
    setLoading(true);
    setError(null);
    try {
      const [expenseRes, statsRes] = await Promise.all([
        ExpenseService.listExpenses(buildParams()),
        ExpenseService.getExpenseStats(monthFilter ? { month: monthFilter } : {}),
      ]);
      setExpenses(expenseRes.results || []);
      setCount(expenseRes.count ?? (expenseRes.results || []).length);
      setHasNext(Boolean(expenseRes.next));
      setHasPrev(Boolean(expenseRes.previous));
      setStats(statsRes);
    } catch (err) {
      console.error(err);
      setError("Failed to load expenses.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { fetchData(); }, [page, debouncedSearch, monthFilter]);

  const handleRecordExpense = async (formData) => {
    await ExpenseService.addExpense(formData);
    await fetchData();
  };

  const handleUpdateExpense = async (formData) => {
    await ExpenseService.updateExpense(editingExpense.id, formData);
    setEditingExpense(null);
    await fetchData();
  };

  const openEdit = (expense) => { setEditingExpense(expense); setDialogOpen(true); };
  const openAdd = () => { setEditingExpense(null); setDialogOpen(true); };

  const handleApprove = async (id) => {
    setApprovingId(id);
    try {
      await ExpenseService.approveExpense(id);
      await fetchData();
    } catch (err) {
      console.error(err);
    } finally {
      setApprovingId(null);
    }
  };

  const handleConfirmDelete = async () => {
    if (!deleteModal.expense) return;
    setDeleting(true);
    try {
      await ExpenseService.deleteExpense(deleteModal.expense.id);
      showToast("success", "Expense deleted.");
      setDeleteModal({ open: false, expense: null });
      await fetchData();
    } catch (err) {
      showToast("error", err?.response?.data?.detail || "Failed to delete expense.");
    } finally {
      setDeleting(false);
    }
  };

  const handleExport = async () => {
    setExporting(true);
    try {
      // Export the full filtered set, not just the current page.
      const all = await ExpenseService.listExpenses({
        ...(debouncedSearch ? { search: debouncedSearch } : {}),
        ...(monthFilter ? { month: monthFilter } : {}),
        page_size: 100000,
      });
      await exportExpensesToPDF(all.results || [], currencySymbol, showBranch);
    } catch (e) {
      showToast("error", "PDF export failed. Please try again.");
      console.error(e);
    } finally {
      setExporting(false);
    }
  };

  const totalPages = Math.max(1, Math.ceil(count / pageSize));

  return (
    <div className="min-h-screen bg-background text-foreground">
      {toast && (
        <div className={`fixed top-4 right-4 z-[100] max-w-sm rounded-xl border px-4 py-3 shadow-lg flex items-center gap-2 text-sm font-medium ${
          toast.type === "success" ? "bg-emerald-50 border-emerald-200 text-emerald-800" : "bg-red-50 border-red-200 text-red-800"
        }`}>
          {toast.message}
        </div>
      )}

      <ConfirmModal
        open={deleteModal.open}
        title="Delete Expense"
        description={deleteModal.expense ? `Delete this ${deleteModal.expense.category_name || "expense"} entry of ${fmt(deleteModal.expense.amount)}? This cannot be undone.` : ""}
        confirmLabel="Delete"
        onConfirm={handleConfirmDelete}
        onCancel={() => setDeleteModal({ open: false, expense: null })}
        loading={deleting}
      />

      <header className="sticky top-0 z-20 border-b border-border/60 bg-background/90 backdrop-blur-sm">
        <div className="flex items-center justify-between px-4 sm:px-6 lg:px-16 xl:px-28 py-3.5">
          <div>
            <p className="text-[11px] font-semibold uppercase tracking-widest text-muted-foreground">Accounting</p>
            <h1 className="text-lg font-semibold leading-tight tracking-tight">Expenses</h1>
          </div>
          <div className="flex items-center gap-2">
            <Button size="sm" className="gap-1.5" onClick={openAdd}>
              <Plus className="h-3.5 w-3.5" /> Record Expense
            </Button>
          </div>
        </div>
      </header>

      <main className="py-6 px-4 sm:px-6 lg:px-16 xl:px-28 space-y-5">

        {error && !loading && (
          <div className="flex items-center gap-3 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
            <AlertCircle className="h-4 w-4 shrink-0" />
            <span>{error}</span>
            <Button size="sm" variant="ghost" className="ml-auto h-7 text-red-700 hover:bg-red-100" onClick={fetchData}>
              Retry
            </Button>
          </div>
        )}

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
          <Card className="border-0 bg-brand-primary text-white shadow-sm overflow-hidden">
            <CardContent className="p-5 flex items-center gap-4">
              <ReceiptText className="h-6 w-6 shrink-0 text-white/80" />
              <div>
                <p className="text-[11px] font-semibold uppercase tracking-widest text-white/60 mb-1">Total Expenses</p>
                <p className="text-2xl font-semibold tracking-tight">{fmt(stats.total_amount)}</p>
              </div>
            </CardContent>
          </Card>
          <Card className="border border-brand-primary/15 bg-brand-primary/5 shadow-none">
            <CardContent className="p-5 flex items-center gap-4">
              <FileText className="h-6 w-6 shrink-0 text-brand-primary" />
              <div>
                <p className="text-[11px] font-semibold uppercase tracking-widest text-brand-primary/60 mb-1">Entries</p>
                <p className="text-2xl font-semibold tracking-tight text-foreground">{stats.entries}</p>
              </div>
            </CardContent>
          </Card>
          <Card className="border border-brand-primary/20 bg-brand-primary/5 shadow-none">
            <CardContent className="p-5 flex items-center gap-4">
              <Clock className="h-6 w-6 shrink-0 text-brand-primary" />
              <div>
                <p className="text-[11px] font-semibold uppercase tracking-widest text-brand-primary/60 mb-1">Pending Approval</p>
                <p className="text-2xl font-semibold tracking-tight text-brand-primary">{stats.pending_approval}</p>
              </div>
            </CardContent>
          </Card>
        </div>

        <Card className="border border-border/60">
          <CardHeader className="px-5 py-4 border-b border-border/60">
            <div className="flex flex-col sm:flex-row sm:items-center gap-3">
              <CardTitle className="text-sm font-semibold tracking-tight">Expense Records</CardTitle>
              <div className="flex flex-wrap items-center gap-2 sm:ml-auto">
                <MonthPicker value={monthFilter} onChange={setMonthFilter} className="h-8 w-40 text-xs" />
                <div className="relative">
                  <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-3.5 w-3.5 text-muted-foreground pointer-events-none" />
                  <Input
                    placeholder="Search category or description…"
                    value={search}
                    onChange={(e) => setSearch(e.target.value)}
                    className="pl-8 h-8 text-sm w-56"
                  />
                </div>
                <ExportButtons pdf={handleExport} busy={{ pdf: exporting }} disabled={count === 0}
                               onRefresh={fetchData} className="sm:ml-0" />
              </div>
            </div>
          </CardHeader>

          <CardContent className="p-0">
            {loading ? (
              <div className="space-y-2 p-4">
                {Array.from({ length: 6 }).map((_, i) => <Skeleton key={i} className="h-10 w-full rounded-md" />)}
              </div>
            ) : expenses.length === 0 ? (
              <div className="flex flex-col items-center justify-center py-16 text-muted-foreground">
                <ReceiptText className="h-10 w-10 mb-3 opacity-30" />
                <p className="text-sm">No expenses recorded yet.</p>
              </div>
            ) : (
              <div className="overflow-x-auto">
                <Table>
                  <TableHeader>
                    <TableRow className={HEAD_ROW}>
                      {["Date", "Category", ...(showBranch ? ["Branch"] : []), "Amount", "Description", "Recorded By", "Status", ""].map((h) => (
                        <TableHead key={h} className="px-5 py-3 text-[11px] font-semibold uppercase tracking-widest text-muted-foreground">
                          {h}
                        </TableHead>
                      ))}
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {expenses.map((e) => (
                      <TableRow key={e.id} className="border-b border-border/40 last:border-0 hover:bg-muted/40 transition-colors">
                        <TableCell className="px-5 py-3.5 text-sm tabular-nums text-muted-foreground whitespace-nowrap">
                          {new Date(e.incurred_on).toLocaleDateString("en-KE", { day: "numeric", month: "short", year: "numeric" })}
                        </TableCell>
                        <TableCell className="px-5 py-3.5 text-sm font-medium">{e.category_name}</TableCell>
                        {showBranch && (
                          <TableCell className="px-5 py-3.5 text-sm text-muted-foreground whitespace-nowrap">{e.branch_name || "Main Branch"}</TableCell>
                        )}
                        <TableCell className="px-5 py-3.5 text-sm font-semibold tabular-nums">{fmt(e.amount)}</TableCell>
                        <TableCell className="px-5 py-3.5 text-sm text-muted-foreground max-w-[220px] truncate">
                          {e.description || <span className="text-muted-foreground/40">—</span>}
                        </TableCell>
                        <TableCell className="px-5 py-3.5 text-xs text-muted-foreground">{e.recorded_by || "—"}</TableCell>
                        <TableCell className="px-5 py-3.5">
                          {e.approved ? (
                            <span className="inline-flex items-center gap-1 rounded-md border border-emerald-200 bg-emerald-50 px-2 py-0.5 text-[11px] font-semibold uppercase tracking-wider text-emerald-700">
                              <CheckCircle className="h-3 w-3" /> Approved
                            </span>
                          ) : (
                            <span className="inline-flex items-center gap-1 rounded-md border border-brand-primary/20 bg-brand-primary/5 px-2 py-0.5 text-[11px] font-semibold uppercase tracking-wider text-brand-primary/80">
                              <Clock className="h-3 w-3" /> Pending
                            </span>
                          )}
                        </TableCell>
                        <TableCell className="px-5 py-3.5">
                          <div className="flex items-center gap-1">
                            {!e.approved && (
                              <Button
                                size="sm" variant="outline" className="h-7 text-xs gap-1"
                                disabled={approvingId === e.id}
                                onClick={() => handleApprove(e.id)}
                              >
                                {approvingId === e.id ? <Loader2 className="h-3 w-3 animate-spin" /> : <CheckCircle className="h-3 w-3" />}
                                Approve
                              </Button>
                            )}
                            {canManageExpenses && (
                              <>
                                <button
                                  onClick={() => openEdit(e)}
                                  className="p-1.5 rounded-lg hover:bg-brand-primary/10 text-muted-foreground hover:text-brand-primary transition-colors"
                                  title="Edit expense"
                                >
                                  <Pencil size={14} />
                                </button>
                                <button
                                  onClick={() => setDeleteModal({ open: true, expense: e })}
                                  className="p-1.5 rounded-lg hover:bg-red-50 text-muted-foreground hover:text-red-500 transition-colors"
                                  title="Delete expense"
                                >
                                  <Trash2 size={14} />
                                </button>
                              </>
                            )}
                          </div>
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </div>
            )}

            {count > 0 && (
              <div className="flex items-center justify-between px-5 py-3.5 border-t border-border/60">
                <p className="text-xs text-muted-foreground">
                  {(page - 1) * pageSize + 1}–{Math.min(page * pageSize, count)} of {count} entries
                </p>
                <div className="flex items-center gap-2">
                  <Button variant="outline" size="sm" className="h-8 px-3 text-xs gap-1" onClick={() => setPage((p) => Math.max(1, p - 1))} disabled={!hasPrev || loading}>
                    <ChevronLeft className="h-3.5 w-3.5" /> Prev
                  </Button>
                  <span className="text-xs text-muted-foreground px-1">{page} / {totalPages}</span>
                  <Button variant="outline" size="sm" className="h-8 px-3 text-xs gap-1" onClick={() => setPage((p) => p + 1)} disabled={!hasNext || loading}>
                    Next <ChevronRight className="h-3.5 w-3.5" />
                  </Button>
                </div>
              </div>
            )}
          </CardContent>
        </Card>

      </main>

      <RecordExpenseDialog
        open={dialogOpen}
        onOpenChange={(open) => { setDialogOpen(open); if (!open) setEditingExpense(null); }}
        categories={categories}
        onCategoryAdded={(cat) => setCategories((prev) => [...prev, cat])}
        onSubmit={editingExpense ? handleUpdateExpense : handleRecordExpense}
        expense={editingExpense}
        showBranch={showBranch}
      />
    </div>
  );
}
