import { useEffect, useRef, useState } from "react";
import MemberService from "@/services/api/MemberService";
import { Button } from "@/components/ui/button";
import {
  Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter,
} from "@/components/ui/dialog";
import {
  AlertCircle, CheckCircle2, Download, FileSpreadsheet, Loader2, Upload, XCircle,
} from "lucide-react";
import { cn } from "@/lib/utils";

const errorMessage = (err, fallback) =>
  err?.response?.data?.message || err?.response?.data?.detail || fallback;

/* Three steps: choose file → preview (dry run, nothing saved) → import. */
export default function BulkUploadMembersDialog({ open, onOpenChange, onImported }) {
  const [file, setFile] = useState(null);
  const [preview, setPreview] = useState(null);
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState(null); // "template" | "preview" | "import"
  const [error, setError] = useState(null);
  const inputRef = useRef(null);

  useEffect(() => {
    if (open) { setFile(null); setPreview(null); setResult(null); setError(null); setBusy(null); }
  }, [open]);

  const downloadTemplate = async () => {
    setBusy("template"); setError(null);
    try { await MemberService.downloadBulkTemplate(); }
    catch { setError("Could not download the template. Please try again."); }
    finally { setBusy(null); }
  };

  const runPreview = async (chosen) => {
    setFile(chosen); setPreview(null); setResult(null); setError(null);
    if (!chosen) return;
    setBusy("preview");
    try { setPreview(await MemberService.bulkImport(chosen, { dryRun: true })); }
    catch (err) { setError(errorMessage(err, "Could not read the file.")); }
    finally { setBusy(null); }
  };

  const runImport = async () => {
    setBusy("import"); setError(null);
    try {
      const res = await MemberService.bulkImport(file, { dryRun: false });
      setResult(res);
      if (res.summary.imported) onImported?.(res.summary.imported);
    } catch (err) {
      setError(errorMessage(err, "Import failed. Nothing was saved for the failed rows."));
    } finally { setBusy(null); }
  };

  const shown = result || preview;
  const summary = shown?.summary;
  const rows = shown?.rows || [];

  return (
    <Dialog open={open} onOpenChange={(v) => !busy && onOpenChange(v)}>
      <DialogContent className="sm:max-w-3xl max-h-[90vh] flex flex-col">
        <DialogHeader>
          <DialogTitle>Bulk Upload Members</DialogTitle>
          <DialogDescription>
            Register many members at once from the Excel template. Only text details are imported —
            add ID copies, photos and other documents from each member's page afterwards.
          </DialogDescription>
        </DialogHeader>

        <div className="space-y-4 overflow-y-auto pr-1">
          {!result && (
            <div className="grid gap-3 sm:grid-cols-2">
              <div className="rounded-lg border border-border p-4">
                <p className="text-xs font-semibold capitalize tracking-wide text-muted-foreground">Step 1</p>
                <p className="mt-1 text-sm font-medium">Download and fill the template</p>
                <p className="mt-0.5 text-xs text-muted-foreground">
                  One member per row: personal details, employment, next of kin and guarantor.
                </p>
                <Button variant="outline" size="sm" className="mt-3 gap-1.5" onClick={downloadTemplate} disabled={!!busy}>
                  {busy === "template" ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Download className="h-3.5 w-3.5" />}
                  Download Template
                </Button>
              </div>
              <div className="rounded-lg border border-border p-4">
                <p className="text-xs font-semibold capitalize tracking-wide text-muted-foreground">Step 2</p>
                <p className="mt-1 text-sm font-medium">Upload the filled file</p>
                <p className="mt-0.5 truncate text-xs text-muted-foreground">
                  {file ? file.name : "You'll see a preview before anything is saved."}
                </p>
                <input
                  ref={inputRef}
                  type="file"
                  accept=".xlsx,.csv,text/csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                  className="hidden"
                  onChange={(e) => { runPreview(e.target.files?.[0] || null); e.target.value = ""; }}
                />
                <Button size="sm" className="mt-3 gap-1.5" onClick={() => inputRef.current?.click()} disabled={!!busy}>
                  {busy === "preview" ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Upload className="h-3.5 w-3.5" />}
                  {file ? "Choose Another File" : "Choose File"}
                </Button>
              </div>
            </div>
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
                  <span className="font-semibold">{summary.imported}</span> member{summary.imported === 1 ? "" : "s"} imported
                  {summary.errors > 0 && <> · <span className="font-semibold text-destructive">{summary.errors}</span> skipped — fix those rows and upload them again</>}.
                  {" "}Imported members are pending — activate them from the members list.
                </p>
              ) : (
                <p>
                  <span className="font-semibold">{summary.total}</span> rows found ·{" "}
                  <span className="font-semibold text-emerald-600">{summary.valid}</span> ready to import
                  {summary.errors > 0 && <> · <span className="font-semibold text-destructive">{summary.errors}</span> with errors (will be skipped)</>}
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
                    <th className="p-2 text-left font-semibold">Name</th>
                    <th className="p-2 text-left font-semibold">Phone</th>
                    <th className="p-2 text-left font-semibold">Result</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r) => (
                    <tr key={r.row} className="border-t align-top">
                      <td className="p-2 tabular-nums text-muted-foreground">{r.row}</td>
                      <td className="p-2 whitespace-nowrap">{r.name || "—"}</td>
                      <td className="p-2 whitespace-nowrap text-muted-foreground">{r.phone || "—"}</td>
                      <td className="p-2">
                        {r.status === "error" ? (
                          <div className="flex gap-1.5 text-destructive">
                            <XCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                            <ul className="space-y-0.5 text-xs">{r.errors.map((e, i) => <li key={i}>{e}</li>)}</ul>
                          </div>
                        ) : (
                          <span className="inline-flex items-center gap-1.5 text-xs text-emerald-600">
                            <CheckCircle2 className="h-3.5 w-3.5" />
                            {r.status === "imported" ? `Imported · ${r.membership_number}` : "Ready"}
                          </span>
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
              <p className="text-xs">Upload the filled-in template to see a preview.</p>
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
              Import {preview?.summary?.valid || 0} Member{preview?.summary?.valid === 1 ? "" : "s"}
            </Button>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
