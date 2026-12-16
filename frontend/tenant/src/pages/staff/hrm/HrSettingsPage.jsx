// HR → Settings: leave types, public holidays, the working week and what reviews rate.
import React, { useCallback, useEffect, useState } from "react";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Checkbox } from "@/components/ui/checkbox";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Pencil, Plus, Settings, Trash2, X } from "lucide-react";
import HrService from "@/services/api/HrService";
import { usePermissions } from "@/hooks/permissions/usePermissions";
import { ErrorLine, Loading, PageHeader, brandButton, errText, headRow, selectClass, shortDate } from "@/components/hrm/HrParts";

function TypeDialog({ type, onClose, onSaved }) {
  const [form, setForm] = useState(type ? { ...type, limited: type.days_per_year !== null } : {
    name: "", days_per_year: "", limited: true, is_paid: true, prorate_first_year: false, max_carry_over: "0", is_active: true,
  });
  const [error, setError] = useState(null);
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));
  const check = (k) => (v) => setForm((f) => ({ ...f, [k]: !!v }));
  const submit = async (e) => {
    e.preventDefault();
    const body = { ...form, days_per_year: form.limited ? form.days_per_year : null, max_carry_over: form.max_carry_over || 0 };
    try {
      if (type) await HrService.updateLeaveType(type.id, body); else await HrService.addLeaveType(body);
      onSaved();
    } catch (err) { setError(errText(err)); }
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-w-md">
        <DialogHeader><DialogTitle>{type ? "Edit leave type" : "New leave type"}</DialogTitle>
          <DialogDescription>Days are working days (weekends and public holidays aren't counted).</DialogDescription></DialogHeader>
        <form onSubmit={submit} className="space-y-3">
          <div className="space-y-1.5"><Label>Name</Label><Input value={form.name} onChange={set("name")} required maxLength={80} /></div>
          <label className="flex items-center gap-2 text-sm"><Checkbox checked={form.limited} onCheckedChange={check("limited")} />Limited number of days a year</label>
          {form.limited && (
            <div className="grid grid-cols-2 gap-3">
              <div className="space-y-1.5"><Label>Days a year</Label><Input type="number" step="0.5" min="0" value={form.days_per_year ?? ""} onChange={set("days_per_year")} required /></div>
              <div className="space-y-1.5"><Label>Carry over up to</Label><Input type="number" step="0.5" min="0" value={form.max_carry_over} onChange={set("max_carry_over")} /></div>
            </div>
          )}
          <label className="flex items-center gap-2 text-sm"><Checkbox checked={form.is_paid} onCheckedChange={check("is_paid")} />Paid (unpaid leave comes off basic pay on the payroll)</label>
          {form.limited && <label className="flex items-center gap-2 text-sm"><Checkbox checked={form.prorate_first_year} onCheckedChange={check("prorate_first_year")} />Share of the year's days in the year someone joins</label>}
          {type && <label className="flex items-center gap-2 text-sm"><Checkbox checked={form.is_active} onCheckedChange={check("is_active")} />In use</label>}
          <ErrorLine>{error}</ErrorLine>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={onClose}>Cancel</Button>
            <Button type="submit" className={brandButton}>Save</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

function LeaveTypes({ canChange }) {
  const [types, setTypes] = useState(null);
  const [editing, setEditing] = useState(null);
  const [error, setError] = useState(null);
  const load = useCallback(() => HrService.leaveTypes().then(setTypes).catch((err) => setError(errText(err))), []);
  useEffect(() => { load(); }, [load]);
  const remove = async (t) => {
    if (!window.confirm(`Remove ${t.name}?`)) return;
    try { await HrService.deleteLeaveType(t.id); load(); } catch (err) { setError(errText(err)); }
  };
  if (!types) return <Loading />;
  return (
    <Card className="border-border shadow-sm"><CardContent className="space-y-3 pt-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div><h2 className="text-sm font-semibold">Leave types</h2>
          <p className="text-xs text-muted-foreground">Uganda Employment Act: 21 working days annual leave, 60 maternity, 4 paternity.</p></div>
        {canChange && (
          <div className="flex gap-2">
            <Button size="sm" variant="outline" className="h-8" onClick={async () => { await HrService.loadDefaultLeaveTypes(); load(); }}>Load Uganda standard set</Button>
            <Button size="sm" className={`h-8 ${brandButton}`} onClick={() => setEditing("new")}><Plus className="mr-1.5 h-3.5 w-3.5" />Add</Button>
          </div>
        )}
      </div>
      <ErrorLine>{error}</ErrorLine>
      {types.length === 0 ? <p className="py-6 text-center text-sm text-muted-foreground">None yet.</p> : (
        <div className="overflow-x-auto rounded-lg border border-border">
          <Table>
            <TableHeader><TableRow className={headRow}>
              <TableHead className="text-white">Type</TableHead>
              <TableHead className="text-right text-white">Days a year</TableHead>
              <TableHead className="text-right text-white">Carry over</TableHead>
              <TableHead className="text-white">Pay</TableHead>
              {canChange && <TableHead />}
            </TableRow></TableHeader>
            <TableBody>
              {types.map((t) => (
                <TableRow key={t.id} className={t.is_active ? "" : "opacity-50"}>
                  <TableCell className="font-medium">{t.name}{!t.is_active && " (off)"}
                    {t.prorate_first_year && <p className="text-[11px] font-normal text-muted-foreground">pro-rated in the year they join</p>}</TableCell>
                  <TableCell className="text-right tabular-nums">{t.days_per_year === null ? "No limit" : Number(t.days_per_year)}</TableCell>
                  <TableCell className="text-right tabular-nums">{t.days_per_year === null ? "—" : Number(t.max_carry_over)}</TableCell>
                  <TableCell>{t.is_paid ? "Paid" : <span className="text-amber-700">Unpaid</span>}</TableCell>
                  {canChange && (
                    <TableCell className="text-right">
                      <Button size="sm" variant="ghost" className="h-7 px-2" aria-label="Edit" onClick={() => setEditing(t)}><Pencil className="h-3.5 w-3.5" /></Button>
                      {!t.in_use && <Button size="sm" variant="ghost" className="h-7 px-2 text-red-600" aria-label="Remove" onClick={() => remove(t)}><Trash2 className="h-3.5 w-3.5" /></Button>}
                    </TableCell>
                  )}
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}
      {editing && <TypeDialog type={editing === "new" ? null : editing} onClose={() => setEditing(null)} onSaved={() => { setEditing(null); load(); }} />}
    </CardContent></Card>
  );
}

function Holidays({ canChange }) {
  const [year, setYear] = useState(new Date().getFullYear());
  const [rows, setRows] = useState(null);
  const [form, setForm] = useState({ date: "", name: "" });
  const [error, setError] = useState(null);
  const load = useCallback(() => HrService.holidays(year).then(setRows).catch((err) => setError(errText(err))), [year]);
  useEffect(() => { load(); }, [load]);
  const add = async (e) => {
    e.preventDefault(); setError(null);
    try { await HrService.addHoliday(form); setForm({ date: "", name: "" }); load(); } catch (err) { setError(errText(err)); }
  };
  return (
    <Card className="border-border shadow-sm"><CardContent className="space-y-3 pt-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div><h2 className="text-sm font-semibold">Public holidays</h2>
          <p className="text-xs text-muted-foreground">Not counted as leave days. Easter and Eid move each year: add them yourself.</p></div>
        <div className="flex gap-2">
          <select className={`${selectClass} h-8 w-24`} value={year} onChange={(e) => setYear(Number(e.target.value))}>
            {[year - 1, year, year + 1].filter((v, i, a) => a.indexOf(v) === i).map((y) => <option key={y} value={y}>{y}</option>)}
          </select>
          {canChange && <Button size="sm" variant="outline" className="h-8" onClick={async () => { await HrService.loadFixedHolidays(year); load(); }}>Load Uganda's fixed holidays</Button>}
        </div>
      </div>
      <ErrorLine>{error}</ErrorLine>
      {!rows ? <Loading /> : rows.length === 0 ? <p className="text-sm text-muted-foreground">None for {year}.</p> : (
        <ul className="grid gap-x-6 sm:grid-cols-2">
          {rows.map((h) => (
            <li key={h.id} className="flex items-center justify-between border-b border-border py-1.5 text-sm">
              <span><span className="inline-block w-28 tabular-nums text-muted-foreground">{shortDate(h.date)}</span>{h.name}</span>
              {canChange && <button className="text-muted-foreground hover:text-red-600" aria-label={`Remove ${h.name}`}
                                    onClick={async () => { await HrService.deleteHoliday(h.id); load(); }}><X className="h-3.5 w-3.5" /></button>}
            </li>
          ))}
        </ul>
      )}
      {canChange && (
        <form onSubmit={add} className="flex flex-wrap gap-2">
          <Input type="date" className="h-9 w-40" value={form.date} onChange={(e) => setForm((f) => ({ ...f, date: e.target.value }))} required />
          <Input className="h-9 max-w-xs" placeholder="e.g. Good Friday" value={form.name} onChange={(e) => setForm((f) => ({ ...f, name: e.target.value }))} required />
          <Button type="submit" size="sm" variant="outline" className="h-9"><Plus className="mr-1 h-3.5 w-3.5" />Add holiday</Button>
        </form>
      )}
    </CardContent></Card>
  );
}

function General({ canChange }) {
  const [s, setS] = useState(null);
  const [criteria, setCriteria] = useState("");
  const [departments, setDepartments] = useState("");
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState(null);
  useEffect(() => {
    HrService.options().then((o) => { setS(o.settings); setCriteria((o.review_criteria || []).join("\n")); setDepartments((o.settings?.departments || []).join("\n")); }).catch((err) => setError(errText(err)));
  }, []);
  const save = async () => {
    setError(null); setSaved(false);
    try {
      const lines = (text) => text.split("\n").map((x) => x.trim()).filter(Boolean);
      const r = await HrService.saveSettings({ saturday_is_workday: s.saturday_is_workday, review_criteria: lines(criteria),
                                               departments: lines(departments) });
      setS(r); setDepartments((r.departments || []).join("\n")); setSaved(true);
    } catch (err) { setError(errText(err)); }
  };
  if (!s) return error ? <ErrorLine>{error}</ErrorLine> : <Loading />;
  return (
    <Card className="border-border shadow-sm"><CardContent className="space-y-4 pt-5">
      <h2 className="text-sm font-semibold">Working week, departments & reviews</h2>
      <label className="flex items-center gap-2 text-sm">
        <Checkbox disabled={!canChange} checked={s.saturday_is_workday} onCheckedChange={(v) => setS((x) => ({ ...x, saturday_is_workday: !!v }))} />
        Saturday is a working day (counts as a leave day)
      </label>
      <div className="space-y-1.5">
        <Label>What every performance review rates (one per line, 1 to 5)</Label>
        <textarea className="min-h-[140px] w-full rounded-md border border-input bg-background px-3 py-2 text-sm" disabled={!canChange}
                  value={criteria} onChange={(e) => setCriteria(e.target.value)} />
        <p className="text-[11px] text-muted-foreground">New reviews start with these. Reviews already started keep theirs.</p>
      </div>
      <div className="space-y-1.5">
        <Label>Departments (one per line)</Label>
        <textarea className="min-h-[160px] w-full rounded-md border border-input bg-background px-3 py-2 text-sm" disabled={!canChange}
                  value={departments} onChange={(e) => setDepartments(e.target.value)} />
        <p className="text-[11px] text-muted-foreground">The Department dropdown on staff and employee forms lists these. Renaming one here doesn't change people already in it.</p>
      </div>
      <ErrorLine>{error}</ErrorLine>
      {canChange && <div className="flex items-center gap-3"><Button className={brandButton} onClick={save}>Save</Button>{saved && <span className="text-xs text-brand-primary">Saved</span>}</div>}
    </CardContent></Card>
  );
}

export default function HrSettingsPage() {
  const { hasPermission } = usePermissions();
  const canChange = hasPermission("hrm.change");
  return (
    <div className="min-h-screen bg-background p-4 sm:p-6">
      <div className="mx-auto max-w-4xl space-y-5">
        <PageHeader icon={Settings} title="HR settings" subtitle="Leave types, public holidays, departments and performance reviews" />
        <LeaveTypes canChange={canChange} />
        <Holidays canChange={canChange} />
        <General canChange={canChange} />
      </div>
    </div>
  );
}
