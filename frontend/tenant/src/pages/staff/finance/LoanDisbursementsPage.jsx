import FinanceService from "@/services/api/FinanceService";
import { cn } from "@/lib/utils";
import { Card, CardHeader, CardTitle, CardContent } from "@/components/ui/card";
import { useCurrency } from "@/hooks/useCurrency";
import { HEAD_ROW, TH } from "@/pages/staff/reports/ReportUI";
import { PageSpinner } from "@/components/ui/spinner";
import TablePager from "@/components/common/TablePager";
import FinanceFilterBar, { useFinanceExport, useFinanceFilters } from "@/components/finance/FinanceFilterBar";
import { usePaginatedFetch } from "@/hooks/usePaginatedFetch";

const SELECTS = [
  { key: "source", label: "Source", options: [
    { value: "mpesa", label: "Mobile money / system" },
    { value: "manual", label: "Manual / import" },
  ] },
];

// Soft pill + dot, same look as LoanStatusPill.
const STATUS_STYLES = {
  COMPLETED: { pill: "bg-brand-primary/10 text-brand-primary ring-brand-primary/25 dark:bg-brand-primary/30 dark:text-white", dot: "bg-brand-primary dark:bg-brand-secondary" },
  PENDING:   { pill: "bg-amber-50 text-amber-800 ring-amber-200 dark:bg-amber-500/10 dark:text-amber-300 dark:ring-amber-500/30", dot: "bg-amber-400" },
  FAILED:    { pill: "bg-red-50 text-red-700 ring-red-200 dark:bg-red-500/10 dark:text-red-300 dark:ring-red-500/30", dot: "bg-red-500" },
};
const FALLBACK_STYLE = { pill: "bg-muted text-muted-foreground ring-border", dot: "bg-muted-foreground/50" };

function StatusPill({ status }) {
  const key = String(status || "").toUpperCase();
  const st = STATUS_STYLES[key] ?? FALLBACK_STYLE;
  const label = key ? key.charAt(0) + key.slice(1).toLowerCase() : "-";
  return (
    <span className={cn("inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-2.5 py-1 text-xs font-semibold ring-1 ring-inset", st.pill)}>
      <span className={cn("h-1.5 w-1.5 rounded-full", st.dot)} />
      {label}
    </span>
  );
}

const CSV_COLUMNS = [
  { header: "Client ID", value: (t) => t.membership_number },
  { header: "Client", value: (t) => t.member_name },
  { header: "Phone", value: (t) => t.phone_number },
  { header: "Loan Ref", value: (t) => t.loan_reference },
  { header: "Amount", value: (t) => t.amount },
  { header: "Transaction Code", value: (t) => t.mpesa_receipt },
  { header: "Status", value: (t) => t.status },
  { header: "Completed At", value: (t) => (t.transaction_completed_at ? new Date(t.transaction_completed_at).toLocaleString() : "") },
];

export default function LoanDisbursement() {
  const { fmt } = useCurrency();
  const filterState = useFinanceFilters({ source: "" });
  const { query } = filterState;
  const queryKey = JSON.stringify(query);

  const { rows: disbursements, count, page, setPage, loading, loaded, error } =
    usePaginatedFetch((page) => FinanceService.getDisbursements({ ...query, page }), queryKey);

  const { runExport, exporting, exportError } = useFinanceExport({
    path: "finance/disbursements/", name: "disbursements", query, csvColumns: CSV_COLUMNS,
  });

  if (!loaded) return <PageSpinner label="Loading disbursements…" />;

  return (
    <div className="py-6 px-4 sm:px-6 lg:px-16 xl:px-28 w-full">
      <Card className="border-0 shadow-none bg-transparent">
        <CardHeader className="px-0">
          <CardTitle className="text-xl font-bold">Disbursements</CardTitle>
        </CardHeader>
        <CardContent className="px-0 space-y-3">
          <FinanceFilterBar
            {...filterState}
            selects={SELECTS}
            placeholder="Search client, ID, phone, loan…"
            onExport={runExport}
            exporting={exporting}
            exportError={exportError}
            exportDisabled={count === 0}
          />

          {error && (
            <div className="rounded-lg border border-red-200 px-4 py-3 text-sm text-red-600">
              Couldn't load disbursements: {error.message || String(error)}
            </div>
          )}

          <div className={`mx-0.5 overflow-x-auto rounded-xl border border-border transition-opacity ${loading ? "opacity-60" : ""}`}>
            <table className="w-full text-sm">
              <thead>
                <tr className={HEAD_ROW}>
                  <th className={TH}>ID</th>
                  <th className={TH}>Client</th>
                  <th className={TH}>Loan Ref</th>
                  <th className={TH}>Amount</th>
                  <th className={TH}>Transaction Code</th>
                  <th className={TH}>Phone</th>
                  <th className={TH}>Completed At</th>
                  <th className={TH}>Status</th>
                </tr>
              </thead>
              <tbody>
                {disbursements.length === 0 && (
                  <tr><td colSpan={8} className="p-6 text-center text-muted-foreground">
                    {filterState.active ? "No disbursements match these filters." : "No disbursements yet."}
                  </td></tr>
                )}
                {disbursements.map((tx) => (
                  <tr key={tx.id} className="border-b border-border hover:bg-accent transition">
                    <td className="px-4 py-3">{tx.membership_number}</td>
                    <td className="px-4 py-3">{tx.member_name || "-"}</td>
                    <td className="px-4 py-3">{tx.loan_reference || "-"}</td>
                    <td className="px-4 py-3">{fmt(tx.amount)}</td>
                    <td className="px-4 py-3">{tx.mpesa_receipt && tx.mpesa_receipt !== tx.loan_reference ? tx.mpesa_receipt : "-"}</td>
                    <td className="px-4 py-3">{tx.phone_number}</td>
                    <td className="px-4 py-3">{tx.transaction_completed_at ? new Date(tx.transaction_completed_at).toLocaleString() : "-"}</td>
                    <td className="px-4 py-3"><StatusPill status={tx.status} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <TablePager page={page} count={count} onPageChange={setPage} loading={loading} noun="disbursements" alwaysShow />
        </CardContent>
      </Card>
    </div>
  );
}
