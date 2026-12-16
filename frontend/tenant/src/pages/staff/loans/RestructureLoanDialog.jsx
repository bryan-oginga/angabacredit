import { useEffect, useState } from "react";
import { CalendarClock, Loader2 } from "lucide-react";
import LoanService from "@/services/api/LoanService";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Switch } from "@/components/ui/switch";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import {
  Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";

const FREQUENCIES = [
  ["daily", "Daily"], ["weekly", "Weekly"], ["biweekly", "Every 2 weeks"], ["monthly", "Monthly"],
];
const INTEREST_MODES = [
  ["keep", "Keep all"],
  ["arrears", "Past-due only"],
  ["waive", "Waive all"],
];

const isoIn = (days) => {
  const d = new Date();
  d.setDate(d.getDate() + days);
  return d.toISOString().slice(0, 10);
};

// "Spread over": the loan's current end date, a preset number of days, or the staff member's own.
const PERIODS = [["end", "Current end date"], ["30", "30 days"], ["60", "60 days"], ["90", "90 days"],
  ["180", "180 days"], ["365", "365 days"], ["custom", "Custom days"]];

const FREQ_BY_DAYS = { 1: "daily", 7: "weekly", 14: "biweekly", 30: "monthly" };
const STEP_DAYS = { daily: 1, weekly: 7, biweekly: 14 };

/* How many instalments from `first` fit by `end` (both ISO dates), so the plan finishes on the loan's end date. */
const countUntil = (first, end, frequency) => {
  if (!first || !end || end < first) return 1;
  const a = new Date(`${first}T00:00:00`), b = new Date(`${end}T00:00:00`);
  if (frequency === "monthly") {
    let months = (b.getFullYear() - a.getFullYear()) * 12 + (b.getMonth() - a.getMonth());
    if (b.getDate() < a.getDate()) months -= 1;
    return Math.max(months + 1, 1);
  }
  const days = Math.round((b - a) / 86400000);
  return Math.floor(days / STEP_DAYS[frequency]) + 1;
};

/* Restructure: same loan, a new repayment plan for what the client still owes.
   No new money goes out (that's a top-up) and the loan isn't closed into a new one (that's a rollover). */
export default function RestructureLoanDialog({ loan, open, onClose, onDone, fmt, fmtDate }) {
  const [installments, setInstallments] = useState("3");
  const [frequency, setFrequency] = useState("monthly");
  const [firstDue, setFirstDue] = useState(isoIn(30));
  const [period, setPeriod] = useState("90");
  const [customDays, setCustomDays] = useState("");
  const [zeroRated, setZeroRated] = useState(true);
  const [interestMode, setInterestMode] = useState("keep");
  const [waivePenalties, setWaivePenalties] = useState(true);
  const [extraRate, setExtraRate] = useState("0");
  const [reason, setReason] = useState("");
  const [preview, setPreview] = useState(null);
  const [error, setError] = useState(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!open) return;
    // Same rhythm as the product (a daily tuk-tuk loan stays daily), starting one period from today,
    // finishing on the loan's current end date: the term still counts from the day it was given.
    const freq = FREQ_BY_DAYS[loan?.loan_product?.installment_frequency] || "monthly";
    const first = isoIn(freq === "monthly" ? 30 : STEP_DAYS[freq]);
    // A loan still running keeps its end date; one already past it (a bad loan) gets 90 days.
    const canKeepEnd = !!loan?.due_date && loan.due_date >= first;
    setFrequency(freq); setFirstDue(first); setPeriod(canKeepEnd ? "end" : "90"); setCustomDays("");
    setZeroRated(true); setInterestMode("keep"); setWaivePenalties(false); setExtraRate("0"); setReason("");
    setPreview(null); setError(null);
  }, [open]); // eslint-disable-line react-hooks/exhaustive-deps

  // The plan ends on: the loan's end date, or today + the period's days. Instalments fill it.
  const periodDays = period === "custom" ? Number(customDays) : Number(period);
  const endDate = period === "end" ? loan?.due_date : (periodDays > 0 ? isoIn(periodDays) : null);
  useEffect(() => {
    if (open && endDate) setInstallments(String(countUntil(firstDue, endDate, frequency)));
  }, [open, endDate, firstDue, frequency]);

  const terms = {
    installments, frequency, first_due_date: firstDue, interest_mode: interestMode,
    waive_penalties: waivePenalties ? 1 : 0, extra_rate: zeroRated ? 0 : (extraRate || 0),
    freeze_charges: zeroRated ? 1 : 0,
  };

  useEffect(() => {
    if (!open || !Number(installments) || !firstDue) { setPreview(null); return undefined; }
    const t = setTimeout(() => {
      LoanService.previewRestructure(loan.id, terms)
        .then((p) => { setPreview(p); setError(null); })
        .catch((e) => { setPreview(null); setError(e?.response?.data?.detail || "Can't restructure this loan."); });
    }, 300);
    return () => clearTimeout(t);
  }, [open, installments, frequency, firstDue, interestMode, waivePenalties, extraRate, zeroRated, loan?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  const save = async () => {
    setSaving(true); setError(null);
    try {
      await LoanService.restructureLoan(loan.id, { ...terms, waive_penalties: waivePenalties, freeze_charges: zeroRated, reason });
      onDone?.(); onClose();
    } catch (e) {
      setError(e?.response?.data?.detail || "Could not restructure the loan.");
    } finally { setSaving(false); }
  };

  const waived = preview ? Number(preview.waived_interest) + Number(preview.waived_penalty) : 0;

  return (
    <Dialog open={open} onOpenChange={(v) => !v && !saving && onClose()}>
      <DialogContent className="sm:max-w-lg" aria-describedby={undefined}>
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <CalendarClock className="h-4 w-4 text-brand-primary dark:text-brand-secondary" /> Restructure loan
          </DialogTitle>
        </DialogHeader>

        <div className="grid grid-cols-3 gap-3">
          <label className="text-xs font-medium">Instalments
            <Input className="mt-1" type="number" min="1" max="365" value={installments} disabled={!!endDate}
                   onChange={(e) => setInstallments(e.target.value)} />
          </label>
          <label className="text-xs font-medium">Every
            <Select value={frequency} onValueChange={setFrequency}>
              <SelectTrigger className="mt-1"><SelectValue /></SelectTrigger>
              <SelectContent>
                {FREQUENCIES.map(([v, l]) => <SelectItem key={v} value={v}>{l}</SelectItem>)}
              </SelectContent>
            </Select>
          </label>
          <label className="text-xs font-medium">First due
            <Input className="mt-1" type="date" value={firstDue} onChange={(e) => setFirstDue(e.target.value)} />
          </label>
        </div>

        <div className="grid grid-cols-3 gap-3 items-end">
          <label className="text-xs font-medium">Spread over
            <Select value={period} onValueChange={setPeriod}>
              <SelectTrigger className="mt-1"><SelectValue /></SelectTrigger>
              <SelectContent>
                {PERIODS.filter(([v]) => v !== "end" || loan?.due_date).map(([v, l]) => (
                  <SelectItem key={v} value={v}>{v === "end" ? `${l} (${fmtDate(loan.due_date)})` : l}</SelectItem>
                ))}
              </SelectContent>
            </Select>
          </label>
          {period === "custom" ? (
            <label className="text-xs font-medium">Days
              <Input className="mt-1" type="number" min="1" max="730" value={customDays}
                     onChange={(e) => setCustomDays(e.target.value)} />
            </label>
          ) : <div />}
          <label className="flex items-center justify-between gap-2 text-xs font-medium rounded-md border border-border px-3 h-9"
                 title="No more interest or penalties, ever: the client pays what they owe today">
            Zero-rated
            <Switch checked={zeroRated} onCheckedChange={setZeroRated} />
          </label>
        </div>

        <div className="grid grid-cols-3 gap-3 items-end">
          <label className="text-xs font-medium">Interest owed
            <Select value={interestMode} onValueChange={setInterestMode}>
              <SelectTrigger className="mt-1"><SelectValue /></SelectTrigger>
              <SelectContent>
                {INTEREST_MODES.map(([v, l]) => <SelectItem key={v} value={v}>{l}</SelectItem>)}
              </SelectContent>
            </Select>
          </label>
          <label className="text-xs font-medium">Extra interest %
            <Input className="mt-1" type="number" min="0" step="0.01" value={zeroRated ? "0" : extraRate}
                   disabled={zeroRated} onChange={(e) => setExtraRate(e.target.value)} />
          </label>
          <label className="flex items-center justify-between gap-2 text-xs font-medium rounded-md border border-border px-3 h-9">
            No penalties
            <Switch checked={waivePenalties} onCheckedChange={setWaivePenalties} />
          </label>
        </div>

        <label className="text-xs font-medium">Reason
          <Textarea className="mt-1" rows={2} value={reason}
                    onChange={(e) => setReason(e.target.value)} />
        </label>

        {preview && (() => {
          const rows = preview.schedule;
          const each = rows[0].amount;
          const last = rows[rows.length - 1].amount;
          const freqLabel = (FREQUENCIES.find(([v]) => v === frequency) || [])[1] || "";
          const lines = [
            ["Owes now", fmt(preview.balance_now)],
            Number(preview.penalty) > 0 && ["Penalties included", fmt(preview.penalty)],
            Number(preview.extra_interest) > 0 && ["Extra interest", fmt(preview.extra_interest)],
            waived > 0 && ["Waived", `− ${fmt(waived)}`, "text-emerald-600 dark:text-emerald-400"],
            ["New total", fmt(preview.total), "font-semibold"],
          ].filter(Boolean);
          return (
            <div className="rounded-lg border border-border overflow-hidden">
              <div className="flex items-center justify-between gap-2 px-3 py-2 bg-muted/40 border-b border-border">
                <span className="text-[11px] font-semibold capitalize tracking-wide text-muted-foreground">New plan</span>
                {preview.zero_rated && (
                  <span className="rounded-full border border-brand-primary/30 px-2 py-0.5 text-[10px] font-semibold capitalize tracking-wide text-brand-primary dark:text-brand-secondary"
                        title="No more interest or penalties will be added to this loan">
                    Zero-rated
                  </span>
                )}
              </div>
              <div className="px-3 py-3 grid grid-cols-2 gap-4">
                <div>
                  <p className="text-[11px] text-muted-foreground">{rows.length} {freqLabel.toLowerCase()} instalment{rows.length === 1 ? "" : "s"} of</p>
                  <p className="text-xl font-bold text-brand-primary dark:text-brand-secondary leading-tight">{fmt(each)}</p>
                  {last !== each && <p className="text-[11px] text-muted-foreground">last one {fmt(last)}</p>}
                  <p className="text-xs mt-1">{fmtDate(rows[0].due_date)} → {fmtDate(rows[rows.length - 1].due_date)}</p>
                </div>
                <dl className="text-xs space-y-1">
                  {lines.map(([label, value, cls]) => (
                    <div key={label} className={`flex justify-between gap-2 ${label === "New total" ? "border-t border-border pt-1" : ""}`}>
                      <dt className="text-muted-foreground">{label}</dt>
                      <dd className={`tabular-nums ${cls || ""}`}>{value}</dd>
                    </div>
                  ))}
                </dl>
              </div>
            </div>
          );
        })()}
        {error && <p className="text-xs text-red-600">{error}</p>}
        <DialogFooter>
          <Button variant="ghost" onClick={onClose} disabled={saving}>Cancel</Button>
          <Button onClick={save} disabled={saving || !preview} className="bg-brand-primary text-white">
            {saving && <Loader2 className="h-3.5 w-3.5 animate-spin" />} Restructure
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
