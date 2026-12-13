/**
 * "Move" on a repayment, wherever repayments are listed (Finance → Repayments,
 * the loan statement): move it to another of the client's loans, into an
 * account (e.g. Repossession), or reverse it. Opens the same dialogs as
 * Finance → Reconciliation, so the same rules and approval apply.
 *
 * Shows nothing unless the user can reconcile and the plan has Reconciliation.
 */
import { useState } from "react";
import { AlertCircle, ArrowRightLeft, ChevronDown, Loader2, Undo2, Wallet } from "lucide-react";
import ReconciliationService from "@/services/api/ReconciliationService";
import { usePermissions } from "@/hooks/permissions/usePermissions";
import { useFeatures } from "@/contexts/features/FeaturesContext";
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { MoveDialog, ReverseDialog, ToAccountDialog } from "@/pages/staff/accounting/Reconciliation";

const STATE_TEXT = {
  reversed: "This repayment has already been reversed or moved.",
  pending: "A change to this repayment is already awaiting approval.",
};

export function useCanMoveRepayments() {
  const { hasPermission } = usePermissions();
  const { isFeatureEnabled } = useFeatures();
  return hasPermission("reconciliation.reconcile") && isFeatureEnabled("reconciliation");
}

/**
 * plain: a text link instead of a bordered button.
 * ledgerId: the repayment's GeneralLedger id. onDone(message) after a move (or its approval request).
 * Why a move can't start (closed loan, no other loan, already reversed) shows in a dialog right
 * here — a page banner sits above the table, out of view when the row is further down.
 */
export default function RepaymentMoveMenu({ ledgerId, onDone, plain = false }) {
  const canMove = useCanMoveRepayments();
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState(null);   // { kind: "move" | "account" | "reverse", row }
  const [problem, setProblem] = useState(null);

  if (!canMove || !ledgerId) return null;

  const start = async (kind) => {
    setBusy(true);
    try {
      const [row] = await ReconciliationService.repayments({ id: ledgerId });
      if (!row) return setProblem("This repayment can't be changed here.");
      if (row.state !== "ok") return setProblem(STATE_TEXT[row.state] || "This repayment can't be changed now.");
      if (kind === "move" && !row.other_loans?.length) {
        return setProblem(`${row.member.name} has no other open loan to move it to.`);
      }
      setOpen({ kind, row });
    } catch (e) {
      setProblem(e?.response?.data?.detail || "Couldn't load this repayment.");
    } finally {
      setBusy(false);
    }
  };

  const close = () => setOpen(null);
  const done = (text) => { setOpen(null); onDone?.(text); };

  return (
    <>
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <button type="button" disabled={busy}
            className={cn("inline-flex items-center gap-1 text-xs font-semibold text-brand-primary dark:text-brand-secondary disabled:opacity-50",
              plain ? "hover:underline" : "rounded-md border border-border px-2 py-1 hover:border-brand-primary/40")}>
            {busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : !plain && <ArrowRightLeft className="h-3.5 w-3.5" />}
            Move {!plain && <ChevronDown className="h-3 w-3" />}
          </button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end">
          <DropdownMenuItem onSelect={() => start("move")}>
            <ArrowRightLeft className="h-4 w-4 mr-2" />To another loan
          </DropdownMenuItem>
          <DropdownMenuItem onSelect={() => start("account")}>
            <Wallet className="h-4 w-4 mr-2" />To an account
          </DropdownMenuItem>
          <DropdownMenuItem onSelect={() => start("reverse")} className="text-red-600 focus:text-red-600">
            <Undo2 className="h-4 w-4 mr-2" />Reverse to Unmatched
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>

      <Dialog open={!!problem} onOpenChange={(o) => !o && setProblem(null)}>
        <DialogContent className="max-w-sm">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2">
              <AlertCircle className="h-5 w-5 text-red-600" /> Can&apos;t move this repayment
            </DialogTitle>
            <DialogDescription>{problem}</DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button onClick={() => setProblem(null)} className="bg-brand-primary hover:bg-brand-primary/90 text-white">OK</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Mounted only when opened — every row has a menu, and the account dialog loads account types. */}
      {open?.kind === "move" && <MoveDialog row={open.row} onClose={close} onDone={done} />}
      {open?.kind === "account" && <ToAccountDialog row={open.row} onClose={close} onDone={done} />}
      {open?.kind === "reverse" && <ReverseDialog row={open.row} onClose={close} onDone={done} />}
    </>
  );
}
