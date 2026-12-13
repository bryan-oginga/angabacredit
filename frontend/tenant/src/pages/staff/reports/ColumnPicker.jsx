/**
 * ColumnPicker.jsx
 *
 * "Columns" menu for report tables: show, hide and order columns. A report
 * opens on a short default set (so the table fits the screen) and the user
 * adds the rest from here. The choice is kept per report in this browser.
 *
 *   const cols = useColumnChoice("loan-book", ALL, DEFAULT_KEYS);
 *   cols.columns  → the column objects to render, in order
 *   cols.custom   → true once the user has made their own choice
 *   <ColumnPicker {...cols.pickerProps} />
 */

import { useEffect, useState } from "react";
import { ArrowDown, ArrowUp, Columns3, RotateCcw } from "lucide-react";
import {
  DropdownMenu, DropdownMenuTrigger, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuSeparator,
} from "@/components/ui/dropdown-menu";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

const storageKey = (report) => `lp.reportColumns.${report}`;
const load = (report) => {
  try { const v = JSON.parse(localStorage.getItem(storageKey(report)) || "null"); return Array.isArray(v) ? v : null; }
  catch { return null; }
};
const save = (report, keys) => {
  try { keys ? localStorage.setItem(storageKey(report), JSON.stringify(keys)) : localStorage.removeItem(storageKey(report)); }
  catch { /* storage blocked — the choice just won't persist */ }
};

/**
 * all:      [{key, label, ...}] every column the report can show
 * defaults: keys shown until the user picks (null/empty = all columns)
 */
export function useColumnChoice(report, all, defaults) {
  const [saved, setSaved] = useState(() => load(report));
  useEffect(() => { setSaved(load(report)); }, [report]);

  const exists = (k) => all.some((c) => c.key === k);
  // A saved choice may predate a column change — keep only keys that still exist.
  const savedKeys = saved ? saved.filter(exists) : [];
  const defaultKeys = (defaults || []).filter(exists);
  const custom = savedKeys.length > 0;
  const order = custom ? savedKeys : defaultKeys.length ? defaultKeys : all.map((c) => c.key);
  const columns = order.map((k) => all.find((c) => c.key === k));

  const choose = (keys) => { setSaved(keys); save(report, keys); };
  return {
    columns,
    custom,
    keys: order,
    pickerProps: { all, order, onChange: choose, canReset: custom },
  };
}

export function ColumnPicker({ all, order, onChange, canReset }) {
  if (all.length < 2) return null;
  const shown = new Set(order);
  // Shown columns first (in their order), then the hidden ones.
  const list = [...order.map((k) => all.find((c) => c.key === k)).filter(Boolean),
                ...all.filter((c) => !shown.has(c.key))];
  const toggle = (key) => {
    const next = shown.has(key) ? order.filter((k) => k !== key) : [...order, key];
    if (next.length) onChange(next);
  };
  const move = (key, dir) => {
    const i = order.indexOf(key), j = i + dir;
    if (i < 0 || j < 0 || j >= order.length) return;
    const next = [...order];
    [next[i], next[j]] = [next[j], next[i]];
    onChange(next);
  };
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button variant="outline" size="sm" className="h-8 gap-1.5 text-xs">
          <Columns3 className="h-3.5 w-3.5" /> Columns
          {order.length < all.length && <span className="text-muted-foreground">({order.length}/{all.length})</span>}
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-72 max-h-[60vh] overflow-y-auto">
        <DropdownMenuLabel className="text-xs font-normal text-muted-foreground">
          Tick the columns to show; arrows change their order.
        </DropdownMenuLabel>
        <DropdownMenuSeparator />
        <DropdownMenuItem onSelect={(e) => { e.preventDefault(); onChange(all.map((c) => c.key)); }}
                          className="gap-2 text-xs font-semibold">
          <Columns3 className="h-3.5 w-3.5" /> Show all columns
        </DropdownMenuItem>
        <DropdownMenuSeparator />
        {list.map((c) => (
          <DropdownMenuItem key={c.key} onSelect={(e) => e.preventDefault()} className="gap-2 text-xs">
            <input type="checkbox" checked={shown.has(c.key)} onChange={() => toggle(c.key)}
                   className="accent-brand-primary" aria-label={`Show ${c.label}`} />
            <span className={cn("flex-1 truncate cursor-pointer", !shown.has(c.key) && "text-muted-foreground")}
                  onClick={() => toggle(c.key)}>{c.label}</span>
            {shown.has(c.key) && <>
              <button type="button" aria-label="Move up" onClick={() => move(c.key, -1)}
                      className="text-muted-foreground hover:text-brand-primary"><ArrowUp className="h-3.5 w-3.5" /></button>
              <button type="button" aria-label="Move down" onClick={() => move(c.key, 1)}
                      className="text-muted-foreground hover:text-brand-primary"><ArrowDown className="h-3.5 w-3.5" /></button>
            </>}
          </DropdownMenuItem>
        ))}
        {canReset && <>
          <DropdownMenuSeparator />
          <DropdownMenuItem onSelect={() => onChange(null)} className="gap-2 text-xs">
            <RotateCcw className="h-3.5 w-3.5" /> Reset to default columns
          </DropdownMenuItem>
        </>}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
