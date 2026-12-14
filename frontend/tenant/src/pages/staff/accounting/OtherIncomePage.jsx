/**
 * Other income — money from outside lending: insurance commission, loan
 * brokerage fees, sales commission… Each income type is its own line on the
 * P&L; recording one posts it to the books straight away (no debit/credit
 * to think about). Backend: expenses/api/views/other_income_views.py.
 */
import { useCallback, useEffect, useState } from "react";
import ExportButtons from "@/components/common/ExportButtons";
import { exportTable } from "@/lib/exportTable";
import OtherIncomeService from "@/services/api/OtherIncomeService";
import { useCurrency } from "@/hooks/useCurrency";
import { usePermissions } from "@/hooks/permissions/usePermissions";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter,
} from "@/components/ui/dialog";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Check, Plus, Search, RefreshCw, Loader2, Pencil, Trash2, ChevronLeft, ChevronRight } from "lucide-react";
import { HEAD_ROW } from "@/pages/staff/reports/ReportUI";
import { cn } from "@/lib/utils";
import { presetPillClass } from "@/components/common/presetPill";

const todayISO = () => new Date().toLocaleDateString("en-CA");
const shiftISO = (days) => { const d = new Date(); d.setDate(d.getDate() + days); return d.toLocaleDateString("en-CA"); };
const monthStartISO = () => { const d = new Date(); d.setDate(1); return d.toLocaleDateString("en-CA"); };
const PRESETS = [
  { key: "month", label: "This month", from: monthStartISO, to: todayISO },
  { key: "30", label: "Last 30 days", from: () => shiftISO(-29), to: todayISO },
  { key: "year", label: "This year", from: () => `${new Date().getFullYear()}-01-01`, to: todayISO },
  { key: "all", label: "All time", from: () => "", to: () => "" },
];
const INTO = [["MPESA", "MTN Mobile Money"], ["AIRTEL", "Airtel Money"], ["BANK", "Bank"], ["CASH", "Cash"]];
const EMPTY = { category: "", amount: "", received_on: todayISO(), received_into: "MPESA", reference: "", description: "" };
const field = "h-9 w-full rounded-md border border-input bg-background px-3 text-sm focus:outline-none focus:ring-2 focus:ring-brand-primary/20";

function IncomeDialog({ open, onOpenChange, initial, categories, onCategoryAdded, onSaved }) {
  const [form, setForm] = useState(EMPTY);
  const [newCat, setNewCat] = useState("");
  const [adding, setAdding] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    if (open) { setForm(initial ? { ...EMPTY, ...initial, category: String(initial.category) } : EMPTY); setError(""); setNewCat(""); }
  }, [open, initial]);
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));

  const addCategory = async () => {
    if (!newCat.trim()) return;
    setAdding(true); setError("");
    try {
      const cat = await OtherIncomeService.addCategory({ name: newCat.trim() });
      onCategoryAdded(cat);
      setForm((f) => ({ ...f, category: String(cat.id) }));
      setNewCat("");
    } catch (e) {
      const d = e.response?.data || {};
      setError(d.detail || d.name?.[0] || (e.response?.status === 403 ? "You don't have permission to add income types." : "Could not add that income type."));
    } finally { setAdding(false); }
  };

  const save = async () => {
    setSaving(true); setError("");
    try {
      const payload = { ...form, category: Number(form.category) };
      if (initial?.id) await OtherIncomeService.update(initial.id, payload);
      else await OtherIncomeService.add(payload);
      onSaved(); onOpenChange(false);
    } catch (e) {
      const d = e.response?.data || {};
      setError(d.detail || d.amount?.[0] || d.category?.[0] || d.received_on?.[0] || "Could not save.");
    } finally { setSaving(false); }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>
            {initial?.id ? "Edit income" : "Record income"}
          </DialogTitle>
          <DialogDescription>Money received from outside lending. It goes straight into your books as income.</DialogDescription>
        </DialogHeader>
        <div className="grid gap-3 sm:grid-cols-2">
          <label className="space-y-1 text-xs sm:col-span-2">
            <span className="font-medium text-foreground">Income type</span>
            <select className={field} value={form.category} onChange={set("category")}>
              <option value="">Choose…</option>
              {categories.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
            </select>
          </label>
          <div className="flex items-end gap-2 sm:col-span-2">
            <label className="flex-1 space-y-1 text-xs">
              <span className="font-medium text-muted-foreground">Or add a new income type</span>
              <Input value={newCat} onChange={(e) => setNewCat(e.target.value)} placeholder="e.g. Insurance Commission" className="h-9" />
            </label>
            <button type="button" onClick={addCategory} disabled={!newCat.trim() || adding}
                    className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-brand-primary/40 bg-brand-primary/5 px-3.5 text-xs font-semibold text-brand-primary transition-colors hover:bg-brand-primary hover:text-white disabled:cursor-not-allowed disabled:opacity-40 disabled:hover:bg-brand-primary/5 disabled:hover:text-brand-primary dark:text-brand-secondary">
              {adding ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Plus className="h-3.5 w-3.5" />} Add type
            </button>
          </div>
          <label className="space-y-1 text-xs">
            <span className="font-medium text-foreground">Amount</span>
            <Input inputMode="decimal" value={form.amount} onChange={set("amount")} className="h-9" placeholder="0.00" />
          </label>
          <label className="space-y-1 text-xs">
            <span className="font-medium text-foreground">Date received</span>
            <input type="date" className={field} value={form.received_on} max={todayISO()} onChange={set("received_on")} />
          </label>
          <div className="space-y-1 text-xs sm:col-span-2">
            <span className="font-medium text-foreground">Received into</span>
            <div className="inline-flex w-full rounded-lg border border-border bg-background p-0.5">
              {INTO.map(([k, l]) => (
                <button key={k} type="button" onClick={() => setForm((f) => ({ ...f, received_into: k }))}
                        className={cn("flex-1 rounded-md px-3 py-1.5 text-xs font-medium transition-colors",
                          form.received_into === k ? "bg-brand-primary text-white shadow-sm" : "text-muted-foreground hover:text-foreground")}>
                  {l}
                </button>
              ))}
            </div>
          </div>
          <label className="space-y-1 text-xs">
            <span className="font-medium text-foreground">Reference</span>
            <Input value={form.reference} onChange={set("reference")} className="h-9" placeholder="Transaction code / bank ref" />
          </label>
          <label className="space-y-1 text-xs">
            <span className="font-medium text-foreground">Note</span>
            <Input value={form.description} onChange={set("description")} className="h-9" placeholder="e.g. Jubilee, November" />
          </label>
        </div>
        {error && <p className="text-xs text-red-600">{error}</p>}
        <DialogFooter className="gap-2 border-t border-border pt-4 sm:gap-2">
          <button type="button" onClick={() => onOpenChange(false)}
                  className="h-10 rounded-lg px-5 text-sm font-medium text-muted-foreground transition-colors hover:bg-muted hover:text-foreground">
            Cancel
          </button>
          <button type="button" onClick={save} disabled={saving || !form.category || !form.amount}
                  className="inline-flex h-10 items-center justify-center gap-2 rounded-lg bg-brand-primary px-6 text-sm font-semibold text-white shadow-sm transition-all hover:shadow-md hover:brightness-110 active:scale-[0.98] disabled:cursor-not-allowed disabled:opacity-45 disabled:shadow-none disabled:hover:brightness-100">
            {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : <Check className="h-4 w-4" />}
            {initial?.id ? "Save changes" : "Record income"}
          </button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

export default function OtherIncomePage() {
  const { fmt } = useCurrency();
  const { hasPermission } = usePermissions();
  const canAdd = hasPermission("expenses.add");
  const canEdit = hasPermission("expenses.change");
  const canDelete = hasPermission("expenses.delete");

  const [categories, setCategories] = useState([]);
  const [rows, setRows] = useState([]);
  const [count, setCount] = useState(0);
  const [page, setPage] = useState(1);
  const [stats, setStats] = useState(null);
  const [loading, setLoading] = useState(true);
  const [preset, setPreset] = useState("month");
  const [range, setRange] = useState({ from: monthStartISO(), to: todayISO() });
  const [category, setCategory] = useState("");
  const [search, setSearch] = useState("");
  const [dialog, setDialog] = useState(null);   // null | {} (new) | income (edit)
  const [deleting, setDeleting] = useState(null);

  const params = { ...(range.from && { start_date: range.from }), ...(range.to && { end_date: range.to }),
                   ...(category && { category }), ...(search && { search }) };
  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [list, st] = await Promise.all([OtherIncomeService.list({ ...params, page }), OtherIncomeService.stats(params)]);
      setRows(list.results ?? list); setCount(list.count ?? (list.results ?? list).length); setStats(st);
    } finally { setLoading(false); }
  }, [JSON.stringify(params), page]);  // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => { OtherIncomeService.listCategories().then(setCategories).catch(() => setCategories([])); }, []);
  useEffect(() => { load(); }, [load]);
  useEffect(() => { setPage(1); }, [range, category, search]);

  const remove = async (row) => {
    setDeleting(row.id);
    try { await OtherIncomeService.remove(row.id); load(); } finally { setDeleting(null); }
  };
  const pages = Math.max(1, Math.ceil(count / 20));

  // Every row for the current filters, not just this page.
  const runExport = async (format) => {
    const all = await OtherIncomeService.list({ ...params, page: 1, page_size: 100000 });
    const typeName = categories.find((c) => String(c.id) === String(category))?.name;
    await exportTable(format, {
      title: "Other Income", name: "other-income", rows: all.results ?? all,
      meta: [`${range.from || "…"} to ${range.to || "…"}`, typeName ? `Income type: ${typeName}` : ""],
      columns: [
        { header: "Date", value: (r) => r.received_on },
        { header: "Income type", value: (r) => r.category_name },
        { header: "Amount", value: (r) => Number(r.amount), numeric: true },
        { header: "Received into", value: (r) => r.received_into_label },
        { header: "Reference", value: (r) => r.reference },
        { header: "Note", value: (r) => r.description },
        { header: "Recorded by", value: (r) => r.recorded_by },
      ],
    });
  };

  return (
    <div className="py-6 px-4 sm:px-6 lg:px-16 xl:px-28 space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-foreground">Other Income</h1>
          <p className="text-sm text-muted-foreground">Income from outside lending, such as commissions and brokerage fees. Each type is its own line on your Profit &amp; Loss.</p>
        </div>
        <div className="flex items-center gap-2">
          <ExportButtons excel={() => runExport("xlsx")} pdf={() => runExport("pdf")} />
          <Button variant="outline" size="sm" onClick={load} className="gap-1.5"><RefreshCw className="h-4 w-4" /> Refresh</Button>
          {canAdd && <Button size="sm" onClick={() => setDialog({})} className="gap-1.5"><Plus className="h-4 w-4" /> Record income</Button>}
        </div>
      </div>

      <div className="grid gap-3 sm:grid-cols-3">
        <div className="rounded-xl border border-border bg-card px-4 py-3">
          <p className="text-[11px] font-bold uppercase tracking-wider text-muted-foreground">Total received</p>
          <p className="text-xl font-bold text-brand-primary">{fmt(stats?.total_amount || 0)}</p>
        </div>
        <div className="rounded-xl border border-border bg-card px-4 py-3">
          <p className="text-[11px] font-bold uppercase tracking-wider text-muted-foreground">Entries</p>
          <p className="text-xl font-bold text-foreground">{stats?.entries ?? 0}</p>
        </div>
        <div className="rounded-xl border border-border bg-card px-4 py-3">
          <p className="text-[11px] font-bold uppercase tracking-wider text-muted-foreground">By type</p>
          <div className="mt-1 space-y-0.5 text-xs">
            {(stats?.by_category || []).slice(0, 3).map((c) => (
              <div key={c.category} className="flex justify-between gap-2"><span className="truncate text-muted-foreground">{c.category}</span><span className="font-semibold">{fmt(c.total)}</span></div>
            ))}
            {!stats?.by_category?.length && <span className="text-muted-foreground">Nothing yet</span>}
          </div>
        </div>
      </div>

      <Card className="border border-border shadow-sm">
        <CardHeader className="pb-3 border-b border-border bg-muted/60">
          <div className="flex flex-wrap items-center gap-2">
            <div className="flex flex-wrap gap-1.5">
              {PRESETS.map((p) => (
                <button key={p.key} type="button" onClick={() => { setPreset(p.key); setRange({ from: p.from(), to: p.to() }); }}
                        className={presetPillClass(preset === p.key)}>
                  {p.label}
                </button>
              ))}
            </div>
            <input type="date" aria-label="From" value={range.from} className="h-8 rounded-md border border-input bg-background px-2 text-xs"
                   onChange={(e) => { setPreset("custom"); setRange((r) => ({ ...r, from: e.target.value })); }} />
            <span className="text-xs text-muted-foreground">to</span>
            <input type="date" aria-label="To" value={range.to} className="h-8 rounded-md border border-input bg-background px-2 text-xs"
                   onChange={(e) => { setPreset("custom"); setRange((r) => ({ ...r, to: e.target.value })); }} />
            <select value={category} onChange={(e) => setCategory(e.target.value)} className="h-8 rounded-md border border-input bg-background px-2 text-xs">
              <option value="">All income types</option>
              {categories.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
            </select>
            <div className="relative ml-auto">
              <Search className="absolute left-2.5 top-1/2 -translate-y-1/2 h-3.5 w-3.5 text-muted-foreground" />
              <Input placeholder="Search note, reference…" value={search} onChange={(e) => setSearch(e.target.value)} className="h-8 w-52 pl-8 text-xs" />
            </div>
          </div>
        </CardHeader>
        <CardContent className="p-0">
          {loading ? (
            <div className="flex justify-center py-12"><Loader2 className="h-5 w-5 animate-spin text-muted-foreground" /></div>
          ) : rows.length === 0 ? (
            <div className="py-12 text-center">
              <p className="text-sm font-medium text-foreground">No income recorded for this period</p>
              <p className="text-xs text-muted-foreground">Record commissions, brokerage fees and other income here.</p>
            </div>
          ) : (
            <Table>
              <TableHeader>
                <TableRow className={HEAD_ROW}>
                  <TableHead>Date</TableHead><TableHead>Income type</TableHead><TableHead className="text-right">Amount</TableHead>
                  <TableHead>Received into</TableHead><TableHead>Reference</TableHead><TableHead>Note</TableHead>
                  <TableHead>Recorded by</TableHead><TableHead />
                </TableRow>
              </TableHeader>
              <TableBody>
                {rows.map((r) => (
                  <TableRow key={r.id}>
                    <TableCell className="whitespace-nowrap text-sm">{new Date(r.received_on).toLocaleDateString()}</TableCell>
                    <TableCell className="text-sm font-medium">{r.category_name}</TableCell>
                    <TableCell className="text-right text-sm font-semibold">{fmt(r.amount)}</TableCell>
                    <TableCell className="text-sm">{r.received_into_label}</TableCell>
                    <TableCell className="font-dm-mono text-xs">{r.reference || "—"}</TableCell>
                    <TableCell className="max-w-[220px] truncate text-sm text-muted-foreground">{r.description || "—"}</TableCell>
                    <TableCell className="text-xs text-muted-foreground">{r.recorded_by || "—"}</TableCell>
                    <TableCell className="whitespace-nowrap text-right">
                      {canEdit && <button onClick={() => setDialog(r)} aria-label="Edit" className="p-1 text-muted-foreground hover:text-foreground"><Pencil className="h-4 w-4" /></button>}
                      {canDelete && (
                        <button onClick={() => remove(r)} aria-label="Delete" disabled={deleting === r.id} className="p-1 text-muted-foreground hover:text-red-600">
                          {deleting === r.id ? <Loader2 className="h-4 w-4 animate-spin" /> : <Trash2 className="h-4 w-4" />}
                        </button>
                      )}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
          {count > 20 && (
            <div className="flex items-center justify-end gap-2 border-t border-border px-4 py-2 text-xs text-muted-foreground">
              Page {page} of {pages}
              <Button variant="outline" size="sm" className="h-7 w-7 p-0" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}><ChevronLeft className="h-4 w-4" /></Button>
              <Button variant="outline" size="sm" className="h-7 w-7 p-0" disabled={page >= pages} onClick={() => setPage((p) => p + 1)}><ChevronRight className="h-4 w-4" /></Button>
            </div>
          )}
        </CardContent>
      </Card>

      <IncomeDialog open={dialog !== null} onOpenChange={(o) => !o && setDialog(null)} initial={dialog?.id ? dialog : null}
                    categories={categories} onCategoryAdded={(c) => setCategories((cs) => [...cs, c].sort((a, b) => a.name.localeCompare(b.name)))}
                    onSaved={load} />
    </div>
  );
}
