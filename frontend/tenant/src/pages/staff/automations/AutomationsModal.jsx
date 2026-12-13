import React, { useEffect, useState, useRef, useCallback } from "react";
import { useForm, Controller } from "react-hook-form";
import AutomationsService from "@/services/api/AutomationsService";
import {
  Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import { Card, CardContent } from "@/components/ui/card";
import {
  Bell, CheckCircle, Loader2, FileText,
  Clock, Calendar, Hash, ChevronDown, AlertCircle,
  RefreshCw, ChevronLeft, ChevronRight, Settings, FileBarChart,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { ReportScheduleFields, loadReportSettings, saveReportSettings, toForm } from "./ReportSchedules";

// ─── Steps — 2 steps, compact ─────────────────────────────────────────────────
const STEPS = [
  { id: 1, name: "Client reminders", icon: Bell     },
  { id: 2, name: "Loan upkeep", icon: Settings },
  { id: 3, name: "Report emails", icon: FileBarChart },
];

// ─── Tasks — dividend removed ─────────────────────────────────────────────────
const STEP_TASKS = {
  1: [
    {
      key: "loan_reminder",
      label: "Loan Reminder",
      desc: "Payment reminders before, on and after the due date",
      wide: true,
      fields: [
        { name: "time_of_day", label: "Send At", type: "time", icon: Clock, full: true },
        // Form-only switch: off saves an empty days list
        { name: "remind_before_enabled", label: "Remind before the due day", type: "toggle", full: true, local: true },
        { name: "reminder_days_before", label: "Days Before Due", type: "dayslist", icon: Hash, full: true, showIf: "remind_before_enabled" },
        { name: "remind_on_due_day", label: "Remind on the due day", type: "toggle", full: true },
        { name: "overdue_reminders_enabled", label: "Remind clients who miss payments", type: "toggle", full: true },
        { name: "overdue_start_days", label: "Start After (days overdue)", type: "days", min: 1, max: 60, icon: Hash, showIf: "overdue_reminders_enabled" },
        { name: "overdue_every_days", label: "Then Every (days)", type: "days", min: 1, max: 30, icon: Hash, showIf: "overdue_reminders_enabled" },
      ],
    },
  ],
  2: [
    {
      key: "loan_recalculation",
      label: "Loan Interest Recalculation",
      desc: "Daily interest on active loans",
      fields: [{ name: "time_of_day", label: "Run At", type: "time", icon: Clock }],
    },
    {
      key: "penalty_recalculation",
      label: "Penalty Recalculation",
      desc: "Penalties on overdue loans, after the grace period",
      fields: [{ name: "time_of_day", label: "Run At", type: "time", icon: Clock }],
    },
  ],
};

const ALL_TASK_KEYS = Object.values(STEP_TASKS).flat().map((t) => t.key);

// ─── useClickOutside ──────────────────────────────────────────────────────────
function useClickOutside(ref, handler) {
  useEffect(() => {
    const fn = (e) => { if (ref.current && !ref.current.contains(e.target)) handler(e); };
    document.addEventListener("mousedown", fn);
    document.addEventListener("touchstart", fn);
    return () => {
      document.removeEventListener("mousedown", fn);
      document.removeEventListener("touchstart", fn);
    };
  }, [ref, handler]);
}

// ─── Time Picker ──────────────────────────────────────────────────────────────
const HOURS   = Array.from({ length: 24 }, (_, i) => String(i).padStart(2, "0"));
const MINUTES = ["00", "15", "30", "45"];

const TimePicker = ({ value, onChange }) => {
  const [open, setOpen] = useState(false);
  const ref = useRef(null);
  useClickOutside(ref, () => setOpen(false));
  const [hh, mm] = (value || "08:00").split(":");
  const h = hh || "08";
  const m = mm || "00";

  return (
    <div ref={ref} className="relative">
      <button type="button" onClick={() => setOpen((v) => !v)}
        className={cn(
          "flex h-9 w-full items-center justify-between gap-2 rounded-lg border px-3 text-sm transition-all",
          open ? "border-brand-primary bg-brand-primary/5 text-brand-primary"
               : "border-border bg-card text-muted-foreground hover:border-brand-primary/40"
        )}>
        <div className="flex items-center gap-2">
          <Clock className="h-3.5 w-3.5 text-muted-foreground shrink-0" />
          <span className="font-mono font-semibold tracking-wider">{h}:{m}</span>
        </div>
        <ChevronDown className={cn("h-3.5 w-3.5 text-muted-foreground transition-transform shrink-0", open && "rotate-180")} />
      </button>
      {open && (
        <div className="absolute z-[200] mt-1 w-full rounded-xl border border-border bg-card shadow-xl overflow-hidden">
          <div className="p-3 space-y-3">
            <div>
              <p className="text-[10px] font-bold text-muted-foreground uppercase tracking-widest mb-2">Hour</p>
              <div className="grid grid-cols-6 gap-1">
                {HOURS.map((hr) => (
                  <button key={hr} type="button" onClick={() => onChange(`${hr}:${m}`)}
                    className={cn("h-7 rounded-lg text-xs font-mono font-bold transition-all",
                      hr === h ? "bg-brand-primary text-white" : "text-muted-foreground hover:bg-accent")}>
                    {hr}
                  </button>
                ))}
              </div>
            </div>
            <div>
              <p className="text-[10px] font-bold text-muted-foreground uppercase tracking-widest mb-2">Minute</p>
              <div className="grid grid-cols-4 gap-1.5">
                {MINUTES.map((mn) => (
                  <button key={mn} type="button"
                    onClick={() => { onChange(`${h}:${mn}`); setOpen(false); }}
                    className={cn("h-9 rounded-lg text-sm font-mono font-bold transition-all border",
                      mn === m
                        ? "bg-brand-secondary text-brand-primary border-brand-secondary shadow-sm"
                        : "text-muted-foreground border-border hover:border-brand-primary/30 hover:bg-accent")}>
                    :{mn}
                  </button>
                ))}
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

// ─── Day of Month Picker ──────────────────────────────────────────────────────
const DayOfMonthPicker = ({ value, onChange }) => {
  const [open, setOpen] = useState(false);
  const ref = useRef(null);
  useClickOutside(ref, () => setOpen(false));
  const selected = Number(value) || null;
  const days = Array.from({ length: 28 }, (_, i) => i + 1);
  const ordinal = (d) => {
    if ([1, 21].includes(d)) return `${d}st`;
    if ([2, 22].includes(d)) return `${d}nd`;
    if ([3, 23].includes(d)) return `${d}rd`;
    return `${d}th`;
  };

  return (
    <div ref={ref} className="relative">
      <button type="button" onClick={() => setOpen((v) => !v)}
        className={cn(
          "flex h-9 w-full items-center justify-between gap-2 rounded-lg border px-3 text-sm transition-all",
          open ? "border-brand-primary bg-brand-primary/5" : "border-border bg-card hover:border-brand-primary/40"
        )}>
        <div className="flex items-center gap-2">
          <Calendar className="h-3.5 w-3.5 text-muted-foreground shrink-0" />
          <span className={cn("font-medium", selected ? "text-brand-primary" : "text-muted-foreground")}>
            {selected ? `${ordinal(selected)} of month` : "Pick a day"}
          </span>
        </div>
        <ChevronDown className={cn("h-3.5 w-3.5 text-muted-foreground transition-transform shrink-0", open && "rotate-180")} />
      </button>
      {open && (
        <div className="absolute z-[200] mt-1 w-full rounded-xl border border-border bg-card shadow-xl p-3">
          <p className="text-[10px] font-bold text-muted-foreground uppercase tracking-widest mb-2">Day (max 28)</p>
          <div className="grid grid-cols-7 gap-1">
            {days.map((d) => (
              <button key={d} type="button" onClick={() => { onChange(d); setOpen(false); }}
                className={cn("aspect-square w-full rounded-lg text-xs font-bold transition-all",
                  d === selected ? "bg-brand-primary text-white" : "text-muted-foreground hover:bg-brand-secondary/20 hover:text-brand-primary")}>
                {d}
              </button>
            ))}
          </div>
        </div>
      )}
    </div>
  );
};

// ─── Day of Week Picker ───────────────────────────────────────────────────────
const DOW_LABELS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const DOW_VALUES = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"];

const DayOfWeekPicker = ({ value, onChange }) => (
  <div className="flex gap-1.5 flex-wrap">
    {DOW_LABELS.map((label, i) => {
      const val = DOW_VALUES[i];
      return (
        <button key={val} type="button" onClick={() => onChange(val)}
          className={cn("h-8 px-2.5 rounded-lg text-xs font-bold transition-all border",
            value === val
              ? "bg-brand-primary text-white border-brand-primary"
              : "bg-card text-muted-foreground border-border hover:border-brand-primary/40 hover:text-brand-primary")}>
          {label}
        </button>
      );
    })}
  </div>
);

// ─── Days Stepper ─────────────────────────────────────────────────────────────
const DaysStepper = ({ value, onChange, min = 1, max = 14 }) => {
  const val = Number(value) || 3;
  return (
    <div className="flex items-center gap-2">
      <button type="button" onClick={() => onChange(Math.max(min, val - 1))} disabled={val <= min}
        className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border border-border text-muted-foreground hover:border-brand-primary/40 disabled:opacity-30 transition-all font-bold text-lg">−</button>
      <div className="flex-1 flex items-center justify-center h-9 rounded-lg bg-brand-primary/5 border border-brand-primary/20">
        <span className="text-sm font-black text-brand-primary leading-none">{val}</span>
      </div>
      <button type="button" onClick={() => onChange(Math.min(max, val + 1))} disabled={val >= max}
        className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border border-border text-muted-foreground hover:border-brand-primary/40 disabled:opacity-30 transition-all font-bold text-lg">+</button>
    </div>
  );
};

// ─── Days-before chips (multi-select) ─────────────────────────────────────────
const DAYS_BEFORE_OPTIONS = [1, 2, 3, 5, 7, 14, 30];

const DaysListPicker = ({ value, onChange }) => {
  const selected = Array.isArray(value) ? value : [];
  const toggle = (d) => onChange(
    selected.includes(d) ? selected.filter((x) => x !== d) : [...selected, d].sort((a, b) => b - a)
  );
  return (
    <div className="flex flex-wrap gap-1.5">
      {DAYS_BEFORE_OPTIONS.map((d) => (
        <button key={d} type="button" onClick={() => toggle(d)}
          className={cn("h-8 min-w-[2.5rem] px-2.5 rounded-lg text-xs font-bold transition-all border",
            selected.includes(d)
              ? "bg-brand-primary text-white border-brand-primary"
              : "bg-card text-muted-foreground border-border hover:border-brand-primary/40 hover:text-brand-primary")}>
          {d}
        </button>
      ))}
      {selected.length === 0 && (
        <span className="self-center text-[11px] text-muted-foreground ml-1">None — no reminders before the due day</span>
      )}
    </div>
  );
};

// Plain-language summary of the loan reminder settings
const reminderSummary = (watch, key) => {
  const before = watch(`${key}_remind_before_enabled`) ? (watch(`${key}_reminder_days_before`) || []) : [];
  const parts = [];
  if (before.length) parts.push(`${before.join(" and ")} day${before.length === 1 && before[0] === 1 ? "" : "s"} before`);
  if (watch(`${key}_remind_on_due_day`)) parts.push("on the due day");
  if (watch(`${key}_overdue_reminders_enabled`)) {
    const start = Number(watch(`${key}_overdue_start_days`)) || 1;
    const every = Number(watch(`${key}_overdue_every_days`)) || 1;
    parts.push(`from ${start} day${start === 1 ? "" : "s"} overdue, ${every === 1 ? "every day" : `every ${every} days`} until they catch up`);
  }
  return parts.length ? `Clients get a reminder ${parts.join(", ")}.` : "No reminders will be sent.";
};

// ─── Field renderer ───────────────────────────────────────────────────────────
const FieldRenderer = ({ f, taskKey, control }) => f.type === "toggle" ? (
  <Controller name={`${taskKey}_${f.name}`} control={control}
    render={({ field }) => (
      <label className={cn("flex h-9 items-center justify-between gap-3 cursor-pointer border-t border-dashed border-brand-primary/10 pt-3 mt-1", f.full && "col-span-2")}>
        <span className="text-sm font-medium text-foreground">{f.label}</span>
        <Switch checked={!!field.value} onCheckedChange={field.onChange}
          className="data-[state=checked]:bg-brand-primary shrink-0" />
      </label>
    )} />
) : (
  <div className={cn("space-y-1", f.full && "col-span-2")}>
    <p className="flex items-center gap-1 text-[10px] font-semibold text-muted-foreground uppercase tracking-wider">
      {f.icon && <f.icon className="h-2.5 w-2.5" />}{f.label}
    </p>
    <Controller name={`${taskKey}_${f.name}`} control={control}
      render={({ field }) => {
        if (f.type === "dayslist") return <DaysListPicker value={field.value} onChange={field.onChange} />;
        if (f.type === "time")  return <TimePicker value={field.value || "08:00"} onChange={field.onChange} />;
        if (f.type === "dom")   return <DayOfMonthPicker value={field.value} onChange={field.onChange} />;
        if (f.type === "dow")   return <DayOfWeekPicker value={field.value || ""} onChange={field.onChange} />;
        if (f.type === "days")  return <DaysStepper value={field.value} onChange={field.onChange} min={f.min} max={f.max} />;
        return null;
      }}
    />
  </div>
);

// ─── Task row — compact ───────────────────────────────────────────────────────
const TaskRow = ({ task, control, watch }) => {
  const isOn   = !!watch(`${task.key}_enabled`);
  const hasDow = task.fields.some((f) => f.type === "dow");

  return (
    <div className={cn(
      "rounded-xl border transition-all duration-200",
      task.wide && "sm:col-span-2",
      isOn ? "border-brand-primary/20 bg-brand-primary/3" : "border-border bg-card"
    )}>
      <div className="flex items-center justify-between px-4 py-3">
        <div className="min-w-0 flex-1">
          <p className={cn("text-sm font-semibold", isOn ? "text-foreground" : "text-muted-foreground")}>{task.label}</p>
          <p className="truncate text-xs text-muted-foreground mt-0.5" title={task.desc}>{task.desc}</p>
        </div>
        <Controller name={`${task.key}_enabled`} control={control}
          render={({ field }) => (
            <Switch checked={!!field.value} onCheckedChange={field.onChange}
              className="data-[state=checked]:bg-brand-primary shrink-0 ml-4" />
          )} />
      </div>
      {isOn && task.fields.length > 0 && (
        <div className={cn(
          "px-4 pb-3 border-t border-dashed border-brand-primary/10 pt-3",
          hasDow ? "space-y-2.5" : cn("grid gap-3", task.fields.length === 1 ? "grid-cols-1" : "grid-cols-2")
        )}>
          {task.fields.filter((f) => !f.showIf || watch(`${task.key}_${f.showIf}`)).map((f) => (
            <FieldRenderer key={f.name} f={f} taskKey={task.key} control={control} />
          ))}
          {task.key === "loan_reminder" && (
            <p className="col-span-2 text-[11px] text-muted-foreground">{reminderSummary(watch, task.key)}</p>
          )}
        </div>
      )}
    </div>
  );
};

// ─── Run order: every switched-on job by time, with when it last ran ──────────
const fmtRun = (iso) => {
  if (!iso) return "Not run yet";
  const d = new Date(iso);
  return `Last ran ${d.toLocaleDateString(undefined, { day: "numeric", month: "short" })}, ${d.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" })}`;
};

const RunOrder = ({ watch, lastRuns }) => {
  const jobs = Object.values(STEP_TASKS).flat()
    .filter((t) => !!watch(`${t.key}_enabled`))
    .map((t) => ({ ...t, time: watch(`${t.key}_time_of_day`) || "08:00" }))
    .sort((a, b) => a.time.localeCompare(b.time));
  return (
    <div className="rounded-xl border border-border p-3 space-y-2">
      <p className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
        <Clock className="h-3 w-3 text-brand-primary dark:text-brand-secondary" /> Each day, in this order
      </p>
      {jobs.length === 0 ? (
        <p className="text-xs text-muted-foreground">Nothing is switched on.</p>
      ) : (
        <ol className="space-y-1.5">
          {jobs.map((j) => (
            <li key={j.key} className="flex items-center gap-3 text-xs">
              <span className="w-12 shrink-0 font-mono font-bold text-brand-primary dark:text-brand-secondary">{j.time}</span>
              <span className="flex-1 truncate font-medium text-foreground">{j.label}</span>
              <span className="shrink-0 text-[11px] text-muted-foreground">{fmtRun(lastRuns[j.key])}</span>
            </li>
          ))}
        </ol>
      )}
    </div>
  );
};

// ─── Step bar ─────────────────────────────────────────────────────────────────
const StepBar = ({ currentStep }) => (
  <div className="flex items-center gap-0">
    {STEPS.map((step, index) => {
      const Icon     = step.icon;
      const isActive = currentStep === step.id;
      const isDone   = currentStep > step.id;
      return (
        <React.Fragment key={step.id}>
          <div className="flex flex-col items-center min-w-[60px]">
            <div className={cn(
              "flex h-7 w-7 items-center justify-center rounded-full border-2 transition-all",
              isDone   && "border-brand-primary bg-brand-primary text-white",
              isActive && "border-brand-primary bg-white text-brand-primary",
              !isDone && !isActive && "border-border bg-card text-muted-foreground",
            )}>
              {isDone ? <CheckCircle className="h-3.5 w-3.5" /> : <Icon className="h-3 w-3" />}
            </div>
            <span className={cn(
              "mt-1 text-center text-[9px] font-semibold leading-tight whitespace-nowrap",
              isActive ? "text-brand-primary" : isDone ? "text-brand-primary" : "text-muted-foreground",
            )}>{step.name}</span>
          </div>
          {index < STEPS.length - 1 && (
            <div className={cn("mb-4 h-0.5 flex-1 mx-1 transition-colors", isDone ? "bg-brand-primary" : "bg-border")} />
          )}
        </React.Fragment>
      );
    })}
  </div>
);

// ─── SectionHead ──────────────────────────────────────────────────────────────
const SectionHead = ({ icon: Icon, label, desc }) => (
  <div className="flex items-center gap-2 mb-4">
    <Icon className="h-4 w-4 text-brand-primary dark:text-brand-secondary" />
    <div>
      <h3 className="text-sm font-bold text-foreground">{label}</h3>
      {desc && <p className="text-xs text-muted-foreground">{desc}</p>}
    </div>
  </div>
);

// ═══════════════════════════════════════════════════════════════════════════════
// MODAL
// ═══════════════════════════════════════════════════════════════════════════════
const AutomationsModal = ({ open, onClose, refresh, onSuccess, onError }) => {
  const { control, handleSubmit, reset, watch } = useForm({ defaultValues: {} });

  const [loading,     setLoading]     = useState(false);
  const [saving,      setSaving]      = useState(false);
  const [apiError,    setApiError]    = useState(null);
  const [saveError,   setSaveError]   = useState(null);
  const [knownKeys,   setKnownKeys]   = useState([]);
  const [lastRuns,    setLastRuns]    = useState({});
  const [currentStep, setCurrentStep] = useState(1);
  const [reports,      setReports]      = useState(null);   // saved report email settings
  const [reportForm,   setReportForm]   = useState(null);

  const loadSchedules = useCallback(() => {
    setLoading(true);
    setApiError(null);
    setSaveError(null);
    AutomationsService.getSchedules()
      .then((data) => {
        setKnownKeys(data.map((j) => j.job_key));
        setLastRuns(Object.fromEntries(data.map((j) => [j.job_key, j.last_run_at])));
        const defaults = {};
        data.forEach((job) => {
          if (!ALL_TASK_KEYS.includes(job.job_key)) return;
          defaults[`${job.job_key}_enabled`]         = job.enabled;
          defaults[`${job.job_key}_time_of_day`]     = job.time_of_day     || "08:00";
          defaults[`${job.job_key}_day_of_week`]     = job.day_of_week     || "";
          defaults[`${job.job_key}_day_of_month`]    = job.day_of_month    ?? "";
          defaults[`${job.job_key}_days_before_due`] = job.days_before_due ?? 3;
          defaults[`${job.job_key}_reminder_days_before`] =
            job.reminder_days_before ?? (job.days_before_due ? [job.days_before_due] : [3]);
          defaults[`${job.job_key}_remind_before_enabled`] =
            defaults[`${job.job_key}_reminder_days_before`].length > 0;
          defaults[`${job.job_key}_remind_on_due_day`]         = job.remind_on_due_day ?? true;
          defaults[`${job.job_key}_overdue_reminders_enabled`] = job.overdue_reminders_enabled ?? false;
          defaults[`${job.job_key}_overdue_start_days`]        = job.overdue_start_days ?? 1;
          defaults[`${job.job_key}_overdue_every_days`]        = job.overdue_every_days ?? 1;
        });
        reset(defaults);
      })
      .catch((err) => {
        const msg = err?.response?.data?.detail || err?.response?.data?.message || err?.message || "Failed to load schedules";
        setApiError(msg);
        onError?.(msg);
      })
      .finally(() => setLoading(false));
  }, [reset, onError]);

  useEffect(() => {
    if (open) {
      setCurrentStep(1); loadSchedules();
      loadReportSettings().then((cfg) => { setReports(cfg); setReportForm(toForm(cfg)); }).catch(() => {});
    }
  }, [open, loadSchedules]);

  // ── Save — only called explicitly, never from Next ───────────────────────
  const doSave = async (formData) => {
    setSaving(true);
    setSaveError(null);
    try {
      const jobs = Object.values(STEP_TASKS).flat()
        .filter((task) => knownKeys.includes(task.key))
        .map((task) => {
          const obj = {
            job_key:     task.key,
            enabled:     !!formData[`${task.key}_enabled`],
            time_of_day: formData[`${task.key}_time_of_day`] || "08:00",
          };
          task.fields.forEach((f) => {
            if (f.name !== "time_of_day" && !f.local) {
              const val = formData[`${task.key}_${f.name}`];
              obj[f.name] = (val !== "" && val !== undefined) ? val : null;
            }
          });
          if (task.key === "loan_reminder" && !formData[`${task.key}_remind_before_enabled`]) {
            obj.reminder_days_before = [];
          }
          return obj;
        });

      if (jobs.length === 0) {
        setSaveError("No jobs to save — schedules may not have loaded.");
        return;
      }

      if (reportForm) {
        try {
          const cfg = await saveReportSettings(reportForm);
          setReports(cfg); setReportForm(toForm(cfg));
        } catch (err) {
          const d = err?.response?.data;
          setSaveError(`Reports: ${d && typeof d === "object" ? Object.values(d).flat().join(" ") : "couldn't save."}`);
          setCurrentStep(3);
          return;
        }
      }

      const result = await AutomationsService.bulkUpdateSchedules(jobs);
      if (result?.errors?.length) {
        setSaveError(`Some jobs failed: ${result.errors.map((e) => `${e.job_key}: ${e.error}`).join(", ")}`);
      } else {
        onSuccess?.("Schedules saved successfully");
        refresh?.();
        onClose();
      }
    } catch (err) {
      const msg = err?.response?.data?.detail || err?.response?.data?.message || err?.message || "Failed to save";
      setSaveError(msg);
      onError?.(msg);
    } finally {
      setSaving(false);
    }
  };

  // Spinner only before the first load: reopening keeps the last values on screen while they refresh,
  // so the dialog doesn't change height (and jump) as it opens.
  const firstLoad = loading && knownKeys.length === 0;

  const currentTasks = STEP_TASKS[currentStep] || [];
  const currentMeta  = STEPS.find((s) => s.id === currentStep);

  if (!open) return null;

  return (
    <Dialog open={open} onOpenChange={onClose}>
      <DialogContent className="max-w-3xl max-h-[90vh] overflow-y-auto [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">

        <DialogHeader>
          <DialogTitle className="text-xl font-bold text-foreground">Manage Schedules</DialogTitle>
          <DialogDescription className="text-sm text-muted-foreground">
            Turn automations on or off and choose when they run
          </DialogDescription>
        </DialogHeader>

        {/* Step bar */}
        <Card className="border border-border mt-3">
          <CardContent className="pt-4 pb-3 px-4">
            <StepBar currentStep={currentStep} />
          </CardContent>
        </Card>

        {/* Body — a fixed minimum height so loading → loaded doesn't resize the dialog */}
        <div className="min-h-[460px]">
        {firstLoad ? (
          <div className="flex h-[460px] flex-col items-center justify-center gap-3">
            <Loader2 className="h-7 w-7 animate-spin text-brand-primary" />
            <span className="text-sm text-muted-foreground">Loading schedules…</span>
          </div>
        ) : apiError ? (
          <div className="flex flex-col items-center py-10 gap-3 text-center">
            <AlertCircle className="h-8 w-8 text-red-400" />
            <p className="text-sm text-muted-foreground">{apiError}</p>
            <Button type="button" onClick={loadSchedules}
              className="h-8 px-4 text-xs bg-brand-primary text-white rounded-lg gap-2">
              <RefreshCw className="h-3 w-3" /> Retry
            </Button>
          </div>
        ) : (
          <div className="space-y-4 mt-3">

            {/* Step content */}
            {currentMeta && (
              <Card className="border border-border">
                <CardContent className="pt-4 pb-4 space-y-2.5">
                  <SectionHead
                    icon={currentMeta.icon}
                    label={currentMeta.name}
                    desc={
                      currentStep === 1
                        ? "Client-facing notifications and reminders"
                        : currentStep === 2
                          ? "Interest accrual and overdue loan penalties"
                          : "Daily, weekly and monthly reports emailed to you"
                    }
                  />
                  {currentStep === 3 ? (
                    reportForm
                      ? <ReportScheduleFields form={reportForm} setForm={setReportForm} saved={reports} />
                      : <p className="text-sm text-muted-foreground">Only admins can change report emails.</p>
                  ) : (
                    <>
                      <div className="grid gap-2.5 sm:grid-cols-2">
                        {currentTasks.map((task) => (
                          <TaskRow key={task.key} task={task} control={control} watch={watch} />
                        ))}
                      </div>
                      {currentStep === 2 && <RunOrder watch={watch} lastRuns={lastRuns} />}
                      <p className="text-[11px] text-muted-foreground pt-1">
                        {currentTasks.filter((t) => !!watch(`${t.key}_enabled`)).length} of {currentTasks.length} active
                      </p>
                    </>
                  )}
                </CardContent>
              </Card>
            )}

            {/* Save error */}
            {saveError && (
              <div className="flex items-start gap-2 rounded-xl bg-red-50 border border-red-100 px-4 py-3">
                <AlertCircle className="h-3.5 w-3.5 text-red-500 shrink-0 mt-0.5" />
                <p className="text-xs text-red-700">{saveError}</p>
              </div>
            )}

            {/* Navigation — outside form, all type="button" explicitly */}
            <div className="flex items-center justify-between pt-2 border-t border-border">
              <Button type="button" variant="outline" onClick={onClose} disabled={saving} className="h-9 text-sm">
                Cancel
              </Button>
              <div className="flex gap-2.5">
                {currentStep > 1 && (
                  <Button type="button" variant="outline" disabled={saving}
                    onClick={() => setCurrentStep((p) => Math.max(p - 1, 1))}
                    className="h-9 text-sm">
                    <ChevronLeft className="mr-1 h-4 w-4" /> Back
                  </Button>
                )}
                {currentStep < STEPS.length ? (
                  // ── Next: type="button", no form involvement ──────────────
                  <Button
                    type="button"
                    onClick={() => setCurrentStep((p) => Math.min(p + 1, STEPS.length))}
                    className="h-9 bg-brand-primary text-white hover:bg-brand-primary/90 text-sm px-5"
                  >
                    Next <ChevronRight className="ml-1 h-4 w-4" />
                  </Button>
                ) : (
                  // ── Save: uses react-hook-form handleSubmit directly ──────
                  <Button
                    type="button"
                    disabled={saving}
                    onClick={handleSubmit(doSave)}
                    className="h-9 bg-brand-primary text-white font-bold hover:bg-brand-primary/90 min-w-[150px] gap-2 text-sm"
                  >
                    {saving
                      ? <><Loader2 className="h-3.5 w-3.5 animate-spin" />Saving…</>
                      : <><CheckCircle className="h-3.5 w-3.5" />Save Schedules</>}
                  </Button>
                )}
              </div>
            </div>

          </div>
        )}
        </div>

      </DialogContent>
    </Dialog>
  );
};

export default AutomationsModal;