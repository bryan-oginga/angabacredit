/**
 * Client detail → Accounts: money held for the client outside their loans —
 * their Client balance (overpayments) and each of the organisation's account
 * types (e.g. Repossession, paid in through the paybill as ID#REPO).
 * Moving money between accounts happens in Finance → Reconciliation.
 * Backend: finance/api/views/member_account_views.py
 */
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ArrowRightLeft, ChevronDown, ChevronRight, Loader2, Wallet } from "lucide-react";
import MemberAccountService from "@/services/api/MemberAccountService";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import {
  Table, TableBody, TableCell, TableHead, TableHeader, TableRow,
} from "@/components/ui/table";
import { cn } from "@/lib/utils";

export default function MemberAccountsTab({ memberId, fmt, fmtDate, canMove }) {
  const [data, setData] = useState(null);
  const [open, setOpen] = useState(null);

  useEffect(() => {
    setData(null);
    MemberAccountService.forMember(memberId).then(setData).catch(() => setData(false));
  }, [memberId]);

  if (data === null) {
    return <div className="flex justify-center py-10"><Loader2 className="h-5 w-5 animate-spin text-brand-primary" /></div>;
  }
  if (data === false) {
    return <p className="py-6 text-center text-sm text-red-600">Couldn&apos;t load this client&apos;s accounts.</p>;
  }

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm text-muted-foreground">
          Money held for this client outside their loans. A plain ID number as the payment reference pays their loan;
          ID#CODE pays into that account.
        </p>
        {canMove && (
          <Button asChild size="sm" variant="outline">
            <Link to="/finance/reconciliation"><ArrowRightLeft className="h-3.5 w-3.5 mr-1.5" />Move money</Link>
          </Button>
        )}
      </div>

      {data.accounts.map((a) => {
        const key = a.account_type?.id ?? "default";
        const expanded = open === key;
        return (
          <Card key={key} className="overflow-hidden border-border shadow-sm">
            <button type="button" onClick={() => setOpen(expanded ? null : key)}
              className="flex w-full flex-wrap items-center gap-4 px-4 py-3.5 text-left hover:bg-accent/50">
              <Wallet className="h-5 w-5 shrink-0 text-brand-primary dark:text-brand-secondary" />
              <div className="min-w-0 flex-1">
                <p className="font-semibold text-foreground">
                  {a.label}
                  {a.account_type && <span className="ml-2 font-mono text-xs text-brand-primary dark:text-brand-secondary">#{a.account_type.code}</span>}
                  {a.account_type && !a.account_type.is_active && <span className="ml-2 text-xs font-normal text-muted-foreground">(switched off)</span>}
                </p>
                <p className="text-xs text-muted-foreground">
                  {a.paybill_account ? <>Pays in with account number <span className="font-mono text-foreground">{a.paybill_account}</span></>
                    : a.account_type ? "Add the client's ID number so they can pay into it" : "Loan overpayments land here"}
                </p>
              </div>
              <div className="text-right">
                <p className="text-lg font-bold tabular-nums text-foreground">{fmt(a.balance)}</p>
                {a.available !== a.balance && <p className="text-xs text-muted-foreground">{fmt(a.available)} available</p>}
              </div>
              {expanded ? <ChevronDown className="h-4 w-4 text-muted-foreground" /> : <ChevronRight className="h-4 w-4 text-muted-foreground" />}
            </button>

            {expanded && (
              <div className="border-t border-border">
                <div className="flex flex-wrap gap-6 px-4 py-2.5 text-xs text-muted-foreground">
                  <span>Account no. <span className="font-mono text-foreground">{a.account_number || "Not opened yet"}</span></span>
                  <span>Paid in {fmt(a.total_in)}</span>
                  <span>Paid out {fmt(a.total_out)}</span>
                </div>
                {a.entries.length === 0 ? (
                  <p className="px-4 pb-4 text-sm text-muted-foreground">Nothing in or out yet.</p>
                ) : (
                  <div className="overflow-x-auto">
                    <Table>
                      <TableHeader>
                        <TableRow className="bg-brand-primary hover:bg-brand-primary">
                          <TableHead className="text-white">Date</TableHead>
                          <TableHead className="text-white">Details</TableHead>
                          <TableHead className="text-white">Ref</TableHead>
                          <TableHead className="text-white text-right">In</TableHead>
                          <TableHead className="text-white text-right">Out</TableHead>
                          <TableHead className="text-white text-right">Balance</TableHead>
                        </TableRow>
                      </TableHeader>
                      <TableBody>
                        {a.entries.map((e) => (
                          <TableRow key={e.id}>
                            <TableCell className="whitespace-nowrap text-xs text-muted-foreground">{fmtDate(e.date)}</TableCell>
                            <TableCell className="text-sm">{e.description}</TableCell>
                            <TableCell className="font-mono text-xs">{e.receipt || "—"}</TableCell>
                            <TableCell className={cn("text-right tabular-nums text-sm", e.type === "CREDIT" && "font-semibold text-brand-primary dark:text-brand-secondary")}>
                              {e.type === "CREDIT" ? fmt(e.amount) : ""}
                            </TableCell>
                            <TableCell className="text-right tabular-nums text-sm">{e.type === "DEBIT" ? fmt(e.amount) : ""}</TableCell>
                            <TableCell className="text-right tabular-nums text-sm">{fmt(e.balance_after)}</TableCell>
                          </TableRow>
                        ))}
                      </TableBody>
                    </Table>
                  </div>
                )}
              </div>
            )}
          </Card>
        );
      })}
    </div>
  );
}
