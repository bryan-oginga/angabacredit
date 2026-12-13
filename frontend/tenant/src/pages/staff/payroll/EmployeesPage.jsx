// Everyone on the payroll: staff who log in and people who don't (cleaners, drivers…).
import React, { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { ArrowLeft, Plus, Search, Users } from "lucide-react";
import PayrollService from "@/services/api/PayrollService";
import { usePermissions } from "@/hooks/permissions/usePermissions";
import { ErrorLine, Loading, PageHeader, Pill, errText, headRow, selectClass, useKenyaPayroll, useMoney } from "@/components/payroll/PayrollParts";

export default function EmployeesPage() {
  const navigate = useNavigate();
  const money = useMoney();
  const { hasPermission } = usePermissions();
  const { kenya } = useKenyaPayroll();
  const [rows, setRows] = useState(null);
  const [error, setError] = useState(null);
  const [q, setQ] = useState("");
  const [status, setStatus] = useState("active");

  useEffect(() => {
    const t = setTimeout(() => {
      PayrollService.employees({ q, status: status || undefined })
        .then(setRows).catch((err) => setError(errText(err, "Couldn't load employees.")));
    }, 250);
    return () => clearTimeout(t);
  }, [q, status]);

  const total = (rows || []).reduce((s, e) => s + Number(e.basic_salary || 0), 0);

  return (
    <div className="min-h-screen bg-background p-4 sm:p-6">
      <div className="mx-auto max-w-5xl space-y-5">
        <Link to="/payroll" className="inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-brand-primary">
          <ArrowLeft className="h-3.5 w-3.5" />Payroll
        </Link>
        <PageHeader icon={Users} title="Employees" subtitle={rows ? `${rows.length} people · basic salaries ${money(total)} a month` : "Everyone on the payroll"}>
          {hasPermission("payroll.change") && (
            <Button asChild className="h-9 bg-brand-primary text-white hover:bg-brand-primary/90">
              <Link to="/payroll/employees/add"><Plus className="mr-1.5 h-4 w-4" />Add employee</Link>
            </Button>
          )}
        </PageHeader>

        <div className="flex flex-wrap gap-2">
          <div className="relative min-w-[220px] flex-1">
            <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
            <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder={kenya ? "Name, number, KRA PIN, ID…" : "Name, number, tax ID, ID…"} className="pl-9" />
          </div>
          <select className={`${selectClass} w-40`} value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="active">Active</option>
            <option value="exited">Left</option>
            <option value="">Everyone</option>
          </select>
        </div>

        <ErrorLine>{error}</ErrorLine>
        {!rows ? <Loading /> : (
          <Card className="overflow-hidden border-border shadow-sm">
            <CardContent className="p-0">
              {rows.length === 0 ? (
                <div className="flex flex-col items-center gap-2 py-12 text-center">
                  <Users className="h-7 w-7 text-brand-primary dark:text-brand-secondary" />
                  <p className="text-sm font-medium">No employees {q || status ? "match" : "yet"}</p>
                  <p className="max-w-sm text-xs text-muted-foreground">Add each person you pay a salary to. Staff who log in can be picked from the staff list.</p>
                </div>
              ) : (
                <div className="overflow-x-auto">
                  <Table>
                    <TableHeader><TableRow className={headRow}>
                      <TableHead className="text-white">Name</TableHead>
                      <TableHead className="text-white">Job</TableHead>
                      <TableHead className="text-white">Type</TableHead>
                      <TableHead className="text-white">Paid by</TableHead>
                      <TableHead className="text-right text-white">Basic salary</TableHead>
                      <TableHead className="text-white">Status</TableHead>
                    </TableRow></TableHeader>
                    <TableBody>
                      {rows.map((e) => (
                        <TableRow key={e.id} className="cursor-pointer" onClick={() => navigate(`/payroll/employees/${e.id}`)}>
                          <TableCell>
                            <p className="font-medium text-brand-primary dark:text-brand-secondary">{e.full_name}</p>
                            <p className="text-[11px] text-muted-foreground">{e.employee_no}{e.kra_pin ? ` · ${e.kra_pin}` : kenya ? " · no KRA PIN" : ""}</p>
                          </TableCell>
                          <TableCell className="text-sm">{e.job_title || "—"}<p className="text-[11px] text-muted-foreground">{e.department}</p></TableCell>
                          <TableCell className="text-sm">
                            {e.employment_type_display}
                            {e.statutory_off.length > 0 && <p className="text-[11px] text-amber-600">No {e.statutory_off.join(", ")}</p>}
                          </TableCell>
                          <TableCell className="text-sm">{e.payment_method_display}</TableCell>
                          <TableCell className="text-right tabular-nums">{money(e.basic_salary)}</TableCell>
                          <TableCell><Pill status={e.status} label={e.status_display} /></TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </div>
              )}
            </CardContent>
          </Card>
        )}
      </div>
    </div>
  );
}
