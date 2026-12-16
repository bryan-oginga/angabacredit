import { useEffect, useState } from "react";
import DocumentsService from "@/services/api/DocumentsService";
import { viewDocument, printDocument, downloadDocument } from "@/utils/documentViewer";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Skeleton } from "@/components/ui/skeleton";
import { usePermissions } from '@/hooks/permissions/usePermissions';
import {
  Select, SelectTrigger, SelectValue, SelectContent, SelectItem,
} from "@/components/ui/select";
import {
  Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter,
} from "@/components/ui/dialog";
import {
  Plus, Search, RefreshCw, AlertCircle, FileText, X, Loader2, Pencil, Trash2,
  Eye, Download, Printer, FolderOpen, CheckCircle,
} from "lucide-react";

const CATEGORIES = [
  { value: "registration_forms",   label: "Registration Forms" },
  { value: "terms_and_conditions", label: "Terms & Conditions" },
  { value: "employee_contracts",   label: "Employee Contracts" },
  { value: "policies",             label: "Policies" },
  { value: "other",                label: "Other" },
];
const categoryLabel = (value) => CATEGORIES.find((c) => c.value === value)?.label || value;

/* ------------------------------------------------------------------ */
/*  Upload zone (mirrors ExpensesPage.jsx pattern)                     */
/* ------------------------------------------------------------------ */
const UploadZone = ({ onChange }) => (
  <label className="flex flex-col items-center justify-center h-20 border-2 border-dashed border-border rounded-xl cursor-pointer hover:border-brand-primary/40 hover:bg-brand-primary/3 transition-colors group">
    <FileText className="h-5 w-5 text-muted-foreground/30 group-hover:text-brand-primary/30 mb-1 transition-colors" />
    <span className="text-xs font-medium text-muted-foreground group-hover:text-foreground">Click to upload PDF</span>
    <input type="file" className="hidden" accept=".pdf" onChange={onChange} />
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
/*  Confirm modal (delete)                                             */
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
/*  Upload / Edit dialog                                               */
/* ------------------------------------------------------------------ */
function DocumentDialog({ open, onOpenChange, onSubmit, document }) {
  const isEdit = Boolean(document);
  const [title, setTitle]             = useState("");
  const [category, setCategory]       = useState("other");
  const [description, setDescription] = useState("");
  const [file, setFile]               = useState(null);
  const [submitting, setSubmitting]   = useState(false);
  const [error, setError]             = useState(null);

  useEffect(() => {
    if (open) {
      setTitle(document?.title || "");
      setCategory(document?.category || "other");
      setDescription(document?.description || "");
      setFile(null);
      setError(null);
    }
  }, [open, document]);

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError(null);

    if (!title.trim()) { setError("Enter a document title."); return; }
    if (!isEdit && !file) { setError("Select a PDF file to upload."); return; }

    const formData = new FormData();
    formData.append("title", title.trim());
    formData.append("category", category);
    formData.append("description", description);
    if (file) formData.append("file", file);

    setSubmitting(true);
    try {
      await onSubmit(formData);
      onOpenChange(false);
    } catch (err) {
      setError(err?.response?.data?.file?.[0] || err?.response?.data?.detail || `Failed to ${isEdit ? "update" : "upload"} document. Please try again.`);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{isEdit ? "Edit Document" : "Upload Document"}</DialogTitle>
          <DialogDescription>
            {isEdit ? "Update this document's details, or replace the file." : "Add a PDF to the organization's document library."}
          </DialogDescription>
        </DialogHeader>

        <form onSubmit={handleSubmit} className="space-y-4">
          <div className="space-y-2">
            <Label htmlFor="doc-title">Title</Label>
            <Input
              id="doc-title"
              placeholder="e.g. Member Registration Form"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
            />
          </div>

          <div className="space-y-2">
            <Label>Category</Label>
            <Select value={category} onValueChange={setCategory}>
              <SelectTrigger>
                <SelectValue placeholder="Select a category" />
              </SelectTrigger>
              <SelectContent>
                {CATEGORIES.map((c) => (
                  <SelectItem key={c.value} value={c.value}>{c.label}</SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>

          <div className="space-y-2">
            <Label htmlFor="doc-description">Description (optional)</Label>
            <Textarea
              id="doc-description"
              placeholder="What this document is for…"
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              rows={2}
            />
          </div>

          <div className="space-y-2">
            <Label>{isEdit ? "Replace file (optional)" : "File"}</Label>
            {file ? (
              <UploadedFileChip name={file.name} onRemove={() => setFile(null)} />
            ) : (
              <>
                {isEdit && document?.file_name && (
                  <p className="text-xs text-muted-foreground flex items-center gap-1 mb-1.5">
                    <FileText className="h-3 w-3" /> Current file: {document.file_name}
                  </p>
                )}
                <UploadZone onChange={(e) => setFile(e.target.files?.[0] || null)} />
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
              {submitting ? "Saving…" : isEdit ? "Save Changes" : "Upload Document"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

/* ------------------------------------------------------------------ */
/*  Page                                                                */
/* ------------------------------------------------------------------ */
export default function DocumentsPage() {
  const { hasPermission } = usePermissions();
  const canManageDocuments = hasPermission("documents.add");

  const [documents, setDocuments]   = useState([]);
  const [loading, setLoading]       = useState(true);
  const [error, setError]           = useState(null);
  const [search, setSearch]         = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  const [activeCategory, setActiveCategory]   = useState("");
  const [dialogOpen, setDialogOpen]       = useState(false);
  const [editingDocument, setEditingDocument] = useState(null);
  const [deleteModal, setDeleteModal]     = useState({ open: false, document: null });
  const [deleting, setDeleting]           = useState(false);
  const [toast, setToast]                 = useState(null);

  const showToast = (type, message) => { setToast({ type, message }); setTimeout(() => setToast(null), type === "error" ? 10000 : 4000); };

  useEffect(() => {
    const t = setTimeout(() => setDebouncedSearch(search), 350);
    return () => clearTimeout(t);
  }, [search]);

  const fetchData = async () => {
    setLoading(true);
    setError(null);
    try {
      const params = {};
      if (activeCategory) params.category = activeCategory;
      if (debouncedSearch) params.search = debouncedSearch;
      const results = await DocumentsService.listDocuments(params);
      setDocuments(results);
    } catch (err) {
      console.error(err);
      setError("Failed to load documents.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { fetchData(); }, [activeCategory, debouncedSearch]);

  const handleUpload = async (formData) => {
    await DocumentsService.addDocument(formData);
    showToast("success", "Document uploaded.");
    await fetchData();
  };

  const handleUpdate = async (formData) => {
    await DocumentsService.updateDocument(editingDocument.id, formData);
    setEditingDocument(null);
    showToast("success", "Document updated.");
    await fetchData();
  };

  const openEdit = (doc) => { setEditingDocument(doc); setDialogOpen(true); };
  const openAdd = () => { setEditingDocument(null); setDialogOpen(true); };

  const handleConfirmDelete = async () => {
    if (!deleteModal.document) return;
    setDeleting(true);
    try {
      await DocumentsService.deleteDocument(deleteModal.document.id);
      showToast("success", "Document deleted.");
      setDeleteModal({ open: false, document: null });
      await fetchData();
    } catch (err) {
      showToast("error", err?.response?.data?.detail || "Failed to delete document.");
    } finally {
      setDeleting(false);
    }
  };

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
        title="Delete Document"
        description={deleteModal.document ? `Delete "${deleteModal.document.title}"? This cannot be undone.` : ""}
        confirmLabel="Delete"
        onConfirm={handleConfirmDelete}
        onCancel={() => setDeleteModal({ open: false, document: null })}
        loading={deleting}
      />

      <header className="mx-auto max-w-5xl px-4 pt-6 sm:px-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <FolderOpen className="h-6 w-6 text-brand-primary dark:text-brand-secondary" />
            <div>
              <h1 className="text-xl font-bold tracking-tight text-foreground">Documents</h1>
              <p className="text-xs text-muted-foreground">Forms, terms, contracts and policies</p>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <Button variant="ghost" size="sm" className="gap-1.5 text-muted-foreground" onClick={fetchData}>
              <RefreshCw className="h-3.5 w-3.5" /> Refresh
            </Button>
            {canManageDocuments && (
              <Button size="sm" className="gap-1.5" onClick={openAdd}>
                <Plus className="h-3.5 w-3.5" /> Upload Document
              </Button>
            )}
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-5xl px-4 py-5 sm:px-6 space-y-5">

        {error && !loading && (
          <div className="flex items-center gap-3 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
            <AlertCircle className="h-4 w-4 shrink-0" />
            <span>{error}</span>
            <Button size="sm" variant="ghost" className="ml-auto h-7 text-red-700 hover:bg-red-100" onClick={fetchData}>
              Retry
            </Button>
          </div>
        )}

        <Card className="border border-border/60">
          <div className="px-5 py-4 border-b border-border/60 flex flex-col sm:flex-row sm:items-center gap-3">
            <div className="flex items-center gap-1.5 flex-wrap">
              <button
                onClick={() => setActiveCategory("")}
                className={`px-3 py-1.5 rounded-full text-xs font-semibold transition-colors ${
                  activeCategory === "" ? "bg-brand-primary text-white" : "bg-muted text-muted-foreground hover:bg-muted/70"
                }`}
              >
                All
              </button>
              {CATEGORIES.map((c) => (
                <button
                  key={c.value}
                  onClick={() => setActiveCategory(c.value)}
                  className={`px-3 py-1.5 rounded-full text-xs font-semibold transition-colors ${
                    activeCategory === c.value ? "bg-brand-primary text-white" : "bg-muted text-muted-foreground hover:bg-muted/70"
                  }`}
                >
                  {c.label}
                </button>
              ))}
            </div>
            <div className="relative sm:ml-auto">
              <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-3.5 w-3.5 text-muted-foreground pointer-events-none" />
              <Input
                placeholder="Search documents…"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                className="pl-8 h-8 text-sm w-56"
              />
            </div>
          </div>

          <CardContent className="p-0">
            {loading ? (
              <div className="space-y-2 p-4">
                {Array.from({ length: 5 }).map((_, i) => <Skeleton key={i} className="h-14 w-full rounded-md" />)}
              </div>
            ) : documents.length === 0 ? (
              <div className="flex flex-col items-center justify-center py-16 text-muted-foreground">
                <FolderOpen className="h-10 w-10 mb-3 opacity-30" />
                <p className="text-sm">No documents in this category yet.</p>
              </div>
            ) : (
              <div className="divide-y divide-border/40">
                {documents.map((doc) => (
                  <div key={doc.id} className="flex items-center gap-4 px-5 py-3.5 hover:bg-muted/30 transition-colors">
                    <FileText className="shrink-0 h-5 w-5 text-brand-primary" />
                    <div className="min-w-0 flex-1">
                      <p className="text-sm font-medium text-foreground truncate">{doc.title}</p>
                      <div className="flex items-center gap-2 mt-0.5 text-xs text-muted-foreground">
                        <span className="inline-flex items-center rounded-md border border-border px-1.5 py-0.5 font-medium">
                          {doc.category_display || categoryLabel(doc.category)}
                        </span>
                        {doc.uploaded_by_name && <span>· {doc.uploaded_by_name}</span>}
                        <span>· {new Date(doc.created_at).toLocaleDateString("en-UG", { day: "numeric", month: "short", year: "numeric" })}</span>
                      </div>
                    </div>
                    <div className="flex items-center gap-1 shrink-0">
                      <button
                        onClick={() => viewDocument(doc.file_url)}
                        className="p-1.5 rounded-lg hover:bg-brand-primary/10 text-muted-foreground hover:text-brand-primary transition-colors"
                        title="View"
                      >
                        <Eye size={14} />
                      </button>
                      <button
                        onClick={() => downloadDocument(doc.file_url, `${doc.title.replace(/\s+/g, "_")}.pdf`)}
                        className="p-1.5 rounded-lg hover:bg-brand-primary/10 text-muted-foreground hover:text-brand-primary transition-colors"
                        title="Download"
                      >
                        <Download size={14} />
                      </button>
                      <button
                        onClick={() => printDocument(doc.file_url, doc.title)}
                        className="p-1.5 rounded-lg hover:bg-brand-primary/10 text-muted-foreground hover:text-brand-primary transition-colors"
                        title="Print"
                      >
                        <Printer size={14} />
                      </button>
                      {canManageDocuments && (
                        <>
                          <button
                            onClick={() => openEdit(doc)}
                            className="p-1.5 rounded-lg hover:bg-brand-primary/10 text-muted-foreground hover:text-brand-primary transition-colors"
                            title="Edit document"
                          >
                            <Pencil size={14} />
                          </button>
                          <button
                            onClick={() => setDeleteModal({ open: true, document: doc })}
                            className="p-1.5 rounded-lg hover:bg-red-50 text-muted-foreground hover:text-red-500 transition-colors"
                            title="Delete document"
                          >
                            <Trash2 size={14} />
                          </button>
                        </>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>

      </main>

      {canManageDocuments && (
        <DocumentDialog
          open={dialogOpen}
          onOpenChange={(open) => { setDialogOpen(open); if (!open) setEditingDocument(null); }}
          onSubmit={editingDocument ? handleUpdate : handleUpload}
          document={editingDocument}
        />
      )}
    </div>
  );
}
