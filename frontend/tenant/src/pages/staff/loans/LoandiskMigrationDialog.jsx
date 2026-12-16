import { useEffect, useRef, useState } from "react";
import LoanService from "@/services/api/LoanService";
import { Button } from "@/components/ui/button";
import {
  Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter,
} from "@/components/ui/dialog";
import {
  AlertCircle, AlertTriangle, CheckCircle2, Download, FileArchive, Info, Loader2, Upload, XCircle,
} from "lucide-react";
import { cn } from "@/lib/utils";

const errorMessage = (err, fallback) =>
  err?.response?.data?.message || err?.response?.data?.detail || fallback;

const COUNTS = [
  ["borrowers", "clients"], ["loans", "loans"], ["repayments", "repayments"], ["guarantors", "guarantors"],
  ["collateral", "collateral items"], ["comments", "comments"], ["audit_entries", "activity log rows"],
];

const LEVEL = {
  error:   { icon: XCircle, cls: "text-destructive", label: "Not imported" },
  warning: { icon: AlertTriangle, cls: "text-amber-600", label: "Check" },
  info:    { icon: Info, cls: "text-muted-foreground", label: "Note" },
};

/* Upload the files Loandisk exports → preview (a full import, rolled back) → import. */
export default function LoandiskMigrationDialog({ open, onOpenChange, onImported }) {
  const [files, setFiles] = useState([]);
  const [products, setProducts] = useState([]);
  const [defaultProduct, setDefaultProduct] = useState("");
  const [mapping, setMapping] = useState({});
  const [preview, setPreview] = useState(null);
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState(null); // "preview" | "import" | "report"
  const [error, setError] = useState(null);
  const inputRef = useRef(null);

  useEffect(() => {
    if (!open) return;
    setFiles([]); setPreview(null); setResult(null); setError(null); setBusy(null); setMapping({});
    LoanService.listLoanProducts().then((p) => setProducts(p || [])).catch(() => setProducts([]));
  }, [open]);

  const options = (patch = {}) => ({ defaultProduct, products: mapping, ...patch });

  const runPreview = async (chosen, opts = options()) => {
    setPreview(null); setResult(null); setError(null);
    if (!chosen.length) return;
    setBusy("preview");
    try { setPreview(await LoanService.migrateFromLoandisk(chosen, { dryRun: true, ...opts })); }
    catch (err) { setError(errorMessage(err, "Could not read the files.")); }
    finally { setBusy(null); }
  };

  const addFiles = (list) => {
    const next = [...files];
    for (const f of list) if (!next.some((x) => x.name === f.name && x.size === f.size)) next.push(f);
    setFiles(next);
    runPreview(next);
  };

  const changeOption = (patch) => {
    if (patch.defaultProduct !== undefined) setDefaultProduct(patch.defaultProduct);
    if (patch.products !== undefined) setMapping(patch.products);
    if (files.length) runPreview(files, options(patch));
  };

  const runImport = async () => {
    setBusy("import"); setError(null);
    try {
      const res = await LoanService.migrateFromLoandisk(files, { dryRun: false, ...options() });
      setResult(res);
      onImported?.(res.summary);
    } catch (err) {
      setError(errorMessage(err, "Import failed — nothing was saved."));
    } finally { setBusy(null); }
  };

  const downloadReport = async (batch) => {
    setBusy("report");
    try { await LoanService.downloadMigrationReport(batch); }
    catch { setError("Could not download the report."); }
    finally { setBusy(null); }
  };

  const shown = result || preview;
  const summary = shown?.summary || {};
  const rec = shown?.reconciliation || {};
  const issues = [...(shown?.issues || [])].sort(
    (a, b) => ["error", "warning", "info"].indexOf(a.level) - ["error", "warning", "info"].indexOf(b.level),
  );
  const exportProducts = preview?.products_in_export || [];

  return (
    <Dialog open={open} onOpenChange={(v) => !busy && onOpenChange(v)}>
      <DialogContent className="sm:max-w-5xl max-h-[92vh] flex flex-col">
        <DialogHeader>
          <DialogTitle>Migrate from Loandisk</DialogTitle>
          <DialogDescription>
            Upload everything you exported from Loandisk. Clients, loans with their exact schedules, every
            repayment (closed loans too), write-offs, guarantors, collateral, comments and the activity log are
            imported, then checked against Loandisk's own figures.
          </DialogDescription>
        </DialogHeader>

        <div className="space-y-4 overflow-y-auto pr-1">
          {!result && (
            <div className="grid gap-3 md:grid-cols-2">
              <div className="rounded-lg border border-border p-4 text-xs text-muted-foreground space-y-1.5">
                <p className="text-sm font-medium text-foreground">Files to export from Loandisk</p>
                <p>• Borrowers → View Borrowers → <b>Export all pages</b> (all columns)</p>
                <p>• Loans → View All Loans, all statuses → <b>Export all pages</b> (all columns), or Export this page</p>
                <p>• Admin → Download Statements/Schedules → <b>Adjusted Loan Schedule</b> → All Borrowers (ZIP)</p>
                <p>• Repayments, Loans → Guarantors, Collateral (<b>Export all pages</b>), Loan Comments, Audit Management, Reports → All Entries</p>
                <p>Excel, CSV and ZIP files all work — upload them as downloaded.</p>
              </div>
              <div className="rounded-lg border border-border p-4 space-y-3">
                <label className="block text-xs">
                  <span className="font-medium text-foreground">Product for loans whose product isn't in the files</span>
                  <select
                    className="mt-1 w-full rounded-md border border-input bg-background px-2 py-1.5 text-sm"
                    value={defaultProduct}
                    onChange={(e) => changeOption({ defaultProduct: e.target.value })}
                    disabled={!!busy}
                  >
                    <option value="">None — report those loans</option>
                    {products.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                  </select>
                </label>
                {exportProducts.map((name) => (
                  <label key={name} className="block text-xs">
                    <span className="font-medium text-foreground">Loandisk "{name}" →</span>
                    <select
                      className="mt-1 w-full rounded-md border border-input bg-background px-2 py-1.5 text-sm"
                      value={mapping[name] || ""}
                      onChange={(e) => changeOption({ products: { ...mapping, [name]: e.target.value } })}
                      disabled={!!busy}
                    >
                      <option value="">Same name here (or the default above)</option>
                      {products.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                    </select>
                  </label>
                ))}
                <input
                  ref={inputRef}
                  type="file"
                  multiple
                  accept=".csv,.xlsx,.zip"
                  className="hidden"
                  onChange={(e) => { addFiles(Array.from(e.target.files || [])); e.target.value = ""; }}
                />
                <div className="flex flex-wrap gap-2">
                  <Button size="sm" className="gap-1.5" onClick={() => inputRef.current?.click()} disabled={!!busy}>
                    {busy === "preview" ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Upload className="h-3.5 w-3.5" />}
                    {files.length ? "Add files" : "Choose files"}
                  </Button>
                  {files.length > 0 && (
                    <Button size="sm" variant="ghost" onClick={() => { setFiles([]); setPreview(null); }} disabled={!!busy}>
                      Clear
                    </Button>
                  )}
                </div>
                {files.length > 0 && (
                  <p className="text-xs text-muted-foreground">{files.length} file{files.length === 1 ? "" : "s"}: {files.map((f) => f.name).join(", ")}</p>
                )}
              </div>
            </div>
          )}

          {error && (
            <div className="flex items-center gap-2 rounded-md border border-destructive/20 bg-destructive/10 px-3 py-2 text-sm text-destructive">
              <AlertCircle className="h-4 w-4 shrink-0" />
              <span>{error}</span>
            </div>
          )}

          {shown && (
            <>
              <div className={cn(
                "rounded-lg border px-4 py-3 text-sm space-y-2",
                result ? "border-emerald-500/30 bg-emerald-500/10" : "border-border bg-muted/40",
              )}>
                <p>
                  {result ? "Imported: " : "Ready to import: "}
                  {COUNTS.filter(([k]) => summary[k]).map(([k, label], i) => (
                    <span key={k}>{i > 0 && " · "}<b>{summary[k]}</b> {label}</span>
                  ))}
                  {!COUNTS.some(([k]) => summary[k]) && "nothing new"}
                  {summary.errors > 0 && <> · <b className="text-destructive">{summary.errors}</b> not imported</>}
                  {summary.warnings > 0 && <> · <b className="text-amber-600">{summary.warnings}</b> to check</>}
                  {!result && <span className="text-muted-foreground"> — nothing saved yet.</span>}
                </p>
                <p className="flex flex-wrap items-center gap-x-3 gap-y-1">
                  <span>
                    Reconciliation: <b>{rec.passed ?? 0}</b> of <b>{rec.checks ?? 0}</b> checks match Loandisk
                  </span>
                  {rec.mismatches?.length > 0
                    ? <span className="font-semibold text-destructive">{rec.mismatches.length} mismatches</span>
                    : <span className="inline-flex items-center gap-1 text-emerald-600"><CheckCircle2 className="h-3.5 w-3.5" /> no mismatches</span>}
                  {rec.known_differences?.length > 0 && (
                    <span className="text-amber-600">{rec.known_differences.length} where Loandisk contradicts its own schedule</span>
                  )}
                  <Button variant="outline" size="sm" className="h-7 gap-1.5" onClick={() => downloadReport(shown.batch)} disabled={!!busy}>
                    {busy === "report" ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Download className="h-3.5 w-3.5" />}
                    Reconciliation report
                  </Button>
                </p>
              </div>

              {(rec.mismatches?.length > 0 || rec.known_differences?.length > 0) && (
                <div className="overflow-x-auto rounded-lg border">
                  <table className="w-full text-sm">
                    <thead className="bg-muted text-xs capitalize tracking-wide text-muted-foreground">
                      <tr>
                        <th className="p-2 text-left font-semibold">Loan / client</th>
                        <th className="p-2 text-left font-semibold">Check</th>
                        <th className="p-2 text-right font-semibold">Loandisk</th>
                        <th className="p-2 text-right font-semibold">Angaba</th>
                      </tr>
                    </thead>
                    <tbody>
                      {[...(rec.mismatches || []).map((m) => ({ ...m, kind: "mismatch" })),
                        ...(rec.known_differences || []).map((m) => ({ ...m, kind: "known" }))].map((m, i) => (
                        <tr key={i} className="border-t">
                          <td className="p-2 whitespace-nowrap">{m.subject}</td>
                          <td className={cn("p-2", m.kind === "mismatch" ? "text-destructive" : "text-amber-600")}>{m.check}</td>
                          <td className="p-2 text-right tabular-nums">{m.loandisk}</td>
                          <td className="p-2 text-right tabular-nums">{m.lendpoint}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}

              {issues.length > 0 && (
                <div className="overflow-x-auto rounded-lg border">
                  <table className="w-full text-sm">
                    <thead className="bg-muted text-xs capitalize tracking-wide text-muted-foreground">
                      <tr>
                        <th className="p-2 text-left font-semibold"></th>
                        <th className="p-2 text-left font-semibold">What</th>
                        <th className="p-2 text-left font-semibold">Ref</th>
                        <th className="p-2 text-left font-semibold">Details</th>
                      </tr>
                    </thead>
                    <tbody>
                      {issues.map((it, i) => {
                        const L = LEVEL[it.level] || LEVEL.info;
                        return (
                          <tr key={i} className="border-t align-top">
                            <td className={cn("p-2 whitespace-nowrap text-xs", L.cls)}>
                              <span className="inline-flex items-center gap-1"><L.icon className="h-3.5 w-3.5" />{L.label}</span>
                            </td>
                            <td className="p-2 whitespace-nowrap text-xs capitalize">{it.entity}</td>
                            <td className="p-2 whitespace-nowrap text-xs">{it.ref || "—"}</td>
                            <td className="p-2 text-xs">{it.message}</td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              )}
            </>
          )}

          {!shown && !busy && !error && (
            <div className="flex flex-col items-center justify-center py-6 text-muted-foreground">
              <FileArchive className="mb-2 h-8 w-8 opacity-40" />
              <p className="text-xs">Choose the files to see exactly what will be imported. Nothing is saved until you confirm.</p>
            </div>
          )}
        </div>

        <DialogFooter>
          <Button variant="ghost" onClick={() => onOpenChange(false)} disabled={!!busy}>
            {result ? "Done" : "Cancel"}
          </Button>
          {!result && (
            <Button onClick={runImport} disabled={!!busy || !preview || !preview.summary?.loans}>
              {busy === "import" && <Loader2 className="mr-1.5 h-4 w-4 animate-spin" />}
              Import {preview?.summary?.loans || 0} loans
            </Button>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
