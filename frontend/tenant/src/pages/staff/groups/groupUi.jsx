import { useEffect, useState } from "react";
import { useLocalization } from "@/contexts/localization/LocalizationContext";
import GroupService from "@/services/api/GroupService";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";
import { Loader2, Save } from "lucide-react";

/* Shared bits for the group lending pages. */

export const errText = (err, fallback) => {
  const d = err?.response?.data;
  return d?.detail || (d && typeof d === "object" ? Object.values(d).flat().join(" ") : null) || fallback;
};

export const today = () => new Date().toISOString().slice(0, 10);

export function useMoney() {
  const localization = useLocalization();
  const currency = localization?.currencySymbol || "KES";
  return (n) => `${currency} ${Number(n || 0).toLocaleString(undefined, { minimumFractionDigits: 0, maximumFractionDigits: 0 })}`;
}

export const ROLES = [
  ["member", "Member"], ["chairperson", "Chairperson"], ["secretary", "Secretary"], ["treasurer", "Treasurer"],
];
export const roleLabel = (r) => (ROLES.find(([k]) => k === r) || [r, r])[1];
const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const FREQUENCIES = [["weekly", "Weekly"], ["fortnightly", "Every two weeks"], ["monthly", "Monthly"]];
export const frequencyLabel = (f) => (FREQUENCIES.find(([k]) => k === f) || [f, f])[1];
export const METHODS = [["cash", "Cash"], ["mpesa", "Mobile money"], ["bank", "Bank"]];

export const selectClass =
  "h-9 w-full rounded-md border border-input bg-background px-3 text-sm focus:outline-none focus:ring-2 focus:ring-brand-primary/30";

export function Box({ title, icon: Icon, action, children }) {
  return (
    <div className="rounded-2xl border border-border bg-card shadow-sm overflow-hidden">
      <div className="flex items-center justify-between px-4 py-3 border-b border-border bg-muted/70">
        <p className="text-[11px] font-bold uppercase tracking-[0.12em] text-muted-foreground flex items-center gap-2">
          {Icon && <Icon className="h-3.5 w-3.5 text-brand-primary/60" />} {title}
        </p>
        {action}
      </div>
      {children}
    </div>
  );
}

// onDark — on the brand-green summary band (group detail header).
export function Stat({ label, value, tone, onDark = false }) {
  const valueTone = tone === "bad"
    ? (onDark ? "text-red-300" : "text-destructive")
    : (onDark ? "text-white" : "text-foreground");
  return (
    <div>
      <p className={`text-[11px] uppercase tracking-wide ${onDark ? "text-white/70" : "text-muted-foreground"}`}>{label}</p>
      <p className={`text-lg font-bold ${valueTone}`}>{value}</p>
    </div>
  );
}

/* Name, registration, meetings, officer and status — used to create and to edit a group. */
// submitIcon — lucide icon for the submit button (Save by default).
export function GroupForm({ initial = {}, onSubmit, submitLabel, busy, showStatus = false, submitIcon: SubmitIcon = Save }) {
  const [form, setForm] = useState({
    name: "", registration_number: "", meeting_day: "", meeting_frequency: "weekly", meeting_place: "",
    status: "active", notes: "", ...initial,
    loan_officer: initial.loan_officer ?? "",
  });
  const [officers, setOfficers] = useState([]);
  useEffect(() => {
    // Any active staff member can run a group (not only the loan officer role).
    GroupService.staffOptions().then((d) => setOfficers(d?.results ?? d ?? [])).catch(() => setOfficers([]));
  }, []);
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));

  const submit = (e) => {
    e.preventDefault();
    const fields = ["name", "registration_number", "meeting_day", "meeting_frequency", "meeting_place", "status", "notes"];
    onSubmit({ ...Object.fromEntries(fields.map((k) => [k, form[k] ?? ""])), loan_officer: form.loan_officer || null });
  };

  return (
    <form onSubmit={submit} className="grid gap-4 sm:grid-cols-2">
      <div className="space-y-1.5 sm:col-span-2">
        <Label>Group name</Label>
        <Input value={form.name} onChange={set("name")} required placeholder="e.g. Umoja Women Group" />
      </div>
      <div className="space-y-1.5">
        <Label>Registration number (optional)</Label>
        <Input value={form.registration_number} onChange={set("registration_number")} placeholder="Social services cert. no." />
      </div>
      <div className="space-y-1.5">
        <Label>Loan officer</Label>
        <select className={selectClass} value={form.loan_officer} onChange={set("loan_officer")}>
          <option value="">Not assigned</option>
          {officers.map((o) => (
            <option key={o.id} value={o.id}>{o.name}{o.role ? ` — ${o.role}` : ""}{o.branch_name ? ` · ${o.branch_name}` : ""}</option>
          ))}
        </select>
      </div>
      <div className="space-y-1.5">
        <Label>Meets</Label>
        <select className={selectClass} value={form.meeting_frequency} onChange={set("meeting_frequency")}>
          {FREQUENCIES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
        </select>
      </div>
      <div className="space-y-1.5">
        <Label>Meeting day</Label>
        <select className={selectClass} value={form.meeting_day} onChange={set("meeting_day")}>
          <option value="">Not set</option>
          {DAYS.map((d) => <option key={d} value={d}>{d}</option>)}
        </select>
      </div>
      {/* Shares a row with Status when editing; full width when creating. */}
      <div className={`space-y-1.5 ${showStatus ? "" : "sm:col-span-2"}`}>
        <Label>Meeting place</Label>
        <Input value={form.meeting_place} onChange={set("meeting_place")} placeholder="e.g. Kitengela market, chief's camp" />
      </div>
      {showStatus && (
        <div className="space-y-1.5">
          <Label>Status</Label>
          <select className={selectClass} value={form.status} onChange={set("status")}>
            <option value="active">Active</option>
            <option value="inactive">Inactive (no new loans)</option>
          </select>
        </div>
      )}
      <div className="space-y-1.5 sm:col-span-2">
        <Label>Notes</Label>
        <Input value={form.notes} onChange={set("notes")} />
      </div>
      <div className="sm:col-span-2 flex justify-end">
        <Button type="submit" disabled={busy || !form.name.trim()} className="gap-2 bg-brand-primary hover:bg-brand-primary/90 text-white">
          {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <SubmitIcon className="h-4 w-4" />}
          {busy ? "Saving…" : submitLabel}
        </Button>
      </div>
    </form>
  );
}

/* The organisation's group lending rules (admins edit; everyone else reads). */
export function RulesDialog({ open, onOpenChange, canEdit }) {
  const [rules, setRules] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  useEffect(() => {
    if (open) GroupService.getRules().then(setRules).catch((err) => setError(errText(err, "Could not load the rules.")));
  }, [open]);

  const save = async () => {
    setBusy(true); setError(null);
    try { setRules(await GroupService.updateRules(rules)); onOpenChange(false); }
    catch (err) { setError(errText(err, "Could not save the rules.")); }
    finally { setBusy(false); }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>Group lending rules</DialogTitle>
          <DialogDescription>Apply to every group. Checked whenever a loan is created for a group member.</DialogDescription>
        </DialogHeader>
        {!rules ? <p className="text-sm text-muted-foreground">{error || "Loading…"}</p> : (
          <div className="space-y-4">
            <div className="grid grid-cols-2 gap-4">
              <div className="space-y-1.5">
                <Label>Loan up to × savings</Label>
                <Input type="number" min="0" step="0.5" disabled={!canEdit} value={rules.savings_multiplier}
                  onChange={(e) => setRules({ ...rules, savings_multiplier: e.target.value })} />
                <p className="text-[11px] text-muted-foreground">0 = no savings rule</p>
              </div>
              <div className="space-y-1.5">
                <Label>Minimum group size</Label>
                <Input type="number" min="1" disabled={!canEdit} value={rules.min_group_size}
                  onChange={(e) => setRules({ ...rules, min_group_size: e.target.value })} />
              </div>
            </div>
            <label className="flex items-start justify-between gap-4">
              <span className="text-sm">
                <span className="font-medium">Block new loans while the group is in arrears</span>
                <span className="block text-xs text-muted-foreground">Nobody in the group borrows until overdue installments are cleared.</span>
              </span>
              <Switch disabled={!canEdit} checked={rules.block_when_group_in_arrears}
                onCheckedChange={(v) => setRules({ ...rules, block_when_group_in_arrears: v })} />
            </label>
            <label className="flex items-start justify-between gap-4">
              <span className="text-sm">
                <span className="font-medium">The group guarantees each loan</span>
                <span className="block text-xs text-muted-foreground">Every other member is added as a guarantor on a member's loan.</span>
              </span>
              <Switch disabled={!canEdit} checked={rules.group_guarantees}
                onCheckedChange={(v) => setRules({ ...rules, group_guarantees: v })} />
            </label>
            {error && <p className="text-xs text-destructive">{error}</p>}
          </div>
        )}
        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>{canEdit ? "Cancel" : "Close"}</Button>
          {canEdit && rules && (
            <Button onClick={save} disabled={busy} className="bg-brand-primary hover:bg-brand-primary/90 text-white">
              {busy && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}Save rules
            </Button>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
