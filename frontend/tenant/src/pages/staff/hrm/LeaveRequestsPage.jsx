// HR → Leave: every request, filtered by status and year, with approve / reject / cancel.
import React, { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { CalendarDays, Plus } from "lucide-react";
import HrService from "@/services/api/HrService";
import { usePermissions } from "@/hooks/permissions/usePermissions";
import { DetailTabs, useTabParam } from "@/components/detail/DetailTabs";
import {
  DecideDialog, ErrorLine, LeaveDialog, Loading, PageHeader, StatusPill, brandButton, dateRange, errText, headRow,
  selectClass, today,
} from "@/components/hrm/HrParts";

export default function LeaveRequestsPage() {
  const { hasPermission } = usePermissions();
  const canApprove = hasPermission("hrm.approve_leave");
  const [status, setStatus] = useTabParam("pending");
  const [year, setYear] = useState(new Date().getFullYear());
  const [q, setQ] = useState("");
  const [rows, setRows] = useState(null);
  const [options, setOptions] = useState(null);
  const [dialog, setDialog] = useState(null);
  const [error, setError] = useState(null);

  const load = useCallback(() => {
    setRows(null);
    const params = status === "all" ? { year } : status === "pending" ? { status } : { status, year };
    HrService.leave(params).then(setRows).catch((err) => setError(errText(err)));
  }, [status, year]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => { HrService.options().then(setOptions).catch(() => {}); }, []);

  const shown = (rows || []).filter((r) => !q || `${r.employee_name} ${r.employee_no} ${r.leave_type_name}`.toLowerCase().includes(q.toLowerCase()));
  const years = [new Date().getFullYear() + 1, new Date().getFullYear(), new Date().getFullYear() - 1, new Date().getFullYear() - 2];

  return (
    <div className="min-h-screen bg-background p-4 sm:p-6">
      <div className="mx-auto max-w-6xl space-y-5">
        <PageHeader icon={CalendarDays} title="Leave" subtitle="Requests from staff, and leave recorded by HR">
          {canApprove && options && (
            <Button size="sm" className={`h-9 ${brandButton}`} onClick={() => setDialog({ kind: "record" })}><Plus className="mr-1.5 h-4 w-4" />Record leave</Button>
          )}
        </PageHeader>
        <DetailTabs value={status} onChange={setStatus} tabs={[
          { key: "pending", label: "Waiting" }, { key: "approved", label: "Approved" },
          { key: "rejected", label: "Rejected" }, { key: "cancelled", label: "Cancelled" }, { key: "all", label: "All" },
        ]} />
        <div className="flex flex-wrap gap-2">
          <Input className="h-9 max-w-xs" placeholder="Search name, number or type" value={q} onChange={(e) => setQ(e.target.value)} />
          {status !== "pending" && (
            <select className={`${selectClass} h-9 w-28`} value={year} onChange={(e) => setYear(Number(e.target.value))}>
              {years.map((y) => <option key={y} value={y}>{y}</option>)}
            </select>
          )}
        </div>
        <ErrorLine>{error}</ErrorLine>
        {!rows ? <Loading /> : (
          <Card className="overflow-hidden border-border shadow-sm"><CardContent className="p-0">
            {shown.length === 0 ? <p className="py-10 text-center text-sm text-muted-foreground">No leave here.</p> : (
              <div className="overflow-x-auto">
                <Table>
                  <TableHeader><TableRow className={headRow}>
                    <TableHead className="text-white">Employee</TableHead>
                    <TableHead className="text-white">Leave</TableHead>
                    <TableHead className="text-white">Dates</TableHead>
                    <TableHead className="text-right text-white">Days</TableHead>
                    <TableHead className="text-white">Status</TableHead>
                    {canApprove && <TableHead />}
                  </TableRow></TableHeader>
                  <TableBody>
                    {shown.map((r) => (
                      <TableRow key={r.id}>
                        <TableCell>
                          <Link to={`/payroll/employees/${r.employee}?tab=leave`} className="font-medium hover:text-brand-primary">{r.employee_name}</Link>
                          <p className="text-[11px] text-muted-foreground">{r.employee_no}{r.department ? ` · ${r.department}` : ""}</p>
                        </TableCell>
                        <TableCell>
                          <p>{r.leave_type_name}{!r.is_paid && <span className="ml-1 text-[11px] text-amber-700">unpaid</span>}</p>
                          {r.reason && <p className="max-w-[16rem] truncate text-[11px] text-muted-foreground">{r.reason}</p>}
                        </TableCell>
                        <TableCell className="whitespace-nowrap text-sm">{dateRange(r.start_date, r.end_date)}{r.half_day && " (half)"}</TableCell>
                        <TableCell className="text-right tabular-nums">{Number(r.days)}</TableCell>
                        <TableCell>
                          <StatusPill status={r.status} label={r.status_display} />
                          {r.decided_by_name && <p className="mt-0.5 text-[11px] text-muted-foreground">{r.decided_by_name}{r.decision_note ? `: ${r.decision_note}` : ""}</p>}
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
          </CardContent></Card>
        )}
      </div>
      {dialog?.kind === "record" && options && (
        <LeaveDialog leaveTypes={options.leave_types.filter((t) => t.is_active)} employees={options.employees}
                     onClose={() => setDialog(null)} onSave={async (body) => { await HrService.recordLeave(body); setDialog(null); load(); }} />
      )}
      {dialog?.kind === "decide" && (
        <DecideDialog request={dialog.request} action={dialog.action} onClose={() => setDialog(null)}
                      onDone={() => { setDialog(null); load(); }} />
      )}
    </div>
  );
}
