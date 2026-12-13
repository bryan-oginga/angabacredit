import { useState } from "react";
import { Link } from "react-router-dom";
import { Loader2, UserCheck } from "lucide-react";
import MemberService from "@/services/api/MemberService";
import { Button } from "@/components/ui/button";
import { usePermissions } from "@/hooks/permissions/usePermissions";

/* On the loan form: a client who isn't active can't get a loan. Verify KYC and activate here in
   one step instead of leaving the application. Whether the client gets a message depends on the
   organisation's notification settings (off = nothing is sent). */
export default function ActivateClientInline({ member, onActivated }) {
  const { hasPermission } = usePermissions();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  if (!member || member.is_activated) return null;

  const canActivate = hasPermission("members.activate");
  const needsKyc = !member.is_kyc_verified;
  const canVerify = !needsKyc || hasPermission("members.change");

  const activate = async () => {
    setBusy(true); setError(null);
    try {
      await MemberService.activateMember(member.id, { verifyKyc: needsKyc });
      onActivated?.({ ...member, is_activated: true, is_kyc_verified: true });
    } catch (e) {
      const d = e?.response?.data;
      setError(d?.readable || d?.error || "Couldn't activate this client.");
    } finally { setBusy(false); }
  };

  return (
    <div className="rounded-xl border border-amber-300 bg-amber-50 px-4 py-3 text-sm dark:border-amber-700 dark:bg-amber-950/30">
      <p className="font-semibold text-amber-900 dark:text-amber-200">This client isn't active yet, so a loan can't be submitted.</p>
      <p className="mt-0.5 text-xs text-amber-900/80 dark:text-amber-200/80">
        {needsKyc ? "Their KYC isn't verified. " : ""}
        Check their ID and details, then activate them here without leaving this application.
      </p>
      {error && (
        <p className="mt-2 text-xs text-red-700 dark:text-red-300">
          {error}{" "}
          <Link to={`/members/${member.id}/update`} target="_blank" className="underline font-semibold">Open their profile</Link>
        </p>
      )}
      <div className="mt-2">
        {canActivate && canVerify ? (
          <Button type="button" size="sm" onClick={activate} disabled={busy}
            className="h-8 gap-1.5 bg-brand-primary text-white hover:bg-brand-primary/90">
            {busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <UserCheck className="h-3.5 w-3.5" />}
            {needsKyc ? "Verify KYC and activate" : "Activate client"}
          </Button>
        ) : (
          <p className="text-xs text-amber-900/80 dark:text-amber-200/80">Ask someone who can activate clients to do this.</p>
        )}
      </div>
    </div>
  );
}
