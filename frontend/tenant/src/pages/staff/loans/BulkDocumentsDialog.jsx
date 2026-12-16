import { useEffect, useRef, useState } from "react";
import LoanService from "@/services/api/LoanService";
import { Button } from "@/components/ui/button";
import {
  Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter,
} from "@/components/ui/dialog";
import { AlertCircle, CheckCircle2, Loader2, Upload, XCircle } from "lucide-react";

const STATUS = {
  ready:    { icon: CheckCircle2, cls: "text-emerald-600", label: "Ready" },
  attached: { icon: CheckCircle2, cls: "text-emerald-600", label: "Attached" },
  skipped:  { icon: CheckCircle2, cls: "text-muted-foreground", label: "Already there" },
  error:    { icon: XCircle, cls: "text-destructive", label: "Not matched" },
};

/* Attach many files at once, matched to loans / clients by their names. */
export default function BulkDocumentsDialog({ open, onOpenChange }) {
  const [files, setFiles] = useState([]);
  const [preview, setPreview] = useState(null);
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState(null);
  const [error, setError] = useState(null);
  const inputRef = useRef(null);

  useEffect(() => {
    if (open) { setFiles([]); setPreview(null); setResult(null); setError(null); setBusy(null); }
  }, [open]);

  const choose = async (list) => {
    setFiles(list); setPreview(null); setResult(null); setError(null);
    if (!list.length) return;
    setBusy("preview");
    try { setPreview(await LoanService.attachDocumentsInBulk(list, { dryRun: true })); }
    catch (err) { setError(err?.response?.data?.message || "Could not read the files."); }
    finally { setBusy(null); }
  };

  const attach = async () => {
    setBusy("attach"); setError(null);
    try { setResult(await LoanService.attachDocumentsInBulk(files, { dryRun: false })); }
    catch (err) { setError(err?.response?.data?.message || "Upload failed."); }
    finally { setBusy(null); }
  };

  const shown = result || preview;
  const s = shown?.summary || {};

  return (
    <Dialog open={open} onOpenChange={(v) => !busy && onOpenChange(v)}>
      <DialogContent className="sm:max-w-3xl max-h-[90vh] flex flex-col">
        <DialogHeader>
          <DialogTitle>Attach documents in bulk</DialogTitle>
          <DialogDescription>
            Name each file or folder with the loan number, the client's Loandisk id, membership number or ID number —
            e.g. <code>1000001/logbook.jpg</code> or <code>8144210 ID front.png</code>. ZIP files are opened.
            Logbooks and title deeds go on the loan's collateral.
          </DialogDescription>
        </DialogHeader>
        <div className="space-y-3 overflow-y-auto pr-1">
          {!result && (
            <>
              <input ref={inputRef} type="file" multiple className="hidden"
                onChange={(e) => { choose(Array.from(e.target.files || [])); e.target.value = ""; }} />
              <Button size="sm" className="gap-1.5" onClick={() => inputRef.current?.click()} disabled={!!busy}>
                {busy === "preview" ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Upload className="h-3.5 w-3.5" />}
                {files.length ? "Choose other files" : "Choose files or a ZIP"}
              </Button>
            </>
          )}
          {error && (
            <div className="flex items-center gap-2 rounded-md border border-destructive/20 bg-destructive/10 px-3 py-2 text-sm text-destructive">
              <AlertCircle className="h-4 w-4 shrink-0" /><span>{error}</span>
            </div>
          )}
          {shown && (
            <>
              <p className="text-sm">
                {result ? <><b>{s.attached}</b> attached</> : <><b>{s.ready}</b> ready to attach</>}
                {s.skipped > 0 && <> · {s.skipped} already there</>}
                {s.error > 0 && <> · <b className="text-destructive">{s.error}</b> not matched</>}
              </p>
              <div className="overflow-x-auto rounded-lg border">
                <table className="w-full text-xs">
                  <thead className="bg-muted text-muted-foreground capitalize tracking-wide">
                    <tr>{["File", "Client", "Loan", "Type", ""].map((h) => <th key={h} className="p-2 text-left font-semibold">{h}</th>)}</tr>
                  </thead>
                  <tbody>
                    {shown.rows.map((r, i) => {
                      const S = STATUS[r.status] || STATUS.error;
                      return (
                        <tr key={i} className="border-t align-top">
                          <td className="p-2 break-all">{r.file}</td>
                          <td className="p-2">{r.client || "—"}</td>
                          <td className="p-2">{r.loan || "—"}</td>
                          <td className="p-2">{r.category}</td>
                          <td className={`p-2 ${S.cls}`}>
                            <span className="inline-flex items-center gap-1"><S.icon className="h-3.5 w-3.5" />{S.label}</span>
                            {r.message && <p className="text-[11px]">{r.message}</p>}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </div>
        <DialogFooter>
          <Button variant="ghost" onClick={() => onOpenChange(false)} disabled={!!busy}>{result ? "Done" : "Cancel"}</Button>
          {!result && (
            <Button onClick={attach} disabled={!!busy || !s.ready}>
              {busy === "attach" && <Loader2 className="mr-1.5 h-4 w-4 animate-spin" />}Attach {s.ready || 0} files
            </Button>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
