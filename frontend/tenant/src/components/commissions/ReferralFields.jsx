// "Who brought this client in" — the referring client and the staff member, used
// by the add and edit client forms. Their commissions follow these two fields.
import React, { useEffect, useRef, useState } from "react";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { X, Loader2 } from "lucide-react";
import MemberService from "@/services/api/MemberService";
import CommissionService from "@/services/api/CommissionService";

export function ClientPicker({ value, onChange, excludeId }) {
  const [query, setQuery] = useState("");
  const [results, setResults] = useState([]);
  const [searching, setSearching] = useState(false);
  const timer = useRef(null);

  useEffect(() => {
    clearTimeout(timer.current);
    if (query.trim().length < 2) { setResults([]); return undefined; }
    timer.current = setTimeout(async () => {
      setSearching(true);
      try {
        const rows = await MemberService.searchMembersByName(query.trim());
        setResults(rows.filter((m) => m.id !== excludeId && m.is_activated).slice(0, 8));
      } catch { setResults([]); } finally { setSearching(false); }
    }, 300);
    return () => clearTimeout(timer.current);
  }, [query, excludeId]);

  if (value) {
    return (
      <div className="flex h-10 items-center justify-between rounded-md border border-input bg-muted/40 px-3 text-sm">
        <span className="truncate">{value.name}{value.code ? <span className="ml-1.5 text-xs text-muted-foreground">{value.code}</span> : null}</span>
        <button type="button" onClick={() => onChange(null)} className="text-muted-foreground hover:text-red-500" aria-label="Clear">
          <X className="h-4 w-4" />
        </button>
      </div>
    );
  }
  return (
    <div className="relative">
      <Input className="h-10" placeholder="Search by name, phone or number" value={query} onChange={(e) => setQuery(e.target.value)} />
      {searching && <Loader2 className="absolute right-3 top-3 h-4 w-4 animate-spin text-muted-foreground" />}
      {results.length > 0 && (
        <div className="absolute z-20 mt-1 w-full overflow-hidden rounded-md border border-border bg-popover shadow-lg">
          {results.map((m) => (
            <button key={m.id} type="button"
              onClick={() => { onChange({ id: m.id, name: m.full_name, code: m.membership_number, phone: m.phone_number }); setQuery(""); setResults([]); }}
              className="flex w-full items-center justify-between px-3 py-2 text-left text-sm hover:bg-muted">
              <span>{m.full_name}</span>
              <span className="text-xs text-muted-foreground">{m.membership_number}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

/**
 * value: { referredBy: {id, name, code} | null, referredByStaff: id | "" }
 * onChange(nextValue)
 */
export default function ReferralFields({ value, onChange, memberLabel = "Client", excludeId, allowAuto = false }) {
  const [staff, setStaff] = useState([]);
  useEffect(() => { CommissionService.staffOptions().then(setStaff).catch(() => setStaff([])); }, []);

  return (
    <div className="grid gap-4 sm:grid-cols-2">
      <div className="space-y-1.5">
        <Label className="text-sm">Referred by ({memberLabel.toLowerCase()})</Label>
        <ClientPicker value={value.referredBy} excludeId={excludeId}
          onChange={(referredBy) => onChange({ ...value, referredBy })} />
        <p className="text-xs text-muted-foreground">An existing {memberLabel.toLowerCase()} who sent them. They earn the referral commission.</p>
      </div>
      <div className="space-y-1.5">
        <Label className="text-sm">Brought in by (staff)</Label>
        <select value={value.referredByStaff ?? ""} onChange={(e) => onChange({ ...value, referredByStaff: e.target.value })}
          className="flex h-10 w-full rounded-md border border-input bg-background px-3 text-sm">
          {allowAuto && <option value="auto">Whoever registers them</option>}
          <option value="">Nobody</option>
          {staff.map((s) => <option key={s.id} value={s.id}>{s.name} ({s.role})</option>)}
        </select>
        <p className="text-xs text-muted-foreground">
          The staff member who found them earns the staff commission.
          {allowAuto && " By default that's whoever registers them, except a business admin."}
        </p>
      </div>
    </div>
  );
}
