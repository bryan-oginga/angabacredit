import { useEffect, useState } from "react";
import FinanceService from "@/services/api/FinanceService";
import LoanService from "@/services/api/LoanService";
import { useCurrency } from "@/hooks/useCurrency";
import { Card, CardHeader, CardTitle, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Search } from "lucide-react";
import { InlineSpinner } from "@/components/ui/spinner";
import { ledgerTypeLabel } from "./ledgerLabels";
import { HEAD_ROW, TH } from "@/pages/staff/reports/ReportUI";
import { MoneyCells } from "./MemberLedger";
import TablePager from "@/components/common/TablePager";
import { usePaginatedFetch } from "@/hooks/usePaginatedFetch";
import FinanceFilterBar, { useFinanceExport, useFinanceFilters } from "@/components/finance/FinanceFilterBar";

const SELECTS = [
  { key: "direction", label: "Direction", options: [
    { value: "in", label: "Money in" },
    { value: "out", label: "Money out" },
  ] },
];

const CSV_COLUMNS = [
  { header: "Date", value: (t) => new Date(t.transaction_date).toLocaleString() },
  { header: "Type", value: (t) => ledgerTypeLabel(t.transaction_type) },
  { header: "Money In", value: (t) => (t.entry_type === "CREDIT" ? t.amount : "") },
  { header: "Money Out", value: (t) => (t.entry_type === "CREDIT" ? "" : t.amount) },
  { header: "Receipt", value: (t) => t.mpesa_receipt || t.reference },
  { header: "Description", value: (t) => t.description },
];

export default function LoanLedger() {
  const { sym } = useCurrency();
  const [loans, setLoans] = useState([]);
  const [search, setSearch] = useState("");
  const [selectedLoan, setSelectedLoan] = useState(null);
  const filterState = useFinanceFilters({ direction: "" });
  const ledgerQuery = selectedLoan ? { ...filterState.query, loan_application: selectedLoan.id } : null;
  const { rows: ledger, count, page, setPage, loading } = usePaginatedFetch(
    (page) => (ledgerQuery ? FinanceService.getGeneralLedger({ ...ledgerQuery, page }) : []),
    JSON.stringify(ledgerQuery),
  );
  const { runExport, exporting, exportError } = useFinanceExport({
    path: "finance/general-ledger/",
    name: `loan-ledger-${selectedLoan?.application_ref || ""}`,
    query: ledgerQuery || {},
    csvColumns: CSV_COLUMNS,
  });

  useEffect(() => {
    LoanService.listLoanApplications().then((res) => setLoans(res || [])).catch(() => setLoans([]));
  }, []);

  const visibleLoans = loans.filter((l) => {
    const q = search.toLowerCase();
    if (!q) return true;
    return (
      (l.application_ref || "").toLowerCase().includes(q) ||
      (l.applicant?.full_name || "").toLowerCase().includes(q)
    );
  });

  return (
    <div className="min-h-screen bg-background py-6 px-4 sm:px-6 lg:px-16 xl:px-28">
      <div className="space-y-4">
      <Card className="border-0 shadow-none bg-transparent">
        <CardHeader className="px-0">
          <CardTitle className="text-xl font-bold">Loan Ledger</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3 px-0">
          {!selectedLoan ? (
            <>
              <div className="relative max-w-sm">
                <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-3.5 w-3.5 text-muted-foreground pointer-events-none" />
                <Input
                  placeholder="Search by loan ref or client…"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  className="pl-8"
                />
              </div>
              <div className="max-h-64 overflow-y-auto rounded-md border divide-y">
                {visibleLoans.slice(0, 30).map((l) => (
                  <button
                    key={l.id}
                    onClick={() => setSelectedLoan(l)}
                    className="w-full text-left px-4 py-2.5 text-sm hover:bg-accent transition-colors flex items-center justify-between"
                  >
                    <span className="font-mono text-xs font-semibold">{l.application_ref}</span>
                    <span className="text-muted-foreground">{l.applicant?.full_name}</span>
                  </button>
                ))}
                {visibleLoans.length === 0 && (
                  <p className="px-4 py-6 text-sm text-muted-foreground">No loans found.</p>
                )}
              </div>
            </>
          ) : (
            <div className="flex items-center justify-between rounded-md border px-4 py-2.5">
              <span className="text-sm font-medium">
                {selectedLoan.application_ref} — {selectedLoan.applicant?.full_name}
              </span>
              <button className="text-xs text-brand-primary font-semibold" onClick={() => { setSelectedLoan(null); filterState.clear(); }}>
                Change loan
              </button>
            </div>
          )}
        </CardContent>
      </Card>

      {selectedLoan && (
        <Card className="border-0 shadow-none bg-transparent">
          <CardContent className="pt-6 px-0 space-y-3">
            <FinanceFilterBar
              {...filterState}
              selects={SELECTS}
              placeholder="Search receipt or reference…"
              onExport={runExport}
              exporting={exporting}
              exportError={exportError}
              exportDisabled={count === 0}
            />
            {loading && ledger.length === 0 ? (
              <InlineSpinner label="Loading ledger…" />
            ) : (
              <div className={`mx-0.5 overflow-x-auto rounded-xl border border-border transition-opacity ${loading ? "opacity-60" : ""}`}>
                <table className="w-full text-sm">
                  <thead>
                    <tr className={HEAD_ROW}>
                      <th className={TH}>Date</th>
                      <th className={TH}>Type</th>
                      <th className={`${TH} text-right`}>Money In</th>
                      <th className={`${TH} text-right`}>Money Out</th>
                      <th className={TH}>Receipt</th>
                      <th className={TH}>Description</th>
                    </tr>
                  </thead>
                  <tbody>
                    {ledger.length === 0 ? (
                      <tr><td colSpan={6} className="p-6 text-center text-muted-foreground">{filterState.active ? "No entries match these filters." : "No ledger entries for this loan."}</td></tr>
                    ) : ledger.map((tx) => (
                      <tr key={tx.id} className="border-b hover:bg-accent transition">
                        <td className="px-4 py-3 whitespace-nowrap">{new Date(tx.transaction_date).toLocaleString()}</td>
                        <td className="px-4 py-3 whitespace-nowrap">{ledgerTypeLabel(tx.transaction_type)}</td>
                        <MoneyCells tx={tx} sym={sym} />
                        <td className="px-4 py-3 font-mono text-xs">{tx.mpesa_receipt || tx.reference || "-"}</td>
                        <td className="px-4 py-3">{tx.description}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            <TablePager page={page} count={count} onPageChange={setPage} loading={loading} noun="entries" />
          </CardContent>
        </Card>
      )}
      </div>
    </div>
  );
}
