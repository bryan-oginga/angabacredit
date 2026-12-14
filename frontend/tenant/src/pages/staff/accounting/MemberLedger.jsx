/**
 * Finance → Client Ledger (/finance/client-ledger)
 *
 * Every money movement on the client ledger (finance.GeneralLedger): all
 * clients by default, or one client picked from the search. Not the
 * double-entry books — those are under Accounting — so columns read
 * Money In / Money Out rather than debit / credit.
 */
import { useEffect, useState } from "react";
import FinanceService from "@/services/api/FinanceService";
import MemberService from "@/services/api/MemberService";
import { useCurrency } from "@/hooks/useCurrency";
import { Card, CardHeader, CardTitle, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Search, X } from "lucide-react";
import { InlineSpinner } from "@/components/ui/spinner";
import { HEAD_ROW, TH } from "@/pages/staff/reports/ReportUI";
import { ledgerTypeLabel } from "./ledgerLabels";
import ExportButtons from "@/components/common/ExportButtons";
import apiClient from "@/services/api/apiClient";
import { downloadBlob, today } from "@/lib/csv";

const PAGE_SIZE = 20; // the API's page size (REST_FRAMEWORK PAGE_SIZE)

export function MoneyCells({ tx, sym }) {
  const amount = `${sym} ${Number(tx.amount).toLocaleString()}`;
  const isIn = tx.entry_type === "CREDIT";
  return (
    <>
      <td className="px-4 py-3 whitespace-nowrap text-right tabular-nums text-emerald-700 dark:text-emerald-400">{isIn ? amount : ""}</td>
      <td className="px-4 py-3 whitespace-nowrap text-right tabular-nums">{isIn ? "" : amount}</td>
    </>
  );
}

export default function MemberLedger() {
  const { sym } = useCurrency();
  const [members, setMembers] = useState([]);
  const [search, setSearch] = useState("");
  const [picking, setPicking] = useState(false);
  const [selectedMember, setSelectedMember] = useState(null);
  const [page, setPage] = useState(1);
  const [data, setData] = useState({ results: [], count: 0, next: null });
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    MemberService.listMembers().then((res) => setMembers(res.results || [])).catch(() => setMembers([]));
  }, []);

  useEffect(() => {
    setLoading(true);
    const params = { page, ...(selectedMember ? { member: selectedMember.id } : {}) };
    FinanceService.getGeneralLedger(params)
      .then((response) => setData(Array.isArray(response)
        ? { results: response, count: response.length, next: null }
        : { results: response.results ?? [], count: response.count ?? 0, next: response.next }))
      .catch(() => setData({ results: [], count: 0, next: null }))
      .finally(() => setLoading(false));
  }, [selectedMember, page]);

  // The whole ledger (or the chosen client's), every page, from the API.
  const runExport = async (format) => {
    const params = { export: format, ...(selectedMember ? { member: selectedMember.id } : {}) };
    const res = await apiClient.get("finance/general-ledger/", { params, responseType: "blob" });
    const who = selectedMember ? `-${selectedMember.membership_number || selectedMember.id}` : "";
    downloadBlob(res.data, `client-ledger${who}-${today()}.${format}`);
  };

  const pick = (m) => { setSelectedMember(m); setPicking(false); setSearch(""); setPage(1); };

  const visibleMembers = members.filter((m) => {
    const q = search.toLowerCase();
    if (!q) return true;
    return (m.full_name || "").toLowerCase().includes(q) || (m.membership_number || "").toLowerCase().includes(q);
  });
  const allClients = !selectedMember;
  const pages = Math.max(1, Math.ceil(data.count / PAGE_SIZE));

  return (
    <div className="min-h-screen bg-background py-6 px-4 sm:px-6 lg:px-16 xl:px-28">
      <div className="space-y-4">
      <Card className="border-0 shadow-none bg-transparent">
        <CardHeader className="px-0 flex flex-row flex-wrap items-center justify-between gap-2 space-y-0">
          <CardTitle className="text-xl font-bold">Client Ledger</CardTitle>
          <ExportButtons excel={() => runExport("xlsx")} pdf={() => runExport("pdf")} />
        </CardHeader>
        <CardContent className="space-y-3 px-0">
          <div className="flex items-center justify-between rounded-md border px-4 py-2.5">
            <span className="text-sm font-medium">
              {allClients ? "All clients" : <>{selectedMember.full_name} <span className="font-mono text-xs text-muted-foreground">({selectedMember.membership_number})</span></>}
            </span>
            <div className="flex items-center gap-3">
              {!allClients && (
                <button className="inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground" onClick={() => pick(null)}>
                  <X className="h-3 w-3" />All clients
                </button>
              )}
              <button className="text-xs text-brand-primary font-semibold" onClick={() => setPicking((p) => !p)}>
                {allClients ? "Choose a client" : "Change client"}
              </button>
            </div>
          </div>
          {picking && (
            <>
              <div className="relative max-w-sm">
                <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-3.5 w-3.5 text-muted-foreground pointer-events-none" />
                <Input autoFocus placeholder="Search by name or membership no…" value={search}
                  onChange={(e) => setSearch(e.target.value)} className="pl-8" />
              </div>
              <div className="max-h-64 overflow-y-auto rounded-md border divide-y">
                {visibleMembers.slice(0, 30).map((m) => (
                  <button key={m.id} onClick={() => pick(m)}
                    className="w-full text-left px-4 py-2.5 text-sm hover:bg-accent transition-colors flex items-center justify-between">
                    <span className="font-medium">{m.full_name}</span>
                    <span className="font-mono text-xs text-muted-foreground">{m.membership_number}</span>
                  </button>
                ))}
                {visibleMembers.length === 0 && <p className="px-4 py-6 text-sm text-muted-foreground">No clients found.</p>}
              </div>
            </>
          )}
        </CardContent>
      </Card>

      <Card className="border-0 shadow-none bg-transparent">
        <CardContent className="pt-6 px-0">
          {loading ? (
            <InlineSpinner label="Loading ledger…" />
          ) : (
            <>
              <div className="mx-0.5 overflow-x-auto rounded-xl border border-border">
                <table className="w-full text-sm">
                  <thead>
                    <tr className={HEAD_ROW}>
                      <th className={TH}>Date</th>
                      {allClients && <th className={TH}>Client</th>}
                      <th className={TH}>Loan Ref</th>
                      <th className={TH}>Type</th>
                      <th className={`${TH} text-right`}>Money In</th>
                      <th className={`${TH} text-right`}>Money Out</th>
                      <th className={TH}>Receipt</th>
                      <th className={TH}>Description</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.results.length === 0 ? (
                      <tr><td colSpan={allClients ? 8 : 7} className="p-6 text-center text-muted-foreground">
                        {allClients ? "No ledger entries yet." : "No ledger entries for this client."}
                      </td></tr>
                    ) : data.results.map((tx) => (
                      <tr key={tx.id} className="border-b hover:bg-accent transition">
                        <td className="px-4 py-3 whitespace-nowrap">{new Date(tx.transaction_date).toLocaleDateString()}</td>
                        {allClients && <td className="px-4 py-3 whitespace-nowrap">{tx.member || "-"}</td>}
                        <td className="px-4 py-3 whitespace-nowrap">{tx.reference || "-"}</td>
                        <td className="px-4 py-3 whitespace-nowrap">{ledgerTypeLabel(tx.transaction_type)}</td>
                        <MoneyCells tx={tx} sym={sym} />
                        <td className="px-4 py-3 font-mono text-xs">{tx.mpesa_receipt || "-"}</td>
                        <td className="px-4 py-3 max-w-[260px] truncate" title={tx.description}>{tx.description}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {data.count > PAGE_SIZE && (
                <div className="flex items-center justify-between pt-3 text-sm">
                  <span className="text-muted-foreground">{data.count.toLocaleString()} entries</span>
                  <div className="flex items-center gap-2">
                    <Button variant="outline" size="sm" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>Newer</Button>
                    <span className="text-muted-foreground">Page {page} of {pages}</span>
                    <Button variant="outline" size="sm" disabled={!data.next} onClick={() => setPage((p) => p + 1)}>Older</Button>
                  </div>
                </div>
              )}
            </>
          )}
        </CardContent>
      </Card>
      </div>
    </div>
  );
}
