import React from "react";
import {
  AlertDialog, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { AlertTriangle, Loader2 } from "lucide-react";
import { cn } from "@/lib/utils";

// Styled replacement for window.confirm / window.prompt.
//   <ConfirmDialog open={open} onOpenChange={setOpen} title="Delete?" description="…"
//                  confirmLabel="Delete" tone="danger" loading={busy} onConfirm={doIt}>
//     {optional inputs}
//   </ConfirmDialog>
// Stays open while `loading`; the caller closes it when the action finishes.
export default function ConfirmDialog({
  open, onOpenChange, title, description, confirmLabel = "Confirm", cancelLabel = "Cancel",
  tone = "primary", loading = false, confirmDisabled = false, onConfirm, children,
}) {
  const danger = tone === "danger";
  return (
    <AlertDialog open={open} onOpenChange={(v) => !loading && onOpenChange(v)}>
      <AlertDialogContent className="max-w-md">
        <AlertDialogHeader>
          <AlertDialogTitle className="flex items-center gap-2 text-base">
            {danger && <AlertTriangle className="h-5 w-5 text-red-600 shrink-0" />}
            {title}
          </AlertDialogTitle>
          {description && (
            <AlertDialogDescription className="text-sm leading-relaxed">{description}</AlertDialogDescription>
          )}
        </AlertDialogHeader>
        {children}
        <AlertDialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)} disabled={loading}>{cancelLabel}</Button>
          <Button
            onClick={onConfirm} disabled={loading || confirmDisabled}
            className={cn("text-white", danger ? "bg-red-600 hover:bg-red-700" : "bg-brand-primary hover:bg-brand-primary/90")}
          >
            {loading && <Loader2 className="h-4 w-4 mr-2 animate-spin" />}
            {confirmLabel}
          </Button>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}

// Promise-based drop-in for window.confirm, rendered with ConfirmDialog:
//   const [confirm, confirmDialog] = useConfirm();
//   if (!(await confirm({ title: "Delete webhook?", tone: "danger", confirmLabel: "Delete" }))) return;
//   …and render {confirmDialog} once in the component.
export function useConfirm() {
  const [request, setRequest] = React.useState(null); // { options, resolve }

  const confirm = React.useCallback(
    (options) => new Promise((resolve) => setRequest({ options, resolve })),
    [],
  );
  const settle = (answer) => {
    request?.resolve(answer);
    setRequest(null);
  };

  const dialog = (
    <ConfirmDialog
      {...(request?.options || {})}
      open={!!request}
      onOpenChange={(open) => !open && settle(false)}
      onConfirm={() => settle(true)}
    />
  );
  return [confirm, dialog];
}
