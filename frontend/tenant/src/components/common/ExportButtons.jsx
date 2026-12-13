/**
 * Export actions as borderless file-type buttons:  [XLS Excel] [PDF PDF]
 *
 *   <ExportButtons excel={() => api.export("xlsx")} pdf={...} csv={...} />
 *
 * Pass a handler for each format you offer. A handler that returns a promise
 * shows a spinner on its own button until it settles; `busy={{ excel: true }}`
 * does the same for pages that track loading themselves. Sits on the filter
 * row — `ml-auto` (default) pushes it to the right end.
 */
import { useState } from "react";
import { Loader2, Printer, RefreshCw } from "lucide-react";
import { cn } from "@/lib/utils";

/* A document with a folded corner and a coloured format tag — reads as the
   file you'll get, the way file managers show xlsx / pdf files. */
function FileTypeIcon({ tag, color, className }) {
  return (
    <svg viewBox="0 0 24 24" className={cn("h-5 w-5 shrink-0", className)} aria-hidden>
      <path d="M6.5 1.75h7.25l5.5 5.5v13a2 2 0 0 1-2 2H6.5a2 2 0 0 1-2-2v-16.5a2 2 0 0 1 2-2z"
            className="fill-white stroke-slate-300 dark:fill-slate-800 dark:stroke-slate-600" strokeWidth="1.25" />
      <path d="M13.75 1.75v4a1.5 1.5 0 0 0 1.5 1.5h4" fill="none"
            className="stroke-slate-300 dark:stroke-slate-600" strokeWidth="1.25" />
      <rect x="1.5" y="11" width="15.5" height="7.5" rx="1.75" fill={color} />
      <text x="9.25" y="16.65" textAnchor="middle" fontSize="5.4" fontWeight="800"
            fontFamily="ui-sans-serif, system-ui, sans-serif" fill="#fff" letterSpacing="0.2">{tag}</text>
    </svg>
  );
}

const FORMATS = [
  { key: "excel", label: "Excel", title: "Download as Excel (.xlsx)", tag: "XLS", color: "#107C41" },
  { key: "pdf",   label: "PDF",   title: "Download as PDF",           tag: "PDF", color: "#E2231A" },
  { key: "csv",   label: "CSV",   title: "Download as CSV",           tag: "CSV", color: "#0F6CBD" },
  { key: "print", label: "Print", title: "Print" },
];

const BTN = "inline-flex h-9 items-center gap-1.5 rounded-lg px-2.5 text-xs font-semibold text-foreground/75 transition-colors hover:bg-muted hover:text-foreground disabled:pointer-events-none disabled:opacity-45 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-primary/40";

export default function ExportButtons({ busy = {}, disabled = false, labels = {}, className, onRefresh, refreshing = false, ...handlers }) {
  const [running, setRunning] = useState({});
  const offered = FORMATS.filter((f) => typeof handlers[f.key] === "function");
  if (offered.length === 0 && !onRefresh) return null;

  const run = async (key) => {
    const out = handlers[key]();
    if (!out || typeof out.then !== "function") return;
    setRunning((r) => ({ ...r, [key]: true }));
    try { await out; } finally { setRunning((r) => ({ ...r, [key]: false })); }
  };

  return (
    <div className={cn("flex shrink-0 items-center gap-0.5 sm:ml-auto", className)} role="group" aria-label="Export">
      {offered.map(({ key, label, title, tag, color }) => {
        const loading = !!(busy[key] || running[key]);
        return (
          <button key={key} type="button" title={title} onClick={() => run(key)}
                  disabled={disabled || loading} className={BTN}>
            {loading
              ? <Loader2 className="h-5 w-5 shrink-0 animate-spin text-muted-foreground" />
              : tag
                ? <FileTypeIcon tag={tag} color={color} />
                : <Printer className="h-4 w-4 shrink-0 text-muted-foreground" />}
            {labels[key] ?? label}
          </button>
        );
      })}
      {onRefresh && (
        <button type="button" title="Refresh" aria-label="Refresh" onClick={onRefresh} disabled={refreshing}
                className={cn(BTN, "w-9 justify-center px-0")}>
          <RefreshCw className={cn("h-4 w-4 text-muted-foreground", refreshing && "animate-spin")} />
        </button>
      )}
    </div>
  );
}
