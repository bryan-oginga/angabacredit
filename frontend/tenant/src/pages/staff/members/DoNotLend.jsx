import { useState } from "react";
import { Ban, Loader2 } from "lucide-react";
import MemberService from "@/services/api/MemberService";
import { Button } from "@/components/ui/button";
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";
import { usePermissions } from "@/hooks/permissions/usePermissions";
import { formatDate } from "@/utils/localization";

/* "Do not lend": blocks any new loan for this client from every channel. The record stays. */
export function DoNotLendButton({ member, onChanged }) {
  const { hasPermission } = usePermissions();
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(null);
  if (!hasPermission("members.change")) return null;

  const on = !member.do_not_lend;
  const save = async () => {
    if (on && !reason.trim()) { setError("Give a reason. Staff see it when they try to lend."); return; }
    setSaving(true); setError(null);
    try {
      await MemberService.setDoNotLend(member.id, { on, reason });
      setOpen(false); setReason(""); onChanged?.();
    } catch (e) {
      setError(e?.response?.data?.detail || "Could not save.");
    } finally { setSaving(false); }
  };

  return (
    <>
      <Button size="sm" variant="outline" onClick={() => { setOpen(true); setError(null); }}
        className="h-8 gap-1.5 border-red-200 text-red-600 hover:bg-red-50 hover:border-red-300 text-xs font-semibold">
        <Ban className="h-3.5 w-3.5" /> {on ? "Do not lend" : "Allow lending"}
      </Button>
      <Dialog open={open} onOpenChange={(v) => !saving && setOpen(v)}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2">
              <Ban className="h-4 w-4 text-red-600" /> {on ? "Mark as Do not lend" : "Allow lending again"}
            </DialogTitle>
            <DialogDescription>
              {on
                ? "No new loan can be created for this client: not by staff, the website, the client portal or USSD. Their record, loans, payments and notes stay as they are."
                : `Remove the block set${member.do_not_lend_by ? ` by ${member.do_not_lend_by}` : ""}. New loans can be created again.`}
            </DialogDescription>
          </DialogHeader>
          {on && (
            <textarea value={reason} onChange={(e) => setReason(e.target.value)} rows={3} maxLength={300}
              placeholder="Reason, e.g. defaulted twice; lawyer's demand letter sent"
              className="w-full rounded-md border border-input bg-background px-3 py-2 text-sm" />
          )}
          {error && <p className="text-xs text-red-600">{error}</p>}
          <DialogFooter>
            <Button variant="ghost" onClick={() => setOpen(false)} disabled={saving}>Cancel</Button>
            <Button onClick={save} disabled={saving}
              className={on ? "bg-red-600 hover:bg-red-700 text-white" : "bg-brand-primary text-white"}>
              {saving && <Loader2 className="h-3.5 w-3.5 animate-spin" />} {on ? "Block new loans" : "Allow lending"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}

export function DoNotLendBanner({ member }) {
  if (!member?.do_not_lend) return null;
  return (
    <div className="flex items-start gap-3 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800 dark:border-red-900 dark:bg-red-950/40 dark:text-red-200">
      <Ban className="h-4 w-4 mt-0.5 shrink-0 text-red-600" />
      <div>
        <p className="font-semibold">Do not lend. New loans are blocked.</p>
        <p className="text-xs mt-0.5">
          {member.do_not_lend_reason}
          {member.do_not_lend_by && <> · {member.do_not_lend_by}</>}
          {member.do_not_lend_on && <>, {formatDate(member.do_not_lend_on)}</>}
        </p>
      </div>
    </div>
  );
}
