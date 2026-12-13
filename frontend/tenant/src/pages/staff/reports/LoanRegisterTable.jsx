/**
 * LoanRegisterTable.jsx
 *
 * Desktop table for the loan-by-loan reports (Loan Book, Closed Loans), driven
 * by the Columns picker: the page passes the columns to show, in order. Full
 * width; scrolls sideways once the user adds more columns than fit.
 */

import { cn } from "@/lib/utils";
import { SortTh, StatusBadge, HEAD_ROW } from "./ReportUI";

/** Every column these reports can show. `total` sums the column in the totals row. */
export function loanRegisterColumns({ fmt, shortDate, showFees = true }) {
  const fees = (r) => Number(r.legal_fee || 0) + Number(r.processing_fee || 0);
  const sum = (key) => (rows) => rows.reduce((a, r) => a + Number(r[key] || 0), 0);
  return [
    { key: "member_name", label: "Client", cls: "font-semibold text-foreground", cell: (r) => r.member_name },
    { key: "membership_number", label: "Mbr #", cls: "font-mono text-muted-foreground", cell: (r) => r.membership_number || "—" },
    { key: "phone", label: "Phone", cls: "text-muted-foreground", cell: (r) => r.phone || "—" },
    { key: "application_ref", label: "Loan Ref", cls: "font-mono font-bold text-foreground", cell: (r) => r.application_ref },
    { key: "loan_product_name", label: "Product", cls: "text-muted-foreground", cell: (r) => r.loan_product_name || "—" },
    { key: "application_date", label: "App Dt", cls: "text-muted-foreground", cell: (r) => shortDate(r.application_date) },
    { key: "disbursement_date", label: "Disb Dt", cls: "text-muted-foreground", cell: (r) => shortDate(r.disbursement_date) },
    { key: "principal_amount", label: "Principal", cls: "font-bold tabular-nums text-foreground",
      cell: (r) => fmt(r.principal_amount), total: sum("principal_amount"), totalCls: "text-brand-primary" },
    { key: "loan_yield", label: "Interest", cls: "tabular-nums text-foreground",
      cell: (r) => fmt(r.loan_yield), total: sum("loan_yield") },
    ...(showFees ? [{
      key: "legal_fee", label: "Fees", cls: "tabular-nums text-muted-foreground",
      cell: (r) => <span title={`Chattel/legal: ${fmt(r.legal_fee)} · Processing: ${fmt(r.processing_fee)}`}>{fmt(fees(r))}</span>,
      total: (rows) => rows.reduce((a, r) => a + fees(r), 0),
    }] : []),
    { key: "amount_paid", label: "Repaid", cls: "font-semibold tabular-nums text-green-700",
      cell: (r) => fmt(r.amount_paid), total: sum("amount_paid"), totalCls: "text-green-700" },
    { key: "due_date", label: "Due Dt", cls: "text-muted-foreground", cell: (r) => shortDate(r.due_date) },
    { key: "outstanding_balance", label: "Balance", cls: "font-bold tabular-nums text-brand-primary",
      cell: (r) => fmt(r.outstanding_balance), total: sum("outstanding_balance"), totalCls: "text-brand-primary" },
    { key: "days_overdue", label: "Days Overdue", cls: "tabular-nums",
      cell: (r) => (r.days_overdue > 0
        ? <span className={r.loan_status === "Closed" ? "text-amber-600" : "text-red-600 font-semibold"}>{r.days_overdue}</span>
        : "—") },
    { key: "loan_status", label: "Status", cls: "",
      cell: (r) => (<>
        <StatusBadge status={r.loan_status} />
        {r.loan_status === "Closed" && r.days_overdue > 0 && (
          <div className="text-[10px] text-amber-600 font-semibold mt-0.5">was {r.days_overdue}d overdue</div>
        )}
      </>) },
    { key: "profit", label: "Margin", cls: "font-bold tabular-nums text-emerald-700",
      cell: (r) => fmt(r.profit), total: sum("profit"), totalCls: "text-emerald-700" },
  ];
}

export function LoanRegisterTable({ columns, rows, sortField, sortDir, onSort, fmt }) {
  return (
    <div className="hidden lg:block w-full overflow-x-auto">
      <table className="w-full text-xs">
        <thead>
          <tr className={HEAD_ROW}>
            {columns.map((c) => (
              <SortTh key={c.key} label={c.label} field={c.key} sortField={sortField} sortDir={sortDir} onSort={onSort} />
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, idx) => (
            <tr key={r.id ?? idx} className={cn(
              "border-b border-border transition-colors",
              r.days_overdue > 0 && r.loan_status !== "Closed" ? "hover:bg-red-50/40" : "hover:bg-brand-primary/5",
            )}>
              {columns.map((c) => (
                <td key={c.key} className={cn("px-4 py-2.5 whitespace-nowrap", c.cls)}>{c.cell(r)}</td>
              ))}
            </tr>
          ))}
          <tr className="bg-brand-primary/5 border-t-2 border-brand-primary/20 font-bold">
            {columns.map((c, i) => (
              <td key={c.key} className={cn("px-4 py-3 tabular-nums whitespace-nowrap", c.totalCls)}>
                {i === 0
                  ? <span className="uppercase tracking-wider text-brand-primary">Totals — {rows.length} loans</span>
                  : c.total ? fmt(c.total(rows)) : ""}
              </td>
            ))}
          </tr>
        </tbody>
      </table>
    </div>
  );
}
