/**
 * Who looks after this client (account manager), and where they stood in the
 * system they were migrated from (running loan / defaulted / closed).
 * With Settings → Clients → "Loan officers see only their own clients" on,
 * the account manager is the loan officer who sees and manages this client.
 */
import { useEffect, useState } from "react";
import { Loader2, UserCog } from "lucide-react";
import apiClient from "@/services/api/apiClient";
import StaffService from "@/services/api/StaffService";
import { Card, CardContent } from "@/components/ui/card";
import { cn } from "@/lib/utils";

const POSITION_STYLE = {
  running:   "bg-brand-primary/10 text-brand-primary ring-brand-primary/25 dark:text-brand-secondary",
  defaulted: "bg-red-50 text-red-700 ring-red-200 dark:bg-red-500/10 dark:text-red-300 dark:ring-red-500/30",
  closed:    "bg-muted text-muted-foreground ring-border",
};

export default function AccountManagerCard({ member, canEdit, onSaved }) {
  const [officers, setOfficers] = useState(null);
  const [value, setValue] = useState(member.account_manager?.id ? String(member.account_manager.id) : "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => { setValue(member.account_manager?.id ? String(member.account_manager.id) : ""); }, [member.account_manager?.id]);
  useEffect(() => {
    if (!canEdit) return;
    StaffService.getLoanOfficers({ scope: "staff" })    // anyone on staff can manage a client
      .then((d) => setOfficers(d?.results ?? d ?? []))
      .catch(() => setOfficers([]));      // not admin / branch manager: read-only
  }, [canEdit]);

  const save = async (next) => {
    setValue(next); setBusy(true); setError("");
    try {
      await apiClient.post(`members/${member.id}/account-manager/`, { account_manager: next || null });
      onSaved?.();
    } catch (e) {
      setError(e?.response?.data?.detail || "Couldn't change the account manager.");
    } finally { setBusy(false); }
  };

  const options = [...(officers || [])];
  if (member.account_manager && !options.some((o) => String(o.id) === String(member.account_manager.id))) {
    options.unshift({ id: member.account_manager.id, name: member.account_manager.full_name });
  }
  const editable = canEdit && officers !== null && officers.length > 0;

  return (
    <Card className="border-border shadow-sm rounded-2xl overflow-hidden">
      <div className="flex h-11 items-center gap-2 px-4 border-b border-border bg-muted/70">
        <UserCog className="h-3.5 w-3.5 text-brand-primary" />
        <p className="text-xs font-bold text-muted-foreground capitalize tracking-wide">Account manager</p>
      </div>
      <CardContent className="p-4">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        {editable ? (
          <select value={value} onChange={(e) => save(e.target.value)} disabled={busy}
                  className="h-9 w-full min-w-0 flex-1 rounded-lg border border-border bg-background px-2.5 text-sm font-semibold text-foreground focus:outline-none focus:ring-2 focus:ring-brand-primary/25 disabled:opacity-60">
            <option value="">Nobody</option>
            {options.map((o) => (
              <option key={o.id} value={String(o.id)}>
                {o.name || o.full_name || `${o.first_name ?? ""} ${o.last_name ?? ""}`}{o.role_label ? ` — ${o.role_label}` : ""}
              </option>
            ))}
          </select>
        ) : (
          <span className="text-sm font-semibold text-foreground">{member.account_manager?.full_name || "Nobody"}</span>
        )}
        {busy && <Loader2 className="h-3.5 w-3.5 animate-spin text-muted-foreground" />}
        {member.legacy_position && (
          <span className={cn("ml-auto inline-flex items-center rounded-full px-2.5 py-0.5 text-[11px] font-semibold ring-1 ring-inset",
                              POSITION_STYLE[member.legacy_position])}
                title="Where this client stood in the system they were migrated from">
            Before migration: {member.legacy_position_label}
          </span>
        )}
      </div>
      {error && <p className="mt-1.5 text-xs text-red-600">{error}</p>}
      </CardContent>
    </Card>
  );
}
