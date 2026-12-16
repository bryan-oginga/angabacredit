import { useState } from "react";
import {
  addMonths, addYears, eachDayOfInterval, endOfMonth, endOfWeek, format, isSameDay, isSameMonth,
  isToday, parseISO, setYear as withYear, startOfMonth, startOfWeek, subYears,
} from "date-fns";
import { CalendarDays, ChevronDown, ChevronLeft, ChevronRight, X } from "lucide-react";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { cn } from "@/lib/utils";

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const YEARS_PER_PAGE = 12;

/* Brand-styled date picker. `value` and `onChange` use "yyyy-MM-dd" strings
   (empty string for no date), the same as a native <input type="date">.
   Click the month name to jump by year and month. `max` ("yyyy-MM-dd") blocks
   later dates; `birthDate` starts an empty picker on the year list. */
export function DatePicker({ value, onChange, placeholder = "Pick a date", className, max, birthDate = false, clearable = true }) {
  const selected = value ? parseISO(value) : null;
  const initialMonth = () => selected || (birthDate ? subYears(new Date(), 30) : new Date());
  const [open, setOpen] = useState(false);
  const [month, setMonth] = useState(initialMonth);
  const [view, setView] = useState("days"); // days | months | years

  const days = eachDayOfInterval({
    start: startOfWeek(startOfMonth(month)),
    end: endOfWeek(endOfMonth(month)),
  });
  const year = month.getFullYear();
  const firstYear = year - (year % YEARS_PER_PAGE);

  const pick = (d) => { onChange(format(d, "yyyy-MM-dd")); setOpen(false); };
  const step = (n) => setMonth(
    view === "days" ? addMonths(month, n) : addYears(month, view === "months" ? n : n * YEARS_PER_PAGE),
  );
  const title = view === "days" ? format(month, "MMMM yyyy")
    : view === "months" ? String(year) : `${firstYear} – ${firstYear + YEARS_PER_PAGE - 1}`;
  const cell = (active) => cn(
    "rounded-md text-xs transition-colors disabled:pointer-events-none disabled:opacity-30",
    active ? "bg-brand-primary font-semibold text-white" : "hover:bg-brand-primary/10",
  );

  const handleOpen = (o) => {
    setOpen(o);
    if (o) { setMonth(initialMonth()); setView(birthDate && !selected ? "years" : "days"); }
  };

  return (
    <Popover open={open} onOpenChange={handleOpen}>
      <PopoverTrigger asChild>
        <button type="button"
          className={cn(
            "flex h-9 w-full items-center gap-2 rounded-md border border-input bg-background px-3 text-left text-sm",
            "hover:border-brand-primary/40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-primary/30",
            className,
          )}>
          <CalendarDays className="h-3.5 w-3.5 shrink-0 text-brand-primary dark:text-brand-secondary" />
          <span className={cn("flex-1 truncate", !selected && "text-muted-foreground")}>
            {selected ? format(selected, "d MMM yyyy") : placeholder}
          </span>
          {selected && clearable && (
            <X className="h-3.5 w-3.5 shrink-0 text-muted-foreground hover:text-foreground"
              onClick={(e) => { e.stopPropagation(); onChange(""); }} />
          )}
        </button>
      </PopoverTrigger>
      <PopoverContent align="start" className="w-64 p-3">
        <div className="mb-2 flex items-center justify-between">
          <button type="button" aria-label="Previous" className="rounded-md p-1 hover:bg-muted" onClick={() => step(-1)}>
            <ChevronLeft className="h-4 w-4" />
          </button>
          <button type="button" className="flex items-center gap-1 rounded-md px-2 py-1 text-sm font-semibold hover:bg-muted"
            onClick={() => setView(view === "days" ? "years" : "days")}>
            {title}
            <ChevronDown className={cn("h-3.5 w-3.5 text-muted-foreground transition-transform", view !== "days" && "rotate-180")} />
          </button>
          <button type="button" aria-label="Next" className="rounded-md p-1 hover:bg-muted" onClick={() => step(1)}>
            <ChevronRight className="h-4 w-4" />
          </button>
        </div>
        {view === "years" && (
          <div className="grid grid-cols-3 gap-1">
            {Array.from({ length: YEARS_PER_PAGE }, (_, n) => firstYear + n).map((y) => (
              <button key={y} type="button" disabled={Boolean(max) && `${y}` > max.slice(0, 4)}
                className={cn("h-10", cell(selected?.getFullYear() === y))}
                onClick={() => { setMonth(withYear(month, y)); setView("months"); }}>
                {y}
              </button>
            ))}
          </div>
        )}
        {view === "months" && (
          <div className="grid grid-cols-3 gap-1">
            {MONTHS.map((m, n) => (
              <button key={m} type="button" disabled={Boolean(max) && `${year}-${String(n + 1).padStart(2, "0")}` > max.slice(0, 7)}
                className={cn("h-10", cell(selected && isSameMonth(selected, new Date(year, n, 1))))}
                onClick={() => { setMonth(new Date(year, n, 1)); setView("days"); }}>
                {m}
              </button>
            ))}
          </div>
        )}
        {view === "days" && (
          <div className="grid grid-cols-7 gap-0.5 text-center">
            {["Su", "Mo", "Tu", "We", "Th", "Fr", "Sa"].map((d) => (
              <span key={d} className="py-1 text-[10px] font-semibold capitalize text-muted-foreground">{d}</span>
            ))}
            {days.map((d) => {
              const active = selected && isSameDay(d, selected);
              return (
                <button key={d.toISOString()} type="button" onClick={() => pick(d)}
                  disabled={Boolean(max) && format(d, "yyyy-MM-dd") > max}
                  className={cn(
                    "h-8", cell(active),
                    !active && !isSameMonth(d, month) && "text-muted-foreground/50",
                    !active && isToday(d) && "font-bold text-brand-primary ring-1 ring-brand-secondary",
                  )}>
                  {format(d, "d")}
                </button>
              );
            })}
          </div>
        )}
      </PopoverContent>
    </Popover>
  );
}

/* Month picker in the same style. `value` and `onChange` use "yyyy-MM" strings,
   the same as a native <input type="month">. */
export function MonthPicker({ value, onChange, placeholder = "Any month", className }) {
  const selected = value ? parseISO(`${value}-01`) : null;
  const [open, setOpen] = useState(false);
  const [year, setYear] = useState((selected || new Date()).getFullYear());

  return (
    <Popover open={open} onOpenChange={(o) => { setOpen(o); if (o) setYear((selected || new Date()).getFullYear()); }}>
      <PopoverTrigger asChild>
        <button type="button"
          className={cn(
            "flex h-9 w-full items-center gap-2 rounded-md border border-input bg-background px-3 text-left text-sm",
            "hover:border-brand-primary/40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-primary/30",
            className,
          )}>
          <CalendarDays className="h-3.5 w-3.5 shrink-0 text-brand-primary" />
          <span className={cn("flex-1 truncate", !selected && "text-muted-foreground")}>
            {selected ? format(selected, "MMMM yyyy") : placeholder}
          </span>
          {selected && (
            <X className="h-3.5 w-3.5 shrink-0 text-muted-foreground hover:text-foreground"
              onClick={(e) => { e.stopPropagation(); onChange(""); }} />
          )}
        </button>
      </PopoverTrigger>
      <PopoverContent align="end" className="w-60 p-3">
        <div className="mb-2 flex items-center justify-between">
          <button type="button" className="rounded-md p-1 hover:bg-muted" onClick={() => setYear(year - 1)}>
            <ChevronLeft className="h-4 w-4" />
          </button>
          <p className="text-sm font-semibold">{year}</p>
          <button type="button" className="rounded-md p-1 hover:bg-muted" onClick={() => setYear(year + 1)}>
            <ChevronRight className="h-4 w-4" />
          </button>
        </div>
        <div className="grid grid-cols-3 gap-1">
          {MONTHS.map((m, i) => {
            const key = `${year}-${String(i + 1).padStart(2, "0")}`;
            const isSel = key === value;
            const now = new Date();
            const isNow = year === now.getFullYear() && i === now.getMonth();
            return (
              <button key={m} type="button" onClick={() => { onChange(key); setOpen(false); }}
                className={cn(
                  "h-9 rounded-md text-xs transition-colors",
                  isSel ? "bg-brand-primary font-semibold text-white" : "hover:bg-brand-primary/10",
                  isNow && !isSel && "font-bold text-brand-primary ring-1 ring-brand-secondary",
                )}>
                {m}
              </button>
            );
          })}
        </div>
      </PopoverContent>
    </Popover>
  );
}
