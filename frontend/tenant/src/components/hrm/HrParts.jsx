// Shared pieces for the HR pages (backend hrm app). Built on the payroll pages' parts.
import React, { useEffect, useState } from "react";
import { Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Checkbox } from "@/components/ui/checkbox";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { cn } from "@/lib/utils";
import HrService from "@/services/api/HrService";
import { ErrorLine, errText, selectClass } from "@/components/payroll/PayrollParts";

export {
  ErrorLine, Loading, PageHeader, SummaryStrip, errText, headRow, selectClass, fmtDate,
} from "@/components/payroll/PayrollParts";

export const LEAVE_STYLES = {
  pending:   "bg-amber-100 text-amber-800 border-amber-200",
  approved:  "bg-brand-primary/10 text-brand-primary border-brand-primary/20",
  rejected:  "bg-red-50 text-red-700 border-red-200",
  cancelled: "bg-muted text-muted-foreground border-border line-through",
  draft:     "bg-amber-100 text-amber-800 border-amber-200",
  completed: "bg-brand-primary/10 text-brand-primary border-brand-primary/20",
  open:      "bg-amber-100 text-amber-800 border-amber-200",
  closed:    "bg-muted text-muted-foreground border-border",
};

export function StatusPill({ status, label }) {
  return (
    <span className={cn("inline-flex whitespace-nowrap rounded-full border px-2 py-0.5 text-[11px] font-semibold", LEAVE_STYLES[status])}>
      {label || status}
    </span>
  );
}

export const days = (n) => {
  const v = Number(n);
  if (Number.isNaN(v)) return "—";
  const s = Number.isInteger(v) ? String(v) : v.toFixed(1);
  return `${s} day${v === 1 ? "" : "s"}`;
};

export const shortDate = (d) => d ? new Date(`${String(d).slice(0, 10)}T00:00:00`)
  .toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }) : "—";

export const dateRange = (a, b) => (a === b ? shortDate(a) : `${shortDate(a)} → ${shortDate(b)}`);

export const today = () => new Date().toISOString().slice(0, 10);

export const brandButton = "bg-brand-primary text-white hover:bg-brand-primary/90";

/** Balances as compact rows: type, entitled (+carried ± adjusted), taken, pending, left. */
export function BalanceTable({ balances }) {
  const rows = balances.filter((b) => b.has_balance || Number(b.taken) > 0 || Number(b.pending) > 0);
  if (!rows.length) return <p className="py-6 text-center text-sm text-muted-foreground">No leave types yet.</p>;
  return (
    <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
      {rows.map((b) => (
        <div key={b.leave_type} className="rounded-xl border border-border bg-card p-4 shadow-sm">
          <div className="flex items-start justify-between gap-2">
            <p className="text-sm font-semibold">{b.name}</p>
            {!b.is_paid && <span className="text-[10px] font-semibold capitalize text-amber-700">Unpaid</span>}
          </div>
          {b.has_balance ? (
            <>
              <p className="mt-2 text-2xl font-bold tabular-nums text-brand-primary dark:text-brand-secondary">
                {Number(b.available).toLocaleString()}<span className="ml-1 text-xs font-medium text-muted-foreground">left</span>
              </p>
              <p className="mt-1 text-[11px] text-muted-foreground">
                {Number(b.entitled)} this year{Number(b.carried) ? ` + ${Number(b.carried)} carried` : ""}
                {Number(b.adjusted) ? ` ${Number(b.adjusted) > 0 ? "+" : "−"} ${Math.abs(Number(b.adjusted))} adjusted` : ""}
                {` · ${Number(b.taken)} taken`}{Number(b.pending) ? ` · ${Number(b.pending)} waiting` : ""}
              </p>
            </>
          ) : (
            <p className="mt-2 text-sm text-muted-foreground">No set limit · {days(b.taken)} taken{Number(b.pending) ? `, ${days(b.pending)} waiting` : ""}</p>
          )}
        </div>
      ))}
    </div>
  );
}

/**
 * Request (or, for an approver, record) leave. `employees` given → pick who (recorded as approved);
 * otherwise it's the signed-in person's own request.
 */
export function LeaveDialog({ leaveTypes, employees, defaultEmployee, onClose, onSave }) {
  const [form, setForm] = useState({
    employee: defaultEmployee || "", leave_type: leaveTypes[0]?.id || "", start_date: today(), end_date: today(),
    half_day: false, reason: "", handover_note: "",
  });
  const [preview, setPreview] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e?.target ? e.target.value : e }));

  useEffect(() => {
    if (!form.start_date || !form.end_date || form.end_date < form.start_date) { setPreview(null); return; }
    let live = true;
    HrService.previewDays(form.start_date, form.half_day ? form.start_date : form.end_date, form.half_day)
      .then((p) => live && setPreview(p)).catch(() => live && setPreview(null));
    return () => { live = false; };
  }, [form.start_date, form.end_date, form.half_day]);

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true); setError(null);
    try {
      await onSave({ ...form, end_date: form.half_day ? form.start_date : form.end_date });
    } catch (err) {
      setError(errText(err, "Couldn't save."));
      setBusy(false);
    }
  };

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-w-lg">
        <DialogHeader>
          <DialogTitle>{employees ? "Record leave" : "Request leave"}</DialogTitle>
          <DialogDescription>
            {employees ? "Leave you record here is approved straight away." : "Your request goes to HR for approval."}
            {" "}Weekends and public holidays aren't counted.
          </DialogDescription>
        </DialogHeader>
        <form onSubmit={submit} className="space-y-3">
          {employees && (
            <div className="space-y-1.5"><Label>Employee</Label>
              <select className={selectClass} value={form.employee} onChange={set("employee")} required>
                <option value="">Pick someone</option>
                {employees.map((e) => <option key={e.id} value={e.id}>{e.name} · {e.employee_no}</option>)}
              </select></div>
          )}
          <div className="space-y-1.5"><Label>Type of leave</Label>
            <select className={selectClass} value={form.leave_type} onChange={set("leave_type")} required>
              {leaveTypes.map((t) => <option key={t.id} value={t.id}>{t.name}{t.is_paid ? "" : " (unpaid)"}</option>)}
            </select></div>
          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1.5"><Label>{form.half_day ? "Day" : "First day"}</Label>
              <Input type="date" value={form.start_date} onChange={set("start_date")} required /></div>
            {!form.half_day && (
              <div className="space-y-1.5"><Label>Last day</Label>
                <Input type="date" value={form.end_date} min={form.start_date} onChange={set("end_date")} required /></div>
            )}
          </div>
          <label className="flex items-center gap-2 text-sm">
            <Checkbox checked={form.half_day} onCheckedChange={(v) => setForm((f) => ({ ...f, half_day: !!v }))} />Half a day
          </label>
          {preview && (
            <p className="rounded-md bg-muted px-3 py-2 text-sm">
              <b>{days(preview.days)}</b> of leave
              {preview.holidays?.length > 0 && <span className="text-muted-foreground"> · skips {preview.holidays.map((h) => h.name).join(", ")}</span>}
            </p>
          )}
          <div className="space-y-1.5"><Label>Reason <span className="font-normal text-muted-foreground">(optional)</span></Label>
            <Textarea rows={2} value={form.reason} onChange={set("reason")} /></div>
          <div className="space-y-1.5"><Label>Who covers your work <span className="font-normal text-muted-foreground">(optional)</span></Label>
            <Input value={form.handover_note} onChange={set("handover_note")} maxLength={255} /></div>
          <ErrorLine>{error}</ErrorLine>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={onClose}>Cancel</Button>
            <Button type="submit" disabled={busy} className={brandButton}>
              {busy && <Loader2 className="mr-1.5 h-4 w-4 animate-spin" />}{employees ? "Record leave" : "Send request"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

/** Approve / reject / cancel with an optional (reject: required) note. */
export function DecideDialog({ request, action, onClose, onDone }) {
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const word = { approve: "Approve", reject: "Reject", cancel: "Cancel leave" }[action];
  const go = async () => {
    setBusy(true); setError(null);
    try { onDone(await HrService.leaveAction(request.id, action, note)); }
    catch (err) { setError(errText(err)); setBusy(false); }
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-w-md">
        <DialogHeader>
          <DialogTitle>{word}: {request.employee_name}</DialogTitle>
          <DialogDescription>{request.leave_type_name} · {dateRange(request.start_date, request.end_date)} · {days(request.days)}</DialogDescription>
        </DialogHeader>
        {request.reason && <p className="rounded-md bg-muted px-3 py-2 text-sm">“{request.reason}”</p>}
        <div className="space-y-1.5">
          <Label>{action === "reject" ? "Why (the employee sees this)" : "Note (optional)"}</Label>
          <Textarea rows={2} value={note} onChange={(e) => setNote(e.target.value)} />
        </div>
        <ErrorLine>{error}</ErrorLine>
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>Back</Button>
          <Button disabled={busy || (action === "reject" && !note.trim())} onClick={go}
                  className={action === "approve" ? brandButton : "bg-red-600 text-white hover:bg-red-700"}>
            {busy && <Loader2 className="mr-1.5 h-4 w-4 animate-spin" />}{word}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
