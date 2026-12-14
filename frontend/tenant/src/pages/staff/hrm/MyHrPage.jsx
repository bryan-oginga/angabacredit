// My leave: the signed-in staff member's own leave balances, requests and completed reviews.
import React, { useCallback, useEffect, useState } from "react";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { CalendarDays, Plus } from "lucide-react";
import HrService from "@/services/api/HrService";
import { ReviewEditor, Stars } from "@/components/hrm/EmployeeHRTabs";
import {
  BalanceTable, ErrorLine, LeaveDialog, Loading, PageHeader, StatusPill, brandButton, dateRange, errText, headRow,
  selectClass, today,
} from "@/components/hrm/HrParts";

function MyReview({ review, onSaved }) {
  const [open, setOpen] = useState(false);
  const [comment, setComment] = useState(review.employee_comment || "");
  const [saved, setSaved] = useState(false);
  const save = async () => { await HrService.commentOnReview(review.id, comment); setSaved(true); onSaved(); };
  return (
    <div className="space-y-2 border-b border-border px-4 py-3 last:border-0">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div><p className="font-medium">{review.title}</p><p className="text-[11px] text-muted-foreground">{dateRange(review.period_start, review.period_end)} · {review.reviewer_name}</p></div>
        <div className="flex items-center gap-3"><Stars value={review.overall_rating} /><Button size="sm" variant="outline" className="h-7" onClick={() => setOpen(true)}>Read</Button></div>
      </div>
      <Textarea rows={2} placeholder="Your comment on this review (optional)" value={comment} onChange={(e) => { setComment(e.target.value); setSaved(false); }} />
      <div className="flex items-center gap-2"><Button size="sm" variant="outline" className="h-7" onClick={save}>Save comment</Button>{saved && <span className="text-xs text-brand-primary">Saved</span>}</div>
      {open && <ReviewEditor review={review} readOnly onClose={() => setOpen(false)} onSaved={() => setOpen(false)} />}
    </div>
  );
}

export default function MyHrPage() {
  const [year, setYear] = useState(new Date().getFullYear());
  const [data, setData] = useState(null);
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState(null);
  const load = useCallback(() => HrService.mine(year).then(setData).catch((err) => setError(errText(err, "Couldn't load."))), [year]);
  useEffect(() => { load(); }, [load]);

  const cancel = async (r) => {
    if (!window.confirm(`Cancel your ${r.leave_type_name.toLowerCase()} (${dateRange(r.start_date, r.end_date)})?`)) return;
    try { await HrService.cancelMyLeave(r.id); load(); } catch (err) { setError(errText(err)); }
  };

  if (!data) return error ? <div className="p-6"><ErrorLine>{error}</ErrorLine></div> : <Loading />;
  if (!data.on_payroll) {
    return (
      <div className="p-6"><PageHeader icon={CalendarDays} title="My leave" />
        <p className="mt-6 text-sm text-muted-foreground">You're not on the payroll yet, so there's no leave to show. Ask HR to add you.</p></div>
    );
  }
  const years = [new Date().getFullYear() + 1, new Date().getFullYear(), new Date().getFullYear() - 1];

  return (
    <div className="min-h-screen bg-background p-4 sm:p-6">
      <div className="mx-auto max-w-4xl space-y-5">
        <PageHeader icon={CalendarDays} title="My leave" subtitle={[data.employee.name, data.employee.job_title, data.employee.employee_no].filter(Boolean).join(" · ")}>
          <select className={`${selectClass} h-9 w-24`} value={year} onChange={(e) => setYear(Number(e.target.value))}>
            {years.map((y) => <option key={y} value={y}>{y}</option>)}
          </select>
          {data.leave_types.length > 0 && (
            <Button size="sm" className={`h-9 ${brandButton}`} onClick={() => setAsking(true)}><Plus className="mr-1.5 h-4 w-4" />Request leave</Button>
          )}
        </PageHeader>
        <ErrorLine>{error}</ErrorLine>
        <BalanceTable balances={data.balances} />

        <Card className="overflow-hidden border-border shadow-sm"><CardContent className="p-0">
          {data.requests.length === 0 ? <p className="py-10 text-center text-sm text-muted-foreground">No leave requested in {year}.</p> : (
            <div className="overflow-x-auto">
              <Table>
                <TableHeader><TableRow className={headRow}>
                  <TableHead className="text-white">Leave</TableHead>
                  <TableHead className="text-white">Dates</TableHead>
                  <TableHead className="text-right text-white">Days</TableHead>
                  <TableHead className="text-white">Status</TableHead>
                  <TableHead />
                </TableRow></TableHeader>
                <TableBody>
                  {data.requests.map((r) => (
                    <TableRow key={r.id}>
                      <TableCell className="font-medium">{r.leave_type_name}</TableCell>
                      <TableCell className="whitespace-nowrap text-sm">{dateRange(r.start_date, r.end_date)}{r.half_day && " (half)"}</TableCell>
                      <TableCell className="text-right tabular-nums">{Number(r.days)}</TableCell>
                      <TableCell>
                        <StatusPill status={r.status} label={r.status_display} />
                        {r.decision_note && <p className="mt-0.5 text-[11px] text-muted-foreground">{r.decision_note}</p>}
                      </TableCell>
                      <TableCell className="text-right">
                        {(r.status === "pending" || (r.status === "approved" && r.start_date > today())) && (
                          <Button size="sm" variant="ghost" className="h-7 px-2" onClick={() => cancel(r)}>Cancel</Button>
                        )}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          )}
        </CardContent></Card>

        {data.reviews.length > 0 && (
          <div className="space-y-2">
            <h2 className="text-sm font-semibold">My performance reviews</h2>
            <Card className="border-border shadow-sm"><CardContent className="p-0">
              {data.reviews.map((r) => <MyReview key={r.id} review={r} onSaved={load} />)}
            </CardContent></Card>
          </div>
        )}
      </div>
      {asking && (
        <LeaveDialog leaveTypes={data.leave_types} onClose={() => setAsking(false)}
                     onSave={async (body) => { await HrService.requestLeave(body); setAsking(false); load(); }} />
      )}
    </div>
  );
}
