import FinanceService from "@/services/api/FinanceService";
import { useCurrency } from "@/hooks/useCurrency";
import TransactionTypePill from "@/components/finance/TransactionTypePill";
import TransactionStatusPill from "@/components/finance/TransactionStatusPill";
import { Card, CardHeader, CardTitle, CardContent } from "@/components/ui/card";
import { HEAD_ROW, TH } from "@/pages/staff/reports/ReportUI";
import { PageSpinner } from "@/components/ui/spinner";
import TablePager from "@/components/common/TablePager";
import FinanceFilterBar, { useFinanceExport, useFinanceFilters } from "@/components/finance/FinanceFilterBar";
import { usePaginatedFetch } from "@/hooks/usePaginatedFetch";

const SELECTS = [
  { key: "purpose", label: "Purpose", options: [
    { value: "REPAYMENT", label: "Repayment" },
    { value: "DISBURSEMENT", label: "Disbursement" },
    { value: "UNALLOCATED", label: "Unallocated" },
  ] },
  { key: "flow", label: "Flow", options: [
    { value: "C2B", label: "Mobile money in" },
    { value: "B2C", label: "Mobile money out" },
    { value: "MANUAL", label: "Manual" },
  ] },
  { key: "status", label: "Status", options: [
    { value: "COMPLETED", label: "Completed" },
    { value: "PENDING", label: "Pending" },
    { value: "FAILED", label: "Failed" },
  ] },
];

const FLOW_LABELS = Object.fromEntries(SELECTS.find((s) => s.key === "flow").options.map((o) => [o.value, o.label]));

const CSV_COLUMNS = [
  { header: "Created", value: (t) => new Date(t.created_at).toLocaleString() },
  { header: "Client", value: (t) => t.member_name },
  { header: "Phone", value: (t) => t.phone_number },
  { header: "Amount", value: (t) => t.amount },
  { header: "Receipt Number", value: (t) => t.transaction_ref },
  { header: "Reference", value: (t) => t.loan_reference },
  { header: "Purpose", value: (t) => t.purpose },
  { header: "Flow", value: (t) => t.flow },
  { header: "Status", value: (t) => t.status },
];

const AllTransactions = () => {
  const { fmt } = useCurrency();
  const filterState = useFinanceFilters({ purpose: "", flow: "", status: "" });
  const { query } = filterState;
  const queryKey = JSON.stringify(query);

  const { rows: transactions, count, page, setPage, loading, loaded, error } =
    usePaginatedFetch((page) => FinanceService.getAllTransactions({ ...query, page }), queryKey);

  const { runExport, exporting, exportError } = useFinanceExport({
    path: "finance/all-transactions/", name: "money-in-out", query, csvColumns: CSV_COLUMNS,
  });

  if (!loaded) return <PageSpinner label="Loading transactions…" />;

  return (
    <div className="py-6 px-4 sm:px-6 lg:px-16 xl:px-28 w-full">
      <Card className="border-0 shadow-none bg-transparent">
        <CardHeader className="px-0">
          <CardTitle className="text-xl font-bold">Money In &amp; Out</CardTitle>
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
              Couldn't load transactions: {error.message || String(error)}
            </div>
          )}

          <div className={`mx-0.5 overflow-x-auto rounded-xl border border-border transition-opacity ${loading ? "opacity-60" : ""}`}>
            <table className="w-full text-sm">
              <thead>
                <tr className={HEAD_ROW}>
                  <th className={TH}>Created</th>
                  <th className={TH}>Client</th>
                  <th className={TH}>Amount</th>
                  <th className={TH}>Receipt Number</th>
                  <th className={TH}>Reference</th>
                  <th className={TH}>Purpose</th>
                  <th className={TH}>Flow</th>
                  <th className={TH}>Status</th>
                </tr>
              </thead>

              <tbody>
                {transactions.length === 0 && (
                  <tr><td colSpan={8} className="p-6 text-center text-muted-foreground">
                    {filterState.active ? "No transactions match these filters." : "No transactions yet."}
                  </td></tr>
                )}
                {transactions.map((tx) => (
                  <tr key={tx.id} className="border-b border-border hover:bg-accent transition">
                    <td className="px-4 py-3 whitespace-nowrap">{new Date(tx.created_at).toLocaleString()}</td>
                    <td className="px-4 py-3 whitespace-nowrap">{tx.member_name || "-"}</td>
                    <td className="px-4 py-3 whitespace-nowrap">{fmt(tx.amount)}</td>
                    <td className="px-4 py-3">{tx.transaction_ref || "-"}</td>
                    <td className="px-4 py-3">{tx.loan_reference || "-"}</td>
                    <td className="px-4 py-3"><TransactionTypePill type={tx.purpose} /></td>
                    <td className="px-4 py-3 whitespace-nowrap text-muted-foreground">{FLOW_LABELS[tx.flow] || tx.flow}</td>
                    <td className="px-4 py-3">
                      <TransactionStatusPill status={tx.status} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <TablePager page={page} count={count} onPageChange={setPage} loading={loading} noun="transactions" />
        </CardContent>
      </Card>
    </div>
  );
};
export default AllTransactions;
