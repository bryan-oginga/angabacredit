/**
 * LoanStatementPage.jsx
 *
 * Route:  /loan-applications/:loanId/statement
 * State:  { applicantName }   (passed via navigate)
 *
 * ONE specific loan — details + all its transactions.
 *
 * LoanService methods needed:
 *   getLoanApplication(loanId)    → already exists
 *   getLoanTransactions(loanId)   → Transaction[] { id, loan_ref, date, amount, type, method, reference, notes }
 *   getBusinessSettings()         → { name, logo_url, address, phone, email, website }
 */

import { Fragment, useEffect, useState, useMemo } from "react";
import ExportButtons from "@/components/common/ExportButtons";
import RepaymentMoveMenu from "@/components/reconciliation/RepaymentMoveMenu";
import { useParams, useLocation, useNavigate } from "react-router-dom";
import LoanService from "@/services/api/LoanService";
import { Card, CardContent } from "@/components/ui/card";
import { useLocalization } from "@/contexts/localization/LocalizationContext";
import { cn } from "@/lib/utils";
import { StatCard, StatGrid, SearchField, FilterSelect, ClearFilters, ListTitle } from "@/components/common/ListToolbar";
import { ArrowLeft, ChevronDown, Loader2 } from "lucide-react";

const fmtDate = (v) =>
  v ? new Date(v).toLocaleDateString("en-KE", { day: "numeric", month: "short", year: "numeric" }) : "—";

const fmtMoney = (v, sym) =>
  `${sym} ${Number(v ?? 0).toLocaleString("en-KE", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

// Overdue / due today come from the server, the same as on the loan page and lists.
const statusLabel = (loan) => {
  const s = loan.display_status || loan.loan_status;
  return (s === "Disbursed" ? "Active" : s)?.replace(/_/g, " ");
};

// Same look as ClientStatement: plain coloured text, red only for penalties.
const TX_TONES = {
  Disbursement: "text-foreground",
  Repayment:    "text-brand-primary dark:text-brand-secondary",
  Rollover:     "text-foreground",
  Penalty:      "text-red-600 dark:text-red-400",
};
const txTone = (t) => TX_TONES[t] ?? "text-muted-foreground";
// Short labels so the Type column stays narrow
const TX_LABELS = { Disbursement: "Payout", Repayment: "Repaid" };
const txLabel = (t) => TX_LABELS[t] ?? t;

// Where one repayment went, as booked in the ledger. Rows with nothing are left out.
const SPLIT_PARTS = [
  ["principal",   "Principal"],
  ["interest",    "Interest"],
  ["fees",        "Fees"],
  ["penalty",     "Penalty"],
  ["overpayment", "Overpayment (wallet)"],
];

function RepaymentSplit({ tx, currencySymbol }) {
  const b = tx.breakdown;
  if (!b) {
    return (
      <p className="text-xs text-muted-foreground">
        No split for this payment: it hasn't been posted to the books yet.
      </p>
    );
  }
  const parts = SPLIT_PARTS.filter(([k]) => Number(b[k]) !== 0);
  return (
    <dl className="grid grid-cols-2 gap-x-8 gap-y-3 text-sm sm:grid-cols-3 lg:grid-cols-5">
      {parts.map(([k, label]) => (
        <div key={k}>
          <dt className="text-xs font-medium text-muted-foreground">{label}</dt>
          <dd className="font-semibold tabular-nums text-foreground">{fmtMoney(b[k], currencySymbol)}</dd>
        </div>
      ))}
    </dl>
  );
}

const loadImageAsBase64 = (url) =>
  new Promise((resolve, reject) => {
    const img = new Image();
    img.crossOrigin = "anonymous";
    img.onload = () => {
      const canvas = document.createElement("canvas");
      canvas.width = img.width; canvas.height = img.height;
      canvas.getContext("2d").drawImage(img, 0, 0);
      resolve(canvas.toDataURL("image/png"));
    };
    img.onerror = reject;
    img.src = url;
  });

const exportPDF = async ({ loan, transactions, currencySymbol, biz, statementDate, clientName }) => {
  const { jsPDF }             = await import("jspdf");
  const { default: autoTable } = await import("jspdf-autotable");

  const doc   = new jsPDF({ orientation: "portrait", unit: "mm", format: "a4" });
  const pageW = doc.internal.pageSize.getWidth();
  const m     = 14;

  // ── Letterhead ────────────────────────────────────────────────────────────
  if (biz?.logo_url) {
    try { doc.addImage(await loadImageAsBase64(biz.logo_url), "PNG", m, 8, 28, 14, undefined, "FAST"); } catch (_) {}
  }
  doc.setFontSize(13); doc.setTextColor(25, 67, 53); doc.setFont("helvetica", "bold");
  doc.text(biz?.name || "Lending Company", pageW - m, 12, { align: "right" });
  doc.setFont("helvetica", "normal"); doc.setFontSize(8); doc.setTextColor(90);
  [biz?.address, biz?.phone && `Tel: ${biz.phone}`, biz?.email && `Email: ${biz.email}`, biz?.website]
    .filter(Boolean).forEach((l, i) => doc.text(l, pageW - m, 17 + i * 4, { align: "right" }));

  const hb = 32;
  doc.setDrawColor(25, 67, 53); doc.setLineWidth(0.5); doc.line(m, hb, pageW - m, hb);

  // ── Title + meta ──────────────────────────────────────────────────────────
  let y = hb + 7;
  doc.setFontSize(12); doc.setFont("helvetica", "bold"); doc.setTextColor(25, 67, 53);
  doc.text("LOAN STATEMENT", m, y);
  doc.setFont("helvetica", "normal"); doc.setFontSize(8.5); doc.setTextColor(70);
  [
    ["Client:",         clientName],
    ["Loan Ref:",       loan.application_ref || "—"],
    ["Product:",        loan.loan_product?.name || "—"],
    ["Statement Date:", statementDate],
  ].forEach(([lbl, val]) => {
    y += 5;
    doc.setFont("helvetica", "bold"); doc.text(lbl, m, y);
    doc.setFont("helvetica", "normal"); doc.text(String(val), m + 32, y);
  });

  // ── Summary boxes ─────────────────────────────────────────────────────────
  y += 9;
  const totalRepaid = transactions.filter(t => t.type === "Repayment").reduce((s, t) => s + Number(t.amount ?? 0), 0);
  const bxW = (pageW - m * 2 - 9) / 4;
  [
    { label: "Principal",     value: fmtMoney(loan.principal_amount, currencySymbol) },
    { label: "Total Repaid",  value: fmtMoney(totalRepaid, currencySymbol) },
    { label: "Outstanding",   value: fmtMoney(loan.outstanding_balance, currencySymbol) },
    { label: "Interest Rate", value: `${loan.interest_rate}%` },
  ].forEach((box, i) => {
    const bx = m + i * (bxW + 3);
    doc.setFillColor(245, 250, 247); doc.setDrawColor(200, 220, 210);
    doc.roundedRect(bx, y, bxW, 14, 2, 2, "FD");
    doc.setFontSize(7); doc.setTextColor(100);
    doc.text(box.label, bx + bxW / 2, y + 5, { align: "center" });
    doc.setFontSize(9); doc.setFont("helvetica", "bold"); doc.setTextColor(25, 67, 53);
    doc.text(box.value, bx + bxW / 2, y + 11, { align: "center" });
    doc.setFont("helvetica", "normal");
  });
  y += 20;

  // ── Loan details row ──────────────────────────────────────────────────────
  doc.setFontSize(9); doc.setFont("helvetica", "bold"); doc.setTextColor(25, 67, 53);
  doc.text("LOAN DETAILS", m, y); y += 2;
  autoTable(doc, {
    startY: y,
    columns: [
      { header: "Status",    dataKey: "status" },
      { header: "Disbursed", dataKey: "disbursed" },
      { header: "Due Date",  dataKey: "due" },
      { header: "Term",      dataKey: "term" },
      { header: "Penalty",   dataKey: "penalty" },
    ],
    body: [{
      status:    statusLabel(loan),
      disbursed: fmtDate(loan.disbursement_date || loan.application_date),
      due:       fmtDate(loan.due_date),
      term:      loan.term_label || "—",
      penalty:   loan.penalty_terms || "—",
    }],
    headStyles:  { fillColor: [25, 67, 53], textColor: 255, fontStyle: "bold", fontSize: 7.5 },
    bodyStyles:  { fontSize: 7.5, textColor: 50 },
    margin:      { left: m, right: m },
  });

  // ── Transaction history ───────────────────────────────────────────────────
  y = doc.lastAutoTable.finalY + 10;
  doc.setFontSize(9); doc.setFont("helvetica", "bold"); doc.setTextColor(25, 67, 53);
  doc.text("TRANSACTION HISTORY", m, y); y += 2;

  const sorted = [...transactions].sort((a, b) => new Date(a.date) - new Date(b.date));
  autoTable(doc, {
    startY: y,
    columns: [
      { header: "#",         dataKey: "idx" },
      { header: "Date",      dataKey: "date" },
      { header: "Type",      dataKey: "type" },
      { header: "Method",    dataKey: "method" },
      { header: "Reference", dataKey: "ref" },
      { header: "Amount",    dataKey: "amount" },
      { header: "Notes",     dataKey: "notes" },
    ],
    body: sorted.map((t, i) => ({
      idx:    i + 1,
      date:   fmtDate(t.date),
      type:   t.type    || "—",
      method: t.method  || "—",
      ref:    t.reference || "—",
      amount: fmtMoney(t.amount, currencySymbol),
      notes:  t.notes   || "",
    })),
    headStyles:          { fillColor: [25, 67, 53], textColor: 255, fontStyle: "bold", fontSize: 7.5 },
    bodyStyles:          { fontSize: 7.5, textColor: 50 },
    alternateRowStyles:  { fillColor: [248, 248, 252] },
    columnStyles:        { amount: { halign: "right" }, idx: { cellWidth: 8 } },
    margin:              { left: m, right: m },
  });

  // ── Footer totals ─────────────────────────────────────────────────────────
  const fy = doc.lastAutoTable.finalY + 6;
  doc.setFontSize(8.5); doc.setFont("helvetica", "bold"); doc.setTextColor(25, 67, 53);
  doc.text(
    `Total Repaid: ${fmtMoney(totalRepaid, currencySymbol)}   Outstanding: ${fmtMoney(loan.outstanding_balance, currencySymbol)}`,
    pageW - m, fy, { align: "right" }
  );

  // ── Page numbers ──────────────────────────────────────────────────────────
  const pages = doc.internal.getNumberOfPages();
  for (let p = 1; p <= pages; p++) {
    doc.setPage(p); doc.setFontSize(7); doc.setTextColor(160);
    doc.text(
      `${biz?.name || "Statement"} · ${loan.application_ref} · Page ${p} of ${pages} · ${statementDate}`,
      pageW / 2, doc.internal.pageSize.getHeight() - 6, { align: "center" }
    );
  }

  doc.save(`loan-stmt-${(loan.application_ref || "loan").toLowerCase()}-${new Date().toISOString().slice(0, 10)}.pdf`);
};

export default function LoanStatementPage() {
  const { loanId }         = useParams();
  const location           = useLocation();
  const navigate           = useNavigate();
  const { currencySymbol } = useLocalization();

  const applicantName = location.state?.applicantName || "Client";

  const [loan,     setLoan]     = useState(null);
  const [txns,     setTxns]     = useState([]);
  const [biz,      setBiz]      = useState(null);
  const [loading,  setLoading]  = useState(true);
  const [error,    setError]    = useState(null);
  const [exporting,setExporting]= useState(false);
  const [typeFilt, setTypeFilt] = useState("All");
  const [search,   setSearch]   = useState("");
  const [notice,   setNotice]   = useState(null);   // { type, text } after a Move
  const [reloadKey,setReloadKey]= useState(0);
  const [openTx,   setOpenTx]   = useState(null);   // repayment row showing its split

  useEffect(() => {
    if (!loanId) return;
    (async () => {
      try {
        const [loanData, txData, bizData] = await Promise.all([
          LoanService.getLoanApplication(loanId),
          LoanService.getLoanTransactions(loanId),
          LoanService.getBusinessSettings().catch(() => null),
        ]);
        setLoan(loanData); setTxns(txData); setBiz(bizData);
      } catch (err) { setError(err); }
      finally { setLoading(false); }
    })();
  }, [loanId, reloadKey]);

  const txTypes = useMemo(() => [...new Set(txns.map(t => t.type).filter(Boolean))], [txns]);

  const filtered = useMemo(() => {
    let list = txns;
    if (typeFilt !== "All") list = list.filter(t => t.type === typeFilt);
    if (search.trim()) {
      const q = search.toLowerCase();
      list = list.filter(t => (t.reference || "").toLowerCase().includes(q) || (t.notes || "").toLowerCase().includes(q) || (t.method || "").toLowerCase().includes(q));
    }
    return [...list].sort((a, b) => new Date(b.date) - new Date(a.date));
  }, [txns, typeFilt, search]);

  const totalRepaid   = useMemo(() => txns.filter(t => t.type === "Repayment").reduce((s, t) => s + Number(t.amount ?? 0), 0), [txns]);
  const statementDate = new Date().toLocaleDateString("en-KE", { day: "numeric", month: "long", year: "numeric" });

  if (loading) return <div className="flex items-center justify-center min-h-[60vh]"><Loader2 className="h-8 w-8 animate-spin text-brand-primary" /></div>;
  if (error)   return <div className="p-6 text-red-500">Error loading statement: {error.message}</div>;
  if (!loan)   return <div className="p-6 text-muted-foreground">Loan not found.</div>;

  const filtering = typeFilt !== "All" || !!search;
  const sumOf = (match) => filtered.filter(t => match(t.type)).reduce((s, t) => s + Number(t.amount ?? 0), 0);
  const splitSum = (part) => filtered.reduce((s, t) => s + Number(t.breakdown?.[part] ?? 0), 0);
  const status = statusLabel(loan);

  return (
    <div className="p-6 max-w-7xl mx-auto space-y-5">

      {/* Header */}
      <div className="flex items-center justify-between flex-wrap gap-3">
        <div className="flex items-center gap-2">
          <button onClick={() => navigate(-1)} aria-label="Back"
                  className="rounded-lg p-2 text-muted-foreground transition-colors hover:bg-muted hover:text-foreground">
            <ArrowLeft size={18} />
          </button>
          <div>
            <h1 className="text-xl font-bold tracking-tight text-foreground">{applicantName}</h1>
            <p className="text-xs text-muted-foreground">Loan statement · {loan.application_ref} · {statementDate}</p>
          </div>
        </div>
        <ExportButtons
          pdf={() => { setExporting(true); return exportPDF({ loan, transactions: txns, currencySymbol, biz, statementDate, clientName: applicantName }).finally(() => setExporting(false)); }}
          busy={{ pdf: exporting }}
        />
      </div>

      {/* Summary cards */}
      <StatGrid className="xl:grid-cols-4">
        <StatCard filled label="Principal" value={fmtMoney(loan.principal_amount, currencySymbol)} />
        <StatCard label="Total repaid" value={fmtMoney(totalRepaid, currencySymbol)} tone="brand" />
        <StatCard label="Outstanding" value={fmtMoney(loan.outstanding_balance, currencySymbol)} />
        <StatCard label="Due date" value={fmtDate(loan.due_date)} />
      </StatGrid>

      {/* Loan details */}
      <Card className="shadow-sm">
        <CardContent className="p-5">
          <div className="grid grid-cols-2 md:grid-cols-4 gap-x-8 gap-y-4 text-sm">
            {[
              ["Product",       loan.loan_product?.name || "—"],
              ["Interest Rate", `${loan.interest_rate}%`],
              ["Status",        status || "—"],
              ["Term",          loan.term_label || "—"],
              ["Applied",       fmtDate(loan.application_date)],
              ["Disbursed",     fmtDate(loan.disbursement_date || loan.application_date)],
              ["Due Date",      fmtDate(loan.due_date)],
              ["Penalty Rate",  loan.penalty_terms || "—"],
            ].map(([label, val]) => (
              <div key={label}>
                <p className="text-xs text-muted-foreground font-medium mb-0.5">{label}</p>
                <p className={cn("font-semibold", label === "Status" && status === "Overdue" ? "text-red-600 dark:text-red-400" : "text-foreground")}>{val}</p>
              </div>
            ))}
          </div>
        </CardContent>
      </Card>

      {notice && (
        <div className={cn("flex items-start gap-2 rounded-lg border px-4 py-3 text-sm",
          notice.type === "success" ? "border-brand-primary/30 text-brand-primary" : "border-red-200 text-red-600")}>
          <span className="flex-1">{notice.text}</span>
          <button type="button" onClick={() => setNotice(null)} className="text-xs font-semibold hover:underline">Dismiss</button>
        </div>
      )}

      {/* Transactions */}
      <Card className="overflow-hidden shadow-sm">
        <div className="flex flex-wrap items-center gap-2 px-5 py-4">
          <ListTitle>Transactions</ListTitle>
          <SearchField value={search} onChange={setSearch} placeholder="Search reference, notes…" />
          {txTypes.length > 1 && (
            <FilterSelect label="Type" value={typeFilt} onChange={setTypeFilt}
              options={[{ value: "All", label: "All" }, ...txTypes.map(t => ({ value: t, label: txLabel(t) }))]} />
          )}
          <ClearFilters show={filtering} onClear={() => { setTypeFilt("All"); setSearch(""); }} />
        </div>

        <CardContent className="p-0">
          {filtered.length === 0 ? (
            <div className="border-t py-14 text-center">
              <p className="text-sm font-medium text-foreground">
                {txns.length === 0 ? "No transactions yet" : "Nothing matches these filters"}
              </p>
            </div>
          ) : (
            <div>
              <table className="w-full table-fixed text-sm">
                <colgroup>
                  <col className="w-[13%]" />
                  <col className="w-[8%]" />
                  <col className="w-[11%]" />
                  <col className="w-[16%]" />
                  <col className="w-[13%]" />
                  <col />
                  <col className="w-[13%]" />
                </colgroup>
                <thead className="sticky top-0 z-10 bg-brand-primary">
                  <tr>
                    {["Date", "Type", "Method", "Reference", "Amount", "Notes", ""].map(h => (
                      <th key={h}
                          className={cn("px-3 py-3 text-[11px] font-semibold uppercase tracking-wider text-white whitespace-nowrap",
                            h === "Amount" ? "text-right" : "text-left")}>
                        {h}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {filtered.map(tx => {
                    const tone = txTone(tx.type);
                    const sign = tx.type === "Repayment" ? "+ " : tx.type === "Penalty" ? "− " : "";
                    const splittable = tx.type === "Repayment" && "breakdown" in tx;
                    const open = splittable && openTx === tx.id;
                    return (
                      <Fragment key={tx.id}>
                      <tr
                        onClick={splittable ? () => setOpenTx(open ? null : tx.id) : undefined}
                        title={splittable ? "Show principal, interest and fees" : undefined}
                        className={cn("transition-colors hover:bg-muted/40", splittable && "cursor-pointer", open && "bg-muted/40")}>
                        <td className="whitespace-nowrap px-3 py-3 text-xs text-muted-foreground">
                          <span className="inline-flex items-center gap-1.5">
                            {splittable && (
                              <ChevronDown size={14} className={cn("shrink-0 text-brand-primary transition-transform dark:text-brand-secondary", !open && "-rotate-90")} />
                            )}
                            {fmtDate(tx.date)}
                          </span>
                        </td>
                        <td className="whitespace-nowrap px-3 py-3">
                          <span className={cn("text-xs font-semibold", tone)}>{txLabel(tx.type) || "—"}</span>
                        </td>
                        <td className="truncate px-3 py-3 text-xs text-muted-foreground" title={tx.method}>{tx.method || "—"}</td>
                        <td className="truncate px-3 py-3 text-xs text-muted-foreground" title={tx.reference}>{tx.reference || "—"}</td>
                        <td className={cn("whitespace-nowrap px-3 py-3 text-right font-semibold tabular-nums", tone)}>
                          {sign}{fmtMoney(tx.amount, currencySymbol)}
                        </td>
                        <td className="px-3 py-3 text-xs text-muted-foreground">
                          <span className="block truncate" title={tx.notes}>{tx.notes || "—"}</span>
                        </td>
                        <td className="whitespace-nowrap px-3 py-3 text-right">
                          {tx.type === "Repayment" && String(tx.id).startsWith("ledger-") && (
                            <div className="inline-flex items-center gap-3" onClick={(e) => e.stopPropagation()}>
                              <button type="button" title="Print receipt"
                                onClick={() => navigate(`/receipts/${String(tx.id).slice(7)}`)}
                                className="text-xs font-semibold text-brand-primary hover:underline dark:text-brand-secondary">
                                Receipt
                              </button>
                              <RepaymentMoveMenu plain ledgerId={String(tx.id).slice(7)}
                                onDone={(text) => { setNotice({ type: "success", text }); setReloadKey((k) => k + 1); }} />
                            </div>
                          )}
                        </td>
                      </tr>
                      {open && (
                        <tr className="bg-muted/30">
                          <td colSpan={7} className="px-4 py-4 pl-10">
                            <RepaymentSplit tx={tx} currencySymbol={currencySymbol} />
                          </td>
                        </tr>
                      )}
                      </Fragment>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>

        {/* Payouts and repayments are totalled apart: adding them together means nothing. */}
        {filtered.length > 0 && (
          <div className="flex flex-wrap items-center justify-between gap-3 border-t bg-muted/30 px-5 py-3 text-xs">
            <span className="text-muted-foreground">
              {filtered.length} transaction{filtered.length !== 1 ? "s" : ""}{filtering ? " (filtered)" : ""}
            </span>
            <div className="flex flex-wrap items-center gap-5">
              {[
                ["Disbursed", sumOf(t => t === "Disbursement"), "text-foreground"],
                ["Repaid", sumOf(t => t === "Repayment"), "text-brand-primary dark:text-brand-secondary"],
                ["Principal", splitSum("principal"), "text-foreground"],
                ["Interest", splitSum("interest"), "text-foreground"],
                ["Fees", splitSum("fees"), "text-foreground"],
                ["Penalties", sumOf(t => t === "Penalty"), "text-red-600 dark:text-red-400"],
                ["Other", sumOf(t => !["Disbursement", "Repayment", "Penalty"].includes(t)), "text-foreground"],
              ].filter(([, v]) => v !== 0).map(([l, v, c]) => (
                <span key={l} className="text-muted-foreground">
                  {l} <strong className={cn("ml-1 tabular-nums", c)}>{fmtMoney(v, currencySymbol)}</strong>
                </span>
              ))}
            </div>
          </div>
        )}
      </Card>
    </div>
  );
}