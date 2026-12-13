// One month's payroll: check the payslips, approve, mark paid, then download
// the statutory returns. Draft → Approved → Paid (see backend payroll/models/run.py).
import React, { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Checkbox } from "@/components/ui/checkbox";
import { DetailTabs, useTabParam } from "@/components/detail/DetailTabs";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import {
  AlertTriangle, ArrowLeft, Banknote, BriefcaseBusiness, CheckCircle2, Download, FileSpreadsheet, FileText, Landmark, Loader2,
  Mail, RefreshCw, RotateCcw, Users, XCircle,
} from "lucide-react";
import PayrollService from "@/services/api/PayrollService";
import { usePermissions } from "@/hooks/permissions/usePermissions";
import {
  ErrorLine, Loading, RunStepper, STATUS_TEXT, errText, fmtDate, headRow, monthLabel, selectClass, useMoney,
} from "@/components/payroll/PayrollParts";

const nextMonthNinth = (period) => {
  const [y, m] = period.split("-").map(Number);
  return new Date(y, m, 9).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" });
};

const RETURNS = [
  { key: "p10", label: "PAYE (P10)", hint: "Paste into KRA's P10 template on iTax", amount: "total_paye" },
  { key: "nssf", label: "NSSF", hint: "Upload on the NSSF employer portal", amount: "total_nssf" },
  { key: "shif", label: "SHIF", hint: "Upload on the SHA employer portal", amount: "total_shif" },
  { key: "housing_levy", label: "Housing levy", hint: "File on the Affordable Housing (AHL) portal", amount: "total_housing_levy" },
];
const OTHER_FILES = [
  { key: "payments", label: "Payment list", hint: "Net pay per person with bank / mobile money details", icon: Landmark },
  { key: "summary", label: "Payroll summary", hint: "Every figure for every person", icon: FileSpreadsheet },
];

// Where the gross pay goes: one bar, each part in proportion, with a legend.
const PARTS = [
  { key: "net", label: "Net pay to staff", color: "bg-brand-primary dark:bg-brand-secondary" },
  { key: "paye", label: "PAYE", color: "bg-amber-400" },
  { key: "nssf", label: "NSSF", color: "bg-sky-500" },
  { key: "shif", label: "SHIF", color: "bg-violet-400" },
  { key: "levy", label: "Housing levy", color: "bg-teal-400" },
  { key: "other", label: "Loans, SACCO & other", color: "bg-slate-400" },
];

// Outside Kenya: the organisation's own deductions, totalled by name across the payslips.
const CUSTOM_COLORS = ["bg-amber-400", "bg-sky-500", "bg-violet-400", "bg-teal-400", "bg-rose-400", "bg-lime-500", "bg-orange-400"];

function customTotals(run) {
  const by = new Map();
  run.payslips.forEach((p) => (p.statutory_lines || []).forEach((ln) => {
    const cur = by.get(ln.name) || { name: ln.name, employee: 0, employer: 0, is_tax: ln.is_tax };
    cur.employee += Number(ln.employee);
    cur.employer += Number(ln.employer);
    by.set(ln.name, cur);
  }));
  return [...by.values()];
}

const lineSum = (p, tax) => (p.statutory_lines || []).filter((ln) => !!ln.is_tax === tax).reduce((s, ln) => s + Number(ln.employee), 0);

function PayBreakdown({ run, money, kenya }) {
  const s = run.payslips.reduce((a, p) => ({
    nssf: a.nssf + Number(p.nssf_employee), levy: a.levy + Number(p.housing_levy),
  }), { nssf: 0, levy: 0 });
  const custom = kenya ? [] : customTotals(run);
  const parts = kenya ? PARTS : [
    PARTS[0],
    ...custom.filter((c) => c.employee > 0).map((c, i) => ({ key: `c:${c.name}`, label: c.name, color: CUSTOM_COLORS[i % CUSTOM_COLORS.length] })),
    PARTS[PARTS.length - 1],
  ];
  const values = {
    net: Number(run.total_net), paye: Number(run.total_paye) + Number(run.total_withholding), nssf: s.nssf,
    shif: Number(run.total_shif), levy: s.levy, other: Number(run.total_other_deductions),
    ...Object.fromEntries(custom.map((c) => [`c:${c.name}`, c.employee])),
  };
  const gross = Number(run.total_gross) || 1;
  const employerAdds = Number(run.total_employer_cost) - Number(run.total_gross);

  return (
    <div className="rounded-2xl border border-border bg-card p-5 shadow-sm sm:p-6 lg:col-span-2">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="text-xs font-medium text-muted-foreground">Net pay to staff</p>
          <p className="text-3xl font-bold tabular-nums tracking-tight text-brand-primary dark:text-brand-secondary">{money(run.total_net)}</p>
        </div>
        <div className="text-right">
          <p className="text-xs text-muted-foreground">Gross pay</p>
          <p className="text-lg font-semibold tabular-nums">{money(run.total_gross)}</p>
        </div>
      </div>

      <div className="mt-5 flex h-3 w-full overflow-hidden rounded-full bg-muted">
        {parts.map((p) => values[p.key] > 0 && (
          <div key={p.key} className={`${p.color} h-full`} style={{ width: `${(values[p.key] / gross) * 100}%` }}
               title={`${p.label}: ${money(values[p.key])}`} />
        ))}
      </div>

      <dl className="mt-4 grid grid-cols-2 gap-x-6 gap-y-2.5 sm:grid-cols-3">
        {parts.map((p) => (
          <div key={p.key} className="min-w-0">
            <dt className="flex items-center gap-1.5 text-[11px] text-muted-foreground">
              <span className={`h-2 w-2 shrink-0 rounded-full ${p.color}`} />{p.label}
            </dt>
            <dd className="pl-3.5 text-sm font-semibold tabular-nums">{money(values[p.key])}</dd>
          </div>
        ))}
      </dl>

      <div className="mt-5 flex flex-wrap justify-between gap-2 border-t border-border pt-3 text-xs text-muted-foreground">
        <span>Employer adds {money(employerAdds)} ({kenya ? "NSSF + housing levy" : "employer contributions"})</span>
        <span>Total cost <strong className="tabular-nums text-foreground">{money(run.total_employer_cost)}</strong></span>
      </div>
    </div>
  );
}

// What has to be sent to the agencies, and by when.
function RemitCard({ run, money, onFiles, kenya }) {
  const rows = kenya ? [
    { who: "KRA", what: "PAYE", amount: Number(run.total_paye) + Number(run.total_withholding) },
    { who: "KRA", what: "Housing levy", amount: Number(run.total_housing_levy) },
    { who: "NSSF", what: "Pension", amount: Number(run.total_nssf) },
    { who: "SHA", what: "SHIF", amount: Number(run.total_shif) },
  ] : customTotals(run).map((c) => ({
    what: c.name, who: c.employer > 0 ? "incl. employer share" : "", amount: c.employee + c.employer,
  }));
  const total = rows.reduce((s, r) => s + r.amount, 0);
  return (
    <div className="flex flex-col rounded-2xl border border-border bg-card p-5 shadow-sm sm:p-6">
      <p className="text-xs font-medium text-muted-foreground">{kenya ? "Remit by" : "To remit"}</p>
      <p className="text-lg font-bold">{kenya ? nextMonthNinth(run.period) : "Statutory deductions"}</p>
      {!kenya && rows.length === 0 && (
        <p className="mt-3 flex-1 text-xs text-muted-foreground">
          None on this payroll. Set them up in <Link to="/payroll?tab=settings" className="text-brand-primary underline">Payroll → Settings</Link>, then recalculate.
        </p>
      )}
      <ul className="mt-3 flex-1 divide-y divide-border">
        {rows.map((r) => (
          <li key={r.what} className="flex items-center justify-between py-2 text-sm">
            <span><span className="font-medium">{r.what}</span> {r.who && <span className="text-[11px] text-muted-foreground">{kenya ? `to ${r.who}` : r.who}</span>}</span>
            <span className="tabular-nums">{money(r.amount)}</span>
          </li>
        ))}
      </ul>
      <div className="mt-2 flex items-center justify-between border-t-2 border-border pt-2.5 text-sm font-semibold">
        <span>Total</span><span className="tabular-nums">{money(total)}</span>
      </div>
      <Button variant="outline" size="sm" className="mt-4 h-9 w-full" onClick={onFiles}>
        <FileSpreadsheet className="mr-1.5 h-4 w-4" />Return files
      </Button>
    </div>
  );
}

function PayDialog({ run, onClose, onPaid }) {
  const [form, setForm] = useState({
    pay_date: new Date().toISOString().slice(0, 10), paid_from: "bank", reference: "", send_emails: true,
  });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const money = useMoney();
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true); setError(null);
    try {
      onPaid(await PayrollService.runAction(run.id, "pay", form));
    } catch (err) {
      setError(errText(err, "Couldn't mark it paid."));
      setBusy(false);
    }
  };

  const loans = run.payslips.filter((p) => Number(p.loan_deductions) > 0).length;
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-w-md">
        <DialogHeader>
          <DialogTitle>Mark {monthLabel(run.period)} paid</DialogTitle>
          <DialogDescription>
            Pay the salaries first ({money(run.total_net)} in total), then record it here. This locks the payroll for good.
          </DialogDescription>
        </DialogHeader>
        <form onSubmit={submit} className="space-y-3">
          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1.5"><Label>Pay date</Label>
              <Input type="date" value={form.pay_date} onChange={set("pay_date")} required /></div>
            <div className="space-y-1.5"><Label>Paid from</Label>
              <select className={selectClass} value={form.paid_from} onChange={set("paid_from")}>
                <option value="bank">Bank</option><option value="mpesa">Mobile money</option><option value="cash">Cash</option>
              </select></div>
          </div>
          <div className="space-y-1.5"><Label>Reference</Label>
            <Input value={form.reference} onChange={set("reference")} maxLength={100} placeholder="e.g. bank batch number" /></div>
          <label className="flex items-center gap-2 text-sm">
            <Checkbox checked={form.send_emails} onCheckedChange={(v) => setForm((f) => ({ ...f, send_emails: !!v }))} />
            Email payslips to everyone now
          </label>
          {loans > 0 && (
            <p className="rounded-md bg-muted px-3 py-2 text-xs text-muted-foreground">
              {loans} staff loan repayment{loans === 1 ? "" : "s"} deducted from salary will be recorded on the loans.
            </p>
          )}
          <ErrorLine>{error}</ErrorLine>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={onClose}>Cancel</Button>
            <Button type="submit" disabled={busy} className="bg-brand-primary text-white hover:bg-brand-primary/90">
              {busy && <Loader2 className="mr-1.5 h-4 w-4 animate-spin" />}Mark paid
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

function PayslipRow({ p, money, onDownload, kenya }) {
  const [open, setOpen] = useState(false);
  const statutory = kenya ? Number(p.nssf_employee) + Number(p.shif) + Number(p.housing_levy) : lineSum(p, false);
  const tax = kenya ? Number(p.paye) + Number(p.withholding_tax) : lineSum(p, true);
  return (
    <>
      <TableRow className="cursor-pointer" onClick={() => setOpen((o) => !o)}>
        <TableCell>
          <p className="font-medium text-brand-primary dark:text-brand-secondary">{p.employee_name}</p>
          <p className="text-[11px] text-muted-foreground">{p.employee_no}{p.job_title ? ` · ${p.job_title}` : ""}</p>
          {p.warnings.length > 0 && (
            <p className="mt-0.5 flex items-center gap-1 text-[11px] text-amber-600">
              <AlertTriangle className="h-3 w-3" />{p.warnings.length} to check
            </p>
          )}
        </TableCell>
        <TableCell className="text-right tabular-nums">{money(p.gross_pay)}</TableCell>
        <TableCell className="text-right tabular-nums">{money(statutory)}</TableCell>
        <TableCell className="text-right tabular-nums">{money(tax)}</TableCell>
        <TableCell className="text-right tabular-nums">{money(p.other_deductions)}</TableCell>
        <TableCell className={`text-right font-semibold tabular-nums ${Number(p.net_pay) < 0 ? "text-red-600" : ""}`}>{money(p.net_pay)}</TableCell>
        <TableCell className="text-right">
          <Button size="sm" variant="ghost" className="h-7 px-2" aria-label="Download payslip"
                  onClick={(e) => { e.stopPropagation(); onDownload(p); }}>
            <Download className="h-3.5 w-3.5" />
          </Button>
        </TableCell>
      </TableRow>
      {open && (
        <TableRow className="bg-muted/40 hover:bg-muted/40">
          <TableCell colSpan={7}>
            <div className="grid gap-4 py-1 text-xs sm:grid-cols-3">
              <div className="space-y-0.5">
                <p className="mb-1 font-semibold">Earnings</p>
                <p className="flex justify-between"><span>Basic{p.days_worked < p.days_in_period ? ` (${p.days_worked}/${p.days_in_period} days)` : ""}</span><span className="tabular-nums">{money(p.basic_pay)}</span></p>
                {p.earnings.map((e, i) => (
                  <p key={i} className="flex justify-between"><span>{e.name}{e.taxable ? "" : " (not taxed)"}</span><span className="tabular-nums">{money(e.amount)}</span></p>
                ))}
              </div>
              <div className="space-y-0.5">
                <p className="mb-1 font-semibold">Deductions</p>
                {[["NSSF", p.nssf_employee], ["SHIF", p.shif], ["Housing levy", p.housing_levy], ["PAYE", p.paye], ["Withholding tax", p.withholding_tax],
                  ...(p.statutory_lines || []).map((ln) => [ln.name, ln.employee])]
                  .filter(([, v]) => Number(v)).map(([k, v]) => (
                    <p key={k} className="flex justify-between"><span>{k}</span><span className="tabular-nums">{money(v)}</span></p>
                  ))}
                {p.deductions.map((d, i) => (
                  <p key={i} className="flex justify-between"><span>{d.name}{d.loan_ref ? ` (${d.loan_ref})` : ""}</span><span className="tabular-nums">{money(d.amount)}</span></p>
                ))}
              </div>
              <div className="space-y-0.5">
                <p className="mb-1 font-semibold">Tax</p>
                <p className="flex justify-between"><span>Taxable pay</span><span className="tabular-nums">{money(p.taxable_pay)}</span></p>
                <p className="flex justify-between"><span>Tax charged</span><span className="tabular-nums">{money(p.tax_charged)}</span></p>
                <p className="flex justify-between"><span>{kenya ? "Personal relief" : "Relief"}</span><span className="tabular-nums">−{money(p.personal_relief)}</span></p>
                {kenya
                  ? <p className="mt-2 text-muted-foreground">Employer adds NSSF {money(p.nssf_employer)} and housing levy {money(p.housing_levy_employer)}.</p>
                  : Number(p.custom_statutory_employer) > 0 && (
                    <p className="mt-2 text-muted-foreground">
                      Employer adds {(p.statutory_lines || []).filter((ln) => Number(ln.employer)).map((ln) => `${ln.name} ${money(ln.employer)}`).join(", ")}.
                    </p>
                  )}
              </div>
              {p.warnings.length > 0 && (
                <ul className="space-y-0.5 text-amber-700 sm:col-span-3">
                  {p.warnings.map((w, i) => <li key={i} className="flex gap-1"><AlertTriangle className="mt-0.5 h-3 w-3 shrink-0" />{w}</li>)}
                </ul>
              )}
              <p className="text-muted-foreground sm:col-span-3">
                Change pay items on the <Link to={`/payroll/employees/${p.employee}?tab=pay`} className="text-brand-primary underline">employee's page</Link>, then recalculate.
                {p.emailed_at && " Emailed."}{p.email_error && ` Email: ${p.email_error}.`}
              </p>
            </div>
          </TableCell>
        </TableRow>
      )}
    </>
  );
}

export default function PayrollRunDetailPage() {
  const { id } = useParams();
  const { hasPermission } = usePermissions();
  const money = useMoney();
  const [run, setRun] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(null);
  const [actionError, setActionError] = useState(null);
  const [notice, setNotice] = useState(null);
  const [paying, setPaying] = useState(false);
  const [tab, setTab] = useTabParam("payslips");

  const load = useCallback(async () => {
    try { setRun(await PayrollService.run(id)); } catch (err) { setError(errText(err, "Couldn't load this payroll.")); }
  }, [id]);
  useEffect(() => { load(); }, [load]);

  const act = async (action, confirmText) => {
    if (confirmText && !window.confirm(confirmText)) return;
    setBusy(action); setActionError(null); setNotice(null);
    try {
      const data = await PayrollService.runAction(id, action);
      setRun(data);
      if (action === "email") setNotice("Payslips are being emailed. Refresh in a minute to see who got theirs.");
    } catch (err) {
      setActionError(errText(err));
    } finally {
      setBusy(null);
    }
  };

  const download = (key, label) => PayrollService.exportRun(id, key, `${label}-${run.period}.csv`).catch((err) => setActionError(errText(err)));
  const downloadSlip = (p) => PayrollService.downloadPayslip(p.id, `payslip-${run.period}-${p.employee_no}.pdf`).catch((err) => setActionError(errText(err)));

  if (error) return <div className="p-6"><ErrorLine>{error}</ErrorLine></div>;
  if (!run) return <Loading />;

  const { status } = run;
  const kenya = run.kenya_rules !== false;
  const empty = run.payslips.length === 0;
  const can = { change: hasPermission("payroll.change"), approve: hasPermission("payroll.approve"), pay: hasPermission("payroll.pay") };
  const Btn = ({ action, icon: Icon, children, confirm, primary, onClick, disabled }) => (
    <Button size="sm" variant={primary ? "default" : "outline"} disabled={!!busy || disabled}
            className={primary ? "h-9 bg-brand-primary text-white hover:bg-brand-primary/90" : "h-9"}
            onClick={onClick || (() => act(action, confirm))}>
      {busy === action ? <Loader2 className="mr-1.5 h-4 w-4 animate-spin" /> : <Icon className="mr-1.5 h-4 w-4" />}{children}
    </Button>
  );

  return (
    <div className="min-h-screen bg-background p-4 sm:p-6">
      <div className="mx-auto max-w-6xl space-y-5">
        <Link to="/payroll" className="inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-brand-primary">
          <ArrowLeft className="h-3.5 w-3.5" />All payrolls
        </Link>
        {/* Month header: what it is, what's next, and where it is in Prepare → Approve → Pay */}
        <div className="overflow-hidden rounded-2xl border border-border bg-card shadow-sm">
          <div className="flex flex-wrap items-start justify-between gap-4 px-5 pb-4 pt-5 sm:px-6">
            <div className="flex items-start gap-3">
              <BriefcaseBusiness className="mt-1 h-6 w-6 text-brand-primary dark:text-brand-secondary" />
              <div>
                <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-muted-foreground">Payroll</p>
                <h1 className="text-2xl font-bold tracking-tight text-foreground">{monthLabel(run.period)}</h1>
                <p className="mt-0.5 text-xs text-muted-foreground">
                  {run.employee_count} {run.employee_count === 1 ? "person" : "people"} · {STATUS_TEXT[status]}
                  {run.status === "cancelled" && run.cancelled_at && ` on ${fmtDate(run.cancelled_at)}`}
                </p>
              </div>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              {["draft", "approved"].includes(status) && can.change && (
                <Button size="sm" variant="ghost" className="h-9 text-muted-foreground hover:text-red-600" disabled={!!busy}
                        onClick={() => act("cancel", "Cancel this payroll? You can start the month again afterwards.")}>
                  {busy === "cancel" ? <Loader2 className="mr-1.5 h-4 w-4 animate-spin" /> : <XCircle className="mr-1.5 h-4 w-4" />}Cancel payroll
                </Button>
              )}
              {status === "draft" && can.change && <Btn action="calculate" icon={RefreshCw}>Recalculate</Btn>}
              {status === "approved" && can.approve && <Btn action="reopen" icon={RotateCcw}>Reopen</Btn>}
              {status === "paid" && can.pay && <Btn action="email" icon={Mail}>Email payslips</Btn>}
              {status === "draft" && can.approve && (
                <Btn action="approve" icon={CheckCircle2} primary disabled={empty || run.problems.length > 0}
                     confirm={`Approve the ${monthLabel(run.period)} payroll? The figures are frozen until someone reopens it.`}>
                  Approve payroll
                </Btn>
              )}
              {status === "approved" && can.pay && <Btn action="pay" icon={Banknote} primary onClick={() => setPaying(true)}>Mark paid</Btn>}
            </div>
          </div>
          <div className={`border-t border-border bg-muted/30 px-5 py-4 sm:px-6 ${status === "cancelled" ? "opacity-50" : ""}`}>
            <RunStepper run={run} />
          </div>
        </div>

        {run.stale && (
          <div className="flex flex-wrap items-center gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-xs text-amber-800">
            <AlertTriangle className="h-3.5 w-3.5" />Employees or pay items changed since this was calculated.
            {can.change && <button type="button" className="font-semibold underline" onClick={() => act("calculate")}>Recalculate now</button>}
          </div>
        )}
        {run.problems.length > 0 && (
          <div className="rounded-lg border border-red-200 bg-red-50 px-3.5 py-2.5 text-xs text-red-700">
            <p className="mb-1 font-semibold">Fix before approving</p>
            {run.problems.map((p, i) => <p key={i}>{p}</p>)}
          </div>
        )}
        {run.loan_problems?.length > 0 && (
          <div className="rounded-lg border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-xs text-amber-800">
            {run.loan_problems.map((p, i) => <p key={i}>{p}</p>)}
          </div>
        )}
        {notice && <p className="text-xs text-brand-primary">{notice}</p>}
        <ErrorLine>{actionError}</ErrorLine>

        {empty ? (
          <div className="flex flex-col items-center gap-2 rounded-2xl border border-dashed border-border bg-card px-6 py-12 text-center">
            <Users className="h-8 w-8 text-brand-primary dark:text-brand-secondary" />
            <p className="text-base font-semibold">No one on this payroll yet</p>
            <p className="max-w-md text-sm text-muted-foreground">
              Everyone employed in {monthLabel(run.period)} is picked up automatically. Add your employees and their
              allowances, then press Recalculate.
            </p>
            {can.change && (
              <div className="mt-2 flex gap-2">
                <Button asChild className="h-9 bg-brand-primary text-white hover:bg-brand-primary/90">
                  <Link to="/payroll/employees/add">Add employee</Link>
                </Button>
                {status === "draft" && <Btn action="calculate" icon={RefreshCw}>Recalculate</Btn>}
              </div>
            )}
          </div>
        ) : (
          <div className="grid gap-4 lg:grid-cols-3">
            <PayBreakdown run={run} money={money} kenya={kenya} />
            <RemitCard run={run} money={money} kenya={kenya} onFiles={() => setTab("returns")} />
          </div>
        )}

        {!empty && <>
        <DetailTabs value={tab} onChange={setTab} tabs={[
          { key: "payslips", label: "Payslips", icon: FileText },
          { key: "returns", label: "Returns & files", icon: FileSpreadsheet },
        ]} />

        {tab === "payslips" ? (
          <Card className="overflow-hidden rounded-2xl border-border shadow-sm">
            <CardContent className="p-0">
              {run.payslips.length === 0 ? (
                <div className="py-12 text-center text-sm text-muted-foreground">
                  Nobody was employed this month. <Link to="/payroll/employees" className="text-brand-primary underline">Add employees</Link>, then recalculate.
                </div>
              ) : (
                <div className="overflow-x-auto">
                  <Table>
                    <TableHeader><TableRow className={headRow}>
                      <TableHead className="text-white">Employee</TableHead>
                      <TableHead className="text-right text-white">Gross</TableHead>
                      <TableHead className="text-right text-white">{kenya ? "NSSF · SHIF · Levy" : "Contributions"}</TableHead>
                      <TableHead className="text-right text-white">{kenya ? "PAYE" : "Income tax"}</TableHead>
                      <TableHead className="text-right text-white">Other</TableHead>
                      <TableHead className="text-right text-white">Net pay</TableHead>
                      <TableHead />
                    </TableRow></TableHeader>
                    <TableBody>
                      {run.payslips.map((p) => <PayslipRow key={p.id} p={p} money={money} kenya={kenya} onDownload={downloadSlip} />)}
                    </TableBody>
                  </Table>
                </div>
              )}
            </CardContent>
          </Card>
        ) : (
          <div className="space-y-4">
            <Card className="rounded-2xl border-border shadow-sm">
              <CardContent className="space-y-3 pt-5">
                <div>
                  <p className="text-sm font-semibold">Statutory returns</p>
                  <p className="text-xs text-muted-foreground">
                    {kenya ? <>All due by <strong>{nextMonthNinth(run.period)}</strong>.</> : "Each person's share of every deduction, to file with each authority by its deadline."}
                    {status !== "paid" && " Download them once the payroll is final."}</p>
                </div>
                {!kenya && (
                  <div className="divide-y divide-border rounded-lg border border-border">
                    <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-3">
                      <div>
                        <p className="text-sm font-medium">All statutory deductions <span className="ml-1 tabular-nums text-muted-foreground">{money(Number(run.total_custom_statutory) + Number(run.total_custom_employer))}</span></p>
                        <p className="text-[11px] text-muted-foreground">
                          {customTotals(run).map((c) => c.name).join(", ") || "None on this payroll"} · employee and employer shares
                        </p>
                      </div>
                      <Button size="sm" variant="outline" className="h-8" onClick={() => download("statutory", "statutory")}>
                        <Download className="mr-1.5 h-3.5 w-3.5" />CSV
                      </Button>
                    </div>
                  </div>
                )}
                {kenya && <div className="divide-y divide-border rounded-lg border border-border">
                  {RETURNS.map((r) => (
                    <div key={r.key} className="flex flex-wrap items-center justify-between gap-2 px-4 py-3">
                      <div>
                        <p className="text-sm font-medium">{r.label} <span className="ml-1 tabular-nums text-muted-foreground">{money(run[r.amount])}</span></p>
                        <p className="text-[11px] text-muted-foreground">{r.hint}</p>
                      </div>
                      <Button size="sm" variant="outline" className="h-8" onClick={() => download(r.key, r.key)}>
                        <Download className="mr-1.5 h-3.5 w-3.5" />CSV
                      </Button>
                    </div>
                  ))}
                </div>}
              </CardContent>
            </Card>
            <Card className="rounded-2xl border-border shadow-sm">
              <CardContent className="pt-5">
                <div className="divide-y divide-border rounded-lg border border-border">
                  {OTHER_FILES.map((r) => (
                    <div key={r.key} className="flex flex-wrap items-center justify-between gap-2 px-4 py-3">
                      <div className="flex items-center gap-2">
                        <r.icon className="h-4 w-4 text-brand-primary dark:text-brand-secondary" />
                        <div>
                          <p className="text-sm font-medium">{r.label}</p>
                          <p className="text-[11px] text-muted-foreground">{r.hint}</p>
                        </div>
                      </div>
                      <Button size="sm" variant="outline" className="h-8" onClick={() => download(r.key, r.key)}>
                        <Download className="mr-1.5 h-3.5 w-3.5" />CSV
                      </Button>
                    </div>
                  ))}
                </div>
                {kenya && <p className="mt-3 text-[11px] text-muted-foreground">P9 forms are on each employee's page, under Payslips.</p>}
              </CardContent>
            </Card>
          </div>
        )}
        </>}
      </div>

      {paying && (
        <PayDialog run={run} onClose={() => setPaying(false)}
                   onPaid={(data) => { setPaying(false); setRun(data); setNotice(data.payslips_emailed_at ? null : "Marked paid."); }} />
      )}
    </div>
  );
}
