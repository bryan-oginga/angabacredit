import { useState } from "react";
import { Loader2 } from "lucide-react";
import MemberService from "@/services/api/MemberService";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";

/* Activate every client brought in from the old system, batch by batch. No messages go out. */
export default function BulkActivateDialog({ waiting, canVerifyKyc, onClose }) {
  const [verifyKyc, setVerifyKyc] = useState(false);
  const [running, setRunning] = useState(false);
  const [done, setDone] = useState(0);
  const [blocked, setBlocked] = useState([]);
  const [finished, setFinished] = useState(false);
  const [error, setError] = useState(null);

  const run = async () => {
    setRunning(true); setError(null); setBlocked([]);
    try {
      let after = 0;
      while (after !== null) {
        const r = await MemberService.bulkActivate({ after_id: after, verify_kyc: verifyKyc });
        setDone((n) => n + r.activated);
        setBlocked((b) => [...b, ...r.blocked]);
        after = r.next_after_id;
      }
      setFinished(true);
    } catch {
      setError("It stopped part-way. Those already activated are saved; press Activate to carry on.");
    } finally { setRunning(false); }
  };

  return (
    <Dialog open onOpenChange={(v) => !v && !running && onClose(done)}>
      <DialogContent className="max-w-lg">
        <DialogHeader>
          <DialogTitle>Activate migrated clients</DialogTitle>
          <DialogDescription>{waiting} clients from your old system aren't active yet. No SMS or email is sent.</DialogDescription>
        </DialogHeader>
        {!finished && canVerifyKyc && (
          <label className="flex items-start gap-2 text-sm">
            <input type="checkbox" className="mt-1" checked={verifyKyc} disabled={running} onChange={(e) => setVerifyKyc(e.target.checked)} />
            <span>Also mark their KYC as verified. Tick this only if you checked their IDs in the old system.</span>
          </label>
        )}
        {(running || finished) && <p className="text-sm">{done} activated{blocked.length > 0 && `, ${blocked.length} not activated`}.</p>}
        {error && <p className="text-sm text-destructive">{error}</p>}
        {blocked.length > 0 && (
          <ul className="max-h-52 space-y-1 overflow-y-auto rounded-md border border-border p-3 text-xs">
            {blocked.map((b) => <li key={b.id}><b>{b.name}</b>: {b.reason}</li>)}
          </ul>
        )}
        <DialogFooter>
          <Button variant="outline" onClick={() => onClose(done)} disabled={running}>{finished ? "Close" : "Cancel"}</Button>
          {!finished && (
            <Button onClick={run} disabled={running}>
              {running && <Loader2 className="mr-1 h-4 w-4 animate-spin" />}Activate
            </Button>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
