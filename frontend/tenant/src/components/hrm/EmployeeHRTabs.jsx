// HR tabs on an employee's page (Payroll → Employees → one person):
// leave, documents, performance reviews and disciplinary records.
import React, { useCallback, useEffect, useState } from "react";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { CheckCircle2, ExternalLink, Loader2, Pencil, Plus, Star, Trash2, X } from "lucide-react";
import HrService from "@/services/api/HrService";
import {
  BalanceTable, DecideDialog, ErrorLine, LeaveDialog, Loading, StatusPill, brandButton, dateRange, days, errText,
  headRow, selectClass, shortDate, today,
} from "@/components/hrm/HrParts";

const YEARS = (() => { const y = new Date().getFullYear(); return [y + 1, y, y - 1, y - 2]; })();

function useOptions() {
  const [options, setOptions] = useState(null);
  useEffect(() => { HrService.options().then(setOptions).catch(() => setOptions(null)); }, []);
  return options;
}

// ─── Leave ───────────────────────────────────────────────────────────────────

function AdjustDialog({ employee, leaveTypes, year, onClose, onSaved }) {
  const [form, setForm] = useState({ leave_type: leaveTypes[0]?.id || "", year, days: "", note: "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));
  const submit = async (e) => {
    e.preventDefault(); setBusy(true); setError(null);
    try { await HrService.addAdjustment(employee.id, form); onSaved(); }
    catch (err) { setError(errText(err)); setBusy(false); }
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-w-md">
        <DialogHeader>
          <DialogTitle>Adjust leave balance</DialogTitle>
          <DialogDescription>Add days (e.g. carried over from before the system, worked a holiday) or take them off (negative).</DialogDescription>
        </DialogHeader>
        <form onSubmit={submit} className="space-y-3">
          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1.5"><Label>Leave type</Label>
              <select className={selectClass} value={form.leave_type} onChange={set("leave_type")}>
                {leaveTypes.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
              </select></div>
            <div className="space-y-1.5"><Label>Year</Label>
              <select className={selectClass} value={form.year} onChange={set("year")}>
                {YEARS.map((y) => <option key={y} value={y}>{y}</option>)}
              </select></div>
          </div>
          <div className="space-y-1.5"><Label>Days (+ or −, halves allowed)</Label>
            <Input type="number" step="0.5" value={form.days} onChange={set("days")} required placeholder="e.g. 3 or -1.5" /></div>
          <div className="space-y-1.5"><Label>Reason</Label>
            <Input value={form.note} onChange={set("note")} required maxLength={255} /></div>
          <ErrorLine>{error}</ErrorLine>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={onClose}>Cancel</Button>
            <Button type="submit" disabled={busy} className={brandButton}>Save</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

export function LeaveTab({ employee, canChange, canApprove }) {
  const options = useOptions();
  const [year, setYear] = useState(new Date().getFullYear());
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [dialog, setDialog] = useState(null);

  const load = useCallback(() => HrService.employeeLeave(employee.id, year).then(setData).catch((err) => setError(errText(err))),
    [employee.id, year]);
  useEffect(() => { load(); }, [load]);

  if (!data) return error ? <ErrorLine>{error}</ErrorLine> : <Loading />;
  const activeTypes = (options?.leave_types || []).filter((t) => t.is_active);
  const balanceTypes = activeTypes.filter((t) => t.days_per_year !== null);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <select className={`${selectClass} h-9 w-28`} value={year} onChange={(e) => setYear(Number(e.target.value))}>
          {YEARS.map((y) => <option key={y} value={y}>{y}</option>)}
        </select>
        <div className="flex gap-2">
          {canChange && balanceTypes.length > 0 && (
            <Button size="sm" variant="outline" className="h-8" onClick={() => setDialog({ kind: "adjust" })}>Adjust balance</Button>
          )}
          {canApprove && activeTypes.length > 0 && employee.status === "active" && (
            <Button size="sm" className={`h-8 ${brandButton}`} onClick={() => setDialog({ kind: "record" })}>
              <Plus className="mr-1.5 h-3.5 w-3.5" />Record leave
            </Button>
          )}
        </div>
      </div>
      <ErrorLine>{error}</ErrorLine>
      {activeTypes.length === 0 && options && (
        <p className="text-sm text-amber-700">No leave types yet: set them up under HR → Settings.</p>
      )}
      <BalanceTable balances={data.balances} />

      <Card className="overflow-hidden border-border shadow-sm">
        <CardContent className="p-0">
          {data.requests.length === 0 ? <p className="py-8 text-center text-sm text-muted-foreground">No leave in {year}.</p> : (
            <div className="overflow-x-auto">
              <Table>
                <TableHeader><TableRow className={headRow}>
                  <TableHead className="text-white">Leave</TableHead>
                  <TableHead className="text-white">Dates</TableHead>
                  <TableHead className="text-right text-white">Days</TableHead>
                  <TableHead className="text-white">Status</TableHead>
                  {canApprove && <TableHead />}
                </TableRow></TableHeader>
                <TableBody>
                  {data.requests.map((r) => (
                    <TableRow key={r.id}>
                      <TableCell>
                        <p className="font-medium">{r.leave_type_name}</p>
                        {r.reason && <p className="max-w-xs truncate text-[11px] text-muted-foreground">{r.reason}</p>}
                      </TableCell>
                      <TableCell className="whitespace-nowrap text-sm">{dateRange(r.start_date, r.end_date)}{r.half_day && " (half)"}</TableCell>
                      <TableCell className="text-right tabular-nums">{Number(r.days)}</TableCell>
                      <TableCell>
                        <StatusPill status={r.status} label={r.status_display} />
                        {r.decision_note && <p className="mt-0.5 max-w-[14rem] truncate text-[11px] text-muted-foreground">{r.decision_note}</p>}
                      </TableCell>
                      {canApprove && (
                        <TableCell className="text-right">
                          <div className="flex justify-end gap-1">
                            {r.status === "pending" && <>
                              <Button size="sm" variant="ghost" className="h-7 px-2 text-brand-primary" onClick={() => setDialog({ kind: "decide", request: r, action: "approve" })}>Approve</Button>
                              <Button size="sm" variant="ghost" className="h-7 px-2 text-red-600" onClick={() => setDialog({ kind: "decide", request: r, action: "reject" })}>Reject</Button>
                            </>}
                            {r.status === "approved" && r.start_date > today() && (
                              <Button size="sm" variant="ghost" className="h-7 px-2" onClick={() => setDialog({ kind: "decide", request: r, action: "cancel" })}>Cancel</Button>
                            )}
                          </div>
                        </TableCell>
                      )}
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          )}
        </CardContent>
      </Card>

      {data.adjustments.length > 0 && (
        <div className="space-y-1">
          <p className="text-xs font-semibold capitalize tracking-wide text-muted-foreground">Adjustments in {year}</p>
          {data.adjustments.map((a) => (
            <div key={a.id} className="flex items-center justify-between gap-2 border-b border-border py-1.5 text-sm last:border-0">
              <span>{a.leave_type_name}: <b>{Number(a.days) > 0 ? "+" : ""}{Number(a.days)}</b> · {a.note}
                <span className="text-[11px] text-muted-foreground"> · {a.created_by_name}</span></span>
              {canChange && (
                <Button size="sm" variant="ghost" className="h-7 px-2 text-red-600" aria-label="Remove adjustment"
                        onClick={async () => { if (window.confirm("Remove this adjustment?")) { await HrService.deleteAdjustment(a.id); load(); } }}>
                  <Trash2 className="h-3.5 w-3.5" />
                </Button>
              )}
            </div>
          ))}
        </div>
      )}

      {dialog?.kind === "record" && (
        <LeaveDialog leaveTypes={activeTypes} employees={[{ id: employee.id, name: employee.full_name, employee_no: employee.employee_no }]}
                     defaultEmployee={employee.id} onClose={() => setDialog(null)}
                     onSave={async (body) => { await HrService.recordLeave(body); setDialog(null); load(); }} />
      )}
      {dialog?.kind === "adjust" && (
        <AdjustDialog employee={employee} leaveTypes={balanceTypes} year={year} onClose={() => setDialog(null)}
                      onSaved={() => { setDialog(null); load(); }} />
      )}
      {dialog?.kind === "decide" && (
        <DecideDialog request={dialog.request} action={dialog.action} onClose={() => setDialog(null)}
                      onDone={() => { setDialog(null); load(); }} />
      )}
    </div>
  );
}

// ─── Documents ───────────────────────────────────────────────────────────────

function DocumentDialog({ employee, categories, onClose, onSaved }) {
  const [form, setForm] = useState({ category: "contract", title: "", issued_on: "", expires_on: "", note: "" });
  const [file, setFile] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));
  const submit = async (e) => {
    e.preventDefault();
    if (!file) { setError("Choose a file."); return; }
    setBusy(true); setError(null);
    const fd = new FormData();
    Object.entries(form).forEach(([k, v]) => v && fd.append(k, v));
    fd.append("file", file);
    try { await HrService.addDocument(employee.id, fd); onSaved(); }
    catch (err) { setError(errText(err, "Couldn't upload.")); setBusy(false); }
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-w-md">
        <DialogHeader>
          <DialogTitle>Upload a document</DialogTitle>
          <DialogDescription>PDF, JPG or PNG, up to 10 MB.</DialogDescription>
        </DialogHeader>
        <form onSubmit={submit} className="space-y-3">
          <div className="space-y-1.5"><Label>Kind</Label>
            <select className={selectClass} value={form.category} onChange={(e) => {
              const c = categories.find((x) => x.value === e.target.value);
              setForm((f) => ({ ...f, category: e.target.value, title: f.title || (c?.label ?? "") }));
            }}>
              {categories.map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}
            </select></div>
          <div className="space-y-1.5"><Label>Title</Label>
            <Input value={form.title} onChange={set("title")} required maxLength={200} placeholder="e.g. Employment contract 2026" /></div>
          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1.5"><Label>Issued <span className="font-normal text-muted-foreground">(optional)</span></Label>
              <Input type="date" value={form.issued_on} onChange={set("issued_on")} /></div>
            <div className="space-y-1.5"><Label>Expires <span className="font-normal text-muted-foreground">(optional)</span></Label>
              <Input type="date" value={form.expires_on} onChange={set("expires_on")} /></div>
          </div>
          <div className="space-y-1.5"><Label>File</Label>
            <Input type="file" accept=".pdf,.jpg,.jpeg,.png" onChange={(e) => setFile(e.target.files?.[0] || null)} required /></div>
          <div className="space-y-1.5"><Label>Note <span className="font-normal text-muted-foreground">(optional)</span></Label>
            <Input value={form.note} onChange={set("note")} maxLength={255} /></div>
          <ErrorLine>{error}</ErrorLine>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={onClose}>Cancel</Button>
            <Button type="submit" disabled={busy} className={brandButton}>
              {busy && <Loader2 className="mr-1.5 h-4 w-4 animate-spin" />}Upload
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

const expiryNote = (d) => {
  if (!d) return null;
  const left = Math.round((new Date(`${d}T00:00:00`) - new Date(`${today()}T00:00:00`)) / 86400000);
  if (left < 0) return <span className="text-red-600">Expired {shortDate(d)}</span>;
  if (left <= 30) return <span className="text-amber-700">Expires {shortDate(d)} ({left} days)</span>;
  return <span className="text-muted-foreground">Expires {shortDate(d)}</span>;
};

export function DocumentsTab({ employee, canChange }) {
  const options = useOptions();
  const [docs, setDocs] = useState(null);
  const [adding, setAdding] = useState(false);
  const [error, setError] = useState(null);
  const load = useCallback(() => HrService.documents(employee.id).then(setDocs).catch((err) => setError(errText(err))), [employee.id]);
  useEffect(() => { load(); }, [load]);

  const remove = async (d) => {
    if (!window.confirm(`Delete "${d.title}"? The file is removed for good.`)) return;
    try { await HrService.deleteDocument(d.id); load(); } catch (err) { setError(errText(err)); }
  };

  if (!docs) return error ? <ErrorLine>{error}</ErrorLine> : <Loading />;
  return (
    <div className="space-y-3">
      {canChange && options && (
        <div className="flex justify-end">
          <Button size="sm" className={`h-8 ${brandButton}`} onClick={() => setAdding(true)}><Plus className="mr-1.5 h-3.5 w-3.5" />Upload document</Button>
        </div>
      )}
      <ErrorLine>{error}</ErrorLine>
      <Card className="border-border shadow-sm">
        <CardContent className="p-0">
          {docs.length === 0 ? <p className="py-10 text-center text-sm text-muted-foreground">No documents yet: contract, ID, certificates…</p> : (
            <ul className="divide-y divide-border">
              {docs.map((d) => (
                <li key={d.id} className="flex flex-wrap items-center justify-between gap-3 px-4 py-3">
                  <div className="min-w-0">
                    <p className="truncate font-medium">{d.title}</p>
                    <p className="text-[11px] text-muted-foreground">
                      {d.category_display}{d.issued_on ? ` · issued ${shortDate(d.issued_on)}` : ""} · added {shortDate(d.created_at)}{d.uploaded_by_name ? ` by ${d.uploaded_by_name}` : ""}
                    </p>
                    {d.expires_on && <p className="text-[11px]">{expiryNote(d.expires_on)}</p>}
                    {d.note && <p className="text-[11px] text-muted-foreground">{d.note}</p>}
                  </div>
                  <div className="flex gap-1">
                    {d.url && (
                      <Button asChild size="sm" variant="outline" className="h-7 px-2">
                        <a href={d.url} target="_blank" rel="noreferrer"><ExternalLink className="mr-1 h-3.5 w-3.5" />Open</a>
                      </Button>
                    )}
                    {canChange && (
                      <Button size="sm" variant="ghost" className="h-7 px-2 text-red-600" aria-label="Delete" onClick={() => remove(d)}>
                        <Trash2 className="h-3.5 w-3.5" />
                      </Button>
                    )}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>
      {adding && options && (
        <DocumentDialog employee={employee} categories={options.document_categories} onClose={() => setAdding(false)}
                        onSaved={() => { setAdding(false); load(); }} />
      )}
    </div>
  );
}

// ─── Performance reviews ─────────────────────────────────────────────────────

export function Stars({ value }) {
  const v = Number(value) || 0;
  return (
    <span className="inline-flex items-center gap-0.5" aria-label={`${v} out of 5`}>
      {[1, 2, 3, 4, 5].map((i) => (
        <Star key={i} className={`h-3.5 w-3.5 ${i <= Math.round(v) ? "fill-amber-400 text-amber-400" : "text-border"}`} />
      ))}
      <span className="ml-1 text-xs font-semibold tabular-nums">{value ?? "—"}</span>
    </span>
  );
}

function RatingPicker({ value, onChange, labels }) {
  return (
    <div className="flex gap-1">
      {[1, 2, 3, 4, 5].map((i) => (
        <button key={i} type="button" title={labels?.[i]} onClick={() => onChange(i)}
                className={`h-8 w-8 rounded-md border text-sm font-semibold transition ${value === i
                  ? "border-brand-primary bg-brand-primary text-white" : "border-border hover:border-brand-primary"}`}>
          {i}
        </button>
      ))}
    </div>
  );
}

export function ReviewEditor({ review, labels, onClose, onSaved, readOnly }) {
  const [form, setForm] = useState({
    title: review.title, period_start: review.period_start, period_end: review.period_end,
    scores: review.scores || [], strengths: review.strengths, improvements: review.improvements, goals: review.goals,
  });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));
  const setScore = (i, patch) => setForm((f) => ({ ...f, scores: f.scores.map((s, j) => (j === i ? { ...s, ...patch } : s)) }));

  const save = async (complete) => {
    setBusy(true); setError(null);
    try {
      let r = await HrService.updateReview(review.id, form);
      if (complete) r = await HrService.completeReview(review.id);
      onSaved(r);
    } catch (err) { setError(errText(err)); setBusy(false); }
  };

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-h-[90vh] max-w-2xl overflow-y-auto">
        <DialogHeader>
          <DialogTitle>{review.title}</DialogTitle>
          <DialogDescription>{review.employee_name} · {dateRange(review.period_start, review.period_end)}{review.reviewer_name ? ` · reviewer ${review.reviewer_name}` : ""}</DialogDescription>
        </DialogHeader>
        {!readOnly && (
          <div className="grid gap-3 sm:grid-cols-3">
            <div className="space-y-1.5 sm:col-span-3"><Label>Title</Label><Input value={form.title} onChange={set("title")} /></div>
            <div className="space-y-1.5"><Label>From</Label><Input type="date" value={form.period_start} onChange={set("period_start")} /></div>
            <div className="space-y-1.5"><Label>To</Label><Input type="date" value={form.period_end} onChange={set("period_end")} /></div>
          </div>
        )}
        <div className="divide-y divide-border rounded-lg border border-border">
          {form.scores.map((s, i) => (
            <div key={s.criterion} className="space-y-2 p-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="text-sm font-semibold">{s.criterion}</p>
                {readOnly ? <Stars value={s.rating} /> : <RatingPicker value={s.rating} labels={labels} onChange={(v) => setScore(i, { rating: v })} />}
              </div>
              {readOnly ? (s.comment && <p className="text-sm text-muted-foreground">{s.comment}</p>) : (
                <Input placeholder="Comment (optional)" value={s.comment || ""} onChange={(e) => setScore(i, { comment: e.target.value })} />
              )}
            </div>
          ))}
        </div>
        {labels && !readOnly && (
          <p className="text-[11px] text-muted-foreground">{Object.entries(labels).map(([k, v]) => `${k} ${v}`).join(" · ")}</p>
        )}
        {[["strengths", "Strengths"], ["improvements", "To improve"], ["goals", "Goals for the next period"]].map(([k, label]) => (
          <div key={k} className="space-y-1.5"><Label>{label}</Label>
            {readOnly ? <p className="whitespace-pre-line text-sm">{form[k] || "—"}</p> : <Textarea rows={2} value={form[k]} onChange={set(k)} />}
          </div>
        ))}
        {readOnly && review.employee_comment && (
          <div className="rounded-md bg-muted p-3 text-sm"><p className="mb-1 text-xs font-semibold">Employee's comment</p>{review.employee_comment}</div>
        )}
        <ErrorLine>{error}</ErrorLine>
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>{readOnly ? "Close" : "Cancel"}</Button>
          {!readOnly && <>
            <Button variant="outline" disabled={busy} onClick={() => save(false)}>Save draft</Button>
            <Button disabled={busy} className={brandButton} onClick={() => save(true)}>
              {busy && <Loader2 className="mr-1.5 h-4 w-4 animate-spin" />}<CheckCircle2 className="mr-1.5 h-4 w-4" />Complete review
            </Button>
          </>}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function NewReviewDialog({ employee, onClose, onCreated }) {
  const y = new Date().getFullYear();
  const [form, setForm] = useState({ title: `${y} annual review`, period_start: `${y}-01-01`, period_end: `${y}-12-31` });
  const [error, setError] = useState(null);
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));
  const submit = async (e) => {
    e.preventDefault();
    try { onCreated(await HrService.addReview(employee.id, form)); } catch (err) { setError(errText(err)); }
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-w-md">
        <DialogHeader><DialogTitle>New performance review</DialogTitle>
          <DialogDescription>It starts with the organisation's review items (HR → Settings).</DialogDescription></DialogHeader>
        <form onSubmit={submit} className="space-y-3">
          <div className="space-y-1.5"><Label>Title</Label><Input value={form.title} onChange={set("title")} required /></div>
          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1.5"><Label>From</Label><Input type="date" value={form.period_start} onChange={set("period_start")} required /></div>
            <div className="space-y-1.5"><Label>To</Label><Input type="date" value={form.period_end} onChange={set("period_end")} required /></div>
          </div>
          <ErrorLine>{error}</ErrorLine>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={onClose}>Cancel</Button>
            <Button type="submit" className={brandButton}>Start review</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

export function ReviewsList({ reviews, canChange, onOpen, onDelete, showEmployee }) {
  if (!reviews.length) return <p className="py-10 text-center text-sm text-muted-foreground">No reviews yet.</p>;
  return (
    <div className="overflow-x-auto">
      <Table>
        <TableHeader><TableRow className={headRow}>
          {showEmployee && <TableHead className="text-white">Employee</TableHead>}
          <TableHead className="text-white">Review</TableHead>
          <TableHead className="text-white">Period</TableHead>
          <TableHead className="text-white">Rating</TableHead>
          <TableHead className="text-white">Status</TableHead>
          <TableHead />
        </TableRow></TableHeader>
        <TableBody>
          {reviews.map((r) => (
            <TableRow key={r.id} className="cursor-pointer" onClick={() => onOpen(r)}>
              {showEmployee && <TableCell className="font-medium">{r.employee_name}</TableCell>}
              <TableCell><p className="font-medium">{r.title}</p><p className="text-[11px] text-muted-foreground">{r.reviewer_name}</p></TableCell>
              <TableCell className="whitespace-nowrap text-sm">{dateRange(r.period_start, r.period_end)}</TableCell>
              <TableCell>{r.overall_rating ? <Stars value={r.overall_rating} /> : "—"}</TableCell>
              <TableCell><StatusPill status={r.status} label={r.status_display} /></TableCell>
              <TableCell className="text-right" onClick={(e) => e.stopPropagation()}>
                {canChange && r.status === "draft" && onDelete && (
                  <Button size="sm" variant="ghost" className="h-7 px-2 text-red-600" aria-label="Delete draft" onClick={() => onDelete(r)}>
                    <Trash2 className="h-3.5 w-3.5" />
                  </Button>
                )}
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}

export function ReviewsTab({ employee, canChange }) {
  const options = useOptions();
  const [reviews, setReviews] = useState(null);
  const [open, setOpen] = useState(null);
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState(null);
  const load = useCallback(() => HrService.reviews(employee.id).then(setReviews).catch((err) => setError(errText(err))), [employee.id]);
  useEffect(() => { load(); }, [load]);

  const remove = async (r) => {
    if (!window.confirm(`Delete the draft "${r.title}"?`)) return;
    try { await HrService.deleteReview(r.id); load(); } catch (err) { setError(errText(err)); }
  };

  if (!reviews) return error ? <ErrorLine>{error}</ErrorLine> : <Loading />;
  return (
    <div className="space-y-3">
      {canChange && (
        <div className="flex justify-end">
          <Button size="sm" className={`h-8 ${brandButton}`} onClick={() => setCreating(true)}><Plus className="mr-1.5 h-3.5 w-3.5" />New review</Button>
        </div>
      )}
      <ErrorLine>{error}</ErrorLine>
      <Card className="overflow-hidden border-border shadow-sm"><CardContent className="p-0">
        <ReviewsList reviews={reviews} canChange={canChange} onOpen={setOpen} onDelete={remove} />
      </CardContent></Card>
      {creating && <NewReviewDialog employee={employee} onClose={() => setCreating(false)}
                                    onCreated={(r) => { setCreating(false); load(); setOpen(r); }} />}
      {open && <ReviewEditor review={open} labels={options?.rating_labels} readOnly={!canChange || open.status !== "draft"}
                             onClose={() => setOpen(null)} onSaved={() => { setOpen(null); load(); }} />}
    </div>
  );
}

// ─── Disciplinary ────────────────────────────────────────────────────────────

function DisciplinaryDialog({ employee, record, kinds, onClose, onSaved }) {
  const [form, setForm] = useState(record ? {
    date: record.date, kind: record.kind, subject: record.subject, details: record.details,
    action_taken: record.action_taken, employee_response: record.employee_response,
    suspension_from: record.suspension_from || "", suspension_to: record.suspension_to || "",
    expires_on: record.expires_on || "", status: record.status,
  } : {
    date: today(), kind: "verbal_warning", subject: "", details: "", action_taken: "", employee_response: "",
    suspension_from: "", suspension_to: "", expires_on: "", status: "open",
  });
  const [file, setFile] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));
  const submit = async (e) => {
    e.preventDefault(); setBusy(true); setError(null);
    const fd = new FormData();
    Object.entries(form).forEach(([k, v]) => fd.append(k, v ?? ""));
    ["suspension_from", "suspension_to", "expires_on"].forEach((k) => { if (!form[k]) fd.delete(k); });
    if (file) fd.append("attachment", file);
    try {
      if (record) await HrService.updateDisciplinary(record.id, fd); else await HrService.addDisciplinary(employee.id, fd);
      onSaved();
    } catch (err) { setError(errText(err)); setBusy(false); }
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-h-[90vh] max-w-lg overflow-y-auto">
        <DialogHeader><DialogTitle>{record ? "Edit disciplinary record" : "New disciplinary record"}</DialogTitle>
          <DialogDescription>Kept on {employee.full_name}'s file. Only people with HR access see it.</DialogDescription></DialogHeader>
        <form onSubmit={submit} className="space-y-3">
          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1.5"><Label>Date</Label><Input type="date" value={form.date} onChange={set("date")} required /></div>
            <div className="space-y-1.5"><Label>Kind</Label>
              <select className={selectClass} value={form.kind} onChange={set("kind")}>
                {kinds.map((k) => <option key={k.value} value={k.value}>{k.label}</option>)}
              </select></div>
          </div>
          <div className="space-y-1.5"><Label>Subject</Label><Input value={form.subject} onChange={set("subject")} required maxLength={200} placeholder="e.g. Late banking of collections" /></div>
          <div className="space-y-1.5"><Label>What happened</Label><Textarea rows={3} value={form.details} onChange={set("details")} /></div>
          <div className="space-y-1.5"><Label>Action taken</Label><Textarea rows={2} value={form.action_taken} onChange={set("action_taken")} /></div>
          {form.kind === "suspension" && (
            <div className="grid grid-cols-2 gap-3">
              <div className="space-y-1.5"><Label>Suspended from</Label><Input type="date" value={form.suspension_from} onChange={set("suspension_from")} required /></div>
              <div className="space-y-1.5"><Label>Until</Label><Input type="date" value={form.suspension_to} onChange={set("suspension_to")} required /></div>
            </div>
          )}
          <div className="space-y-1.5"><Label>Employee's response <span className="font-normal text-muted-foreground">(optional)</span></Label>
            <Textarea rows={2} value={form.employee_response} onChange={set("employee_response")} /></div>
          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1.5"><Label>Stops counting on <span className="font-normal text-muted-foreground">(optional)</span></Label>
              <Input type="date" value={form.expires_on} onChange={set("expires_on")} /></div>
            <div className="space-y-1.5"><Label>Status</Label>
              <select className={selectClass} value={form.status} onChange={set("status")}>
                <option value="open">Open</option><option value="closed">Closed</option>
              </select></div>
          </div>
          <div className="space-y-1.5"><Label>Letter / evidence <span className="font-normal text-muted-foreground">(optional)</span></Label>
            <Input type="file" accept=".pdf,.jpg,.jpeg,.png" onChange={(e) => setFile(e.target.files?.[0] || null)} /></div>
          <ErrorLine>{error}</ErrorLine>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={onClose}>Cancel</Button>
            <Button type="submit" disabled={busy} className={brandButton}>{busy && <Loader2 className="mr-1.5 h-4 w-4 animate-spin" />}Save</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

export function DisciplinaryList({ records, canChange, onEdit, onDelete, showEmployee }) {
  if (!records.length) return <p className="py-10 text-center text-sm text-muted-foreground">Nothing on file.</p>;
  return (
    <ul className="divide-y divide-border">
      {records.map((r) => (
        <li key={r.id} className="flex flex-wrap items-start justify-between gap-3 px-4 py-3">
          <div className="min-w-0 space-y-0.5">
            <p className="font-medium">{showEmployee && <span className="text-brand-primary">{r.employee_name} · </span>}{r.subject}</p>
            <p className="text-[11px] text-muted-foreground">
              {r.kind_display} · {shortDate(r.date)}{r.recorded_by_name ? ` · by ${r.recorded_by_name}` : ""}
              {r.kind === "suspension" && r.suspension_from ? ` · suspended ${dateRange(r.suspension_from, r.suspension_to)}` : ""}
              {r.expires_on ? ` · counts until ${shortDate(r.expires_on)}` : ""}
            </p>
            {r.details && <p className="whitespace-pre-line text-sm">{r.details}</p>}
            {r.action_taken && <p className="text-sm text-muted-foreground"><b>Action:</b> {r.action_taken}</p>}
            {r.employee_response && <p className="text-sm text-muted-foreground"><b>Response:</b> {r.employee_response}</p>}
          </div>
          <div className="flex items-center gap-1">
            <StatusPill status={r.is_current ? "open" : "closed"} label={r.is_current ? "Current" : r.status === "closed" ? "Closed" : "Lapsed"} />
            {r.attachment_url && (
              <Button asChild size="sm" variant="ghost" className="h-7 px-2"><a href={r.attachment_url} target="_blank" rel="noreferrer" aria-label="Open attachment"><ExternalLink className="h-3.5 w-3.5" /></a></Button>
            )}
            {canChange && onEdit && <Button size="sm" variant="ghost" className="h-7 px-2" aria-label="Edit" onClick={() => onEdit(r)}><Pencil className="h-3.5 w-3.5" /></Button>}
            {canChange && onDelete && <Button size="sm" variant="ghost" className="h-7 px-2 text-red-600" aria-label="Delete" onClick={() => onDelete(r)}><X className="h-3.5 w-3.5" /></Button>}
          </div>
        </li>
      ))}
    </ul>
  );
}

export function DisciplinaryTab({ employee, canChange }) {
  const options = useOptions();
  const [records, setRecords] = useState(null);
  const [editing, setEditing] = useState(null);
  const [error, setError] = useState(null);
  const load = useCallback(() => HrService.disciplinary(employee.id).then(setRecords).catch((err) => setError(errText(err))), [employee.id]);
  useEffect(() => { load(); }, [load]);

  const remove = async (r) => {
    if (!window.confirm(`Delete "${r.subject}" from ${employee.full_name}'s file?`)) return;
    try { await HrService.deleteDisciplinary(r.id); load(); } catch (err) { setError(errText(err)); }
  };

  if (!records) return error ? <ErrorLine>{error}</ErrorLine> : <Loading />;
  return (
    <div className="space-y-3">
      {canChange && options && (
        <div className="flex justify-end">
          <Button size="sm" className={`h-8 ${brandButton}`} onClick={() => setEditing("new")}><Plus className="mr-1.5 h-3.5 w-3.5" />New record</Button>
        </div>
      )}
      <ErrorLine>{error}</ErrorLine>
      <Card className="border-border shadow-sm"><CardContent className="p-0">
        <DisciplinaryList records={records} canChange={canChange} onEdit={setEditing} onDelete={remove} />
      </CardContent></Card>
      {editing && options && (
        <DisciplinaryDialog employee={employee} record={editing === "new" ? null : editing} kinds={options.disciplinary_kinds}
                            onClose={() => setEditing(null)} onSaved={() => { setEditing(null); load(); }} />
      )}
    </div>
  );
}
