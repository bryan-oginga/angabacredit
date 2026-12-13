/**
 * pages/staff/audits/ActivityLog.jsx — /audit/activity
 *
 * Who did what, when — in plain language, with before → after values.
 * Business admins and auditors. Read-only: entries can't be edited or deleted.
 */
import { useEffect, useState } from "react";
import { Loader2, Lock, Search } from "lucide-react";
import ExportButtons from "@/components/common/ExportButtons";
import ActivityService from "@/services/api/ActivityService";
import ActivityTimeline from "@/components/activity/ActivityTimeline";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";

const selectCls = "h-9 rounded-md border border-input bg-background px-2 text-sm";

export default function ActivityLog() {
  const [filters, setFilters] = useState({ q: "", area: "", actor: "", date_from: "", date_to: "" });
  const [page, setPage] = useState(1);
  const [data, setData] = useState(null);
  const [options, setOptions] = useState({ results: [], areas: [] });
  const [exporting, setExporting] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => {
    ActivityService.actors().then(setOptions).catch(() => {});
  }, []);

  const params = Object.fromEntries(Object.entries(filters).filter(([, v]) => v));

  useEffect(() => {
    setData(null);
    setError(null);
    const t = setTimeout(() => {
      ActivityService.list({ ...params, page })
        .then(setData)
        .catch((e) => { setError(e?.response?.status === 403 ? "Only business admins and auditors can see the activity log." : "Couldn't load the activity log."); setData({ results: [], count: 0 }); });
    }, 250);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [JSON.stringify(params), page]);

  const set = (key) => (e) => { setFilters((f) => ({ ...f, [key]: e.target.value })); setPage(1); };

  const exportCsv = async () => {
    setExporting(true);
    try { await ActivityService.exportCsv(params); } finally { setExporting(false); }
  };

  const pages = data ? Math.max(1, Math.ceil(data.count / 50)) : 1;

  return (
    <div className="min-h-screen bg-background p-6">
      <div className="max-w-6xl mx-auto space-y-6">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
          <div>
            <h1 className="text-2xl font-bold text-brand-primary dark:text-brand-secondary tracking-tight">Activity Log</h1>
            <p className="text-sm text-muted-foreground mt-1">Who did what, and when — across clients, loans, staff, settings and money.</p>
          </div>
        </div>

        <Card className="border border-border shadow-sm p-4">
          <div className="grid gap-3 md:grid-cols-[1fr_auto_auto_auto_auto_auto]">
            <div className="relative">
              <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground pointer-events-none" />
              <Input value={filters.q} onChange={set("q")} placeholder="Search — a name, loan ref, phone…" className="pl-9" />
            </div>
            <select value={filters.actor} onChange={set("actor")} className={selectCls}>
              <option value="">Everyone</option>
              <option value="system">System &amp; payments</option>
              {options.results.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </select>
            <select value={filters.area} onChange={set("area")} className={selectCls}>
              <option value="">All areas</option>
              {options.areas.map((a) => <option key={a.value} value={a.value}>{a.label}</option>)}
            </select>
            <Input type="date" value={filters.date_from} onChange={set("date_from")} className="h-9" aria-label="From" />
            <Input type="date" value={filters.date_to} onChange={set("date_to")} className="h-9" aria-label="To" />
            <ExportButtons csv={exportCsv} busy={{ csv: exporting }} className="sm:ml-0" />
          </div>
        </Card>

        <Card className="border border-border shadow-sm overflow-hidden">
          {data === null ? (
            <div className="flex justify-center py-16"><Loader2 className="h-6 w-6 animate-spin text-brand-primary" /></div>
          ) : error ? (
            <p className="px-4 py-12 text-center text-sm text-red-600">{error}</p>
          ) : (
            <ActivityTimeline items={data.results} empty="No activity matches these filters." />
          )}
          {data && data.count > 50 && (
            <div className="flex items-center justify-between border-t border-border px-4 py-3 text-sm">
              <span className="text-muted-foreground">{data.count.toLocaleString()} entries</span>
              <div className="flex items-center gap-2">
                <Button variant="outline" size="sm" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>Newer</Button>
                <span className="text-muted-foreground">Page {page} of {pages}</span>
                <Button variant="outline" size="sm" disabled={!data.next} onClick={() => setPage((p) => p + 1)}>Older</Button>
              </div>
            </div>
          )}
        </Card>

        <p className="flex items-center gap-2 text-xs text-muted-foreground">
          <Lock className="h-3.5 w-3.5" />
          Entries can't be edited or deleted — not even by an admin. Passwords, PINs and API keys are never shown.
        </p>
      </div>
    </div>
  );
}
