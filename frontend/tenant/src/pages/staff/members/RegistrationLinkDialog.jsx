import { useEffect, useState } from "react";
import MemberService from "@/services/api/MemberService";
import { Button } from "@/components/ui/button";
import {
  Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter,
} from "@/components/ui/dialog";
import { AlertTriangle, Check, Copy, ExternalLink, Loader2 } from "lucide-react";

export const publicRegistrationUrl = (ref) =>
  `${window.location.origin}/register/${ref ? `?ref=${encodeURIComponent(ref)}` : ""}`;

/* Share link for the public web sign-up form. Governance → Allow
   Self-Registration opens and closes it. */
export default function RegistrationLinkDialog({ open, onOpenChange }) {
  const [enabled, setEnabled] = useState(null);
  const [copied, setCopied] = useState(false);
  const url = publicRegistrationUrl();

  useEffect(() => {
    if (!open) return;
    setEnabled(null); setCopied(false);
    MemberService.getPublicRegistration()
      .then((d) => setEnabled(Boolean(d.enabled)))
      .catch(() => setEnabled(false));
  }, [open]);

  const copy = async () => {
    try { await navigator.clipboard.writeText(url); setCopied(true); setTimeout(() => setCopied(false), 2000); }
    catch { /* clipboard blocked — the link is selectable below */ }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>Online Registration Link</DialogTitle>
          <DialogDescription>
            Share this link on WhatsApp, Facebook or your website. People who sign up appear here as
            pending clients (Source: Web sign-up) so you can call them and complete their details.
          </DialogDescription>
        </DialogHeader>

        {enabled === null ? (
          <div className="flex justify-center py-6"><Loader2 className="h-5 w-5 animate-spin text-muted-foreground" /></div>
        ) : (
          <div className="space-y-3">
            {!enabled && (
              <div className="flex gap-2 rounded-md border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-sm text-amber-700 dark:text-amber-400">
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
                <span>
                  The form is currently <b>closed</b>. Turn on <b>Allow Self-Registration</b> in
                  Settings → Organization → Governance to accept sign-ups.
                </span>
              </div>
            )}
            <div className="flex items-center gap-2">
              <input
                readOnly
                value={url}
                onFocus={(e) => e.target.select()}
                className="h-9 flex-1 min-w-0 rounded-lg border border-border bg-muted/40 px-3 text-xs text-foreground"
              />
              <Button size="sm" variant="outline" className="h-9 gap-1.5 shrink-0" onClick={copy}>
                {copied ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
                {copied ? "Copied" : "Copy"}
              </Button>
            </div>
            <p className="text-xs text-muted-foreground">
              Tip: add <code className="rounded bg-muted px-1">?ref=MEMBER_NO</code> to the end to pre-fill the
              "Who referred you?" field for people using that link.
            </p>
          </div>
        )}

        <DialogFooter>
          <Button variant="ghost" onClick={() => onOpenChange(false)}>Close</Button>
          <Button asChild variant="outline" className="gap-1.5">
            <a href={url} target="_blank" rel="noopener noreferrer"><ExternalLink className="h-3.5 w-3.5" /> Open Form</a>
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
