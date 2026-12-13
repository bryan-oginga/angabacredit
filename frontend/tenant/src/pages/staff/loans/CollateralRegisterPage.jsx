import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Card, CardHeader, CardTitle, CardContent } from "@/components/ui/card";
import { useCurrency } from "@/hooks/useCurrency";
import { HEAD_ROW, TH } from "@/pages/staff/reports/ReportUI";
import { PageSpinner } from "@/components/ui/spinner";
import TablePager from "@/components/common/TablePager";
import { usePaginatedFetch } from "@/hooks/usePaginatedFetch";
import FinanceFilterBar, { useFinanceExport, useFinanceFilters } from "@/components/finance/FinanceFilterBar";
import LoanStatusPill from "@/components/loans/LoanStatusPill";
import apiClient from "@/services/api/apiClient";
import StaffService from "@/services/api/StaffService";
import useCollateralTypes from "@/hooks/useCollateralTypes";

/* Collateral Register: every collateral item on every loan, where it is and what it secures. */

const PATH = "loans/collateral-register/";
const CUSTODY = [
  ["held", "Held by us"], ["with_borrower", "With the borrower"], ["repossessed", "Repossessed"],
  ["sold", "Sold"], ["released", "Released"],
];
const LOAN_STATUS = [["open", "Open loans"], ["written_off", "Written off"], ["closed", "Closed"]];
const opts = (pairs) => pairs.map(([value, label]) => ({ value, label }));

const CSV_COLUMNS = [
  { header: "Client", value: (r) => r.member_name },
  { header: "Phone", value: (r) => r.member_phone },
  { header: "Loan", value: (r) => r.loan_ref },
  { header: "Type", value: (r) => r.type_label },
  { header: "Item", value: (r) => r.name },
  { header: "Serial / reg / title no.", value: (r) => r.identifier },
  { header: "Valuation", value: (r) => r.valuation },
  { header: "Forced-sale value", value: (r) => r.figures?.forced_sale_estimate },
  { header: "Lending limit", value: (r) => r.figures?.lending_limit },
  { header: "Custody", value: (r) => r.custody_label },
  { header: "Account manager", value: (r) => r.account_manager },
];

export default function CollateralRegisterPage() {
  const { fmt } = useCurrency();
  const [managers, setManagers] = useState([]);
  const collateralTypes = useCollateralTypes();
  const filterState = useFinanceFilters({ custody: "", type: "", loan_status: "", account_manager: "" });
  const { query } = filterState;
  const { rows, count, page, setPage, loading, loaded, error } = usePaginatedFetch(
    (page) => apiClient.get(PATH, { params: { ...query, page } }).then((r) => r.data), JSON.stringify(query));
  const { runExport, exporting, exportError } = useFinanceExport({
    path: PATH, name: "collateral-register", query, csvColumns: CSV_COLUMNS,
  });

  useEffect(() => {
    StaffService.getLoanOfficers({ scope: "staff" }).then((d) => setManagers(d?.results ?? d ?? [])).catch(() => setManagers([]));
  }, []);

  const selects = [
    { key: "custody", label: "Custody", options: opts(CUSTODY) },
    { key: "type", label: "Type", options: opts(collateralTypes.types.map((t) => [t.key, t.label])) },
    { key: "loan_status", label: "Loan", options: opts(LOAN_STATUS) },
    ...(managers.length ? [{
      key: "account_manager", label: "Account manager",
      options: [{ value: "none", label: "No account manager" },
        ...managers.map((m) => ({ value: String(m.id), label: m.full_name || m.name }))],
    }] : []),
  ];

  if (!loaded) return <PageSpinner label="Loading collateral…" />;

  return (
    <div className="py-6 px-6 lg:px-16 xl:px-28 w-full">
      <Card className="border-0 shadow-none bg-transparent">
        <CardHeader className="px-0 space-y-0">
          <CardTitle className="text-xl font-bold">Collateral Register</CardTitle>
          <p className="text-sm text-muted-foreground">Every collateral item, where it is, and the loan it secures.</p>
        </CardHeader>
        <CardContent className="px-0 space-y-3">
          <FinanceFilterBar {...filterState} selects={selects} dates={false}
            placeholder="Search item, serial, reg no., client, loan…"
            onExport={runExport} exporting={exporting} exportError={exportError} exportDisabled={count === 0} />
          {error && (
            <div className="rounded-lg border border-red-200 px-4 py-3 text-sm text-red-600">
              Couldn't load the register: {error.message || String(error)}
            </div>
          )}
          <div className={`mx-0.5 overflow-x-auto rounded-xl border border-border transition-opacity ${loading ? "opacity-60" : ""}`}>
            <table className="w-full text-sm">
              <thead>
                <tr className={HEAD_ROW}>
                  <th className={TH}>Item</th>
                  <th className={TH}>Serial / Reg / Title No.</th>
                  <th className={`${TH} text-right`}>Valuation</th>
                  <th className={TH}>Custody</th>
                  <th className={TH}>Client</th>
                  <th className={TH}>Phone</th>
                  <th className={TH}>Loan</th>
                  <th className={TH}>Account Manager</th>
                </tr>
              </thead>
              <tbody>
                {rows.length === 0 && (
                  <tr><td colSpan={8} className="p-6 text-center text-muted-foreground">
                    {filterState.active ? "No collateral matches these filters." : "No collateral recorded yet."}
                  </td></tr>
                )}
                {rows.map((r) => (
                  <tr key={r.id} className="border-b border-border hover:bg-accent transition">
                    <td className="px-4 py-3">
                      <p className="font-medium text-foreground">{r.name}</p>
                      <p className="text-xs text-muted-foreground">
                        {[r.type_label, r.make_model, r.condition].filter(Boolean).join(" · ")}
                        {r.files ? ` · ${r.files} file${r.files > 1 ? "s" : ""}` : ""}
                      </p>
                    </td>
                    <td className="px-4 py-3 font-mono text-xs">{r.identifier || "-"}</td>
                    <td className="px-4 py-3 text-right tabular-nums whitespace-nowrap">
                      <p>{r.valuation ? fmt(r.valuation) : "-"}</p>
                      {r.figures?.forced_sale_estimate != null && (
                        <p className="text-xs text-muted-foreground">Forced sale {fmt(r.figures.forced_sale_estimate)}</p>
                      )}
                      {r.figures?.lending_limit != null && (
                        <p className="text-xs text-muted-foreground">Lend up to {fmt(r.figures.lending_limit)}</p>
                      )}
                    </td>
                    <td className="px-4 py-3 whitespace-nowrap">
                      <p>{r.custody_label}</p>
                      {r.custody_since && <p className="text-xs text-muted-foreground">since {r.custody_since}</p>}
                    </td>
                    <td className="px-4 py-3">
                      <Link to={`/members/${r.member_id}`} className="hover:underline text-brand-primary dark:text-brand-secondary">
                        {r.member_name}
                      </Link>
                    </td>
                    <td className="px-4 py-3 whitespace-nowrap">{r.member_phone || "-"}</td>
                    <td className="px-4 py-3 whitespace-nowrap">
                      <Link to={`/loan-applications/${r.loan_id}`} className="font-mono text-xs hover:underline">{r.loan_ref}</Link>
                      <div className="mt-1"><LoanStatusPill status={r.loan_status} /></div>
                    </td>
                    <td className="px-4 py-3">{r.account_manager || "-"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <TablePager page={page} count={count} onPageChange={setPage} loading={loading} noun="items" />
        </CardContent>
      </Card>
    </div>
  );
}
