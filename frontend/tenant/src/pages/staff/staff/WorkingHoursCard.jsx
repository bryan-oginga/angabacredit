// Working hours: when a staff member may be signed in (web and app), in the
// workspace's local time. Outside them sign-in is refused with a warning and
// an open session stops. Business admins are never limited. Backend:
// TenantUser.shift_* / outside_shift_message.
import React, { useEffect, useState } from "react";
import { Clock, Loader2 } from "lucide-react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { cn } from "@/lib/utils";
import StaffService from "@/services/api/StaffService";

const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

const fromStaff = (s) => ({
  shift_enabled: s.shift_enabled !== false,
  shift_start: (s.shift_start || "08:00").slice(0, 5),
  shift_end: (s.shift_end || "18:00").slice(0, 5),
  shift_days: s.shift_days ?? [0, 1, 2, 3, 4, 5],
});

export default function WorkingHoursCard({ staff, staffId, canEdit, onSaved, showToast }) {
  const [form, setForm] = useState(() => fromStaff(staff));
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => { setForm(fromStaff(staff)); }, [staff]);

  if (staff.role === "business_admin") {
    return (
      <Card className="overflow-hidden border-border shadow-sm">
        <CardHeader className="bg-brand-primary px-5 py-3">
          <CardTitle className="flex items-center gap-2 text-sm font-semibold text-white">
            <Clock className="h-4 w-4 text-white/80" /> Working Hours
          </CardTitle>
        </CardHeader>
        <CardContent className="pt-4 text-sm text-muted-foreground">
          Admins can sign in at any time.
        </CardContent>
      </Card>
    );
  }

  const saved = fromStaff(staff);
  const dirty = JSON.stringify(form) !== JSON.stringify(saved);
  const set = (patch) => { setForm((f) => ({ ...f, ...patch })); setError(null); };
  const toggleDay = (d) => set({
    shift_days: form.shift_days.includes(d) ? form.shift_days.filter((x) => x !== d) : [...form.shift_days, d].sort(),
  });
  const invalid = form.shift_enabled && (!form.shift_days.length || form.shift_start === form.shift_end);
  const overnight = form.shift_end < form.shift_start;

  const save = async () => {
    setSaving(true); setError(null);
    try {
      const updated = await StaffService.update(staffId, form);
      onSaved?.(updated);
      showToast?.("success", "Working hours saved.");
    } catch (err) {
      const data = err?.response?.data || {};
      setError([].concat(data.shift_days || data.shift_end || data.shift_enabled || data.detail || [])[0]
        || "Couldn't save the working hours.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <Card className="overflow-hidden border-border shadow-sm">
      <CardHeader className="bg-brand-primary px-5 py-3">
        <CardTitle className="flex items-center gap-2 text-sm font-semibold text-white">
          <Clock className="h-4 w-4 text-white/80" /> Working Hours
        </CardTitle>
      </CardHeader>
      <CardContent className="pt-4 space-y-4">
        <div className="flex items-start gap-3">
          <Switch checked={form.shift_enabled} disabled={!canEdit}
                  onCheckedChange={(v) => set({ shift_enabled: v })}
                  className="mt-0.5 data-[state=checked]:bg-brand-primary" aria-label="Limit sign-in to working hours" />
          <div>
            <p className="text-sm font-semibold text-foreground">Limit sign-in to working hours</p>
            <p className="text-xs text-muted-foreground">
              Outside these hours {staff.first_name || "they"} can't sign in to the web or the app and get a
              warning instead. A session still open when the hours end stops.
            </p>
          </div>
        </div>

        {form.shift_enabled && (
          <>
            <div className="grid grid-cols-2 gap-3 sm:max-w-xs">
              <div className="space-y-1">
                <Label className="text-xs">From</Label>
                <Input type="time" className="h-9" value={form.shift_start} disabled={!canEdit}
                       onChange={(e) => set({ shift_start: e.target.value })} />
              </div>
              <div className="space-y-1">
                <Label className="text-xs">To</Label>
                <Input type="time" className="h-9" value={form.shift_end} disabled={!canEdit}
                       onChange={(e) => set({ shift_end: e.target.value })} />
              </div>
            </div>
            {overnight && (
              <p className="text-[11px] text-muted-foreground">Runs past midnight into the next morning.</p>
            )}
            <div className="space-y-1">
              <Label className="text-xs">Days</Label>
              <div className="flex flex-wrap gap-1.5">
                {DAYS.map((name, d) => {
                  const on = form.shift_days.includes(d);
                  return (
                    <button key={name} type="button" disabled={!canEdit} onClick={() => toggleDay(d)}
                      aria-pressed={on}
                      className={cn(
                        "h-8 w-12 rounded-md border text-xs font-semibold transition-colors disabled:opacity-60",
                        on ? "border-brand-primary bg-brand-primary text-white"
                           : "border-border bg-card text-muted-foreground hover:border-brand-primary/50",
                      )}>
                      {name}
                    </button>
                  );
                })}
              </div>
            </div>
          </>
        )}

        {error && <p className="text-xs text-red-600">{error}</p>}
        {canEdit && dirty && (
          <div className="flex gap-2">
            <Button size="sm" className="h-8 bg-brand-primary text-white hover:bg-brand-primary/90"
                    disabled={invalid || saving} onClick={save}>
              {saving ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : "Save working hours"}
            </Button>
            <Button size="sm" variant="outline" className="h-8" disabled={saving} onClick={() => setForm(saved)}>
              Cancel
            </Button>
          </div>
        )}
        {invalid && (
          <p className="text-[11px] text-amber-700">
            {form.shift_days.length ? "The end time must differ from the start time." : "Pick at least one day."}
          </p>
        )}
      </CardContent>
    </Card>
  );
}
