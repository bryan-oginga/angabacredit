import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Clock, X } from "lucide-react";

export const PENDING_APPROVAL_EVENT = "lp:pending-approval";

// apiClient fires PENDING_APPROVAL_EVENT whenever a response says
// { pending_approval: true } — a repayment or other action held for a
// second person under maker-checker. One notice for every screen, so each
// screen only has to skip its own "done" message.
export default function PendingApprovalNotice() {
  const navigate = useNavigate();
  const [notice, setNotice] = useState(null);

  useEffect(() => {
    let timer;
    const onPending = (e) => {
      setNotice(e.detail?.detail || "Sent for approval. Nothing changes until it is approved.");
      clearTimeout(timer);
      timer = setTimeout(() => setNotice(null), 8000);
    };
    window.addEventListener(PENDING_APPROVAL_EVENT, onPending);
    return () => { window.removeEventListener(PENDING_APPROVAL_EVENT, onPending); clearTimeout(timer); };
  }, []);

  if (!notice) return null;
  return (
    <div className="fixed bottom-4 right-4 left-4 sm:left-auto z-[100] sm:max-w-sm rounded-xl border border-amber-300 bg-amber-50 shadow-lg dark:border-amber-700/60 dark:bg-amber-950">
      <div className="flex items-start gap-3 p-4">
        <Clock className="h-4 w-4 mt-0.5 shrink-0 text-amber-600 dark:text-amber-400" />
        <div className="flex-1 min-w-0">
          <p className="text-sm font-semibold text-foreground">Waiting for approval</p>
          <p className="text-xs text-muted-foreground mt-0.5">{notice}</p>
          <button onClick={() => { setNotice(null); navigate("/finance/approvals"); }}
            className="mt-2 text-xs font-semibold text-brand-primary hover:underline dark:text-brand-secondary">
            View approvals
          </button>
        </div>
        <button onClick={() => setNotice(null)} aria-label="Close" className="text-muted-foreground hover:text-foreground">
          <X className="h-4 w-4" />
        </button>
      </div>
    </div>
  );
}
