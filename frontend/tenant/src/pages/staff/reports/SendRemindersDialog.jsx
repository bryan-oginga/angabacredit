/**
 * Collection Sheets → Send SMS. Shows exactly what will go out before it
 * does: who gets a message, who can't be reached, and the real text of the
 * first few messages (rendered by the backend through the same templates
 * the send uses).
 */
import { useEffect, useState } from "react";
import { AlertTriangle, Loader2, Mail, MessageSquare, Send, UserX } from "lucide-react";
import ReportService from "@/services/api/ReportService";
import { Button } from "@/components/ui/button";
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";
import { cn } from "@/lib/utils";

const SMS_LENGTH = 160;

function SmsBubble({ sample }) {
  const parts = Math.max(1, Math.ceil(sample.text.length / SMS_LENGTH));
  return (
    <div className="space-y-1.5">
      <div className="flex items-baseline justify-between gap-3 text-xs">
        <span className="font-semibold text-foreground">{sample.name}</span>
        <span className="font-mono text-muted-foreground">{sample.phone}</span>
      </div>
      <div className="rounded-2xl rounded-tl-sm bg-muted px-4 py-3 text-sm leading-relaxed text-foreground whitespace-pre-line">
        {sample.text}
      </div>
      <p className={cn("text-right text-[11px]", parts > 1 ? "text-amber-700 dark:text-amber-400" : "text-muted-foreground")}>
        {sample.text.length} characters · {parts} SMS{parts > 1 ? " each" : ""}
      </p>
    </div>
  );
}

export default function SendRemindersDialog({ open, onClose, sheet, loanIds, date, onSent }) {
  const [preview, setPreview] = useState(null);
  const [error, setError] = useState(null);
  const [sending, setSending] = useState(false);

  useEffect(() => {
    if (!open) return;
    setPreview(null);
    setError(null);
    ReportService.previewCollectionSheetSms(sheet, loanIds, date)
      .then(setPreview)
      .catch((e) => setError(e?.response?.data?.detail || "Couldn't prepare the messages."));
  }, [open, sheet, loanIds, date]);

  const send = async () => {
    setSending(true);
    setError(null);
    try {
      const res = await ReportService.sendCollectionSheetSms(sheet, loanIds, date);
      onSent(res.queued);
    } catch (e) {
      setError(e?.response?.data?.detail || "Couldn't send the reminders.");
    } finally {
      setSending(false);
    }
  };

  const count = preview?.count ?? 0;
  const noun = preview?.kind === "Overdue notice" ? "overdue notice" : "payment reminder";

  return (
    <Dialog open={open} onOpenChange={(o) => !o && !sending && onClose()}>
      <DialogContent className="max-w-lg max-h-[90vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <MessageSquare className="h-5 w-5 text-brand-primary" />
            Send {noun}s
          </DialogTitle>
          <DialogDescription>
            Each borrower gets their own name, loan and amount. Check the message before sending.
          </DialogDescription>
        </DialogHeader>

        {!preview && !error && (
          <div className="flex justify-center py-12"><Loader2 className="h-6 w-6 animate-spin text-brand-primary" /></div>
        )}

        {preview && (
          <div className="space-y-5">
            <div className="grid grid-cols-3 gap-2">
              <div className="rounded-xl border border-border p-3">
                <MessageSquare className="h-4 w-4 text-brand-primary" />
                <p className="mt-2 text-xl font-bold text-foreground">{preview.with_phone}</p>
                <p className="text-xs text-muted-foreground">by SMS</p>
              </div>
              <div className="rounded-xl border border-border p-3">
                <Mail className="h-4 w-4 text-brand-primary" />
                <p className="mt-2 text-xl font-bold text-foreground">{preview.email_only}</p>
                <p className="text-xs text-muted-foreground">email only</p>
              </div>
              <div className={cn("rounded-xl border p-3",
                preview.unreachable.length ? "border-amber-300 bg-amber-50 dark:bg-amber-500/10 dark:border-amber-500/30" : "border-border")}>
                <UserX className={cn("h-4 w-4", preview.unreachable.length ? "text-amber-600" : "text-muted-foreground")} />
                <p className="mt-2 text-xl font-bold text-foreground">{preview.unreachable.length}</p>
                <p className="text-xs text-muted-foreground">can't be reached</p>
              </div>
            </div>

            {preview.unreachable.length > 0 && (
              <p className="text-xs text-muted-foreground">
                No phone or email on file for {preview.unreachable.slice(0, 5).join(", ")}
                {preview.unreachable.length > 5 && ` and ${preview.unreachable.length - 5} more`}. They'll be skipped.
              </p>
            )}

            {preview.payment_setup_missing && (
              <div className="flex gap-2 rounded-lg border border-amber-300 bg-amber-50 px-3 py-2.5 text-sm text-amber-900 dark:bg-amber-500/10 dark:text-amber-200 dark:border-amber-500/30">
                <AlertTriangle className="h-4 w-4 mt-0.5 shrink-0" />
                <span>No payment method is set up, so the message can't tell borrowers where to pay. Add it under Integrations to include it.</span>
              </div>
            )}

            {preview.samples.length > 0 && (
              <div className="space-y-3">
                <p className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                  Message preview{count > preview.samples.length ? ` · ${preview.samples.length} of ${count}` : ""}
                </p>
                {preview.samples.map((s, i) => <SmsBubble key={i} sample={s} />)}
              </div>
            )}

            {count === 0 && (
              <p className="py-4 text-center text-sm text-muted-foreground">None of the selected borrowers can be reached.</p>
            )}
          </div>
        )}

        {error && (
          <div className="flex gap-2 rounded-lg border border-red-200 bg-red-50 px-3 py-2.5 text-sm text-red-800 dark:bg-red-500/10 dark:text-red-300 dark:border-red-500/30">
            <AlertTriangle className="h-4 w-4 mt-0.5 shrink-0" />{error}
          </div>
        )}

        <DialogFooter className="gap-2">
          <Button variant="outline" onClick={onClose} disabled={sending}>Cancel</Button>
          <Button onClick={send} disabled={!preview || count === 0 || sending}>
            {sending ? <Loader2 className="h-4 w-4 mr-2 animate-spin" /> : <Send className="h-4 w-4 mr-2" />}
            Send to {count} borrower{count === 1 ? "" : "s"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

