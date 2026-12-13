import { useState } from "react";
import { Upload } from "lucide-react";
import FinanceService from "@/services/api/FinanceService";
import { Badge } from "@/components/ui/badge";
import { Card, CardHeader, CardTitle, CardContent } from "@/components/ui/card";
import { useCurrency } from "@/hooks/useCurrency";
import { HEAD_ROW, TH } from "@/pages/staff/reports/ReportUI";
import { PageSpinner } from "@/components/ui/spinner";
import TablePager from "@/components/common/TablePager";
import { usePaginatedFetch } from "@/hooks/usePaginatedFetch";
import FinanceFilterBar, { useFinanceExport, useFinanceFilters } from "@/components/finance/FinanceFilterBar";
import { Button } from "@/components/ui/button";
import { usePermissions } from "@/hooks/permissions/usePermissions";
import PaymentUploadDialog from "@/pages/staff/loans/PaymentUploadDialog";
import RepaymentMoveMenu, { useCanMoveRepayments } from "@/components/reconciliation/RepaymentMoveMenu";
import { AlertCircle, CheckCircle2 } from "lucide-react";
import { cn } from "@/lib/utils";

const SELECTS = [
  { key: "source", label: "Source", options: [
    { value: "mpesa", label: "Mobile money" },
    { value: "manual", label: "Manual / upload" },
  ] },
];

const CSV_COLUMNS = [
  { header: "Created At", value: (t) => new Date(t.created_at).toLocaleString() },
  { header: "First Name", value: (t) => t.first_name },
  { header: "Last Name", value: (t) => t.last_name },
  { header: "Amount", value: (t) => t.amount },
  { header: "Transaction Code", value: (t) => t.mpesa_receipt || t.reference },
  { header: "Reference", value: (t) => t.reference },
  { header: "Loan", value: (t) => t.loan_reference },
  { header: "Source", value: (t) => (t.transaction_type === "MANUAL_REPAYMENT" ? "Manual" : "Mobile money") },
];

export default function LoanRepayments() {
  const { fmt } = useCurrency();
  const filterState = useFinanceFilters({ source: "" });
  const { query } = filterState;
  const queryKey = JSON.stringify(query);
  const { rows: repayments, count, page, setPage, loading, loaded, error, reload: fetchRepayments } =
    usePaginatedFetch((page) => FinanceService.getRepayments({ ...query, page }), queryKey);

  const { runExport, exporting, exportError } = useFinanceExport({
    path: "finance/repayments/", name: "repayments", query, csvColumns: CSV_COLUMNS,
  });
  const [uploadOpen, setUploadOpen] = useState(false);
  const { hasPermission } = usePermissions();
  const canMove = useCanMoveRepayments();
  const [notice, setNotice] = useState(null);   // { type: "success" | "error", text }

  if (!loaded) return <PageSpinner label="Loading repayments…" />;

  return (
    <div className="py-6 px-4 sm:px-6 lg:px-16 xl:px-28 w-full">
      <Card className="border-0 shadow-none bg-transparent">
        <CardHeader className="px-0 flex flex-row items-center justify-between gap-3 space-y-0">
          <CardTitle className="text-xl font-bold">Repayments</CardTitle>
          {hasPermission("loans.repay") && (
            <Button size="sm" className="gap-1.5" onClick={() => setUploadOpen(true)}>
              <Upload className="h-3.5 w-3.5" /> Upload Payments
            </Button>
          )}
        </CardHeader>
        <CardContent className="px-0 space-y-3">
          <FinanceFilterBar
            {...filterState}
            selects={SELECTS}
            placeholder="Search client, phone, receipt, loan…"
            onExport={runExport}
            exporting={exporting}
            exportError={exportError}
            exportDisabled={count === 0}
          />
          {error && (
            <div className="rounded-lg border border-red-200 px-4 py-3 text-sm text-red-600">
              Couldn't load repayments: {error.message || String(error)}
            </div>
          )}
          {notice && (
            <div className={cn("flex items-start gap-2 rounded-lg border px-4 py-3 text-sm",
              notice.type === "success" ? "border-brand-primary/30 text-brand-primary" : "border-red-200 text-red-600")}>
              {notice.type === "success" ? <CheckCircle2 className="h-4 w-4 mt-0.5 shrink-0" /> : <AlertCircle className="h-4 w-4 mt-0.5 shrink-0" />}
              <span className="flex-1">{notice.text}</span>
              <button type="button" onClick={() => setNotice(null)} className="text-xs font-semibold hover:underline">Dismiss</button>
            </div>
          )}
          <div className={`mx-0.5 overflow-x-auto rounded-xl border border-border transition-opacity ${loading ? "opacity-60" : ""}`}>
            <table className="w-full text-sm">
              <thead>
                <tr className={HEAD_ROW}>
                  <th className={TH}>Created At</th>
                  <th className={TH}>First Name</th>
                  <th className={TH}>Last Name</th>
                  <th className={TH}>Amount</th>
                  <th className={TH}>Transaction Code</th>
                  <th className={TH}>Loan</th>
                  {canMove && <th className={TH} />}
                </tr>
              </thead>
              <tbody>
                {repayments.length === 0 && (
                  <tr><td colSpan={canMove ? 7 : 6} className="p-6 text-center text-muted-foreground">
                    {filterState.active ? "No repayments match these filters." : "No repayments yet."}
                  </td></tr>
                )}
                {repayments.map((tx) => (
                  <tr key={tx.id} className="border-b border-border hover:bg-accent transition">
                    <td className="px-4 py-3">{new Date(tx.created_at).toLocaleString()}</td>
                    <td className="px-4 py-3">{tx.first_name || "-"}</td>
                    <td className="px-4 py-3">{tx.last_name || "-"}</td>
                    <td className="px-4 py-3">{fmt(tx.amount)}</td>
                    <td className="px-4 py-3 font-mono text-xs">{tx.mpesa_receipt || tx.reference || "-"}</td>
                    <td className="px-4 py-3">{tx.loan_reference || "-"}</td>
                    {canMove && (
                      <td className="px-4 py-3 text-right">
                        {tx.loan_id && (
                          <RepaymentMoveMenu ledgerId={tx.id}
                            onDone={(text) => { setNotice({ type: "success", text }); fetchRepayments(); }} />
                        )}
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <TablePager page={page} count={count} onPageChange={setPage} loading={loading} noun="repayments" />
        </CardContent>
      </Card>
      <PaymentUploadDialog open={uploadOpen} onOpenChange={setUploadOpen} onPosted={fetchRepayments} />
    </div>
  );
}
