// The signed-in staff member's own payslips and, in Kenya, P9s (paid payrolls only).
import React, { useEffect, useState } from "react";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Download, FileText } from "lucide-react";
import PayrollService from "@/services/api/PayrollService";
import { ErrorLine, Loading, PageHeader, errText, headRow, monthLabel, useKenyaPayroll, useMoney } from "@/components/payroll/PayrollParts";

export default function MyPayslipsPage() {
  const money = useMoney();
  const { kenya } = useKenyaPayroll();
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    PayrollService.mine().then(setData).catch((err) => setError(errText(err, "Couldn't load your payslips.")));
  }, []);

  const dl = (fn) => fn().catch((err) => setError(errText(err)));

  return (
    <div className="min-h-screen bg-background p-4 sm:p-6">
      <div className="mx-auto max-w-3xl space-y-5">
        <PageHeader icon={FileText} title="My Payslips" subtitle={data?.on_payroll ? `${data.name} · ${data.employee_no}` : kenya ? "Your salary slips and P9 forms" : "Your salary slips"} />
        <ErrorLine>{error}</ErrorLine>
        {!data ? (!error && <Loading />) : !data.on_payroll ? (
          <Card className="border-border shadow-sm"><CardContent className="py-10 text-center text-sm text-muted-foreground">
            You're not on the payroll here yet. Ask whoever runs payroll to add you.
          </CardContent></Card>
        ) : (
          <>
            {kenya && data.years.length > 0 && (
              <Card className="border-border shadow-sm">
                <CardContent className="flex flex-wrap items-center justify-between gap-3 pt-5">
                  <div>
                    <p className="text-sm font-semibold">P9 forms</p>
                    <p className="text-xs text-muted-foreground">For filing your annual tax return on iTax.</p>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    {data.years.map((y) => (
                      <Button key={y} size="sm" variant="outline" className="h-8" onClick={() => dl(() => PayrollService.downloadMyP9(y))}>
                        <Download className="mr-1.5 h-3.5 w-3.5" />P9 {y}
                      </Button>
                    ))}
                  </div>
                </CardContent>
              </Card>
            )}
            <Card className="overflow-hidden border-border shadow-sm">
              <CardContent className="p-0">
                {data.payslips.length === 0 ? <p className="py-10 text-center text-sm text-muted-foreground">No payslips yet.</p> : (
                  <Table>
                    <TableHeader><TableRow className={headRow}>
                      <TableHead className="text-white">Month</TableHead>
                      <TableHead className="text-right text-white">Gross</TableHead>
                      <TableHead className="text-right text-white">Deductions</TableHead>
                      <TableHead className="text-right text-white">Net pay</TableHead>
                      <TableHead />
                    </TableRow></TableHeader>
                    <TableBody>
                      {data.payslips.map((p) => (
                        <TableRow key={p.id}>
                          <TableCell className="font-medium">{monthLabel(p.period)}</TableCell>
                          <TableCell className="text-right tabular-nums">{money(p.gross_pay)}</TableCell>
                          <TableCell className="text-right tabular-nums">{money(p.total_deductions)}</TableCell>
                          <TableCell className="text-right font-semibold tabular-nums">{money(p.net_pay)}</TableCell>
                          <TableCell className="text-right">
                            <Button size="sm" variant="ghost" className="h-7 px-2" aria-label="Download payslip"
                                    onClick={() => dl(() => PayrollService.downloadMyPayslip(p.id, `payslip-${p.period}.pdf`))}>
                              <Download className="h-3.5 w-3.5" />
                            </Button>
                          </TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                )}
              </CardContent>
            </Card>
          </>
        )}
      </div>
    </div>
  );
}
