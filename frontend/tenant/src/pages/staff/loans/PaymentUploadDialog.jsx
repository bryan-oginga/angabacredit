import { useEffect, useRef, useState } from "react";
import LoanService from "@/services/api/LoanService";
import { useLocalization } from "@/contexts/localization/LocalizationContext";
import { Button } from "@/components/ui/button";
import {
  Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter,
} from "@/components/ui/dialog";
import {
  AlertCircle, CheckCircle2, Download, FileSpreadsheet, Info, Loader2, MinusCircle, Upload, XCircle,
} from "lucide-react";
import { cn } from "@/lib/utils";

const errorMessage = (err, fallback) =>
  err?.response?.data?.message || err?.response?.data?.detail || fallback;

/*
 * Upload payments received: an M-Pesa paybill statement, a bank statement export,
 * or our template. Choose file → preview (nothing saved) → post repayments.
 * Each row goes through the same path as "Record Repayment" on a loan, so the
 * client gets their SMS receipt and re-uploading the same file is safe.
 */
export default function PaymentUploadDialog({ open, onOpenChange, onPosted }) {
  const { currencySymbol, countryCode } = useLocalization();
  const [file, setFile] = useState(null);
  const [dateOrder, setDateOrder] = useState("dmy");
  const [defaultMethod, setDefaultMethod] = useState("mpesa");
  const [preview, setPreview] = useState(null);
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState(null); // "template" | "preview" | "post"
  const [error, setError] = useState(null);
  const inputRef = useRef(null);

  useEffect(() => {
    if (open) { setFile(null); setPreview(null); setResult(null); setError(null); setBusy(null); }
  }, [open]);

  const options = { dateOrder, defaultMethod };

  const downloadTemplate = async () => {
    setBusy("template"); setError(null);
    try { await LoanService.downloadPaymentTemplate(); }
    catch { setError("Could not download the template. Please try again."); }
    finally { setBusy(null); }
  };

  const runPreview = async (chosen, opts = options) => {
    setFile(chosen); setPreview(null); setResult(null); setError(null);
    if (!chosen) return;
    setBusy("preview");
    try { setPreview(await LoanService.uploadPayments(chosen, { dryRun: true, ...opts })); }
    catch (err) { setError(errorMessage(err, "Could not read the file.")); }
    finally { setBusy(null); }
  };

  const changeOption = (patch) => {
    if (patch.dateOrder !== undefined) setDateOrder(patch.dateOrder);
    if (patch.defaultMethod !== undefined) setDefaultMethod(patch.defaultMethod);
    if (file) runPreview(file, { ...options, ...patch });
  };

  const runPost = async () => {
    setBusy("post"); setError(null);
    try {
      const res = await LoanService.uploadPayments(file, { dryRun: false, ...options });
      setResult(res);
      if (res.summary.imported) onPosted?.(res.summary.imported);
    } catch (err) {
      setError(errorMessage(err, "Upload failed. Rows that weren't posted can be uploaded again safely."));
    } finally { setBusy(null); }
  };

  const shown = result || preview;
  const summary = shown?.summary;
  const rows = shown?.rows || [];
  const money = (v) => `${currencySymbol || "KES"} ${Number(v || 0).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  const plural = (n) => `payment${n === 1 ? "" : "s"}`;
  const select = "mt-1 w-full rounded-md border border-input bg-background px-2 py-1.5 text-sm";

  return (
    <Dialog open={open} onOpenChange={(v) => !busy && onOpenChange(v)}>
      <DialogContent className="sm:max-w-4xl max-h-[90vh] flex flex-col">
        <DialogHeader>
          <DialogTitle>Upload Payments</DialogTitle>
          <DialogDescription>
            Post repayments from a mobile money statement, a bank statement or our template. Payments are
            matched by loan number, ID number or phone, the client gets an SMS receipt, and uploading the same
            file twice won't double-count.
          </DialogDescription>
        </DialogHeader>

        <div className="space-y-4 overflow-y-auto pr-1">
          {!result && (
            <div className="grid gap-3 sm:grid-cols-2">
              <div className="rounded-lg border border-border p-4">
                <p className="text-sm font-medium">Which file?</p>
                <p className="mt-0.5 text-xs text-muted-foreground">
                  {countryCode === "KE"
                    ? "Upload your M-Pesa statement (CSV or Excel), or fill in our template:"
                    : "Fill in our template and upload it:"}
                </p>
                <Button variant="outline" size="sm" className="mt-3 gap-1.5" onClick={downloadTemplate} disabled={!!busy}>
                  {busy === "template" ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Download className="h-3.5 w-3.5" />}
                  Download template
                </Button>
              </div>
              <div className="rounded-lg border border-border p-4 space-y-3">
                <label className="block text-xs">
                  <span className="font-medium text-foreground">Dates like 03/04/2026 mean</span>
                  <select className={select} value={dateOrder} disabled={!!busy}
                          onChange={(e) => changeOption({ dateOrder: e.target.value })}>
                    <option value="dmy">3 April 2026 (day/month/year)</option>
                    <option value="mdy">March 4, 2026 (month/day/year)</option>
                  </select>
                </label>
                <label className="block text-xs">
                  <span className="font-medium text-foreground">Payment method for rows that don't say</span>
                  <select className={select} value={defaultMethod} disabled={!!busy}
                          onChange={(e) => changeOption({ defaultMethod: e.target.value })}>
                    <option value="mpesa">MTN Mobile Money</option>
                    <option value="airtel">Airtel Money</option>
                    <option value="bank">Bank</option>
                    <option value="cash">Cash</option>
                  </select>
                </label>
                <input
                  ref={inputRef} type="file" className="hidden"
                  accept=".csv,.xlsx,text/csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                  onChange={(e) => { runPreview(e.target.files?.[0] || null); e.target.value = ""; }}
                />
                <Button size="sm" className="gap-1.5" onClick={() => inputRef.current?.click()} disabled={!!busy}>
                  {busy === "preview" ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Upload className="h-3.5 w-3.5" />}
                  {file ? "Choose Another File" : "Choose File"}
                </Button>
                {file && <p className="truncate text-xs text-muted-foreground">{file.name}</p>}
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
                  <span className="font-semibold">{summary.imported}</span> {plural(summary.imported)} posted
                  ({money(summary.amount)})
                  {summary.errors > 0 && <> · <span className="font-semibold text-destructive">{summary.errors}</span> not posted. Fix those rows and upload again</>}.
                </p>
              ) : (
                <p>
                  <span className="font-semibold">{summary.total}</span> rows ·{" "}
                  <span className="font-semibold text-emerald-600">{summary.valid}</span> ready ({money(summary.amount)})
                  {summary.errors > 0 && <> · <span className="font-semibold text-destructive">{summary.errors}</span> with problems (will be skipped)</>}
                  {summary.skipped > 0 && <> · {summary.skipped} not payments (ignored)</>}
                  . Nothing has been posted yet.
                </p>
              )}
            </div>
          )}

          {rows.length > 0 && (
            <div className="overflow-x-auto rounded-lg border">
              <table className="w-full text-sm">
                <thead className="bg-brand-primary text-xs uppercase tracking-wide text-white">
                  <tr>
                    <th className="p-2 text-left font-semibold">Row</th>
                    <th className="p-2 text-left font-semibold">Loan #</th>
                    <th className="p-2 text-left font-semibold">Client · Amount · Date</th>
                    <th className="p-2 text-left font-semibold">Result</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r) => (
                    <tr key={r.row} className={cn("border-t align-top", r.status === "skipped" && "opacity-60")}>
                      <td className="p-2 tabular-nums text-muted-foreground">{r.row}</td>
                      <td className="p-2 whitespace-nowrap">{r.loan_number || "—"}</td>
                      <td className="p-2 whitespace-nowrap text-muted-foreground">{r.label || "—"}</td>
                      <td className="p-2 space-y-1">
                        {r.status === "error" ? (
                          <div className="flex gap-1.5 text-destructive">
                            <XCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                            <ul className="space-y-0.5 text-xs">{r.errors.map((e, i) => <li key={i}>{e}</li>)}</ul>
                          </div>
                        ) : r.status === "skipped" ? (
                          <span className="inline-flex items-center gap-1.5 text-xs text-muted-foreground">
                            <MinusCircle className="h-3.5 w-3.5" /> Ignored
                          </span>
                        ) : (
                          <span className="inline-flex items-center gap-1.5 text-xs text-emerald-600">
                            <CheckCircle2 className="h-3.5 w-3.5" />
                            {r.status === "imported" ? "Posted" : "Ready"}
                          </span>
                        )}
                        {r.notes?.length > 0 && (
                          <div className={cn("flex gap-1.5", r.status === "skipped" ? "text-muted-foreground" : "text-amber-600")}>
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
              <FileSpreadsheet className="mb-2 h-8 w-8 text-brand-primary dark:text-brand-secondary" />
              <p className="text-xs">Choose a file to see a preview. Nothing is posted until you confirm.</p>
            </div>
          )}
        </div>

        <DialogFooter>
          <Button variant="ghost" onClick={() => onOpenChange(false)} disabled={!!busy}>
            {result ? "Done" : "Cancel"}
          </Button>
          {!result && (
            <Button onClick={runPost} disabled={!!busy || !preview?.summary?.valid}>
              {busy === "post" && <Loader2 className="mr-1.5 h-4 w-4 animate-spin" />}
              Post {preview?.summary?.valid || 0} {plural(preview?.summary?.valid || 0)}
            </Button>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
