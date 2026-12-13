/**
 * The Activity Log's rows — used full-page (Audit Trail → Activity Log) and as
 * the History card on a client or loan page.
 */
import { useState } from "react";
import { ChevronDown, Cpu, Globe, User } from "lucide-react";
import { cn } from "@/lib/utils";

export const fmtWhen = (d) =>
  new Date(d).toLocaleString("en-KE", { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });

// Area labels: coloured text, no pill background.
const AREA_TONE = {
  client: "text-blue-700 dark:text-blue-300",
  loan: "text-brand-primary dark:text-brand-secondary",
  reconciliation: "text-amber-700 dark:text-amber-300",
  access: "text-muted-foreground",
  settings: "text-purple-700 dark:text-purple-300",
  integration: "text-purple-700 dark:text-purple-300",
};

function Avatar({ system }) {
  return (
    <span className={cn("flex h-5 w-5 shrink-0 items-center justify-center mt-0.5",
      system ? "text-muted-foreground" : "text-brand-primary dark:text-brand-secondary")}>
      {system ? <Cpu className="h-4 w-4" /> : <User className="h-4 w-4" />}
    </span>
  );
}

function Row({ item, showArea }) {
  const [open, setOpen] = useState(false);
  const hasChanges = item.changes?.length > 0;
  const system = item.actor_id === null;
  const failed = item.action?.endsWith("_failed");
  return (
    <li className="flex gap-3 px-4 py-3">
      <Avatar system={system} />
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
          <span className="text-sm font-semibold text-foreground">{item.actor}</span>
          {item.role && <span className="text-xs text-muted-foreground">{item.role}</span>}
          <span className="ml-auto whitespace-nowrap text-xs text-muted-foreground">{fmtWhen(item.at)}</span>
        </div>
        <p className={cn("mt-0.5 text-sm", failed ? "text-red-600 dark:text-red-400" : "text-foreground")}>{item.summary}</p>
        <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
          {showArea && (
            <span className={cn("font-semibold", AREA_TONE[item.area] || "text-muted-foreground")}>
              {item.area_label}
            </span>
          )}
          {item.ip && <span className="inline-flex items-center gap-1"><Globe className="h-3 w-3" />{item.ip}</span>}
          {hasChanges && (
            <button type="button" onClick={() => setOpen((o) => !o)}
              className="inline-flex items-center gap-0.5 font-medium text-brand-primary hover:underline">
              {open ? "Hide" : "Show"} {item.changes.length} change{item.changes.length === 1 ? "" : "s"}
              <ChevronDown className={cn("h-3 w-3 transition-transform", open && "rotate-180")} />
            </button>
          )}
        </div>
        {open && hasChanges && (
          <div className="mt-2 overflow-x-auto rounded-lg border border-border">
            <table className="w-full text-xs">
              <thead className="bg-muted/40">
                <tr>
                  <th className="px-3 py-1.5 text-left font-medium text-muted-foreground">Field</th>
                  <th className="px-3 py-1.5 text-left font-medium text-muted-foreground">Before</th>
                  <th className="px-3 py-1.5 text-left font-medium text-muted-foreground">After</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {item.changes.map((c) => (
                  <tr key={c.field}>
                    <td className="px-3 py-1.5 font-medium text-foreground">{c.label}</td>
                    <td className="px-3 py-1.5 text-muted-foreground line-through decoration-muted-foreground/40">{c.old}</td>
                    <td className="px-3 py-1.5 text-foreground">{c.new}{c.masked && <span className="ml-1 text-muted-foreground">(hidden)</span>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </li>
  );
}

export default function ActivityTimeline({ items, showArea = true, empty = "Nothing recorded yet." }) {
  if (!items?.length) {
    return <p className="px-4 py-10 text-center text-sm text-muted-foreground">{empty}</p>;
  }
  return (
    <ul className="divide-y divide-border">
      {items.map((item) => <Row key={item.id} item={item} showArea={showArea} />)}
    </ul>
  );
}
