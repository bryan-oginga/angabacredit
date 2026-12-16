import { useEffect, useRef, useState } from "react";
import LoanService from "@/services/api/LoanService";
import { Button } from "@/components/ui/button";
import {
  Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter,
} from "@/components/ui/dialog";
import {
  AlertCircle, CheckCircle2, Download, FileSpreadsheet, Info, Loader2, Upload, XCircle,
} from "lucide-react";
import { cn } from "@/lib/utils";

const errorMessage = (err, fallback) =>
  err?.response?.data?.message || err?.response?.data?.detail || fallback;

export const IMPORT_KINDS = {
  loans: {
    title: "Import Loans",
    noun: "loan",
    description:
      "One row per loan. Figures (interest, fees, penalty) are kept exactly as in your old system. " +
      "Each loan gets an evenly split schedule — upload the real schedule in the next step if you have it.",
  },
  schedules: {
    title: "Import Repayment Schedules",
    noun: "installment",
    description:
      "One row per installment. Replaces the generated schedule of each imported loan. " +
      "Do this before importing repayments.",
  },
  repayments: {
    title: "Import Repayments",
    noun: "repayment",
    description:
      "One row per payment received. Payments are applied in date order, no SMS is sent, " +
      "and uploading the same file twice won't double-count.",
  },
};

/* Choose file → preview (dry run, nothing saved) → import. */
export default function LoanImportDialog({ kind, open, onOpenChange, onImported }) {
  const meta = IMPORT_KINDS[kind] ?? IMPORT_KINDS.loans;
  const [file, setFile] = useState(null);
  const [dateOrder, setDateOrder] = useState("dmy");
  const [defaultProduct, setDefaultProduct] = useState("");
  const [products, setProducts] = useState([]);
  const [preview, setPreview] = useState(null);
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState(null); // "template" | "preview" | "import"
  const [error, setError] = useState(null);
  const inputRef = useRef(null);

  useEffect(() => {
    if (!open) return;
    setFile(null); setPreview(null); setResult(null); setError(null); setBusy(null);
    if (kind === "loans") {
      LoanService.listLoanProducts().then((p) => setProducts(p || [])).catch(() => setProducts([]));
    }
  }, [open, kind]);

  const options = { dateOrder, defaultProduct };

  const downloadTemplate = async () => {
    setBusy("template"); setError(null);
    try { await LoanService.downloadImportTemplate(kind); }
    catch { setError("Could not download the template. Please try again."); }
    finally { setBusy(null); }
  };

  const runPreview = async (chosen, opts = options) => {
    setFile(chosen); setPreview(null); setResult(null); setError(null);
    if (!chosen) return;
    setBusy("preview");
    try { setPreview(await LoanService.bulkImport(kind, chosen, { dryRun: true, ...opts })); }
    catch (err) { setError(errorMessage(err, "Could not read the file.")); }
    finally { setBusy(null); }
  };

  // Options change how rows are read — re-run the preview so it stays truthful.
  const changeOption = (patch) => {
    if (patch.dateOrder !== undefined) setDateOrder(patch.dateOrder);
    if (patch.defaultProduct !== undefined) setDefaultProduct(patch.defaultProduct);
    if (file) runPreview(file, { ...options, ...patch });
  };

  const runImport = async () => {
    setBusy("import"); setError(null);
    try {
      const res = await LoanService.bulkImport(kind, file, { dryRun: false, ...options });
      setResult(res);
      if (res.summary.imported) onImported?.(kind, res.summary.imported);
    } catch (err) {
      setError(errorMessage(err, "Import failed. Nothing was saved for the failed rows."));
    } finally { setBusy(null); }
  };

  const shown = result || preview;
  const summary = shown?.summary;
  const rows = shown?.rows || [];
  const plural = (n) => `${meta.noun}${n === 1 ? "" : "s"}`;

  return (
    <Dialog open={open} onOpenChange={(v) => !busy && onOpenChange(v)}>
      <DialogContent className="sm:max-w-4xl max-h-[90vh] flex flex-col">
        <DialogHeader>
          <DialogTitle>{meta.title}</DialogTitle>
          <DialogDescription>{meta.description}</DialogDescription>
        </DialogHeader>

        <div className="space-y-4 overflow-y-auto pr-1">
          {!result && (
            <>
              <div className="grid gap-3 sm:grid-cols-2">
                <div className="rounded-lg border border-border p-4">
                  <p className="text-sm font-medium">Which file?</p>
                  <p className="mt-0.5 text-xs text-muted-foreground">
                    Your old system's export (CSV or Excel) works as-is. Or fill in our template:
                  </p>
                  <Button variant="outline" size="sm" className="mt-3 gap-1.5" onClick={downloadTemplate} disabled={!!busy}>
                    {busy === "template" ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Download className="h-3.5 w-3.5" />}
                    Fill our template
                  </Button>
                </div>
                <div className="rounded-lg border border-border p-4 space-y-3">
                  <label className="block text-xs">
                    <span className="font-medium text-foreground">Dates like 03/04/2026 mean</span>
                    <select
                      className="mt-1 w-full rounded-md border border-input bg-background px-2 py-1.5 text-sm"
                      value={dateOrder}
                      onChange={(e) => changeOption({ dateOrder: e.target.value })}
                      disabled={!!busy}
                    >
                      <option value="dmy">3 April 2026 (day/month/year)</option>
                      <option value="mdy">March 4, 2026 (month/day/year)</option>
                    </select>
                  </label>
                  {kind === "loans" && (
                    <label className="block text-xs">
                      <span className="font-medium text-foreground">Product for rows with a blank / unknown product</span>
                      <select
                        className="mt-1 w-full rounded-md border border-input bg-background px-2 py-1.5 text-sm"
                        value={defaultProduct}
                        onChange={(e) => changeOption({ defaultProduct: e.target.value })}
                        disabled={!!busy}
                      >
                        <option value="">None — report those rows as errors</option>
                        {products.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                      </select>
                    </label>
                  )}
                  <input
                    ref={inputRef}
                    type="file"
                    accept=".csv,.xlsx,text/csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                    className="hidden"
                    onChange={(e) => { runPreview(e.target.files?.[0] || null); e.target.value = ""; }}
                  />
                  <Button size="sm" className="gap-1.5" onClick={() => inputRef.current?.click()} disabled={!!busy}>
                    {busy === "preview" ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Upload className="h-3.5 w-3.5" />}
                    {file ? "Choose Another File" : "Choose File"}
                  </Button>
                  {file && <p className="truncate text-xs text-muted-foreground">{file.name}</p>}
                </div>
              </div>
            </>
          )}

          {error && (
            <div className="flex items-center gap-2 rounded-md border border-destructive/20 bg-destructive/10 px-3 py-2 text-sm text-destructive">
              <AlertCircle className="h-4 w-4 shrink-0" />
              <span>{error}</span>
            </div>
          )}

          {summary && (
            <div className={cn(
              "rounded-lg border px-4 py-3 text-sm",
              result ? "border-emerald-500/30 bg-emerald-500/10" : "border-border bg-muted/40",
            )}>
              {result ? (
                <p>
                  <span className="font-semibold">{summary.imported}</span> {plural(summary.imported)} imported
                  {summary.errors > 0 && <> · <span className="font-semibold text-destructive">{summary.errors}</span> skipped — fix those rows and upload them again</>}.
                </p>
              ) : (
                <p>
                  <span className="font-semibold">{summary.total}</span> rows found ·{" "}
                  <span className="font-semibold text-emerald-600">{summary.valid}</span> ready to import
                  {summary.errors > 0 && <> · <span className="font-semibold text-destructive">{summary.errors}</span> with errors (will be skipped)</>}
                  . Nothing has been saved yet.
                </p>
              )}
            </div>
          )}

          {rows.length > 0 && (
            <div className="overflow-x-auto rounded-lg border">
              <table className="w-full text-sm">
                <thead className="bg-muted text-xs capitalize tracking-wide text-muted-foreground">
                  <tr>
                    <th className="p-2 text-left font-semibold">Row</th>
                    <th className="p-2 text-left font-semibold">Loan #</th>
                    <th className="p-2 text-left font-semibold">{kind === "loans" ? "Borrower" : "Details"}</th>
                    <th className="p-2 text-left font-semibold">Result</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r) => (
                    <tr key={r.row} className="border-t align-top">
                      <td className="p-2 tabular-nums text-muted-foreground">{r.row}</td>
                      <td className="p-2 whitespace-nowrap">{r.loan_number || "—"}</td>
                      <td className="p-2 whitespace-nowrap text-muted-foreground">{r.label || "—"}</td>
                      <td className="p-2 space-y-1">
                        {r.status === "error" ? (
                          <div className="flex gap-1.5 text-destructive">
                            <XCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                            <ul className="space-y-0.5 text-xs">{r.errors.map((e, i) => <li key={i}>{e}</li>)}</ul>
                          </div>
                        ) : (
                          <span className="inline-flex items-center gap-1.5 text-xs text-emerald-600">
                            <CheckCircle2 className="h-3.5 w-3.5" />
                            {r.status === "imported" ? "Imported" : "Ready"}
                          </span>
                        )}
                        {r.notes?.length > 0 && (
                          <div className="flex gap-1.5 text-amber-600">
                            <Info className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                            <ul className="space-y-0.5 text-xs">{r.notes.map((n, i) => <li key={i}>{n}</li>)}</ul>
                          </div>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {!shown && !busy && !error && (
            <div className="flex flex-col items-center justify-center py-6 text-muted-foreground">
              <FileSpreadsheet className="mb-2 h-8 w-8 opacity-40" />
              <p className="text-xs">Choose a file to see a preview. Nothing is saved until you confirm.</p>
            </div>
          )}
        </div>

        <DialogFooter>
          <Button variant="ghost" onClick={() => onOpenChange(false)} disabled={!!busy}>
            {result ? "Done" : "Cancel"}
          </Button>
          {!result && (
            <Button onClick={runImport} disabled={!!busy || !preview?.summary?.valid}>
              {busy === "import" && <Loader2 className="mr-1.5 h-4 w-4 animate-spin" />}
              Import {preview?.summary?.valid || 0} {plural(preview?.summary?.valid || 0)}
            </Button>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
