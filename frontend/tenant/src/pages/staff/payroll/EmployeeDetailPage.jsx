// One employee: details, their regular allowances & deductions, and payslips / P9s.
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
import { ArrowLeft, CalendarDays, Download, FileText, FolderOpen, Gavel, IdCard, Loader2, Pencil, Plus, Star, Trash2, User, Coins } from "lucide-react";
import { DisciplinaryTab, DocumentsTab, LeaveTab, ReviewsTab } from "@/components/hrm/EmployeeHRTabs";
import PayrollService from "@/services/api/PayrollService";
import { usePermissions } from "@/hooks/permissions/usePermissions";
import {
  ErrorLine, Loading, PageHeader, Pill, errText, headRow, monthLabel, selectClass, thisMonth, useKenyaPayroll, useMoney,
} from "@/components/payroll/PayrollParts";
import { AmountInput } from "@/components/ui/amount-input";

function Row({ label, children }) {
  return (
    <div className="flex justify-between gap-4 border-b border-border py-2 text-sm last:border-0">
      <span className="text-muted-foreground">{label}</span><span className="text-right font-medium">{children || "—"}</span>
    </div>
  );
}

function ItemDialog({ employee, item, options, onClose, onSaved }) {
  const [form, setForm] = useState(item ? {
    ...item, one_off: false,
  } : {
    kind: "earning", category: "allowance", name: "", amount: "", taxable: true, loan: null,
    start_period: thisMonth(), end_period: "", one_off: false, note: "",
  });
  const [loans, setLoans] = useState([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e?.target ? e.target.value : e }));

  useEffect(() => {
    if (form.category === "loan") PayrollService.employeeLoans(employee.id).then(setLoans).catch(() => setLoans([]));
  }, [form.category, employee.id]);

  const cats = form.kind === "earning" ? options.earning_categories : options.deduction_categories;
  const pickKind = (e) => {
    const kind = e.target.value;
    setForm((f) => ({ ...f, kind, category: kind === "earning" ? "allowance" : "sacco" }));
  };
  const pickLoan = (e) => {
    const l = loans.find((x) => String(x.id) === e.target.value);
    setForm((f) => ({ ...f, loan: l ? l.id : null, name: f.name || (l ? `Loan ${l.ref}` : "") }));
  };

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true); setError(null);
    const body = { ...form, end_period: form.one_off ? null : (form.end_period || null) };
    try {
      if (item) await PayrollService.updateItem(item.id, body); else await PayrollService.addItem(employee.id, body);
      onSaved();
    } catch (err) {
      setError(errText(err, "Couldn't save."));
      setBusy(false);
    }
  };

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-w-lg">
        <DialogHeader>
          <DialogTitle>{item ? "Edit" : "Add"} {form.kind === "earning" ? "earning" : "deduction"}</DialogTitle>
          <DialogDescription>Applies to every payroll from the first month until the last (or until removed).</DialogDescription>
        </DialogHeader>
        <form onSubmit={submit} className="space-y-3">
          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1.5"><Label>Kind</Label>
              <select className={selectClass} value={form.kind} onChange={pickKind} disabled={!!item}>
                <option value="earning">Earning (added to pay)</option><option value="deduction">Deduction</option>
              </select></div>
            <div className="space-y-1.5"><Label>Type</Label>
              <select className={selectClass} value={form.category} onChange={set("category")}>
                {cats.map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}
              </select></div>
          </div>
          {form.category === "loan" && (
            <div className="space-y-1.5"><Label>Loan</Label>
              {employee.member ? (
                <select className={selectClass} value={form.loan || ""} onChange={pickLoan} required>
                  <option value="">Pick a loan</option>
                  {loans.map((l) => <option key={l.id} value={l.id}>{l.ref} · {l.product} · owes {Number(l.outstanding).toLocaleString()}</option>)}
                </select>
              ) : (
                <p className="text-xs text-amber-700">Link this employee's client record first (Edit → Staff loans).</p>
              )}
            </div>
          )}
          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1.5"><Label>Name on payslip</Label>
              <Input value={form.name} onChange={set("name")} required maxLength={120}
                     placeholder={form.kind === "earning" ? "e.g. House allowance" : "e.g. SACCO contribution"} /></div>
            <div className="space-y-1.5"><Label>Amount per month</Label>
              <AmountInput min="0.01" step="0.01" value={form.amount} onChange={set("amount")} required /></div>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1.5"><Label>{form.one_off ? "Month" : "First month"}</Label>
              <Input type="month" value={form.start_period} onChange={set("start_period")} required /></div>
            {!form.one_off && (
              <div className="space-y-1.5"><Label>Last month (optional)</Label>
                <Input type="month" value={form.end_period || ""} onChange={set("end_period")} /></div>
            )}
          </div>
          <div className="flex flex-wrap gap-x-6 gap-y-2">
            {!item && (
              <label className="flex items-center gap-2 text-sm">
                <Checkbox checked={form.one_off} onCheckedChange={(v) => setForm((f) => ({ ...f, one_off: !!v }))} />One month only
              </label>
            )}
            {form.kind === "earning" && form.category !== "reimbursement" && (
              <label className="flex items-center gap-2 text-sm">
                <Checkbox checked={form.taxable} onCheckedChange={(v) => setForm((f) => ({ ...f, taxable: !!v }))} />Taxable
              </label>
            )}
            {item && (
              <label className="flex items-center gap-2 text-sm">
                <Checkbox checked={form.is_active} onCheckedChange={(v) => setForm((f) => ({ ...f, is_active: !!v }))} />Active
              </label>
            )}
          </div>
          <ErrorLine>{error}</ErrorLine>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={onClose}>Cancel</Button>
            <Button type="submit" disabled={busy} className="bg-brand-primary text-white hover:bg-brand-primary/90">
              {busy && <Loader2 className="mr-1.5 h-4 w-4 animate-spin" />}Save
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

function PayTab({ employee, canChange, money }) {
  const [items, setItems] = useState(null);
  const [options, setOptions] = useState(null);
  const [editing, setEditing] = useState(null);
  const [error, setError] = useState(null);

  const load = useCallback(() => PayrollService.items(employee.id).then(setItems).catch((err) => setError(errText(err))), [employee.id]);
  useEffect(() => { load(); PayrollService.options().then(setOptions).catch(() => {}); }, [load]);

  const remove = async (item) => {
    if (!window.confirm(`Remove "${item.name}"? Payslips already paid keep it.`)) return;
    try { await PayrollService.deleteItem(item.id); load(); } catch (err) { setError(errText(err)); }
  };

  if (!items) return <Loading />;
  const now = thisMonth();
  const current = (i) => i.is_active && i.start_period <= now && (!i.end_period || i.end_period >= now);
  const sum = (kind) => items.filter((i) => i.kind === kind && current(i)).reduce((s, i) => s + Number(i.amount), 0);

  const period = (i) => {
    if (i.end_period && i.end_period === i.start_period) return monthLabel(i.start_period, true);
    return `${monthLabel(i.start_period, true)} → ${i.end_period ? monthLabel(i.end_period, true) : "ongoing"}`;
  };

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm text-muted-foreground">
          This month: basic {money(employee.basic_salary)} + earnings {money(sum("earning"))} − deductions {money(sum("deduction"))}, before tax
        </p>
        {canChange && options && (
          <Button size="sm" className="h-8 bg-brand-primary text-white hover:bg-brand-primary/90" onClick={() => setEditing("new")}>
            <Plus className="mr-1.5 h-3.5 w-3.5" />Add earning or deduction
          </Button>
        )}
      </div>
      <ErrorLine>{error}</ErrorLine>
      <Card className="overflow-hidden border-border shadow-sm">
        <CardContent className="p-0">
          {items.length === 0 ? (
            <p className="py-10 text-center text-sm text-muted-foreground">Basic salary only. Add allowances (house, transport…) and deductions (SACCO, staff loan…) here.</p>
          ) : (
            <div className="overflow-x-auto">
              <Table>
                <TableHeader><TableRow className={headRow}>
                  <TableHead className="text-white">Item</TableHead>
                  <TableHead className="text-white">Type</TableHead>
                  <TableHead className="text-white">Months</TableHead>
                  <TableHead className="text-right text-white">Amount</TableHead>
                  {canChange && <TableHead />}
                </TableRow></TableHeader>
                <TableBody>
                  {items.map((i) => (
                    <TableRow key={i.id} className={current(i) ? "" : "opacity-60"}>
                      <TableCell>
                        <p className="font-medium">{i.name}</p>
                        {i.loan_ref && <p className="text-[11px] text-muted-foreground">Loan {i.loan_ref} · balance {money(i.loan_balance)}</p>}
                      </TableCell>
                      <TableCell className="text-sm">
                        <span className={i.kind === "earning" ? "text-brand-primary dark:text-brand-secondary" : "text-amber-700"}>{i.kind_display}</span>
                        <p className="text-[11px] text-muted-foreground">{i.category_display}{i.kind === "earning" && !i.taxable ? " · not taxed" : ""}</p>
                      </TableCell>
                      <TableCell className="whitespace-nowrap text-sm">{period(i)}{!i.is_active && " (off)"}</TableCell>
                      <TableCell className="text-right tabular-nums">{i.kind === "deduction" ? "−" : ""}{money(i.amount)}</TableCell>
                      {canChange && (
                        <TableCell className="text-right">
                          <div className="flex justify-end gap-1">
                            <Button size="sm" variant="ghost" className="h-7 px-2" aria-label="Edit" onClick={() => setEditing(i)}><Pencil className="h-3.5 w-3.5" /></Button>
                            <Button size="sm" variant="ghost" className="h-7 px-2 text-red-600" aria-label="Remove" onClick={() => remove(i)}><Trash2 className="h-3.5 w-3.5" /></Button>
                          </div>
                        </TableCell>
                      )}
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          )}
        </CardContent>
      </Card>
      <p className="text-[11px] text-muted-foreground">Changes show on a draft payroll after you press Recalculate on it.</p>
      {editing && options && (
        <ItemDialog employee={employee} item={editing === "new" ? null : editing} options={options}
                    onClose={() => setEditing(null)} onSaved={() => { setEditing(null); load(); }} />
      )}
    </div>
  );
}

function PayslipsTab({ employee, money, kenya }) {
  const [slips, setSlips] = useState(null);
  const [error, setError] = useState(null);
  const [year, setYear] = useState(new Date().getFullYear());

  useEffect(() => {
    PayrollService.employeePayslips(employee.id).then(setSlips).catch((err) => setError(errText(err)));
  }, [employee.id]);

  if (!slips) return error ? <ErrorLine>{error}</ErrorLine> : <Loading />;
  const years = [...new Set([new Date().getFullYear(), ...slips.map((s) => Number(s.period.slice(0, 4)))])].sort((a, b) => b - a);
  const dl = (p) => PayrollService.downloadPayslip(p.id, `payslip-${p.period}-${employee.employee_no}.pdf`).catch((err) => setError(errText(err)));

  return (
    <div className="space-y-3">
      {kenya && <Card className="border-border shadow-sm">
        <CardContent className="flex flex-wrap items-center justify-between gap-3 pt-5">
          <div>
            <p className="text-sm font-semibold">P9 tax deduction card</p>
            <p className="text-xs text-muted-foreground">From paid payrolls in the year. Employees file their annual return with it.</p>
          </div>
          <div className="flex items-center gap-2">
            <select className={`${selectClass} h-9 w-28`} value={year} onChange={(e) => setYear(e.target.value)}>
              {years.map((y) => <option key={y} value={y}>{y}</option>)}
            </select>
            <Button size="sm" variant="outline" className="h-9" onClick={() => PayrollService.downloadP9(employee.id, year, employee.employee_no).catch((err) => setError(errText(err)))}>
              <Download className="mr-1.5 h-3.5 w-3.5" />P9 {year}
            </Button>
          </div>
        </CardContent>
      </Card>}
      <ErrorLine>{error}</ErrorLine>
      <Card className="overflow-hidden border-border shadow-sm">
        <CardContent className="p-0">
          {slips.length === 0 ? <p className="py-10 text-center text-sm text-muted-foreground">No payslips yet.</p> : (
            <div className="overflow-x-auto">
              <Table>
                <TableHeader><TableRow className={headRow}>
                  <TableHead className="text-white">Month</TableHead>
                  <TableHead className="text-white">Payroll</TableHead>
                  <TableHead className="text-right text-white">Gross</TableHead>
                  <TableHead className="text-right text-white">{kenya ? "PAYE" : "Statutory"}</TableHead>
                  <TableHead className="text-right text-white">Net pay</TableHead>
                  <TableHead />
                </TableRow></TableHeader>
                <TableBody>
                  {slips.map((p) => (
                    <TableRow key={p.id}>
                      <TableCell className="font-medium">{monthLabel(p.period)}</TableCell>
                      <TableCell><Pill status={p.run_status} label={p.run_status} /></TableCell>
                      <TableCell className="text-right tabular-nums">{money(p.gross_pay)}</TableCell>
                      <TableCell className="text-right tabular-nums">{money(kenya ? p.paye : p.custom_statutory)}</TableCell>
                      <TableCell className="text-right font-semibold tabular-nums">{money(p.net_pay)}</TableCell>
                      <TableCell className="text-right">
                        <Button size="sm" variant="ghost" className="h-7 px-2" aria-label="Download payslip" onClick={() => dl(p)}>
                          <Download className="h-3.5 w-3.5" />
                        </Button>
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

export default function EmployeeDetailPage() {
  const { id } = useParams();
  const money = useMoney();
  const { hasPermission } = usePermissions();
  const canChange = hasPermission("payroll.change");
  // Angaba HR (hrm app): leave, documents, reviews and disciplinary on the same person.
  const hr = hasPermission("hrm.view");
  const hrChange = hasPermission("hrm.change");
  const hrApprove = hasPermission("hrm.approve_leave");
  const [e, setE] = useState(null);
  const [error, setError] = useState(null);
  const [tab, setTab] = useTabParam("details");
  const { kenya } = useKenyaPayroll();

  const load = useCallback(() => PayrollService.employee(id).then(setE).catch((err) => setError(errText(err, "Couldn't load."))), [id]);
  useEffect(() => { load(); }, [load]);

  const exit = async () => {
    const d = window.prompt("Date they left (YYYY-MM-DD). They're paid up to that day.", new Date().toISOString().slice(0, 10));
    if (!d) return;
    try { setE(await PayrollService.exitEmployee(id, d)); } catch (err) { setError(errText(err)); }
  };
  const back = async () => {
    try { setE(await PayrollService.returnEmployee(id)); } catch (err) { setError(errText(err)); }
  };

  if (!e) return error ? <div className="p-6"><ErrorLine>{error}</ErrorLine></div> : <Loading />;

  return (
    <div className="min-h-screen bg-background p-4 sm:p-6">
      <div className="mx-auto max-w-4xl space-y-5">
        <Link to="/payroll/employees" className="inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-brand-primary">
          <ArrowLeft className="h-3.5 w-3.5" />Employees
        </Link>
        <PageHeader icon={User} title={e.full_name}
                    subtitle={[e.employee_no, e.job_title, e.employment_type_display, `basic ${money(e.basic_salary)}`].filter(Boolean).join(" · ")}>
          <Pill status={e.status} label={e.status_display} />
          {canChange && (
            <>
              <Button asChild size="sm" variant="outline" className="h-9"><Link to={`/payroll/employees/${id}/edit`}><Pencil className="mr-1.5 h-3.5 w-3.5" />Edit</Link></Button>
              {e.status === "active"
                ? <Button size="sm" variant="outline" className="h-9" onClick={exit}>Mark as left</Button>
                : <Button size="sm" variant="outline" className="h-9" onClick={back}>Back on payroll</Button>}
            </>
          )}
        </PageHeader>
        <ErrorLine>{error}</ErrorLine>

        <DetailTabs value={tab} onChange={setTab} tabs={[
          { key: "details", label: "Details", icon: IdCard },
          { key: "pay", label: "Earnings & deductions", icon: Coins },
          { key: "payslips", label: kenya ? "Payslips & P9" : "Payslips", icon: FileText },
          hr && { key: "leave", label: "Leave", icon: CalendarDays },
          hr && { key: "documents", label: "Documents", icon: FolderOpen },
          hr && { key: "reviews", label: "Reviews", icon: Star },
          hr && { key: "disciplinary", label: "Disciplinary", icon: Gavel },
        ]} />

        {tab === "details" && (
          <div className="space-y-4">
            <Card className="border-border shadow-sm"><CardContent className="pt-4">
              <Row label="Phone">{e.phone}</Row>
              <Row label="Email">{e.email}</Row>
              <Row label="ID number">{e.national_id}</Row>
              {kenya ? <>
                <Row label="KRA PIN">{e.kra_pin || <span className="text-amber-600">Missing</span>}</Row>
                <Row label="NSSF / SHIF">{[e.nssf_no, e.shif_no].filter(Boolean).join(" / ")}</Row>
              </> : <>
                <Row label="Tax ID">{e.kra_pin}</Row>
                <Row label="Social security no.">{e.nssf_no}</Row>
              </>}
              <Row label="Department · branch">{[e.department, e.branch_name].filter(Boolean).join(" · ")}</Row>
              <Row label="Joined">{e.date_joined}{e.date_left ? ` · left ${e.date_left}` : ""}</Row>
              <Row label="Logs in as">{e.staff_name}</Row>
              <Row label="Client record (staff loans)">{e.member_name}</Row>
            </CardContent></Card>
            <Card className="border-border shadow-sm"><CardContent className="pt-4">
              <Row label="Paid by">{e.payment_method_display}</Row>
              {e.payment_method === "bank" && <Row label="Bank">{[e.bank_name, e.bank_branch, e.bank_account_no].filter(Boolean).join(" · ")}</Row>}
              {e.payment_method === "mpesa" && <Row label="Mobile money">{e.mpesa_phone || e.phone}</Row>}
              <Row label="Statutory deductions">
                {kenya
                  ? [e.apply_paye && "PAYE", e.apply_nssf && "NSSF", e.apply_shif && "SHIF", e.apply_housing_levy && "Housing levy", e.apply_withholding && "Withholding tax 5%"].filter(Boolean).join(", ") || "None"
                  : e.statutory_off.length ? "All of the organisation's, except these below" : "All of the organisation's that apply to them"}
              </Row>
              {e.statutory_off.length > 0 && <Row label={`No ${e.statutory_off.join(", ")} because`}>{e.exemption_note}</Row>}
              {e.secondary_employment && <Row label="Second job">No personal relief, PAYE at 35%</Row>}
              {e.disability_exempt && <Row label="Disability exemption">Certificate {e.disability_cert_no}</Row>}
            </CardContent></Card>
          </div>
        )}
        {tab === "pay" && <PayTab employee={e} canChange={canChange} money={money} />}
        {tab === "payslips" && <PayslipsTab employee={e} money={money} kenya={kenya} />}
        {hr && tab === "leave" && <LeaveTab employee={e} canChange={hrChange} canApprove={hrApprove} />}
        {hr && tab === "documents" && <DocumentsTab employee={e} canChange={hrChange} />}
        {hr && tab === "reviews" && <ReviewsTab employee={e} canChange={hrChange} />}
        {hr && tab === "disciplinary" && <DisciplinaryTab employee={e} canChange={hrChange} />}
      </div>
    </div>
  );
}
