import { useEffect, useState } from "react";
import LoanService from "@/services/api/LoanService";
import { useLocalization } from "@/contexts/localization/LocalizationContext";
import { usePermissions } from "@/hooks/permissions/usePermissions";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { AlertCircle, Briefcase, ChevronLeft, ChevronRight, Download, Inbox, Loader2, Plus, Split } from "lucide-react";
import { AmountInput } from "@/components/ui/amount-input";

/* Employer check-off: who deducts what each month, what they sent, and splitting it across borrowers. */

const thisMonth = () => new Date().toISOString().slice(0, 7);
const today = () => new Date().toISOString().slice(0, 10);
const errText = (err, fallback) => {
  const d = err?.response?.data;
  return d?.detail || (d && typeof d === "object" ? Object.values(d).flat().join(" ") : null) || fallback;
};

// Controls sitting on a Box's dark-green header bar.
const onHeader = "h-8 rounded-lg border border-white/25 bg-white/10 px-3 text-xs font-medium text-white shadow-none " +
  "hover:bg-white/20 hover:text-white focus-visible:ring-white/40";

const monthLabel = (ym) => new Date(`${ym}-01T00:00:00`).toLocaleDateString(undefined, { month: "long", year: "numeric" });
const shiftMonth = (ym, by) => {
  const [y, m] = ym.split("-").map(Number);
  const d = new Date(y, m - 1 + by, 1);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
};
const CHANNELS = { mpesa: "Mobile money", bank: "Bank", cash: "Cash / cheque" };

// The native month input can't be themed (dark text, dark calendar icon) — step through months instead.
function MonthStepper({ value, onChange }) {
  const arrow = "flex h-full w-7 items-center justify-center text-white/80 hover:bg-white/15 hover:text-white transition-colors";
  return (
    <div className="flex h-8 items-stretch overflow-hidden rounded-lg border border-white/25 bg-white/10">
      <button type="button" className={arrow} onClick={() => onChange(shiftMonth(value, -1))} aria-label="Previous month">
        <ChevronLeft className="h-3.5 w-3.5" />
      </button>
      <span className="flex min-w-[7.5rem] items-center justify-center border-x border-white/15 px-2 text-xs font-medium text-white tabular-nums">
        {monthLabel(value)}
      </span>
      <button type="button" className={arrow} onClick={() => onChange(shiftMonth(value, 1))} aria-label="Next month">
        <ChevronRight className="h-3.5 w-3.5" />
      </button>
    </div>
  );
}

function Box({ title, icon: Icon, action, children }) {
  return (
    <div className="rounded-2xl border border-border bg-card shadow-sm overflow-hidden">
      <div className="flex min-h-[3.25rem] flex-wrap items-center justify-between gap-2 px-4 py-2.5 bg-brand-primary">
        <p className="text-[11px] font-bold capitalize text-white flex items-center gap-2">
          <Icon className="h-3.5 w-3.5 text-white/80" /> {title}
        </p>
        {action}
      </div>
      {children}
    </div>
  );
}

function RemittanceSplit({ remittanceId, fmt, onDone, canRepay }) {
  const [r, setR] = useState(null);
  const [amounts, setAmounts] = useState({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const load = () => LoanService.getRemittance(remittanceId).then((data) => {
    setR(data);
    setAmounts(Object.fromEntries(data.proposal.lines.map((l) => [l.loan_id, Number(l.suggested) ? l.suggested : ""])));
  });
  useEffect(() => { load(); }, [remittanceId]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!r) return <p className="px-4 py-3 text-xs text-muted-foreground">Loading…</p>;

  const total = Object.values(amounts).reduce((s, v) => s + (Number(v) || 0), 0);
  const allocate = async () => {
    setBusy(true); setError(null);
    try {
      await LoanService.allocateRemittance(r.id, Object.entries(amounts).filter(([, v]) => Number(v) > 0)
        .map(([loan, amount]) => ({ loan, amount })));
      await load(); onDone?.();
    } catch (err) { setError(errText(err, "Could not split the remittance.")); }
    finally { setBusy(false); }
  };

  return (
    <div className="px-4 py-3 space-y-3 bg-brand-primary/5">
      <p className="text-xs">
        {fmt(r.amount)} received {r.received_on} by {CHANNELS[r.channel] || r.channel}{r.reference && ` (${r.reference})`} ·{" "}
        <b>{fmt(r.unallocated)}</b> left to split
      </p>
      {Number(r.unallocated) > 0 && canRepay && (
        <>
          <table className="w-full text-xs">
            <thead className="bg-brand-primary text-white"><tr>
              <th className="text-left px-2 py-1.5">Borrower</th><th className="text-left px-2">Loan</th>
              <th className="text-right px-2">Still due</th><th className="text-right px-2">Amount</th></tr></thead>
            <tbody>
              {r.proposal.lines.map((l) => (
                <tr key={l.loan_id} className="border-t">
                  <td className="py-1">{l.name} <span className="text-muted-foreground">{l.payroll_number}</span></td>
                  <td>{l.loan_ref}</td>
                  <td className="text-right tabular-nums">{fmt(Number(l.expected) - Number(l.allocated))}</td>
                  <td className="text-right">
                    <AmountInput className="h-7 w-28 ml-auto text-right text-xs" value={amounts[l.loan_id] ?? ""}
                      onChange={(e) => setAmounts((a) => ({ ...a, [l.loan_id]: e.target.value }))} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="flex items-center justify-between">
            <p className={`text-xs ${total > Number(r.unallocated) ? "text-destructive" : "text-muted-foreground"}`}>
              Splitting {fmt(total)} of {fmt(r.unallocated)}
            </p>
            <Button size="sm" onClick={allocate} disabled={busy || total <= 0 || total > Number(r.unallocated)}>
              {busy && <Loader2 className="mr-1 h-3.5 w-3.5 animate-spin" />}Post repayments
            </Button>
          </div>
        </>
      )}
      {r.allocations.length > 0 && (
        <p className="text-[11px] text-muted-foreground">
          Posted: {r.allocations.map((a) => `${a.name} ${fmt(a.amount)}`).join(" · ")}
        </p>
      )}
      {error && <p className="text-xs text-destructive">{error}</p>}
    </div>
  );
}

export default function CheckoffPage() {
  const localization = useLocalization();
  const { hasPermission } = usePermissions();
  const currency = localization?.currencySymbol || "UGX";
  const fmt = (n) => `${currency} ${Number(n || 0).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  const canChange = hasPermission("loans.change");
  const canRepay = hasPermission("loans.repay");

  const [employers, setEmployers] = useState([]);
  const [selected, setSelected] = useState(null);
  const [month, setMonth] = useState(thisMonth());
  const [data, setData] = useState(null);
  const [incoming, setIncoming] = useState([]);
  const [openSplit, setOpenSplit] = useState(null);
  const [newEmployer, setNewEmployer] = useState(null);
  const [newRemittance, setNewRemittance] = useState(null);
  const [error, setError] = useState(null);

  const loadEmployers = () => LoanService.listEmployers().then((list) => {
    setEmployers(list);
    if (!selected && list.length) setSelected(list[0].id);
  });
  const loadMonth = () => selected && LoanService.getEmployerMonth(selected, month).then(setData).catch(() => setData(null));
  const loadIncoming = () => LoanService.listIncomingRemittances().then(setIncoming).catch(() => setIncoming([]));
  useEffect(() => { loadEmployers(); loadIncoming(); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { loadMonth(); }, [selected, month]); // eslint-disable-line react-hooks/exhaustive-deps

  const refresh = () => { loadMonth(); loadIncoming(); loadEmployers(); };

  const saveEmployer = async () => {
    setError(null);
    try {
      const e = await LoanService.addEmployer(newEmployer);
      setNewEmployer(null); setSelected(e.id); loadEmployers();
    } catch (err) { setError(errText(err, "Could not add the employer.")); }
  };
  const receive = async (item) => {
    setError(null);
    try {
      const r = await LoanService.receiveIncoming(item.id, month);
      setSelected(item.employer.id); setOpenSplit(r.id); refresh();
    } catch (err) { setError(errText(err, "Could not receive the payment.")); }
  };
  const saveRemittance = async () => {
    setError(null);
    try {
      const r = await LoanService.recordRemittance({ ...newRemittance, employer: selected, month });
      setNewRemittance(null); setOpenSplit(r.id); refresh();
    } catch (err) { setError(errText(err, "Could not record the remittance.")); }
  };

  const emp = employers.find((e) => e.id === selected);

  return (
    <div className="min-h-screen bg-background p-6">
      <div className="max-w-6xl mx-auto space-y-5">
        <div>
          <h1 className="text-2xl font-bold text-brand-primary flex items-center gap-2">Employer check-off</h1>
          <p className="text-sm text-muted-foreground">Payslip loans repaid by the borrower's employer: send each employer their deduction list, then split what they remit across their staff's loans.</p>
        </div>

        {error && (
          <div className="flex items-center gap-2 rounded-md border border-destructive/20 bg-destructive/10 px-3 py-2 text-sm text-destructive">
            <AlertCircle className="h-4 w-4 shrink-0" />{error}
          </div>
        )}

        {incoming.length > 0 && (
          <Box title="Employer payments waiting — mobile money & bank" icon={Inbox}>
            <div className="divide-y">
              {incoming.map((i) => (
                <div key={i.id} className="flex items-center gap-3 px-4 py-2.5 text-sm">
                  <div className="flex-1">
                    <b>{i.employer.name}</b> paid {fmt(i.amount)}{" "}
                    <span className="text-muted-foreground">by {CHANNELS[i.source] || i.source} ({i.receipt}, reference {i.account})</span>
                  </div>
                  {canRepay && <Button size="sm" variant="outline" onClick={() => receive(i)}>Receive for {monthLabel(month)}</Button>}
                </div>
              ))}
            </div>
          </Box>
        )}

        <div className="grid gap-5 lg:grid-cols-4">
          <Box title="Employers" icon={Briefcase}
            action={canChange && !newEmployer && <Button size="sm" variant="ghost" className={`${onHeader} gap-1.5`} onClick={() => setNewEmployer({ name: "", code: "", pay_day: "" })}><Plus className="h-3.5 w-3.5" /> Add</Button>}>
            {newEmployer && (
              <div className="p-3 space-y-2 border-b">
                <Input placeholder="Employer name" value={newEmployer.name} onChange={(e) => setNewEmployer({ ...newEmployer, name: e.target.value })} />
                <Input placeholder="Payment reference code, e.g. EMP-UMEME" value={newEmployer.code} onChange={(e) => setNewEmployer({ ...newEmployer, code: e.target.value })} />
                <Input placeholder="Pay day (1–31)" type="number" value={newEmployer.pay_day} onChange={(e) => setNewEmployer({ ...newEmployer, pay_day: e.target.value || null })} />
                <div className="flex justify-end gap-2">
                  <Button size="sm" variant="ghost" onClick={() => setNewEmployer(null)}>Cancel</Button>
                  <Button size="sm" onClick={saveEmployer} disabled={!newEmployer.name.trim() || !newEmployer.code.trim()}>Save</Button>
                </div>
              </div>
            )}
            {employers.length === 0 && !newEmployer
              ? <p className="px-4 py-6 text-xs text-muted-foreground text-center">No employers yet.</p>
              : (
                <ul>
                  {employers.map((e) => (
                    <li key={e.id}>
                      <button type="button" onClick={() => setSelected(e.id)}
                        className={`w-full text-left px-4 py-2.5 border-b text-sm ${e.id === selected ? "bg-brand-primary/10 font-semibold" : "hover:bg-muted"}`}>
                        {e.name}
                        <span className="block text-[11px] text-muted-foreground">{e.code} · {e.employees} staff</span>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
          </Box>

          <div className="lg:col-span-3 space-y-5">
            {emp && (
              <Box title={`${emp.name} — deductions`} icon={Download}
                action={
                  <div className="flex items-center gap-2">
                    <MonthStepper value={month} onChange={setMonth} />
                    <Button size="sm" variant="ghost" className={`${onHeader} gap-1.5`} onClick={() => LoanService.downloadDeductionSchedule(emp.id, month, emp.code)}>
                      <Download className="h-3.5 w-3.5" /> Excel for payroll
                    </Button>
                  </div>
                }>
                {data && (
                  <>
                    <div className="grid grid-cols-2 sm:grid-cols-5 gap-3 px-4 py-3 border-b text-xs">
                      {[["To deduct", data.total_expected], ["Received", data.received], ["Split", data.allocated],
                        ["Not split yet", data.unallocated], ["Short", data.short_total]].map(([l, v]) => (
                        <div key={l}><p className="text-muted-foreground">{l}</p>
                          <p className={`font-bold ${l === "Short" && Number(v) > 0 ? "text-destructive" : ""}`}>{fmt(v)}</p></div>
                      ))}
                    </div>
                    {data.lines.length === 0 ? (
                      <p className="px-4 py-6 text-xs text-muted-foreground text-center">
                        No check-off loans for {emp.name}. Link clients to this employer on their client page, and use a product with check-off on.
                      </p>
                    ) : (
                      <table className="w-full text-xs">
                        <thead className="bg-brand-primary text-white"><tr>
                          {["Payroll no.", "Borrower", "Loan", "Arrears", "This month", "To deduct", "Split", "Short"].map((h) =>
                            <th key={h} className={`px-3 py-2.5 text-[11px] font-semibold capitalize tracking-wide ${["Payroll no.", "Borrower", "Loan"].includes(h) ? "text-left" : "text-right"}`}>{h}</th>)}
                        </tr></thead>
                        <tbody>
                          {data.lines.map((l) => (
                            <tr key={l.loan_id} className="border-t">
                              <td className="px-3 py-1.5">{l.payroll_number || "—"}</td><td className="px-3">{l.name}</td><td className="px-3">{l.loan_ref}</td>
                              <td className="px-3 text-right tabular-nums">{fmt(l.arrears)}</td>
                              <td className="px-3 text-right tabular-nums">{fmt(l.this_month)}</td>
                              <td className="px-3 text-right tabular-nums font-semibold">{fmt(l.expected)}</td>
                              <td className="px-3 text-right tabular-nums">{fmt(l.allocated)}</td>
                              <td className={`px-3 text-right tabular-nums ${Number(l.short) > 0 ? "text-destructive" : ""}`}>{fmt(l.short)}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    )}
                  </>
                )}
              </Box>
            )}

            {emp && (
              <Box title={`Remittances for ${monthLabel(month)}`} icon={Split}
                action={canRepay && !newRemittance && (
                  <Button size="sm" variant="ghost" className={`${onHeader} gap-1.5`}
                    onClick={() => setNewRemittance({ amount: "", received_on: today(), channel: "bank", reference: "" })}>
                    <Plus className="h-3.5 w-3.5" /> Bank / cash remittance
                  </Button>
                )}>
                {newRemittance && (
                  <div className="p-3 grid gap-2 sm:grid-cols-5 items-end border-b">
                    <AmountInput placeholder="Amount" value={newRemittance.amount} onChange={(e) => setNewRemittance({ ...newRemittance, amount: e.target.value })} />
                    <Input type="date" value={newRemittance.received_on} onChange={(e) => setNewRemittance({ ...newRemittance, received_on: e.target.value })} />
                    <select className="rounded-md border border-input bg-background px-2 py-2 text-sm" value={newRemittance.channel}
                      onChange={(e) => setNewRemittance({ ...newRemittance, channel: e.target.value })}>
                      <option value="bank">Bank</option><option value="cash">Cash / cheque</option>
                    </select>
                    <Input placeholder="Reference" value={newRemittance.reference} onChange={(e) => setNewRemittance({ ...newRemittance, reference: e.target.value })} />
                    <div className="flex gap-2">
                      <Button size="sm" variant="ghost" onClick={() => setNewRemittance(null)}>Cancel</Button>
                      <Button size="sm" onClick={saveRemittance} disabled={!Number(newRemittance.amount)}>Save</Button>
                    </div>
                  </div>
                )}
                {(data?.remittances || []).length === 0 && !newRemittance ? (
                  <p className="px-4 py-6 text-xs text-muted-foreground text-center">
                    Nothing received for this month. Payments to your mobile money account or a connected bank account with reference{" "}
                    <b>{emp.code}</b> appear at the top of this page — record anything else with Bank / cash remittance.
                  </p>
                ) : (
                  <div className="divide-y">
                    {(data?.remittances || []).map((r) => (
                      <div key={r.id}>
                        <button type="button" className="w-full text-left px-4 py-2.5 text-sm flex items-center gap-3 hover:bg-muted"
                          onClick={() => setOpenSplit(openSplit === r.id ? null : r.id)}>
                          <span className="flex-1">{fmt(r.amount)} · {CHANNELS[r.channel] || r.channel} · {r.received_on}{r.reference && ` · ${r.reference}`}</span>
                          <span className={`text-xs ${Number(r.unallocated) > 0 ? "text-amber-600" : "text-emerald-600"}`}>
                            {Number(r.unallocated) > 0 ? `${fmt(r.unallocated)} to split` : "fully split"}
                          </span>
                        </button>
                        {openSplit === r.id && <RemittanceSplit remittanceId={r.id} fmt={fmt} canRepay={canRepay} onDone={refresh} />}
                      </div>
                    ))}
                  </div>
                )}
              </Box>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
