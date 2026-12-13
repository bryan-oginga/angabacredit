// Payroll → Settings, outside Kenya: the organisation's own statutory deductions
// (backend payroll.StatutoryDeduction). Each is a percentage of pay, a fixed
// amount, or income-tax bands; country defaults can be loaded as a start.
import React, { useEffect, useState } from "react";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Checkbox } from "@/components/ui/checkbox";
import { Switch } from "@/components/ui/switch";
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Landmark, Loader2, Pencil, Plus, Trash2, Wand2, X } from "lucide-react";
import PayrollService from "@/services/api/PayrollService";
import { ErrorLine, Loading, errText, headRow, selectClass } from "@/components/payroll/PayrollParts";

const num = (v) => (v === null || v === undefined || v === "" ? "" : String(Number(v)));
const fmtNum = (v) => Number(v || 0).toLocaleString(undefined, { maximumFractionDigits: 2 });

const BLANK = {
  name: "", method: "percent", employee_rate: "", employer_rate: "", pay_ceiling: "", minimum: "", maximum: "",
  fixed_employee: "", fixed_employer: "", bands: [{ up_to: "", rate: "" }, { up_to: null, rate: "" }], relief: "",
  reduces_taxable_pay: false, applies_to_consultants: false, is_active: true,
};

function describe(d) {
  if (d.method === "bands") {
    const rates = d.bands.map((b) => `${num(b.rate)}%`).join(" / ");
    return `Tax bands ${rates}${Number(d.relief) ? `, relief ${fmtNum(d.relief)}` : ""}`;
  }
  if (d.method === "fixed") return "Fixed amount a month";
  const bits = [];
  if (Number(d.pay_ceiling)) bits.push(`on pay up to ${fmtNum(d.pay_ceiling)}`);
  if (Number(d.minimum)) bits.push(`at least ${fmtNum(d.minimum)}`);
  if (Number(d.maximum)) bits.push(`at most ${fmtNum(d.maximum)}`);
  return `Percentage of pay${bits.length ? `, ${bits.join(", ")}` : ""}`;
}

const share = (d, who) => {
  if (d.method === "bands") return who === "employee" ? "Tax" : "—";
  if (d.method === "fixed") {
    const v = who === "employee" ? d.fixed_employee : d.fixed_employer;
    return Number(v) ? fmtNum(v) : "—";
  }
  const v = who === "employee" ? d.employee_rate : d.employer_rate;
  return Number(v) ? `${num(v)}%` : "—";
};

function DeductionDialog({ open, initial, onClose, onSaved }) {
  const [form, setForm] = useState(BLANK);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => {
    if (!open) return;
    setError(null);
    setForm(initial ? {
      ...BLANK, ...initial,
      employee_rate: num(initial.employee_rate), employer_rate: num(initial.employer_rate),
      pay_ceiling: num(initial.pay_ceiling), minimum: num(initial.minimum), maximum: num(initial.maximum),
      fixed_employee: num(initial.fixed_employee), fixed_employer: num(initial.fixed_employer), relief: num(initial.relief),
      bands: initial.bands?.length ? initial.bands.map((b) => ({ up_to: b.up_to === null ? null : num(b.up_to), rate: num(b.rate) })) : BLANK.bands,
    } : BLANK);
  }, [open, initial]);

  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e?.target ? e.target.value : e }));
  const setBand = (i, k, v) => setForm((f) => ({ ...f, bands: f.bands.map((b, j) => (j === i ? { ...b, [k]: v } : b)) }));
  // A new band goes before the open top band.
  const addBand = () => setForm((f) => ({ ...f, bands: [...f.bands.slice(0, -1), { up_to: "", rate: "" }, f.bands[f.bands.length - 1]] }));
  const dropBand = (i) => setForm((f) => ({ ...f, bands: f.bands.filter((_, j) => j !== i) }));

  const save = async (e) => {
    e.preventDefault();
    setSaving(true); setError(null);
    const orNull = (v) => (v === "" || v === null ? null : v);
    const orZero = (v) => (v === "" || v === null ? "0" : v);
    const body = {
      name: form.name, method: form.method, is_active: form.is_active,
      applies_to_consultants: form.applies_to_consultants,
      reduces_taxable_pay: form.method !== "bands" && form.reduces_taxable_pay,
      employee_rate: orZero(form.employee_rate), employer_rate: orZero(form.employer_rate),
      pay_ceiling: orNull(form.pay_ceiling), minimum: orNull(form.minimum), maximum: orNull(form.maximum),
      fixed_employee: orZero(form.fixed_employee), fixed_employer: orZero(form.fixed_employer),
      relief: orZero(form.relief),
      bands: form.method === "bands"
        ? form.bands.map((b, i) => ({ up_to: i === form.bands.length - 1 ? null : b.up_to, rate: orZero(b.rate) }))
        : [],
    };
    try {
      const saved = initial ? await PayrollService.updateStatutory(initial.id, body) : await PayrollService.addStatutory(body);
      onSaved(saved);
    } catch (err) {
      setError(errText(err, "Couldn't save."));
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-lg">
        <DialogHeader><DialogTitle>{initial ? `Edit ${initial.name}` : "Add a statutory deduction"}</DialogTitle></DialogHeader>
        <form onSubmit={save} className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="space-y-1.5"><Label>Name</Label>
              <Input value={form.name} onChange={set("name")} maxLength={80} placeholder="e.g. NSSF, PAYE, Health insurance" required /></div>
            <div className="space-y-1.5"><Label>Worked out as</Label>
              <select className={selectClass} value={form.method} onChange={set("method")}>
                <option value="percent">A percentage of pay</option>
                <option value="fixed">A fixed amount a month</option>
                <option value="bands">Income tax bands</option>
              </select></div>
          </div>

          {form.method === "percent" && (
            <div className="grid gap-3 sm:grid-cols-2">
              <div className="space-y-1.5"><Label>Employee pays (%)</Label>
                <Input type="number" step="0.0001" min="0" max="100" value={form.employee_rate} onChange={set("employee_rate")} placeholder="0" /></div>
              <div className="space-y-1.5"><Label>Employer adds (%)</Label>
                <Input type="number" step="0.0001" min="0" max="100" value={form.employer_rate} onChange={set("employer_rate")} placeholder="0" /></div>
              <div className="space-y-1.5 sm:col-span-2"><Label>Only on pay up to <span className="font-normal text-muted-foreground">(optional ceiling)</span></Label>
                <Input type="number" step="0.01" min="0" value={form.pay_ceiling} onChange={set("pay_ceiling")} placeholder="No ceiling" /></div>
              <div className="space-y-1.5"><Label>Employee pays at least <span className="font-normal text-muted-foreground">(optional)</span></Label>
                <Input type="number" step="0.01" min="0" value={form.minimum} onChange={set("minimum")} /></div>
              <div className="space-y-1.5"><Label>Employee pays at most <span className="font-normal text-muted-foreground">(optional)</span></Label>
                <Input type="number" step="0.01" min="0" value={form.maximum} onChange={set("maximum")} /></div>
            </div>
          )}

          {form.method === "fixed" && (
            <div className="grid gap-3 sm:grid-cols-2">
              <div className="space-y-1.5"><Label>Employee pays a month</Label>
                <Input type="number" step="0.01" min="0" value={form.fixed_employee} onChange={set("fixed_employee")} placeholder="0" /></div>
              <div className="space-y-1.5"><Label>Employer adds a month</Label>
                <Input type="number" step="0.01" min="0" value={form.fixed_employer} onChange={set("fixed_employer")} placeholder="0" /></div>
            </div>
          )}

          {form.method === "bands" && (
            <div className="space-y-2">
              <Label>Monthly tax bands</Label>
              <p className="text-[11px] text-muted-foreground">Each rate applies to the part of taxable pay inside its band. The last band has no upper limit.</p>
              <div className="space-y-1.5">
                {form.bands.map((b, i) => {
                  const last = i === form.bands.length - 1;
                  return (
                    <div key={i} className="flex items-center gap-2">
                      <span className="w-14 shrink-0 text-xs text-muted-foreground">{i === 0 ? "First" : last ? "Above" : "Next"}</span>
                      {last
                        ? <span className="flex h-10 flex-1 items-center rounded-md border border-dashed border-border px-3 text-xs text-muted-foreground">everything above</span>
                        : <Input type="number" step="0.01" min="0" value={b.up_to ?? ""} onChange={(e) => setBand(i, "up_to", e.target.value)} placeholder="Up to" className="flex-1" />}
                      <div className="relative w-28">
                        <Input type="number" step="0.01" min="0" max="100" value={b.rate} onChange={(e) => setBand(i, "rate", e.target.value)} placeholder="Rate" className="pr-7" />
                        <span className="pointer-events-none absolute right-2.5 top-1/2 -translate-y-1/2 text-xs text-muted-foreground">%</span>
                      </div>
                      <Button type="button" variant="ghost" size="icon" className="h-9 w-9 shrink-0" aria-label="Remove band"
                              disabled={last || form.bands.length <= 2} onClick={() => dropBand(i)}>
                        <X className="h-4 w-4" />
                      </Button>
                    </div>
                  );
                })}
              </div>
              <Button type="button" variant="outline" size="sm" className="h-8" onClick={addBand}><Plus className="mr-1 h-3.5 w-3.5" />Add band</Button>
              <div className="space-y-1.5 pt-1"><Label>Monthly relief <span className="font-normal text-muted-foreground">(taken off the tax, optional)</span></Label>
                <Input type="number" step="0.01" min="0" value={form.relief} onChange={set("relief")} placeholder="0" /></div>
            </div>
          )}

          <div className="space-y-2 rounded-lg border border-border p-3">
            {form.method !== "bands" && (
              <label className="flex items-start gap-2 text-sm">
                <Checkbox className="mt-0.5" checked={form.reduces_taxable_pay} onCheckedChange={(v) => set("reduces_taxable_pay")(!!v)} />
                <span>Comes off pay before income tax<span className="block text-[11px] text-muted-foreground">e.g. a pension contribution the tax authority allows as a deduction</span></span>
              </label>
            )}
            <label className="flex items-center gap-2 text-sm">
              <Checkbox checked={form.applies_to_consultants} onCheckedChange={(v) => set("applies_to_consultants")(!!v)} />
              Consultants pay it too
            </label>
            <label className="flex items-center gap-2 text-sm">
              <Checkbox checked={form.is_active} onCheckedChange={(v) => set("is_active")(!!v)} />
              In use on payrolls
            </label>
          </div>

          <ErrorLine>{error}</ErrorLine>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={onClose}>Cancel</Button>
            <Button type="submit" disabled={saving} className="bg-brand-primary text-white hover:bg-brand-primary/90">
              {saving && <Loader2 className="mr-1.5 h-4 w-4 animate-spin" />}Save
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

export default function StatutoryDeductions({ canChange }) {
  const [data, setData] = useState(null);   // options: statutory, has_defaults, country, country_name
  const [error, setError] = useState(null);
  const [editing, setEditing] = useState(undefined);  // undefined: closed, null: new, row: edit
  const [busy, setBusy] = useState(false);

  const load = () => PayrollService.options().then(setData).catch((err) => setError(errText(err)));
  useEffect(() => { load(); }, []);

  if (!data) return error ? <ErrorLine>{error}</ErrorLine> : <Loading />;
  const rows = data.statutory || [];
  const canLoadDefaults = data.has_defaults && !rows.some((r) => r.preset === data.country);

  const loadDefaults = async () => {
    setBusy(true); setError(null);
    try { await PayrollService.loadStatutoryDefaults(); await load(); }
    catch (err) { setError(errText(err, "Couldn't load the defaults.")); }
    finally { setBusy(false); }
  };
  const remove = async (row) => {
    if (!window.confirm(`Remove ${row.name}? Payslips already worked out keep it.`)) return;
    try { await PayrollService.deleteStatutory(row.id); await load(); }
    catch (err) { setError(errText(err, "Couldn't remove it.")); }
  };
  const toggle = async (row, on) => {
    try { await PayrollService.updateStatutory(row.id, { is_active: on }); await load(); }
    catch (err) { setError(errText(err)); }
  };

  return (
    <Card className="overflow-hidden border-border shadow-sm">
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-brand-primary/10 bg-brand-primary/5 px-5 py-4">
        <div className="flex items-start gap-2.5">
          <Landmark className="mt-0.5 h-5 w-5 shrink-0 text-brand-primary dark:text-brand-secondary" />
          <div>
            <p className="font-semibold text-foreground">Statutory deductions</p>
            <p className="text-xs text-muted-foreground">
              Income tax, social security and other deductions the law requires in {data.country_name}, worked out on every payslip.
            </p>
          </div>
        </div>
        {canChange && (
          <div className="flex flex-wrap gap-2">
            {canLoadDefaults && (
              <Button variant="outline" size="sm" className="h-9" onClick={loadDefaults} disabled={busy}>
                {busy ? <Loader2 className="mr-1.5 h-4 w-4 animate-spin" /> : <Wand2 className="mr-1.5 h-4 w-4" />}
                Load {data.country_name} defaults
              </Button>
            )}
            <Button size="sm" className="h-9 bg-brand-primary text-white hover:bg-brand-primary/90" onClick={() => setEditing(null)}>
              <Plus className="mr-1.5 h-4 w-4" />Add deduction
            </Button>
          </div>
        )}
      </div>

      <CardContent className="p-0">
        {rows.length === 0 ? (
          <div className="flex flex-col items-center gap-2 px-6 py-10 text-center">
            <Landmark className="h-7 w-7 text-brand-primary dark:text-brand-secondary" />
            <p className="text-sm font-medium">No statutory deductions yet</p>
            <p className="max-w-md text-xs text-muted-foreground">
              {data.has_defaults
                ? `Load the ${data.country_name} defaults to start from the usual income tax and social security, then check them against your tax authority.`
                : "Add your income tax bands and social security contributions. Until you do, payslips have no statutory deductions."}
            </p>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <Table>
              <TableHeader><TableRow className={headRow}>
                <TableHead className="text-white">Deduction</TableHead>
                <TableHead className="text-right text-white">Employee</TableHead>
                <TableHead className="text-right text-white">Employer</TableHead>
                <TableHead className="text-white">In use</TableHead>
                {canChange && <TableHead className="w-20" />}
              </TableRow></TableHeader>
              <TableBody>
                {rows.map((d) => (
                  <TableRow key={d.id} className={d.is_active ? "" : "opacity-60"}>
                    <TableCell>
                      <p className="font-semibold text-foreground">{d.name}</p>
                      <p className="text-[11px] text-muted-foreground">
                        {describe(d)}{d.reduces_taxable_pay ? " · before tax" : ""}{d.applies_to_consultants ? " · consultants too" : ""}
                      </p>
                    </TableCell>
                    <TableCell className="text-right tabular-nums">{share(d, "employee")}</TableCell>
                    <TableCell className="text-right tabular-nums">{share(d, "employer")}</TableCell>
                    <TableCell>
                      <Switch className="data-[state=checked]:bg-brand-primary" checked={d.is_active} disabled={!canChange}
                              onCheckedChange={(on) => toggle(d, on)} aria-label={`Use ${d.name}`} />
                    </TableCell>
                    {canChange && (
                      <TableCell className="text-right whitespace-nowrap">
                        <Button variant="ghost" size="icon" className="h-8 w-8" aria-label={`Edit ${d.name}`} onClick={() => setEditing(d)}>
                          <Pencil className="h-3.5 w-3.5" />
                        </Button>
                        <Button variant="ghost" size="icon" className="h-8 w-8 text-red-600 hover:text-red-700" aria-label={`Remove ${d.name}`} onClick={() => remove(d)}>
                          <Trash2 className="h-3.5 w-3.5" />
                        </Button>
                      </TableCell>
                    )}
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        )}
        <div className="space-y-1 border-t border-border px-5 py-3">
          <p className="text-[11px] text-muted-foreground">
            Rates and bands are yours to keep current. Check them against your tax authority before your first payroll and whenever the law changes; payslips already worked out keep the rates they used.
          </p>
          <ErrorLine>{error}</ErrorLine>
        </div>
      </CardContent>

      <DeductionDialog open={editing !== undefined} initial={editing || null} onClose={() => setEditing(undefined)}
                       onSaved={() => { setEditing(undefined); load(); }} />
    </Card>
  );
}
