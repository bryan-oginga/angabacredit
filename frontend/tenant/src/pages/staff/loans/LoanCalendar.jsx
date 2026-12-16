/**
 * pages/staff/loans/LoanCalendar.jsx
 *
 * Route: /calendar
 * Month / week view of disbursements, maturities (expiring), installments
 * due, payments received, and staff-added events. Branch/officer scoped
 * server-side; officer filter for admins and branch managers.
 */

import { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import {
  addDays, addMonths, addWeeks, endOfMonth, endOfWeek, format, isSameDay, isSameMonth,
  startOfMonth, startOfWeek, subMonths, subWeeks,
} from "date-fns";
import LoanService from "@/services/api/LoanService";
import { useLocalization } from "@/contexts/localization/LocalizationContext";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter,
} from "@/components/ui/dialog";
import { ChevronLeft, ChevronRight, Loader2, Plus, Trash2, AlertCircle } from "lucide-react";
import { cn } from "@/lib/utils";
import { OfficerFilterSelect } from "@/components/reports/OfficerFilterSelect";
import { fmtMoney } from "@/pages/staff/reports/ReportUI";

// Brand-tinted chips; only "expiring" keeps red because it is a warning.
const TYPES = {
  disbursed: { label: "Disbursed", dot: "bg-brand-primary", chip: "bg-brand-primary/10 text-brand-primary dark:bg-brand-primary/30 dark:text-white" },
  payments:  { label: "Payments",  dot: "bg-brand-secondary", chip: "bg-brand-secondary/30 text-brand-accent dark:text-brand-secondary" },
  due:       { label: "Due",       dot: "bg-brand-primary/40", chip: "bg-brand-primary/10 text-brand-primary dark:bg-brand-primary/30 dark:text-white" },
  expiring:  { label: "Expiring",  dot: "bg-red-500", chip: "bg-red-500/10 text-red-700 dark:text-red-300" },
  events:    { label: "Events",    dot: "border border-brand-primary bg-card", chip: "border border-brand-primary/30 bg-card text-brand-primary dark:text-brand-secondary" },
};
const STORAGE_KEY = "loan_calendar_types";
const WEEK_OPTS = { weekStartsOn: 1 };
const iso = (d) => format(d, "yyyy-MM-dd");

function loadTypes() {
  try {
    const saved = JSON.parse(localStorage.getItem(STORAGE_KEY) || "null");
    if (Array.isArray(saved) && saved.length) return new Set(saved.filter((t) => TYPES[t]));
  } catch { /* storage unavailable */ }
  return new Set(Object.keys(TYPES));
}

export default function LoanCalendar() {
  const { currencySymbol: symbol } = useLocalization();
  const [view, setView] = useState("month");
  const [cursor, setCursor] = useState(new Date());
  const [types, setTypes] = useState(loadTypes);
  const [officerId, setOfficerId] = useState("");
  const [items, setItems] = useState([]);
  const [truncated, setTruncated] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [selectedDay, setSelectedDay] = useState(new Date());
  const [adding, setAdding] = useState(false);

  const [rangeStart, rangeEnd] = useMemo(() => (
    view === "month"
      ? [startOfWeek(startOfMonth(cursor), WEEK_OPTS), endOfWeek(endOfMonth(cursor), WEEK_OPTS)]
      : [startOfWeek(cursor, WEEK_OPTS), endOfWeek(cursor, WEEK_OPTS)]
  ), [view, cursor]);

  const days = useMemo(() => {
    const out = [];
    for (let d = rangeStart; d <= rangeEnd; d = addDays(d, 1)) out.push(d);
    return out;
  }, [rangeStart, rangeEnd]);

  const fetchData = useCallback(async () => {
    if (!types.size) { setItems([]); return; }
    setLoading(true); setError(null);
    try {
      const data = await LoanService.getCalendar({
        start: iso(rangeStart), end: iso(rangeEnd), types: [...types].join(","),
        ...(officerId ? { officer_id: officerId } : {}),
      });
      setItems(data.items || []);
      setTruncated(!!data.truncated);
    } catch {
      setError("Could not load the calendar.");
    } finally { setLoading(false); }
  }, [rangeStart, rangeEnd, types, officerId]);

  useEffect(() => { fetchData(); }, [fetchData]);

  const byDay = useMemo(() => {
    const map = {};
    items.forEach((it) => { (map[it.date] ||= []).push(it); });
    return map;
  }, [items]);

  const toggleType = (t) => setTypes((prev) => {
    const next = new Set(prev);
    next.has(t) ? next.delete(t) : next.add(t);
    try { localStorage.setItem(STORAGE_KEY, JSON.stringify([...next])); } catch { /* ignore */ }
    return next;
  });

  const move = (dir) => setCursor((c) => (view === "month"
    ? (dir > 0 ? addMonths(c, 1) : subMonths(c, 1))
    : (dir > 0 ? addWeeks(c, 1) : subWeeks(c, 1))));

  const title = view === "month"
    ? format(cursor, "MMMM yyyy")
    : `${format(rangeStart, "d MMM")} — ${format(rangeEnd, "d MMM yyyy")}`;

  const dayItems = byDay[iso(selectedDay)] || [];
  const perCell = view === "month" ? 3 : 14;

  const deleteEvent = async (id) => {
    if (!window.confirm("Delete this event?")) return;
    try { await LoanService.deleteCalendarEvent(id); fetchData(); }
    catch (e) { setError(e?.response?.data?.detail || "Could not delete the event."); }
  };

  return (
    <div className="min-h-screen bg-background p-4 sm:p-6">
      <div className="max-w-screen-xl mx-auto space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
          <h1 className="text-3xl font-bold text-brand-primary flex items-center gap-3">
            Calendar
          </h1>
          <Button size="sm" className="gap-1.5 self-start sm:self-auto" onClick={() => setAdding(true)}>
            <Plus className="h-4 w-4" /> Add Event
          </Button>
        </div>

        {/* Filters */}
        <div className="flex flex-wrap items-center gap-2">
          {Object.entries(TYPES).map(([key, t]) => (
            <button
              key={key}
              onClick={() => toggleType(key)}
              className={cn(
                "inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1 text-xs font-medium transition-opacity",
                types.has(key) ? "border-border bg-card" : "border-dashed border-border opacity-50",
              )}
              aria-pressed={types.has(key)}
            >
              <span className={cn("h-2.5 w-2.5 rounded-sm", t.dot)} /> {t.label}
            </button>
          ))}
          <OfficerFilterSelect value={officerId} onChange={(e) => setOfficerId(e.target.value)} className="ml-auto" />
        </div>

        {/* Toolbar */}
        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex rounded-md border border-border">
            <Button variant="ghost" size="sm" className="h-8 px-2" onClick={() => move(-1)} aria-label="Previous"><ChevronLeft className="h-4 w-4" /></Button>
            <Button variant="ghost" size="sm" className="h-8 px-2" onClick={() => move(1)} aria-label="Next"><ChevronRight className="h-4 w-4" /></Button>
          </div>
          <Button variant="outline" size="sm" className="h-8" onClick={() => { setCursor(new Date()); setSelectedDay(new Date()); }}>Today</Button>
          <h2 className="mx-2 text-lg font-semibold">{title}</h2>
          {loading && <Loader2 className="h-4 w-4 animate-spin text-muted-foreground" />}
          <div className="ml-auto inline-flex rounded-md border border-border p-0.5">
            {["month", "week"].map((v) => (
              <button key={v} onClick={() => setView(v)}
                className={cn("rounded px-3 py-1 text-xs font-medium capitalize",
                  view === v ? "bg-brand-primary text-white" : "text-muted-foreground hover:text-foreground")}>
                {v}
              </button>
            ))}
          </div>
        </div>

        {error && (
          <div className="flex items-center gap-2 rounded-md border border-destructive/20 bg-destructive/10 px-3 py-2 text-sm text-destructive">
            <AlertCircle className="h-4 w-4 shrink-0" /> {error}
          </div>
        )}
        {truncated && (
          <p className="text-xs text-amber-600">Too many items in this range to show them all — switch to week view or filter by officer.</p>
        )}

        <div className="grid gap-4 lg:grid-cols-[1fr_300px]">
          {/* Grid */}
          <div className="overflow-x-auto rounded-xl border border-border bg-card">
            <div className="grid min-w-[640px] grid-cols-7 border-b border-border bg-muted/50 text-[11px] font-semibold capitalize tracking-wide text-muted-foreground">
              {days.slice(0, 7).map((d) => <div key={iso(d)} className="px-2 py-2">{format(d, "EEE")}</div>)}
            </div>
            <div className="grid min-w-[640px] grid-cols-7">
              {days.map((d) => {
                const list = byDay[iso(d)] || [];
                const isToday = isSameDay(d, new Date());
                return (
                  <button
                    key={iso(d)}
                    onClick={() => setSelectedDay(d)}
                    className={cn(
                      "flex flex-col items-stretch gap-1 overflow-hidden border-b border-r border-border p-1.5 text-left align-top transition-colors hover:bg-brand-primary/5",
                      // Fixed height: a busy day shows the first few items and "+N more"
                      // instead of stretching its whole row; the day panel lists everything.
                      view === "month" ? "h-[118px]" : "h-[440px]",
                      view === "month" && !isSameMonth(d, cursor) && "bg-muted/30 text-muted-foreground",
                      isSameDay(d, selectedDay) && "ring-2 ring-inset ring-brand-primary",
                    )}
                  >
                    <div className="flex items-center justify-between">
                      <span className={cn(
                        "rounded-full px-1.5 text-xs font-semibold",
                        isToday && "bg-brand-primary text-white",
                      )}>
                        {format(d, "d")}
                      </span>
                      {list.length > 0 && (
                        <span className="text-[10px] font-medium text-muted-foreground">{list.length}</span>
                      )}
                    </div>
                    {list.slice(0, perCell).map((it, i) => (
                      <span key={i} className={cn("shrink-0 truncate rounded px-1.5 py-0.5 text-[10px] font-medium leading-tight", TYPES[it.type].chip)}>
                        {it.type === "events" ? it.title : `${it.title}${it.amount != null ? ` · ${fmtMoney(it.amount, symbol)}` : ""}`}
                      </span>
                    ))}
                    {list.length > perCell && (
                      <span className="mt-auto self-start rounded px-1 text-[10px] font-semibold text-brand-primary hover:underline dark:text-brand-secondary">
                        +{list.length - perCell} more
                      </span>
                    )}
                  </button>
                );
              })}
            </div>
          </div>

          {/* Day panel */}
          <aside className="rounded-xl border border-border bg-card p-4 space-y-3 h-fit">
            <h3 className="text-sm font-semibold">{format(selectedDay, "EEEE, d MMMM yyyy")}</h3>
            {dayItems.length === 0 ? (
              <p className="text-xs text-muted-foreground">Nothing on this day.</p>
            ) : (
              <ul className="space-y-2 max-h-[560px] overflow-y-auto">
                {dayItems.map((it, i) => (
                  <li key={i} className="flex items-start gap-2 text-sm">
                    <span className={cn("mt-1.5 h-2 w-2 shrink-0 rounded-full", TYPES[it.type].dot)} />
                    <div className="min-w-0 flex-1">
                      <p className="truncate font-medium">
                        {it.time ? `${it.time.slice(0, 5)} · ` : ""}{it.title || "—"}
                      </p>
                      <p className="text-xs text-muted-foreground">
                        {TYPES[it.type].label}
                        {it.amount != null && ` · ${fmtMoney(it.amount, symbol)}`}
                        {it.type === "due" && it.paid && " · paid"}
                        {it.ref && <> · {it.loan_id
                          ? <Link to={`/loan-applications/${it.loan_id}`} className="text-brand-primary hover:underline">{it.ref}</Link>
                          : it.ref}</>}
                      </p>
                      {it.notes && <p className="mt-0.5 text-xs text-muted-foreground">{it.notes}</p>}
                    </div>
                    {it.type === "events" && it.can_delete && (
                      <button onClick={() => deleteEvent(it.id)} className="text-muted-foreground hover:text-destructive" aria-label="Delete event">
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </aside>
        </div>
      </div>

      <AddEventDialog
        open={adding}
        defaultDate={iso(selectedDay)}
        onOpenChange={setAdding}
        onCreated={() => { setAdding(false); fetchData(); }}
      />
    </div>
  );
}

function AddEventDialog({ open, defaultDate, onOpenChange, onCreated }) {
  const [form, setForm] = useState({ title: "", date: defaultDate, time: "", notes: "" });
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => {
    if (open) { setForm({ title: "", date: defaultDate, time: "", notes: "" }); setError(null); }
  }, [open, defaultDate]);

  const save = async () => {
    if (!form.title.trim() || !form.date) { setError("Title and date are required."); return; }
    setSaving(true); setError(null);
    try {
      await LoanService.createCalendarEvent({ ...form, time: form.time || null });
      onCreated();
    } catch (e) {
      setError(e?.response?.data?.detail || "Could not save the event.");
    } finally { setSaving(false); }
  };

  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));

  return (
    <Dialog open={open} onOpenChange={(v) => !saving && onOpenChange(v)}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader><DialogTitle>Add Event</DialogTitle></DialogHeader>
        <div className="space-y-3">
          <Input placeholder="Title, e.g. Field visit — Kasarani group" value={form.title} onChange={set("title")} maxLength={200} />
          <div className="grid grid-cols-2 gap-2">
            <Input type="date" value={form.date} onChange={set("date")} />
            <Input type="time" value={form.time} onChange={set("time")} aria-label="Time (optional)" />
          </div>
          <textarea
            placeholder="Notes (optional)"
            value={form.notes}
            onChange={set("notes")}
            rows={3}
            className="w-full rounded-md border border-input bg-background px-3 py-2 text-sm"
          />
          {error && <p className="text-xs text-destructive">{error}</p>}
        </div>
        <DialogFooter>
          <Button variant="ghost" onClick={() => onOpenChange(false)} disabled={saving}>Cancel</Button>
          <Button onClick={save} disabled={saving}>
            {saving && <Loader2 className="mr-1.5 h-4 w-4 animate-spin" />} Save
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
