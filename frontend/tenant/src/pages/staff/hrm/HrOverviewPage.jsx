// HR → Overview: who's away today, leave waiting for approval, what's coming up, documents expiring.
import React, { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { CalendarDays, FolderOpen, Gavel, Plus, Star, Users } from "lucide-react";
import HrService from "@/services/api/HrService";
import { usePermissions } from "@/hooks/permissions/usePermissions";
import {
  DecideDialog, ErrorLine, LeaveDialog, Loading, PageHeader, SummaryStrip, brandButton, dateRange, days, errText,
  shortDate,
} from "@/components/hrm/HrParts";

function Section({ title, action, children }) {
  return (
    <Card className="border-border shadow-sm">
      <CardContent className="space-y-3 pt-5">
        <div className="flex items-center justify-between gap-2">
          <h2 className="text-sm font-semibold">{title}</h2>{action}
        </div>
        {children}
      </CardContent>
    </Card>
  );
}

function PersonRow({ r, right }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border py-2 text-sm last:border-0">
      <div className="min-w-0">
        <Link to={`/payroll/employees/${r.employee}?tab=leave`} className="font-medium hover:text-brand-primary">{r.employee_name}</Link>
        <p className="text-[11px] text-muted-foreground">{r.leave_type_name} · {dateRange(r.start_date, r.end_date)} · {days(r.days)}{r.department ? ` · ${r.department}` : ""}</p>
      </div>
      {right}
    </div>
  );
}

export default function HrOverviewPage() {
  const { hasPermission } = usePermissions();
  const canApprove = hasPermission("hrm.approve_leave");
  const [data, setData] = useState(null);
  const [pending, setPending] = useState([]);
  const [options, setOptions] = useState(null);
  const [dialog, setDialog] = useState(null);
  const [error, setError] = useState(null);

  const load = useCallback(() => {
    HrService.summary().then(setData).catch((err) => setError(errText(err, "Couldn't load HR.")));
    HrService.leave({ status: "pending" }).then(setPending).catch(() => {});
  }, []);
  useEffect(() => { load(); HrService.options().then(setOptions).catch(() => {}); }, [load]);

  if (!data) return error ? <div className="p-6"><ErrorLine>{error}</ErrorLine></div> : <Loading />;
  const leaveTypes = (options?.leave_types || []).filter((t) => t.is_active);

  return (
    <div className="min-h-screen bg-background p-4 sm:p-6">
      <div className="mx-auto max-w-5xl space-y-5">
        <PageHeader icon={Users} title="HR" subtitle={`Today, ${shortDate(data.today)}`}>
          {canApprove && leaveTypes.length > 0 && (
            <Button size="sm" className={`h-9 ${brandButton}`} onClick={() => setDialog({ kind: "record" })}>
              <Plus className="mr-1.5 h-4 w-4" />Record leave
            </Button>
          )}
          <Button asChild size="sm" variant="outline" className="h-9"><Link to="/hr/leave">All leave</Link></Button>
        </PageHeader>
        <ErrorLine>{error}</ErrorLine>
        {options && leaveTypes.length === 0 && (
          <p className="rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900">
            No leave types yet. <Link to="/hr/settings" className="font-semibold underline">Set them up</Link> (the Uganda standard set loads in one click).
          </p>
        )}

        <SummaryStrip items={[
          { label: "Staff", value: data.headcount, icon: Users },
          { label: "Away today", value: data.on_leave_today.length, icon: CalendarDays, tone: "brand" },
          { label: "Leave waiting", value: data.pending_leave, icon: CalendarDays, hint: data.pending_leave ? "needs a decision" : "" },
          { label: "Open disciplinary", value: data.open_disciplinary, icon: Gavel, hint: data.draft_reviews ? `${data.draft_reviews} review(s) in draft` : "" },
        ]} />

        <div className="grid gap-4 lg:grid-cols-2">
          <Section title={`Waiting for approval (${pending.length})`}>
            {pending.length === 0 ? <p className="text-sm text-muted-foreground">Nothing waiting.</p> : pending.map((r) => (
              <PersonRow key={r.id} r={r} right={canApprove && (
                <div className="flex gap-1">
                  <Button size="sm" variant="ghost" className="h-7 px-2 text-brand-primary" onClick={() => setDialog({ kind: "decide", request: r, action: "approve" })}>Approve</Button>
                  <Button size="sm" variant="ghost" className="h-7 px-2 text-red-600" onClick={() => setDialog({ kind: "decide", request: r, action: "reject" })}>Reject</Button>
                </div>
              )} />
            ))}
          </Section>
          <Section title="Away today">
            {data.on_leave_today.length === 0 ? <p className="text-sm text-muted-foreground">Everyone's in.</p>
              : data.on_leave_today.map((r) => <PersonRow key={r.id} r={r} right={<span className="text-[11px] text-muted-foreground">back after {shortDate(r.end_date)}</span>} />)}
          </Section>
          <Section title="Leave in the next two weeks">
            {data.upcoming_leave.length === 0 ? <p className="text-sm text-muted-foreground">None booked.</p>
              : data.upcoming_leave.map((r) => <PersonRow key={r.id} r={r} />)}
          </Section>
          <Section title="Documents expiring within 30 days" action={<Link to="/hr/records?tab=documents" className="text-xs text-brand-primary hover:underline">See all</Link>}>
            {data.expiring_documents.length === 0 ? <p className="text-sm text-muted-foreground">None.</p> : data.expiring_documents.map((d) => (
              <div key={d.id} className="flex items-center justify-between gap-2 border-b border-border py-2 text-sm last:border-0">
                <div className="min-w-0">
                  <Link to={`/payroll/employees/${d.employee}?tab=documents`} className="font-medium hover:text-brand-primary">{d.employee_name}</Link>
                  <p className="truncate text-[11px] text-muted-foreground"><FolderOpen className="mr-1 inline h-3 w-3" />{d.title}</p>
                </div>
                <span className={`whitespace-nowrap text-xs ${d.expires_on < data.today ? "text-red-600" : "text-amber-700"}`}>
                  {d.expires_on < data.today ? "Expired" : "Expires"} {shortDate(d.expires_on)}
                </span>
              </div>
            ))}
          </Section>
        </div>

        <div className="flex flex-wrap gap-2 text-sm">
          <Button asChild variant="outline" size="sm"><Link to="/hr/records?tab=reviews"><Star className="mr-1.5 h-3.5 w-3.5" />Performance reviews</Link></Button>
          <Button asChild variant="outline" size="sm"><Link to="/hr/records?tab=disciplinary"><Gavel className="mr-1.5 h-3.5 w-3.5" />Disciplinary records</Link></Button>
          <Button asChild variant="outline" size="sm"><Link to="/payroll/employees"><Users className="mr-1.5 h-3.5 w-3.5" />Employees</Link></Button>
        </div>
      </div>

      {dialog?.kind === "record" && options && (
        <LeaveDialog leaveTypes={leaveTypes} employees={options.employees} onClose={() => setDialog(null)}
                     onSave={async (body) => { await HrService.recordLeave(body); setDialog(null); load(); }} />
      )}
      {dialog?.kind === "decide" && (
        <DecideDialog request={dialog.request} action={dialog.action} onClose={() => setDialog(null)}
                      onDone={() => { setDialog(null); load(); }} />
      )}
    </div>
  );
}
