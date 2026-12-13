// Payroll — one row per month. Start a month's payroll here, then open it to
// check, approve and pay. The Settings tab holds the employer's statutory numbers.
import React, { useCallback, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Checkbox } from "@/components/ui/checkbox";
import { DetailTabs, useTabParam } from "@/components/detail/DetailTabs";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { BriefcaseBusiness, CalendarDays, Loader2, Plus, Settings2, Users } from "lucide-react";
import PayrollService from "@/services/api/PayrollService";
import { usePermissions } from "@/hooks/permissions/usePermissions";
import {
  ErrorLine, Loading, PageHeader, RunProgress, errText, headRow, monthLabel, selectClass, thisMonth, useKenyaPayroll, useMoney,
} from "@/components/payroll/PayrollParts";
import StatutoryDeductions from "@/components/payroll/StatutoryDeductions";

function StartPayroll({ existing, onStarted }) {
  const [month, setMonth] = useState(thisMonth());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const taken = existing.some((r) => r.period === month);

  const start = async () => {
    setBusy(true); setError(null);
    try {
      onStarted(await PayrollService.startRun(month));
    } catch (err) {
      setError(errText(err, "Couldn't start the payroll."));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex flex-wrap items-end gap-2">
      <div className="space-y-1">
        <Label className="text-xs">Month</Label>
        <Input type="month" value={month} onChange={(e) => setMonth(e.target.value)} className="h-9 w-40" />
      </div>
      <Button onClick={start} disabled={busy || taken || !month} className="h-9 bg-brand-primary text-white hover:bg-brand-primary/90">
        {busy ? <Loader2 className="mr-1.5 h-4 w-4 animate-spin" /> : <Plus className="mr-1.5 h-4 w-4" />}
        Start {month ? monthLabel(month, true) : ""} payroll
      </Button>
      {taken && <p className="w-full text-[11px] text-muted-foreground">There's already a payroll for that month.</p>}
      <div className="w-full"><ErrorLine>{error}</ErrorLine></div>
    </div>
  );
}

function RunsTab({ canChange }) {
  const navigate = useNavigate();
  const money = useMoney();
  const { kenya } = useKenyaPayroll();
  const [runs, setRuns] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    PayrollService.runs().then(setRuns).catch((err) => setError(errText(err, "Couldn't load payrolls.")));
  }, []);

  if (error) return <Card className="border-red-200"><CardContent className="pt-6"><ErrorLine>{error}</ErrorLine></CardContent></Card>;
  if (!runs) return <Loading />;

  return (
    <div className="space-y-4">
      {canChange && (
        <Card className="border-border shadow-sm">
          <CardContent className="pt-5">
            <StartPayroll existing={runs} onStarted={(run) => navigate(`/payroll/runs/${run.id}`)} />
            <p className="mt-2 text-[11px] text-muted-foreground">
              Everyone employed that month is included, with their allowances and deductions. You can check and change it before approving.
            </p>
          </CardContent>
        </Card>
      )}

      <Card className="overflow-hidden border-border shadow-sm">
        <CardContent className="p-0">
          {runs.length === 0 ? (
            <div className="flex flex-col items-center gap-2 py-12 text-center">
              <CalendarDays className="h-7 w-7 text-brand-primary dark:text-brand-secondary" />
              <p className="text-sm font-medium">No payrolls yet</p>
              <p className="max-w-sm text-xs text-muted-foreground">
                Add your <Link to="/payroll/employees" className="text-brand-primary underline">employees</Link> first, then start this month's payroll.
              </p>
            </div>
          ) : (
            <div className="overflow-x-auto">
              <Table>
                <TableHeader><TableRow className={headRow}>
                  <TableHead className="text-white">Month</TableHead>
                  <TableHead className="text-white">Status</TableHead>
                  <TableHead className="text-right text-white">People</TableHead>
                  <TableHead className="text-right text-white">Gross pay</TableHead>
                  <TableHead className="text-right text-white">{kenya ? "PAYE" : "Statutory"}</TableHead>
                  <TableHead className="text-right text-white">Net pay</TableHead>
                  <TableHead className="text-white">Paid</TableHead>
                </TableRow></TableHeader>
                <TableBody>
                  {runs.map((r) => (
                    <TableRow key={r.id} className="cursor-pointer" onClick={() => navigate(`/payroll/runs/${r.id}`)}>
                      <TableCell>
                        <p className="font-semibold text-foreground">{monthLabel(r.period)}</p>
                        {r.created_by_name && <p className="text-[11px] text-muted-foreground">Started by {r.created_by_name}</p>}
                      </TableCell>
                      <TableCell><RunProgress status={r.status} /></TableCell>
                      <TableCell className="text-right tabular-nums">{r.employee_count}</TableCell>
                      <TableCell className="text-right tabular-nums">{money(r.total_gross)}</TableCell>
                      <TableCell className="text-right tabular-nums">{money(kenya ? r.total_paye : r.total_custom_statutory)}</TableCell>
                      <TableCell className="text-right font-semibold tabular-nums">{money(r.total_net)}</TableCell>
                      <TableCell className="whitespace-nowrap text-xs text-muted-foreground">
                        {r.pay_date ? new Date(`${r.pay_date}T00:00:00`).toLocaleDateString("en-GB", { day: "numeric", month: "short" }) : "—"}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}

function SettingsTab({ canChange }) {
  const { kenya } = useKenyaPayroll();
  const [form, setForm] = useState(null);
  const [rates, setRates] = useState(null);
  const [saving, setSaving] = useState(false);
  const [msg, setMsg] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    PayrollService.settings().then(setForm).catch((err) => setError(errText(err)));
    if (kenya) PayrollService.options().then((o) => setRates(o.rates)).catch(() => {});
  }, [kenya]);

  if (!form) return error ? <ErrorLine>{error}</ErrorLine> : <Loading />;
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e?.target ? e.target.value : e }));

  const save = async (e) => {
    e.preventDefault();
    setSaving(true); setError(null); setMsg(null);
    try {
      setForm(await PayrollService.saveSettings(form));
      setMsg("Saved.");
    } catch (err) {
      setError(errText(err, "Couldn't save."));
    } finally {
      setSaving(false);
    }
  };

  const pct = (v) => `${(Number(v) * 100).toFixed(2).replace(/\.?0+$/, "")}%`;

  return (
    <div className="space-y-4">
      <Card className="border-border shadow-sm">
        <CardContent className="pt-5">
          <form onSubmit={save} className="space-y-4">
            <div className="grid gap-3 sm:grid-cols-3">
              <div className="space-y-1.5"><Label>{kenya ? "Employer KRA PIN" : "Employer tax ID"}</Label>
                <Input value={form.employer_kra_pin} onChange={set("employer_kra_pin")} disabled={!canChange} maxLength={20} /></div>
              <div className="space-y-1.5"><Label>{kenya ? "NSSF employer number" : "Social security employer number"}</Label>
                <Input value={form.nssf_employer_no} onChange={set("nssf_employer_no")} disabled={!canChange} maxLength={30} /></div>
              {kenya && (
                <div className="space-y-1.5"><Label>SHIF employer number</Label>
                  <Input value={form.shif_employer_no} onChange={set("shif_employer_no")} disabled={!canChange} maxLength={30} /></div>
              )}
            </div>
            <div className="grid gap-3 sm:grid-cols-3">
              <div className="space-y-1.5"><Label>Salaries are usually paid from</Label>
                <select className={selectClass} value={form.default_pay_from} onChange={set("default_pay_from")} disabled={!canChange}>
                  <option value="bank">Bank</option><option value="mpesa">Mobile money</option><option value="cash">Cash</option>
                </select></div>
              <div className="space-y-1.5 sm:col-span-2"><Label>Note printed on every payslip</Label>
                <Input value={form.payslip_note} onChange={set("payslip_note")} disabled={!canChange} maxLength={255}
                       placeholder="e.g. Queries to hr@yourcompany.com" /></div>
            </div>
            <label className="flex items-center gap-2 text-sm">
              <Checkbox checked={form.email_payslips} disabled={!canChange}
                        onCheckedChange={(v) => setForm((f) => ({ ...f, email_payslips: !!v }))} />
              Email each payslip to the employee when a payroll is marked paid
            </label>
            {canChange && (
              <div className="flex items-center gap-3">
                <Button type="submit" disabled={saving} className="bg-brand-primary text-white hover:bg-brand-primary/90">
                  {saving && <Loader2 className="mr-1.5 h-4 w-4 animate-spin" />}Save
                </Button>
                {msg && <span className="text-xs text-brand-primary">{msg}</span>}
                <ErrorLine>{error}</ErrorLine>
              </div>
            )}
          </form>
        </CardContent>
      </Card>

      {!kenya && <StatutoryDeductions canChange={canChange} />}

      {kenya && rates && (
        <Card className="border-border shadow-sm">
          <CardContent className="space-y-2 pt-5 text-sm">
            <p className="font-semibold">Statutory rates in use</p>
            <p className="text-xs text-muted-foreground">Set by law and kept up to date in the system (in force from {rates.effective}).</p>
            <ul className="grid gap-1 text-xs sm:grid-cols-2">
              <li><strong>PAYE:</strong> {rates.paye_bands.map((b) => pct(b.rate)).join(" / ")}, personal relief KSh {Number(rates.personal_relief).toLocaleString()}</li>
              <li><strong>NSSF:</strong> {pct(rates.nssf_rate)} up to KSh {Number(rates.nssf_upper_limit).toLocaleString()} (max KSh {Number(rates.nssf_max).toLocaleString()}), employer matches</li>
              <li><strong>SHIF:</strong> {pct(rates.shif_rate)} of gross, at least KSh {Number(rates.shif_minimum).toLocaleString()}</li>
              <li><strong>Housing levy:</strong> {pct(rates.housing_levy_rate)} employee + {pct(rates.housing_levy_rate)} employer</li>
              <li><strong>Consultants:</strong> {pct(rates.withholding_rate)} withholding tax instead of PAYE</li>
            </ul>
          </CardContent>
        </Card>
      )}
    </div>
  );
}

export default function PayrollRunsPage() {
  const { hasPermission } = usePermissions();
  const { kenya } = useKenyaPayroll();
  const canChange = hasPermission("payroll.change");
  const [tab, setTab] = useTabParam("runs");

  return (
    <div className="min-h-screen bg-background p-4 sm:p-6">
      <div className="mx-auto max-w-5xl space-y-5">
        <PageHeader icon={BriefcaseBusiness} title="Payroll" subtitle={kenya ? "Salaries, payslips, P9s and statutory returns" : "Salaries, payslips and statutory deductions"}>
          <Button asChild variant="outline" className="h-9">
            <Link to="/payroll/employees"><Users className="mr-1.5 h-4 w-4" />Employees</Link>
          </Button>
        </PageHeader>
        <DetailTabs value={tab} onChange={setTab} tabs={[
          { key: "runs", label: "Payrolls", icon: CalendarDays },
          { key: "settings", label: "Settings", icon: Settings2 },
        ]} />
        {tab === "settings" ? <SettingsTab canChange={canChange} /> : <RunsTab canChange={canChange} />}
      </div>
    </div>
  );
}
