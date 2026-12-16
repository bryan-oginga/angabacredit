// Add or edit an employee. Statutory deductions start from the employment type's
// defaults; switching one off needs a reason (the backend enforces it too).
// Outside Kenya they are the organisation's own (Payroll → Settings), ticked by default.
import React, { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Checkbox } from "@/components/ui/checkbox";
import { ArrowLeft, Loader2, UserPlus, UserCog, X } from "lucide-react";
import PayrollService from "@/services/api/PayrollService";
import DepartmentSelect from "@/components/hrm/DepartmentSelect";
import MemberService from "@/services/api/MemberService";
import { ErrorLine, Loading, PageHeader, errText, selectClass } from "@/components/payroll/PayrollParts";
import { AmountInput } from "@/components/ui/amount-input";

const EMPTY = {
  staff: null, member: null, first_name: "", middle_name: "", last_name: "", phone: "", email: "",
  national_id: "", kra_pin: "", nssf_no: "", shif_no: "", job_title: "", department: "", branch: null,
  employment_type: "permanent", date_joined: new Date().toISOString().slice(0, 10), basic_salary: "",
  payment_method: "bank", bank_name: "", bank_branch: "", bank_account_no: "", mpesa_phone: "",
  apply_paye: true, apply_nssf: true, apply_shif: true, apply_housing_levy: true, apply_withholding: false,
  secondary_employment: false, disability_exempt: false, disability_cert_no: "", exemption_note: "",
  statutory_exempt: [],
};
const STATUTORY = [
  ["apply_paye", "PAYE"], ["apply_nssf", "NSSF"], ["apply_shif", "SHIF"],
  ["apply_housing_levy", "Housing levy"], ["apply_withholding", "Withholding tax (5%)"],
];

function Field({ label, children, hint, className = "" }) {
  return (
    <div className={`space-y-1.5 ${className}`}>
      <Label>{label}</Label>
      {children}
      {hint && <p className="text-[11px] text-muted-foreground">{hint}</p>}
    </div>
  );
}

function Section({ title, children }) {
  return (
    <Card className="border-border shadow-sm">
      <CardContent className="space-y-3 pt-5">
        <p className="text-sm font-semibold">{title}</p>
        {children}
      </CardContent>
    </Card>
  );
}

function ClientPicker({ value, label, onChange }) {
  const [q, setQ] = useState("");
  const [results, setResults] = useState([]);
  useEffect(() => {
    if (q.trim().length < 2) { setResults([]); return undefined; }
    const t = setTimeout(() => {
      MemberService.searchMembers(q.trim()).then((r) => setResults(r.slice(0, 6))).catch(() => setResults([]));
    }, 250);
    return () => clearTimeout(t);
  }, [q]);

  if (value) {
    return (
      <div className="flex h-10 items-center justify-between rounded-md border border-input px-3 text-sm">
        <span>{label || `Client #${value}`}</span>
        <button type="button" aria-label="Remove" onClick={() => onChange(null, "")}><X className="h-4 w-4 text-muted-foreground" /></button>
      </div>
    );
  }
  return (
    <div className="relative">
      <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search clients by name or phone" />
      {results.length > 0 && (
        <div className="absolute z-10 mt-1 w-full rounded-md border border-border bg-popover shadow-md">
          {results.map((m) => (
            <button key={m.id} type="button" className="block w-full px-3 py-2 text-left text-sm hover:bg-muted"
                    onClick={() => { onChange(m.id, m.full_name); setQ(""); setResults([]); }}>
              <span className="font-medium">{m.full_name}</span>
              <span className="text-muted-foreground"> · {m.phone_number} · {m.membership_number}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

export default function EmployeeFormPage() {
  const { id } = useParams();
  const editing = Boolean(id);
  const navigate = useNavigate();
  const [options, setOptions] = useState(null);
  const [form, setForm] = useState(editing ? null : EMPTY);
  const [memberLabel, setMemberLabel] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => {
    PayrollService.options().then(setOptions).catch((err) => setError(errText(err)));
    if (editing) {
      PayrollService.employee(id).then((e) => { setForm(e); setMemberLabel(e.member_name); })
        .catch((err) => setError(errText(err, "Couldn't load the employee.")));
    }
  }, [id, editing]);

  const typeDefaults = useMemo(
    () => options?.employment_types.find((t) => t.value === form?.employment_type)?.defaults || {},
    [options, form?.employment_type],
  );
  if (!form || !options) return error ? <div className="p-6"><ErrorLine>{error}</ErrorLine></div> : <Loading />;

  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e?.target ? e.target.value : e }));
  const setBool = (k) => (v) => setForm((f) => ({ ...f, [k]: !!v }));
  const kenya = options.kenya_rules !== false;
  const consultant = form.employment_type === "consultant";
  const exempt = form.statutory_exempt || [];
  // Outside Kenya: the deductions this person would pay, ticked unless they're exempt.
  const custom = (options.statutory || []).filter((d) => d.is_active && (!consultant || d.applies_to_consultants));
  const switchedOff = kenya
    ? STATUTORY.filter(([k]) => typeDefaults[k] && !form[k]).map(([, l]) => l)
    : custom.filter((d) => exempt.includes(d.id)).map((d) => d.name);
  const toggleCustom = (id, on) => setForm((f) => {
    const cur = f.statutory_exempt || [];
    return { ...f, statutory_exempt: on ? cur.filter((x) => x !== id) : [...cur, id] };
  });

  const pickType = (e) => {
    const value = e.target.value;
    const d = options.employment_types.find((t) => t.value === value)?.defaults || {};
    setForm((f) => ({ ...f, employment_type: value, ...d }));
  };

  const pickStaff = (e) => {
    const s = options.staff.find((x) => String(x.id) === e.target.value);
    if (!s) { setForm((f) => ({ ...f, staff: null })); return; }
    const [first, ...rest] = s.name.split(" ");
    setForm((f) => ({
      ...f, staff: s.id, first_name: f.first_name || first, last_name: f.last_name || rest.join(" "),
      phone: f.phone || s.phone, email: f.email || s.email,
    }));
  };

  const submit = async (e) => {
    e.preventDefault();
    setSaving(true); setError(null);
    const body = { ...form };
    ["date_left"].forEach((k) => { if (!body[k]) body[k] = null; });
    try {
      const saved = editing ? await PayrollService.updateEmployee(id, body) : await PayrollService.addEmployee(body);
      navigate(`/payroll/employees/${saved.id}${editing ? "" : "?tab=pay"}`);
    } catch (err) {
      setError(errText(err, "Couldn't save."));
      setSaving(false);
    }
  };

  return (
    <div className="min-h-screen bg-background p-4 sm:p-6">
      <form onSubmit={submit} className="mx-auto max-w-3xl space-y-4">
        <Link to={editing ? `/payroll/employees/${id}` : "/payroll/employees"}
              className="inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-brand-primary">
          <ArrowLeft className="h-3.5 w-3.5" />Back
        </Link>
        <PageHeader icon={editing ? UserCog : UserPlus} title={editing ? `Edit ${form.full_name}` : "Add employee"}
                    subtitle={editing ? form.employee_no : "Allowances and deductions are added on the next page"} />

        <Section title="Who">
          {!editing && (
            <Field label="Staff member (optional)" hint="Pick them if they log in to the portal, so they can see their own payslips. Leave blank for people who don't.">
              <select className={selectClass} value={form.staff || ""} onChange={pickStaff}>
                <option value="">Not a system user</option>
                {options.staff.map((s) => <option key={s.id} value={s.id}>{s.name} · {s.role}</option>)}
              </select>
            </Field>
          )}
          <div className="grid gap-3 sm:grid-cols-3">
            <Field label="First name"><Input value={form.first_name} onChange={set("first_name")} required maxLength={150} /></Field>
            <Field label="Middle name"><Input value={form.middle_name} onChange={set("middle_name")} maxLength={150} /></Field>
            <Field label="Last name"><Input value={form.last_name} onChange={set("last_name")} required maxLength={150} /></Field>
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Phone"><Input value={form.phone} onChange={set("phone")} maxLength={20} /></Field>
            <Field label="Email" hint="Payslips are emailed here."><Input type="email" value={form.email} onChange={set("email")} /></Field>
          </div>
          <div className={`grid gap-3 ${kenya ? "sm:grid-cols-4" : "sm:grid-cols-3"}`}>
            <Field label="ID number"><Input value={form.national_id} onChange={set("national_id")} maxLength={20} /></Field>
            <Field label={kenya ? "KRA PIN" : "Tax ID"}><Input value={form.kra_pin} onChange={(e) => set("kra_pin")(e.target.value.toUpperCase())} maxLength={20} /></Field>
            <Field label={kenya ? "NSSF no." : "Social security no."}><Input value={form.nssf_no} onChange={set("nssf_no")} maxLength={30} /></Field>
            {kenya && <Field label="SHIF no."><Input value={form.shif_no} onChange={set("shif_no")} maxLength={30} /></Field>}
          </div>
        </Section>

        <Section title="Job & pay">
          <div className="grid gap-3 sm:grid-cols-3">
            <Field label="Job title"><Input value={form.job_title} onChange={set("job_title")} maxLength={120} /></Field>
            <Field label="Department"><DepartmentSelect value={form.department} onChange={set("department")} /></Field>
            <Field label="Branch">
              <select className={selectClass} value={form.branch || ""} onChange={(e) => set("branch")(e.target.value || null)}>
                <option value="">—</option>
                {options.branches.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
              </select>
            </Field>
          </div>
          <div className="grid gap-3 sm:grid-cols-3">
            <Field label="Employment type">
              <select className={selectClass} value={form.employment_type} onChange={pickType}>
                {options.employment_types.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}
              </select>
            </Field>
            <Field label="Date joined"><Input type="date" value={form.date_joined} onChange={set("date_joined")} required /></Field>
            <Field label={form.employment_type === "consultant" ? "Monthly fee" : "Basic salary (monthly)"}>
              <AmountInput min="0" step="0.01" value={form.basic_salary} onChange={set("basic_salary")} required />
            </Field>
          </div>
        </Section>

        <Section title="How they're paid">
          <div className="grid gap-3 sm:grid-cols-4">
            <Field label="Method">
              <select className={selectClass} value={form.payment_method} onChange={set("payment_method")}>
                <option value="bank">Bank transfer</option><option value="mpesa">Mobile money</option><option value="cash">Cash</option>
              </select>
            </Field>
            {form.payment_method === "bank" && <>
              <Field label="Bank"><Input value={form.bank_name} onChange={set("bank_name")} maxLength={120} /></Field>
              <Field label="Branch"><Input value={form.bank_branch} onChange={set("bank_branch")} maxLength={120} /></Field>
              <Field label="Account number"><Input value={form.bank_account_no} onChange={set("bank_account_no")} maxLength={40} /></Field>
            </>}
            {form.payment_method === "mpesa" && (
              <Field label="Mobile money number" className="sm:col-span-3"><Input value={form.mpesa_phone} onChange={set("mpesa_phone")} maxLength={20} placeholder={form.phone} /></Field>
            )}
          </div>
        </Section>

        <Section title="Statutory deductions">
          {kenya ? (
            <>
              <p className="text-xs text-muted-foreground">
                Set from the employment type. Only switch one off when the law allows it for this person, and say why.
              </p>
              <div className="flex flex-wrap gap-x-6 gap-y-2">
                {STATUTORY.map(([k, label]) => (
                  <label key={k} className="flex items-center gap-2 text-sm">
                    <Checkbox checked={!!form[k]} onCheckedChange={setBool(k)} />{label}
                  </label>
                ))}
              </div>
            </>
          ) : custom.length === 0 ? (
            <p className="text-xs text-muted-foreground">
              {consultant && (options.statutory || []).length > 0
                ? "Consultants pay none of your statutory deductions. "
                : "Your organisation hasn't set up any statutory deductions yet. "}
              They're set up in <Link to="/payroll?tab=settings" className="text-brand-primary underline">Payroll → Settings</Link>.
            </p>
          ) : (
            <>
              <p className="text-xs text-muted-foreground">
                Everyone pays these. Only untick one when the law exempts this person, and say why.
              </p>
              <div className="flex flex-wrap gap-x-6 gap-y-2">
                {custom.map((d) => (
                  <label key={d.id} className="flex items-center gap-2 text-sm">
                    <Checkbox checked={!exempt.includes(d.id)} onCheckedChange={(v) => toggleCustom(d.id, !!v)} />{d.name}
                  </label>
                ))}
              </div>
            </>
          )}
          {switchedOff.length > 0 && (
            <Field label={`Why is ${switchedOff.join(", ")} off?`}>
              <Input value={form.exemption_note} onChange={set("exemption_note")} required maxLength={255} />
            </Field>
          )}
          {kenya && <div className="flex flex-wrap gap-x-6 gap-y-2 pt-1">
            <label className="flex items-center gap-2 text-sm">
              <Checkbox checked={form.secondary_employment} onCheckedChange={setBool("secondary_employment")} />
              Second job (no personal relief, taxed at 35%)
            </label>
            <label className="flex items-center gap-2 text-sm">
              <Checkbox checked={form.disability_exempt} onCheckedChange={setBool("disability_exempt")} />
              KRA disability exemption
            </label>
          </div>}
          {kenya && form.disability_exempt && (
            <Field label="Exemption certificate no."><Input value={form.disability_cert_no} onChange={set("disability_cert_no")} required maxLength={50} /></Field>
          )}
        </Section>

        <Section title="Staff loans">
          <Field label="Their client record (optional)" hint="Link it if they borrow from you, so loan repayments can be deducted from salary.">
            <ClientPicker value={form.member} label={memberLabel}
                          onChange={(mid, name) => { setForm((f) => ({ ...f, member: mid })); setMemberLabel(name); }} />
          </Field>
        </Section>

        <ErrorLine>{error}</ErrorLine>
        <div className="flex justify-end gap-2">
          <Button type="button" variant="outline" onClick={() => navigate(-1)}>Cancel</Button>
          <Button type="submit" disabled={saving} className="bg-brand-primary text-white hover:bg-brand-primary/90">
            {saving && <Loader2 className="mr-1.5 h-4 w-4 animate-spin" />}{editing ? "Save changes" : "Add employee"}
          </Button>
        </div>
      </form>
    </div>
  );
}
