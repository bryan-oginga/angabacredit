import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import GroupService from "@/services/api/GroupService";
import MemberService from "@/services/api/MemberService";
import { usePermissions } from "@/hooks/permissions/usePermissions";
import { DetailTabs, useTabParam } from "@/components/detail/DetailTabs";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";
import {
  ArrowLeft, ClipboardList, Coins, Info, Loader2, PiggyBank, Plus, Search, UserMinus, UsersRound,
} from "lucide-react";
import {
  Box, GroupForm, METHODS, ROLES, Stat, errText, frequencyLabel, roleLabel, selectClass, today, useMoney,
} from "./groupUi";
import { AmountInput } from "@/components/ui/amount-input";

/* ── Members ─────────────────────────────────────────────────────────────── */

function AddMember({ groupId, onAdded }) {
  const [query, setQuery] = useState("");
  const [results, setResults] = useState([]);
  const [role, setRole] = useState("member");
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (query.trim().length < 2) { setResults([]); return undefined; }
    const t = setTimeout(() => {
      MemberService.searchMembers(query.trim()).then((r) => setResults(r.slice(0, 8))).catch(() => setResults([]));
    }, 250);
    return () => clearTimeout(t);
  }, [query]);

  const add = async (member) => {
    setBusy(true); setError(null);
    try {
      await GroupService.addMember(groupId, member.id, role);
      setQuery(""); setResults([]); setRole("member");
      onAdded();
    } catch (err) { setError(errText(err, "Could not add the member.")); }
    finally { setBusy(false); }
  };

  return (
    <div className="px-4 py-3 border-b border-border space-y-2">
      <div className="flex flex-wrap gap-2">
        <div className="relative flex-1 min-w-[220px]">
          <Search className="absolute left-3 top-2.5 h-4 w-4 text-muted-foreground" />
          <Input className="pl-9" placeholder="Add a client: search name, phone or number"
            value={query} onChange={(e) => setQuery(e.target.value)} />
        </div>
        <select className={`${selectClass} w-40`} value={role} onChange={(e) => setRole(e.target.value)}>
          {ROLES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
        </select>
      </div>
      {results.length > 0 && (
        <div className="rounded-lg border border-border divide-y divide-border">
          {results.map((m) => (
            <button key={m.id} type="button" disabled={busy} onClick={() => add(m)}
              className="w-full flex items-center justify-between px-3 py-2 text-left text-sm hover:bg-muted/50">
              <span>
                <span className="font-medium">{m.full_name}</span>
                <span className="text-muted-foreground"> · {m.phone_number} · {m.membership_number}</span>
              </span>
              <Plus className="h-4 w-4 text-brand-primary" />
            </button>
          ))}
        </div>
      )}
      {error && <p className="text-xs text-destructive">{error}</p>}
    </div>
  );
}

function SavingsDialog({ row, onClose, onChanged, canCollect, canWithdraw }) {
  const fmt = useMoney();
  const [data, setData] = useState(null);
  const [mode, setMode] = useState(null);   // deposit | refund | apply
  const [form, setForm] = useState({ amount: "", method: "cash", reference: "", date: today(), notes: "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  const load = useCallback(() => {
    if (row) GroupService.getSavings(row.member_id).then(setData).catch((err) => setError(errText(err, "Could not load savings.")));
  }, [row]);
  useEffect(() => { setData(null); setMode(null); setError(null); load(); }, [load]);

  const submit = async () => {
    setBusy(true); setError(null);
    try {
      if (mode === "apply") await GroupService.applyToLoan(row.member_id, { loan_id: row.loan.id, amount: form.amount, notes: form.notes });
      else await (mode === "deposit" ? GroupService.deposit : GroupService.refund)(row.member_id, form);
      setMode(null); setForm({ amount: "", method: "cash", reference: "", date: today(), notes: "" });
      load(); onChanged();
    } catch (err) { setError(errText(err, "Could not record it.")); }
    finally { setBusy(false); }
  };

  const titles = { deposit: "Record a savings deposit", refund: "Refund savings", apply: `Pay ${row?.loan?.ref} from savings` };

  return (
    <Dialog open={!!row} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>{row?.name}: savings</DialogTitle>
          <DialogDescription>
            Security savings held against this member's loans. Refunds are only possible once every loan is closed.
          </DialogDescription>
        </DialogHeader>
        {!data ? <p className="text-sm text-muted-foreground">{error || "Loading…"}</p> : (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <p className="text-2xl font-bold">{fmt(data.balance)}</p>
              {!mode && (
                <div className="flex flex-wrap gap-2">
                  {canCollect && <Button size="sm" onClick={() => setMode("deposit")} className="bg-brand-primary hover:bg-brand-primary/90 text-white">Deposit</Button>}
                  {canWithdraw && row?.loan && Number(data.balance) > 0 && <Button size="sm" variant="outline" onClick={() => setMode("apply")}>Pay loan from savings</Button>}
                  {canWithdraw && !row?.loan && Number(data.balance) > 0 && <Button size="sm" variant="outline" onClick={() => setMode("refund")}>Refund</Button>}
                </div>
              )}
            </div>

            {mode && (
              <div className="rounded-xl border border-brand-primary/25 bg-brand-primary/5 p-4 space-y-3">
                <p className="text-sm font-semibold text-brand-primary dark:text-brand-secondary">{titles[mode]}</p>
                <div className="grid gap-3 sm:grid-cols-2">
                  <div className="space-y-1.5">
                    <Label>Amount</Label>
                    <AmountInput min="1" value={form.amount} onChange={(e) => setForm({ ...form, amount: e.target.value })} />
                  </div>
                  {mode !== "apply" && (
                    <>
                      <div className="space-y-1.5">
                        <Label>Method</Label>
                        <select className={selectClass} value={form.method} onChange={(e) => setForm({ ...form, method: e.target.value })}>
                          {METHODS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
                        </select>
                      </div>
                      <div className="space-y-1.5">
                        <Label>Reference</Label>
                        <Input value={form.reference} onChange={(e) => setForm({ ...form, reference: e.target.value })} placeholder="Transaction code, receipt no." />
                      </div>
                      <div className="space-y-1.5">
                        <Label>Date</Label>
                        <Input type="date" value={form.date} onChange={(e) => setForm({ ...form, date: e.target.value })} />
                      </div>
                    </>
                  )}
                  <div className="space-y-1.5 sm:col-span-2">
                    <Label>Notes</Label>
                    <Input value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} />
                  </div>
                </div>
                {error && <p className="text-xs text-destructive">{error}</p>}
                <div className="flex justify-end gap-2">
                  <Button variant="outline" size="sm" onClick={() => { setMode(null); setError(null); }}>Cancel</Button>
                  <Button size="sm" disabled={busy || !Number(form.amount)} onClick={submit} className="bg-brand-primary hover:bg-brand-primary/90 text-white">
                    {busy && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}Record
                  </Button>
                </div>
              </div>
            )}

            <div className="max-h-72 overflow-y-auto rounded-lg border border-border">
              <table className="w-full text-sm">
                <thead className="bg-brand-primary text-white sticky top-0">
                  <tr>
                    <th className="px-3 py-2 text-left font-semibold">Date</th>
                    <th className="px-3 py-2 text-left font-semibold">Type</th>
                    <th className="px-3 py-2 text-left font-semibold">Reference</th>
                    <th className="px-3 py-2 text-right font-semibold">Amount</th>
                  </tr>
                </thead>
                <tbody>
                  {data.transactions.length === 0 && (
                    <tr><td colSpan={4} className="px-3 py-6 text-center text-muted-foreground">No savings yet.</td></tr>
                  )}
                  {data.transactions.map((t) => (
                    <tr key={t.id} className="border-t border-border">
                      <td className="px-3 py-2">{t.date}</td>
                      <td className="px-3 py-2">{t.kind_label}{t.loan_ref && ` · ${t.loan_ref}`}</td>
                      <td className="px-3 py-2 text-muted-foreground">{t.reference || t.notes || "—"}</td>
                      <td className={`px-3 py-2 text-right font-medium ${t.kind === "deposit" ? "" : "text-destructive"}`}>
                        {t.kind === "deposit" ? "" : "−"}{fmt(t.amount)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}

function MembersTab({ group, reload, perms }) {
  const fmt = useMoney();
  const [savingsRow, setSavingsRow] = useState(null);
  const [removing, setRemoving] = useState(null);
  const [error, setError] = useState(null);

  const setRole = async (row, role) => {
    setError(null);
    try { await GroupService.setRole(group.id, row.membership_id, role); reload(); }
    catch (err) { setError(errText(err, "Could not change the role.")); }
  };
  const remove = async () => {
    setError(null);
    try { await GroupService.removeMember(group.id, removing.membership_id); setRemoving(null); reload(); }
    catch (err) { setError(errText(err, "Could not remove the member.")); setRemoving(null); }
  };

  return (
    <Box title={`Members (${group.members.length})`} icon={UsersRound}>
      {perms.add && <AddMember groupId={group.id} onAdded={reload} />}
      {error && <p className="px-4 pt-3 text-xs text-destructive">{error}</p>}
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="bg-brand-primary text-white">
            <tr>
              <th className="px-4 py-3 text-left font-semibold">Member</th>
              <th className="px-4 py-3 text-left font-semibold">Role</th>
              <th className="px-4 py-3 text-right font-semibold">Savings</th>
              <th className="px-4 py-3 text-left font-semibold">Loan</th>
              <th className="px-4 py-3 text-right font-semibold">Outstanding</th>
              <th className="px-4 py-3 text-right font-semibold">Overdue</th>
              <th className="px-4 py-3" />
            </tr>
          </thead>
          <tbody>
            {group.members.length === 0 && (
              <tr><td colSpan={7} className="px-4 py-8 text-center text-muted-foreground">No members yet.</td></tr>
            )}
            {group.members.map((r) => (
              <tr key={r.membership_id} className="border-t border-border">
                <td className="px-4 py-3">
                  <Link to={`/members/${r.member_id}/detail`} className="font-medium text-foreground hover:text-brand-primary">{r.name}</Link>
                  <p className="text-xs text-muted-foreground">{r.phone} · {r.membership_number}</p>
                </td>
                <td className="px-4 py-3">
                  {perms.change ? (
                    <select className="h-8 rounded-md border border-input bg-background px-2 text-xs" value={r.role} onChange={(e) => setRole(r, e.target.value)}>
                      {ROLES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
                    </select>
                  ) : roleLabel(r.role)}
                </td>
                <td className="px-4 py-3 text-right">
                  <button type="button" onClick={() => setSavingsRow(r)} className="font-medium text-brand-primary dark:text-brand-secondary hover:underline">
                    {fmt(r.savings)}
                  </button>
                </td>
                <td className="px-4 py-3">
                  {r.loan ? <Link to={`/loan-applications/${r.loan.id}`} className="text-brand-primary dark:text-brand-secondary hover:underline">{r.loan.ref}</Link>
                    : <span className="text-muted-foreground">—</span>}
                  {r.loan && <p className="text-xs text-muted-foreground">{r.loan.status}</p>}
                </td>
                <td className="px-4 py-3 text-right">{Number(r.outstanding) ? fmt(r.outstanding) : "—"}</td>
                <td className={`px-4 py-3 text-right ${Number(r.overdue) ? "text-destructive font-semibold" : "text-muted-foreground"}`}>
                  {Number(r.overdue) ? fmt(r.overdue) : "—"}
                </td>
                <td className="px-4 py-3 text-right whitespace-nowrap">
                  <Button variant="ghost" size="sm" onClick={() => setSavingsRow(r)} title="Savings">
                    <PiggyBank className="h-4 w-4 text-brand-primary dark:text-brand-secondary" />
                  </Button>
                  {perms.change && (
                    <Button variant="ghost" size="sm" onClick={() => setRemoving(r)} title="Remove from group">
                      <UserMinus className="h-4 w-4 text-muted-foreground" />
                    </Button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <SavingsDialog row={savingsRow} onClose={() => setSavingsRow(null)} onChanged={reload}
        canCollect={perms.collect} canWithdraw={perms.withdraw} />

      <Dialog open={!!removing} onOpenChange={(o) => !o && setRemoving(null)}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>Remove {removing?.name}?</DialogTitle>
            <DialogDescription>
              They leave the group today. Members with an open loan can't leave until it is closed. Their savings stay
              on record until refunded.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" onClick={() => setRemoving(null)}>Cancel</Button>
            <Button variant="destructive" onClick={remove}>Remove</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </Box>
  );
}

/* ── Meeting collection ──────────────────────────────────────────────────── */

function MeetingTab({ group, reload, canCollect }) {
  const fmt = useMoney();
  const [date, setDate] = useState(today());
  const [sheet, setSheet] = useState(null);
  const [amounts, setAmounts] = useState({});
  const [method, setMethod] = useState("cash");
  const [reference, setReference] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [done, setDone] = useState(null);

  const load = useCallback(() => {
    GroupService.getCollection(group.id, date).then((s) => {
      setSheet(s);
      setAmounts(Object.fromEntries(s.rows.map((r) => [r.member_id, {
        repayment: r.loan && Number(r.due) > 0 ? String(Math.ceil(Number(r.due))) : "", savings: "",
      }])));
    }).catch((err) => setError(errText(err, "Could not load the meeting sheet.")));
  }, [group.id, date]);
  useEffect(() => { load(); }, [load]);

  const set = (id, key) => (e) => setAmounts((a) => ({ ...a, [id]: { ...a[id], [key]: e.target.value } }));
  const total = (key) => Object.values(amounts).reduce((s, a) => s + (Number(a[key]) || 0), 0);

  const record = async () => {
    setBusy(true); setError(null); setDone(null);
    const rows = Object.entries(amounts)
      .map(([member_id, a]) => ({ member_id: Number(member_id), repayment: a.repayment || 0, savings: a.savings || 0 }))
      .filter((r) => Number(r.repayment) > 0 || Number(r.savings) > 0);
    try {
      const result = await GroupService.recordCollection(group.id, { date, method, reference, rows });
      setDone(result); load(); reload();
    } catch (err) { setError(errText(err, "Nothing was recorded.")); }
    finally { setBusy(false); }
  };

  if (!sheet) return <p className="text-sm text-muted-foreground">{error || "Loading…"}</p>;

  return (
    <Box title="Meeting collection" icon={ClipboardList}>
      <div className="px-4 py-3 border-b border-border grid gap-3 sm:grid-cols-3">
        <div className="space-y-1.5">
          <Label>Meeting date</Label>
          <Input type="date" value={date} onChange={(e) => setDate(e.target.value)} />
        </div>
        <div className="space-y-1.5">
          <Label>Collected as</Label>
          <select className={selectClass} value={method} onChange={(e) => setMethod(e.target.value)}>
            {METHODS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>
        </div>
        <div className="space-y-1.5">
          <Label>Deposit reference (optional)</Label>
          <Input value={reference} onChange={(e) => setReference(e.target.value)} placeholder="Bank slip / transaction code" />
        </div>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="bg-brand-primary text-white">
            <tr>
              <th className="px-4 py-3 text-left font-semibold">Member</th>
              <th className="px-4 py-3 text-right font-semibold">Due</th>
              <th className="px-4 py-3 text-right font-semibold">Savings so far</th>
              <th className="px-4 py-3 text-right font-semibold w-36">Repayment</th>
              <th className="px-4 py-3 text-right font-semibold w-36">Savings</th>
            </tr>
          </thead>
          <tbody>
            {sheet.rows.map((r) => (
              <tr key={r.member_id} className="border-t border-border">
                <td className="px-4 py-2">
                  <p className="font-medium">{r.name}</p>
                  <p className="text-xs text-muted-foreground">{r.loan ? r.loan.ref : "No running loan"}</p>
                </td>
                <td className={`px-4 py-2 text-right ${Number(r.overdue) ? "text-destructive font-semibold" : ""}`}>
                  {Number(r.due) ? fmt(r.due) : "—"}
                </td>
                <td className="px-4 py-2 text-right text-muted-foreground">{fmt(r.savings)}</td>
                <td className="px-4 py-2">
                  <AmountInput min="0" className="text-right h-8" disabled={!canCollect || !r.loan}
                    value={amounts[r.member_id]?.repayment ?? ""} onChange={set(r.member_id, "repayment")} />
                </td>
                <td className="px-4 py-2">
                  <AmountInput min="0" className="text-right h-8" disabled={!canCollect}
                    value={amounts[r.member_id]?.savings ?? ""} onChange={set(r.member_id, "savings")} />
                </td>
              </tr>
            ))}
            <tr className="border-t-2 border-border font-semibold">
              <td className="px-4 py-3">Total</td>
              <td className="px-4 py-3 text-right">{fmt(sheet.totals.due)}</td>
              <td className="px-4 py-3 text-right text-muted-foreground">{fmt(sheet.totals.savings)}</td>
              <td className="px-4 py-3 text-right">{fmt(total("repayment"))}</td>
              <td className="px-4 py-3 text-right">{fmt(total("savings"))}</td>
            </tr>
          </tbody>
        </table>
      </div>
      {canCollect && (
        <div className="px-4 py-3 border-t border-border flex flex-wrap items-center justify-between gap-3">
          <div className="text-sm">
            {error && <span className="text-destructive">{error}</span>}
            {done && (
              <span className="text-brand-primary dark:text-brand-secondary font-medium">
                Recorded {fmt(done.repayments)} in repayments and {fmt(done.savings)} in savings for {done.count} members.
              </span>
            )}
          </div>
          <Button disabled={busy || (total("repayment") + total("savings")) <= 0} onClick={record}
            className="bg-brand-primary hover:bg-brand-primary/90 text-white">
            {busy && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
            Record {fmt(total("repayment") + total("savings"))}
          </Button>
        </div>
      )}
    </Box>
  );
}

/* ── Page ────────────────────────────────────────────────────────────────── */

const GroupDetail = () => {
  const { groupId } = useParams();
  const navigate = useNavigate();
  const fmt = useMoney();
  const { hasPermission } = usePermissions();
  const [group, setGroup] = useState(null);
  const [error, setError] = useState(null);
  const [tab, setTab] = useTabParam("members");
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState(null);

  const perms = {
    add: hasPermission("groups.add"), change: hasPermission("groups.change"),
    collect: hasPermission("groups.collect"), withdraw: hasPermission("groups.withdraw"),
  };

  const load = useCallback(() => {
    GroupService.get(groupId).then(setGroup).catch((err) => setError(errText(err, "Could not load the group.")));
  }, [groupId]);
  useEffect(() => { load(); }, [load]);

  const save = async (form) => {
    setSaving(true); setSaveError(null);
    try { setGroup(await GroupService.update(groupId, form)); setTab("members"); }
    catch (err) { setSaveError(errText(err, "Could not save the group.")); }
    finally { setSaving(false); }
  };

  if (!group) {
    return <div className="max-w-7xl mx-auto p-6 text-sm text-muted-foreground">{error || "Loading…"}</div>;
  }
  const t = group.totals;

  return (
    <div className="max-w-7xl mx-auto p-6 space-y-6">
      <button type="button" onClick={() => navigate("/groups")} className="inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-brand-primary">
        <ArrowLeft className="h-4 w-4" />All groups
      </button>

      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="flex items-start gap-3">
          <UsersRound className="h-7 w-7 mt-1 text-brand-primary dark:text-brand-secondary" />
          <div>
            <h1 className="text-2xl font-bold text-foreground tracking-tight">
              {group.name}
              {group.status !== "active" && <span className="ml-2 align-middle text-xs font-semibold text-muted-foreground">INACTIVE</span>}
            </h1>
            <p className="text-sm text-muted-foreground">
              {frequencyLabel(group.meeting_frequency)}{group.meeting_day && ` on ${group.meeting_day}`}
              {group.meeting_place && ` · ${group.meeting_place}`}
              {group.loan_officer_name && ` · Officer: ${group.loan_officer_name}`}
              {group.registration_number && ` · Reg. ${group.registration_number}`}
            </p>
          </div>
        </div>
      </div>

      <div className="grid grid-cols-2 md:grid-cols-5 gap-4 rounded-2xl bg-brand-primary p-4 shadow-sm">
        <Stat onDark label="Members" value={t.members} />
        <Stat onDark label="Savings held" value={fmt(t.savings)} />
        <Stat onDark label="Outstanding" value={fmt(t.outstanding)} />
        <Stat onDark label="Overdue" value={Number(t.overdue) ? `${fmt(t.overdue)} (${t.members_behind})` : "—"} tone={Number(t.overdue) ? "bad" : null} />
        <Stat onDark label="Loan cap" value={Number(group.rules.savings_multiplier) ? `${group.rules.savings_multiplier}× savings` : "No savings rule"} />
      </div>

      <DetailTabs value={tab} onChange={setTab} tabs={[
        { key: "members", label: "Members", icon: UsersRound, count: group.members.length },
        { key: "meeting", label: "Meeting collection", icon: Coins },
        perms.change && { key: "details", label: "Details", icon: Info },
      ]} />

      {tab === "members" && <MembersTab group={group} reload={load} perms={perms} />}
      {tab === "meeting" && <MeetingTab group={group} reload={load} canCollect={perms.collect} />}
      {tab === "details" && perms.change && (
        <Box title="Group details" icon={Info}>
          <div className="p-5 space-y-3">
            <GroupForm initial={group} onSubmit={save} submitLabel="Save changes" busy={saving} showStatus />
            {saveError && <p className="text-sm text-destructive">{saveError}</p>}
          </div>
        </Box>
      )}
    </div>
  );
};

export default GroupDetail;
