// HR → Records: everyone's performance reviews, disciplinary records and expiring documents in one place.
import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Card, CardContent } from "@/components/ui/card";
import { FolderOpen, Gavel, ClipboardList, Star } from "lucide-react";
import HrService from "@/services/api/HrService";
import { usePermissions } from "@/hooks/permissions/usePermissions";
import { DetailTabs, useTabParam } from "@/components/detail/DetailTabs";
import { DisciplinaryList, ReviewEditor, ReviewsList } from "@/components/hrm/EmployeeHRTabs";
import { ErrorLine, Loading, PageHeader, errText, selectClass, shortDate } from "@/components/hrm/HrParts";

function Reviews({ canChange }) {
  const [rows, setRows] = useState(null);
  const [status, setStatus] = useState("");
  const [open, setOpen] = useState(null);
  const [labels, setLabels] = useState(null);
  const [error, setError] = useState(null);
  const load = () => HrService.reviews(null, status ? { status } : {}).then(setRows).catch((err) => setError(errText(err)));
  useEffect(() => { load(); }, [status]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { HrService.options().then((o) => setLabels(o.rating_labels)).catch(() => {}); }, []);
  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between gap-2">
        <select className={`${selectClass} h-9 w-40`} value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="">All reviews</option><option value="draft">Drafts</option><option value="completed">Completed</option>
        </select>
        <p className="text-xs text-muted-foreground">Start a review from the employee's page → Reviews.</p>
      </div>
      <ErrorLine>{error}</ErrorLine>
      {!rows ? <Loading /> : (
        <Card className="overflow-hidden border-border shadow-sm"><CardContent className="p-0">
          <ReviewsList reviews={rows} showEmployee onOpen={setOpen} canChange={false} />
        </CardContent></Card>
      )}
      {open && <ReviewEditor review={open} labels={labels} readOnly={!canChange || open.status !== "draft"}
                             onClose={() => setOpen(null)} onSaved={() => { setOpen(null); load(); }} />}
    </div>
  );
}

function Disciplinary() {
  const [rows, setRows] = useState(null);
  const [status, setStatus] = useState("open");
  const [error, setError] = useState(null);
  useEffect(() => {
    setRows(null);
    HrService.disciplinary(null, status ? { status } : {}).then(setRows).catch((err) => setError(errText(err)));
  }, [status]);
  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between gap-2">
        <select className={`${selectClass} h-9 w-40`} value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="open">Open</option><option value="closed">Closed</option><option value="">All</option>
        </select>
        <p className="text-xs text-muted-foreground">Add or edit from the employee's page → Disciplinary.</p>
      </div>
      <ErrorLine>{error}</ErrorLine>
      {!rows ? <Loading /> : (
        <Card className="border-border shadow-sm"><CardContent className="p-0">
          <DisciplinaryList records={rows} showEmployee canChange={false} />
        </CardContent></Card>
      )}
    </div>
  );
}

function Documents() {
  const [rows, setRows] = useState(null);
  const [within, setWithin] = useState(60);
  const [error, setError] = useState(null);
  useEffect(() => {
    setRows(null);
    HrService.expiringDocuments(within).then(setRows).catch((err) => setError(errText(err)));
  }, [within]);
  const now = new Date().toISOString().slice(0, 10);
  return (
    <div className="space-y-3">
      <select className={`${selectClass} h-9 w-56`} value={within} onChange={(e) => setWithin(Number(e.target.value))}>
        {[30, 60, 90, 180, 365].map((d) => <option key={d} value={d}>Expired or expiring in {d} days</option>)}
      </select>
      <ErrorLine>{error}</ErrorLine>
      {!rows ? <Loading /> : (
        <Card className="border-border shadow-sm"><CardContent className="p-0">
          {rows.length === 0 ? <p className="py-10 text-center text-sm text-muted-foreground">Nothing expiring.</p> : (
            <ul className="divide-y divide-border">
              {rows.map((d) => (
                <li key={d.id} className="flex flex-wrap items-center justify-between gap-2 px-4 py-3 text-sm">
                  <div>
                    <Link to={`/payroll/employees/${d.employee}?tab=documents`} className="font-medium hover:text-brand-primary">{d.employee_name}</Link>
                    <p className="text-[11px] text-muted-foreground">{d.category_display} · {d.title}</p>
                  </div>
                  <span className={d.expires_on < now ? "text-red-600" : "text-amber-700"}>
                    {d.expires_on < now ? "Expired" : "Expires"} {shortDate(d.expires_on)}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </CardContent></Card>
      )}
    </div>
  );
}

export default function HrRecordsPage() {
  const { hasPermission } = usePermissions();
  const [tab, setTab] = useTabParam("reviews");
  return (
    <div className="min-h-screen bg-background p-4 sm:p-6">
      <div className="mx-auto max-w-5xl space-y-5">
        <PageHeader icon={ClipboardList} title="HR records" subtitle="Reviews, disciplinary records and staff documents across the organisation" />
        <DetailTabs value={tab} onChange={setTab} tabs={[
          { key: "reviews", label: "Performance reviews", icon: Star },
          { key: "disciplinary", label: "Disciplinary", icon: Gavel },
          { key: "documents", label: "Expiring documents", icon: FolderOpen },
        ]} />
        {tab === "reviews" && <Reviews canChange={hasPermission("hrm.change")} />}
        {tab === "disciplinary" && <Disciplinary />}
        {tab === "documents" && <Documents />}
      </div>
    </div>
  );
}
