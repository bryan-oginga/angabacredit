import { useEffect, useState } from "react";
import LoanService from "@/services/api/LoanService";
import MemberService from "@/services/api/MemberService";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Briefcase, Link2, Loader2, Pencil } from "lucide-react";

/* Which employer pays this client (for check-off loans), and their payroll number. */
export default function EmployerCard({ member, canEdit, onSaved }) {
  const [employers, setEmployers] = useState([]);
  const [editing, setEditing] = useState(false);
  const [form, setForm] = useState({ employer: "", payroll_number: "" });
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => { LoanService.listEmployers().then(setEmployers).catch(() => setEmployers([])); }, []);
  const current = employers.find((e) => e.id === member.employer);

  const save = async () => {
    setSaving(true); setError(null);
    try {
      await MemberService.updateMember(member.id, { employer: form.employer || null, payroll_number: form.payroll_number });
      setEditing(false); onSaved?.();
    } catch (err) {
      const d = err?.response?.data;
      setError(d && typeof d === "object" ? Object.values(d).flat().join(" ") : "Could not save.");
    } finally { setSaving(false); }
  };

  return (
    <Card className="border-border shadow-sm rounded-2xl overflow-hidden">
      <div className="flex h-11 items-center justify-between gap-2 px-4 border-b border-border bg-muted/70">
        <div className="flex items-center gap-2">
          <Briefcase className="h-3.5 w-3.5 text-brand-primary" />
          <p className="text-xs font-bold text-muted-foreground capitalize tracking-wide">Employer (check-off)</p>
        </div>
        {canEdit && !editing && (
          <button type="button"
            className="inline-flex items-center gap-1 text-[11px] font-semibold text-brand-primary hover:underline dark:text-brand-secondary"
            onClick={() => { setForm({ employer: member.employer || "", payroll_number: member.payroll_number || "" }); setEditing(true); }}>
            {member.employer
              ? <><Pencil className="h-3 w-3" />Change</>
              : <><Link2 className="h-3 w-3" />Link employer</>}
          </button>
        )}
      </div>
      <CardContent className="p-4 space-y-2 text-sm">
        {editing ? (
          <>
            <select className="w-full rounded-md border border-input bg-background px-2 py-2 text-sm" value={form.employer}
              onChange={(e) => setForm({ ...form, employer: e.target.value ? Number(e.target.value) : "" })}>
              <option value="">Not on check-off</option>
              {employers.map((e) => <option key={e.id} value={e.id}>{e.name} ({e.code})</option>)}
            </select>
            <Input placeholder="Payroll / staff number" value={form.payroll_number}
              onChange={(e) => setForm({ ...form, payroll_number: e.target.value })} />
            {employers.length === 0 && <p className="text-[11px] text-muted-foreground">Add employers under Loans → Check-off.</p>}
            {error && <p className="text-xs text-destructive">{error}</p>}
            <div className="flex justify-end gap-2">
              <Button size="sm" variant="ghost" onClick={() => setEditing(false)} disabled={saving}>Cancel</Button>
              <Button size="sm" onClick={save} disabled={saving}>{saving && <Loader2 className="mr-1 h-3.5 w-3.5 animate-spin" />}Save</Button>
            </div>
          </>
        ) : current ? (
          <div>
            <p className="font-semibold text-foreground">{current.name}</p>
            <p className="mt-0.5 text-xs text-muted-foreground">Payroll no. {member.payroll_number || "—"}</p>
          </div>
        ) : (
          <p className="text-xs text-muted-foreground italic">Not on check-off.</p>
        )}
      </CardContent>
    </Card>
  );
}
