import { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import LoanService from '@/services/api/LoanService';
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { usePermissions } from "@/hooks/permissions/usePermissions";
import {
  Plus, Loader2, ArrowRight,
  Wallet, Pencil, Trash2, AlertTriangle,
} from "lucide-react";

/* ─────────────────────────────── utils ─────────────────────────────── */

const fmtDuration = (product) =>
  product.duration_unit === "calendar_month"
    ? `${product.loan_duration}mo (cal)`
    : `${product.loan_duration}d`;

/* ── confirm modal — matches the pattern used on Members/delete flows ── */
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
          <Button
            onClick={onConfirm}
            disabled={loading}
            className={cn("h-9 min-w-[90px]", confirmClass || "bg-red-600 text-white hover:bg-red-700")}
          >
            {loading ? <Loader2 className="h-4 w-4 animate-spin" /> : confirmLabel}
          </Button>
        </div>
      </div>
    </div>
  );
}

/* ── product card — rate first, then amount and term; nothing else ── */

// Products on flexible terms repay on repayment_cycle; installment_frequency
// is only the original rules' "every N days" (and keeps its default of 7).
const CYCLE_LABELS = {
  daily: "Daily", weekly: "Weekly", biweekly: "Every 2 weeks", monthly: "Monthly",
  bimonthly: "Every 2 months", quarterly: "Quarterly", lump_sum: "Lump sum",
};

const frequencyLabel = (product) => {
  if (product.repayment_cycle) return CYCLE_LABELS[product.repayment_cycle] || product.repayment_cycle;
  if (product.loan_type === "bullet") return "Lump sum";
  const f = Number(product.installment_frequency);
  if (f === 1) return "Daily";
  if (f === 7) return "Weekly";
  if (f === 14) return "Fortnightly";
  if (f === 30 || f === 31) return "Monthly";
  return `Every ${f} days`;
};

function ProductCard({ product, onEdit, onApply, onDelete, canEdit, canDelete, canApply }) {
  const active = product.is_active;
  const term = product.term_label || fmtDuration(product);

  return (
    <Card className={cn(
      "group flex flex-col rounded-2xl border border-brand-primary bg-brand-primary text-white shadow-sm transition-shadow hover:shadow-md",
      !active && "opacity-60",
    )}>
      <CardContent className="flex flex-1 flex-col p-5">
        {/* name + quiet actions */}
        <div className="flex items-center justify-between gap-2">
          <h3 className="truncate text-sm font-semibold text-white">{product.name}</h3>
          <div className="flex shrink-0 items-center gap-0.5 opacity-60 transition-opacity group-hover:opacity-100 focus-within:opacity-100">
            {canEdit && (
              <button
                onClick={onEdit}
                title="Edit product"
                className="flex h-7 w-7 items-center justify-center rounded-md text-white/80 hover:bg-white/10 hover:text-white"
              >
                <Pencil className="h-3.5 w-3.5" />
              </button>
            )}
            {canDelete && (
              <button
                onClick={onDelete}
                title="Delete product"
                className="flex h-7 w-7 items-center justify-center rounded-md text-white/80 hover:bg-white/10 hover:text-red-300"
              >
                <Trash2 className="h-3.5 w-3.5" />
              </button>
            )}
          </div>
        </div>

        {/* the one number that matters most */}
        <p className="mt-3 text-3xl font-bold leading-none text-white tabular-nums">
          {Number(product.interest_rate)}%
          <span className="ml-1.5 text-xs font-medium text-white/60">interest</span>
        </p>

        <p className="mt-3 text-sm font-medium text-white">
          {term} · {frequencyLabel(product)}
        </p>

        {product.item_types?.length > 0 && (
          <p className="mt-1 truncate text-xs text-white/70" title={product.item_types.map((t) => t.name).join(", ")}>
            {product.item_types.map((t) => t.name).join(" · ")}
          </p>
        )}

        <div className="mt-3 flex items-center justify-between">
          <span className={cn(
            "inline-flex items-center gap-1.5 text-xs font-medium",
            active ? "text-white" : "text-white/60",
          )}>
            <span className={cn("h-1.5 w-1.5 rounded-full", active ? "bg-brand-secondary" : "bg-white/40")} />
            {active ? "Active" : "Inactive"}
          </span>
          {canApply && active && (
            <button
              onClick={onApply}
              className="inline-flex items-center gap-1 text-xs font-semibold text-white hover:underline"
            >
              Apply <ArrowRight className="h-3.5 w-3.5" />
            </button>
          )}
        </div>
      </CardContent>
    </Card>
  );
}

/* ═══════════════════════════ PAGE ═══════════════════════════ */
const LoanProducts = () => {
  const navigate = useNavigate();
  const { hasPermission } = usePermissions();
  const canCreate = hasPermission("loan_products.add");
  const [loanProducts, setLoanProducts] = useState([]);
  const [loading, setLoading] = useState(true);
  const [deleteModal, setDeleteModal] = useState({ open: false, product: null });
  const [deleting, setDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState("");

  useEffect(() => { fetchLoanProducts(); }, []);

  const fetchLoanProducts = async () => {
    setLoading(true);
    try {
      const response = await LoanService.listLoanProducts();
      setLoanProducts(response || []);
    } catch (err) {
      console.error("Fetch error:", err);
    } finally {
      setLoading(false);
    }
  };

  const handleConfirmDelete = async () => {
    if (!deleteModal.product) return;
    setDeleting(true);
    setDeleteError("");
    try {
      await LoanService.deleteLoanProduct(deleteModal.product.id);
      setLoanProducts((prev) => prev.filter((p) => p.id !== deleteModal.product.id));
      setDeleteModal({ open: false, product: null });
    } catch (err) {
      const readable = err?.response?.data?.readable || "Could not delete this loan product. Please try again.";
      setDeleteError(readable);
    } finally {
      setDeleting(false);
    }
  };

  if (loading) return (
    <div className="flex flex-col justify-center items-center min-h-screen bg-background">
      <Loader2 className="animate-spin h-8 w-8 text-brand-primary mb-3" />
      <span className="text-sm text-muted-foreground">Loading loan products...</span>
    </div>
  );


  return (
    <div className="min-h-screen bg-background p-6">
      <div className="max-w-7xl mx-auto space-y-6">

        {/* ── Page header ── */}
        <div className="flex flex-col sm:flex-row sm:items-start sm:justify-between gap-4">
          <div className="space-y-1.5">
            <h1 className="text-3xl font-bold text-brand-primary flex items-center gap-3">
              Loan Products
            </h1>
            <p className="text-sm text-muted-foreground">
              Manage your loan portfolio and product offerings
            </p>
          </div>
          {canCreate && (
            <Button
              onClick={() => navigate('/loan-products/add')}
              className="bg-brand-primary text-white hover:bg-brand-accent font-semibold shadow-sm"
            >
              <Plus className="h-4 w-4 mr-2" />
              Create Product
            </Button>
          )}
        </div>

        {/* ── Product grid or empty state ── */}
        {loanProducts.length === 0 ? (
          <Card className="border-2 border-dashed border-border shadow-none rounded-2xl">
            <CardContent className="py-20 flex flex-col items-center gap-4">
              <Wallet className="h-6 w-6 text-muted-foreground" />
              <div className="text-center">
                <p className="text-sm font-bold text-muted-foreground">No loan products yet</p>
                <p className="text-xs text-muted-foreground mt-1 max-w-xs">
                  Create your first loan product to start offering loans to clients.
                </p>
              </div>
              {canCreate && (
                <Button
                  onClick={() => navigate('/loan-products/add')}
                  className="bg-brand-primary hover:bg-brand-primary/90 text-white mt-1"
                >
                  <Plus className="h-4 w-4 mr-2" /> Create First Product
                </Button>
              )}
            </CardContent>
          </Card>
        ) : (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-4">
            {/* active products first, then by name */}
            {[...loanProducts]
              .sort((a, b) => (b.is_active - a.is_active) || (a.name || "").localeCompare(b.name || ""))
              .map((product) => (
              <ProductCard
                key={product.id}
                product={product}
                canEdit={hasPermission("loan_products.change")}
                canDelete={hasPermission("loan_products.delete")}
                canApply={hasPermission("loans.add")}
                onEdit={() => navigate(`/loan-products/${product.id}/update`)}
                onApply={() => navigate(`/loan-applications/add?product=${product.id}`)}
                onDelete={() => { setDeleteError(""); setDeleteModal({ open: true, product }); }}
              />
            ))}
          </div>
        )}

      </div>

      <ConfirmModal
        open={deleteModal.open}
        title="Delete loan product"
        description={
          deleteError
            ? deleteError
            : deleteModal.product
              ? `"${deleteModal.product.name}" will be permanently deleted. This cannot be undone. If it already has loan applications linked to it, deletion will be blocked — deactivate it instead via Edit.`
              : ""
        }
        confirmLabel="Delete"
        confirmClass="bg-red-600 text-white hover:bg-red-700"
        onConfirm={handleConfirmDelete}
        onCancel={() => setDeleteModal({ open: false, product: null })}
        loading={deleting}
      />
    </div>
  );
};

export default LoanProducts;
