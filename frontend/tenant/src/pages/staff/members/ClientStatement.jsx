/**
 * ClientStatementPage.jsx
 * Route: /members/:memberId/statement
 *
 * Full payment history for ONE member — disbursements, repayments,
 * rollovers and penalties in a single chronological table.
 * No loan-portfolio section; pure transaction history.
 */

import { useEffect, useState, useMemo } from "react";
import ExportButtons from "@/components/common/ExportButtons";
import { useParams, useLocation, useNavigate } from "react-router-dom";
import LoanService from "@/services/api/LoanService";
import { Card, CardContent } from "@/components/ui/card";
import { StatCard, StatGrid, SearchField, FilterSelect, ClearFilters, ListTitle } from "@/components/common/ListToolbar";
import { useLocalization } from "@/contexts/localization/LocalizationContext";
import { useFeatures } from "@/contexts/features/FeaturesContext";
import { cn } from "@/lib/utils";
import { ArrowLeft, Loader2 } from "lucide-react";

/* ── formatters ── */
const fmtDate = (v) =>
  v ? new Date(v).toLocaleDateString("en-UG", { day: "numeric", month: "short", year: "numeric" }) : "—";

const fmtMoney = (v, sym) =>
  `${sym} ${Number(v ?? 0).toLocaleString("en-UG", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

const normalizeStatus = (s) => (s === "Disbursed" ? "Active" : s);

/* ── transaction type styling — brand colours; red only for penalties ── */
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

/* ── image-to-base64 helper for PDF logo ── */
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

// No synthetic timeline needed — the API returns real events from GeneralLedger,
// LoanRollover, and LoanAuditLog already sorted chronologically.

/* ── PDF export ── */
const exportPDF = async ({ clientName, memberLabel, timeline, loans, currencySymbol, biz, statementDate }) => {
  const { jsPDF }              = await import("jspdf");
  const { default: autoTable } = await import("jspdf-autotable");

  const doc   = new jsPDF({ orientation: "portrait", unit: "mm", format: "a4" });
  const pageW = doc.internal.pageSize.getWidth();
  const m     = 14;

  // ── Letterhead ──────────────────────────────────────────────────────────
  if (biz?.logo_url) {
    try { doc.addImage(await loadImageAsBase64(biz.logo_url), "PNG", m, 8, 28, 14, undefined, "FAST"); } catch (_) {}
  }
  doc.setFontSize(13); doc.setTextColor(25, 67, 53); doc.setFont("helvetica", "bold");
  doc.text(biz?.name || "Lending Company", pageW - m, 12, { align: "right" });
  doc.setFont("helvetica", "normal"); doc.setFontSize(8); doc.setTextColor(90);
  [biz?.address, biz?.phone && `Tel: ${biz.phone}`, biz?.email && `Email: ${biz.email}`, biz?.website]
    .filter(Boolean).forEach((l, i) => doc.text(l, pageW - m, 17 + i * 4, { align: "right" }));

  doc.setDrawColor(25, 67, 53); doc.setLineWidth(0.5); doc.line(m, 32, pageW - m, 32);

  // ── Title + meta ──────────────────────────────────────────────────────
  let y = 40;
  doc.setFontSize(12); doc.setFont("helvetica", "bold"); doc.setTextColor(25, 67, 53);
  doc.text(`${memberLabel.replace(/\b\w/g, (c) => c.toUpperCase())} Statement`, m, y);
  doc.setFont("helvetica", "normal"); doc.setFontSize(8.5); doc.setTextColor(70);
  [
    [`${memberLabel}:`,  clientName],
    ["Total Loans:",    String(loans.length)],
    ["Statement Date:", statementDate],
  ].forEach(([lbl, val]) => {
    y += 5;
    doc.setFont("helvetica", "bold"); doc.text(lbl, m, y);
    doc.setFont("helvetica", "normal"); doc.text(String(val), m + 32, y);
  });

  // ── Summary boxes ─────────────────────────────────────────────────────
  y += 9;
  const totalPrincipal   = loans.reduce((s, l) => s + Number(l.principal_amount ?? 0), 0);
  const totalOutstanding = loans.reduce((s, l) => s + Number(l.outstanding_balance ?? 0), 0);
  const totalRepaid      = timeline.filter(t => t.type === "Repayment").reduce((s, t) => s + Number(t.amount ?? 0), 0);
  const bxW = (pageW - m * 2 - 6) / 3;
  [
    { label: "Total Approved",   value: fmtMoney(totalPrincipal,   currencySymbol) },
    { label: "Total Repaid",     value: fmtMoney(totalRepaid,      currencySymbol) },
    { label: "Outstanding",      value: fmtMoney(totalOutstanding, currencySymbol) },
  ].forEach((box, i) => {
    const bx = m + i * (bxW + 3);
    doc.setFillColor(245, 250, 247); doc.setDrawColor(200, 220, 210);
    doc.roundedRect(bx, y, bxW, 14, 2, 2, "FD");
    doc.setFontSize(7); doc.setTextColor(100); doc.text(box.label, bx + bxW / 2, y + 5, { align: "center" });
    doc.setFontSize(9); doc.setFont("helvetica", "bold"); doc.setTextColor(25, 67, 53);
    doc.text(box.value, bx + bxW / 2, y + 11, { align: "center" });
    doc.setFont("helvetica", "normal");
  });
  y += 20;

  // ── Transaction history ────────────────────────────────────────────────
  doc.setFontSize(9); doc.setFont("helvetica", "bold"); doc.setTextColor(25, 67, 53);
  doc.text("Transaction History", m, y); y += 2;

  autoTable(doc, {
    startY: y,
    columns: [
      { header: "Date",      dataKey: "date" },
      { header: "Loan Ref",  dataKey: "ref" },
      { header: "Product",   dataKey: "product" },
      { header: "Type",      dataKey: "type" },
      { header: "Method",    dataKey: "method" },
      { header: "Reference", dataKey: "reference" },
      { header: "Amount",    dataKey: "amount" },
      { header: "Notes",     dataKey: "notes" },
    ],
    body: timeline.map(t => ({
      date:      fmtDate(t.date),
      ref:       t.loan_ref,
      product:   t.loan_product,
      type:      t.type,
      method:    t.method    || "—",
      reference: t.reference || "—",
      amount:    fmtMoney(t.amount, currencySymbol),
      notes:     t.notes || "",
    })),
    headStyles:         { fillColor: [25, 67, 53], textColor: 255, fontStyle: "bold", fontSize: 7 },
    bodyStyles:         { fontSize: 7, textColor: 50 },
    alternateRowStyles: { fillColor: [248, 248, 252] },
    columnStyles:       { amount: { halign: "right" } },
    margin:             { left: m, right: m },
  });

  // ── Footer ─────────────────────────────────────────────────────────────
  const pages = doc.internal.getNumberOfPages();
  for (let p = 1; p <= pages; p++) {
    doc.setPage(p); doc.setFontSize(7); doc.setTextColor(160);
    doc.text(
      `${biz?.name || "Statement"} · ${clientName} · Page ${p} of ${pages} · ${statementDate}`,
      pageW / 2, doc.internal.pageSize.getHeight() - 6, { align: "center" }
    );
  }

  doc.save(`client-stmt-${clientName.replace(/\s+/g, "-").toLowerCase()}-${new Date().toISOString().slice(0, 10)}.pdf`);
};

/* ═══════════════════════════════════════════════════════════════════════════
 * Page component
 * ═══════════════════════════════════════════════════════════════════════════*/
export default function ClientStatementPage() {
  const { memberId }       = useParams();
  const location           = useLocation();
  const navigate           = useNavigate();
  const { currencySymbol } = useLocalization();
  const { label }          = useFeatures();
  const memberLabel        = label('member', 'Member');

  const memberName = location.state?.memberName || memberLabel;

  const [loans,     setLoans]     = useState([]);
  const [repayments, setRepayments] = useState([]);
  const [biz,       setBiz]       = useState(null);
  const [loading,   setLoading]   = useState(true);
  const [error,     setError]     = useState(null);
  const [exporting, setExporting] = useState(false);

  // Filters
  const [typeFilter, setTypeFilter] = useState("All");
  const [loanFilter, setLoanFilter] = useState("All");
  const [search,     setSearch]     = useState("");

  useEffect(() => {
    if (!memberId) return;
    (async () => {
      try {
        const [loansData, txData, bizData] = await Promise.all([
          LoanService.getClientLoans(memberId),
          LoanService.getClientRepayments(memberId),
          LoanService.getBusinessSettings().catch(() => null),
        ]);
        setLoans(loansData);
        setRepayments(txData);
        setBiz(bizData);
      } catch (err) { setError(err); }
      finally { setLoading(false); }
    })();
  }, [memberId]);

  /* Timeline comes directly from the API — already sorted chronologically */
  const timeline = useMemo(() => repayments, [repayments]);

  /* Summary */
  const summary = useMemo(() => ({
    totalDisbursed:   timeline.filter(t => t.type === "Disbursement").reduce((s, t) => s + Number(t.amount ?? 0), 0),
    totalRepaid:      timeline.filter(t => t.type === "Repayment").reduce((s, t) => s + Number(t.amount ?? 0), 0),
    totalOutstanding: loans.reduce((s, l) => s + Number(l.outstanding_balance ?? 0), 0),
    activeLoans:      loans.filter(l => ["Active", "Disbursed", "Overdue"].includes(normalizeStatus(l.loan_status))).length,
  }), [timeline, loans]);

  /* Filter options */
  const txTypes  = useMemo(() => [...new Set(timeline.map(t => t.type))], [timeline]);
  const loanRefs = useMemo(() => [...new Set(timeline.map(t => t.loan_ref).filter(r => r && r !== "—"))], [timeline]);

  /* Filtered + sorted view */
  const filtered = useMemo(() => {
    let list = timeline;
    if (typeFilter !== "All") list = list.filter(t => t.type === typeFilter);
    if (loanFilter !== "All") list = list.filter(t => t.loan_ref === loanFilter);
    if (search.trim()) {
      const q = search.toLowerCase();
      list = list.filter(t =>
        (t.reference   || "").toLowerCase().includes(q) ||
        (t.loan_ref    || "").toLowerCase().includes(q) ||
        (t.loan_product || "").toLowerCase().includes(q) ||
        (t.method      || "").toLowerCase().includes(q) ||
        (t.notes       || "").toLowerCase().includes(q)
      );
    }
    return list; // already sorted chronologically by the API
  }, [timeline, typeFilter, loanFilter, search]);

  const statementDate = new Date().toLocaleDateString("en-UG", { day: "numeric", month: "long", year: "numeric" });

  if (loading) return (
    <div className="flex items-center justify-center min-h-[60vh]">
      <Loader2 className="h-8 w-8 animate-spin text-brand-primary" />
    </div>
  );
  if (error) return <div className="p-6 text-red-500">Error loading statement: {error.message}</div>;

  const filtering = typeFilter !== "All" || loanFilter !== "All" || !!search;
  const sumOf = (type) => filtered.filter(t => t.type === type).reduce((s, t) => s + Number(t.amount ?? 0), 0);

  return (
    <div className="p-6 max-w-6xl mx-auto space-y-5">

      {/* ── Header ── */}
      <div className="flex items-center justify-between flex-wrap gap-3">
        <div className="flex items-center gap-2">
          <button onClick={() => navigate(-1)} aria-label="Back"
                  className="rounded-lg p-2 text-muted-foreground transition-colors hover:bg-muted hover:text-foreground">
            <ArrowLeft size={18} />
          </button>
          <div>
            <h1 className="text-xl font-bold tracking-tight text-foreground">{memberName}</h1>
            <p className="text-xs text-muted-foreground">{memberLabel} statement · {statementDate}</p>
          </div>
        </div>
        <ExportButtons
          pdf={() => {
            setExporting(true);
            return exportPDF({ clientName: memberName, memberLabel, timeline, loans, currencySymbol, biz, statementDate })
              .finally(() => setExporting(false));
          }}
          busy={{ pdf: exporting }}
          disabled={timeline.length === 0}
        />
      </div>

      {/* ── Summary cards ── */}
      <StatGrid className="xl:grid-cols-4">
        <StatCard filled label="Total disbursed" value={fmtMoney(summary.totalDisbursed, currencySymbol)} />
        <StatCard label="Total repaid" value={fmtMoney(summary.totalRepaid, currencySymbol)} tone="brand" />
        <StatCard label="Outstanding" value={fmtMoney(summary.totalOutstanding, currencySymbol)} />
        <StatCard label={`Active loans (${loans.length} in total)`} value={summary.activeLoans} />
      </StatGrid>

      {/* ── Transaction history ── */}
      <Card className="overflow-hidden shadow-sm">
        <div className="flex flex-wrap items-center gap-2 px-5 py-4">
          <ListTitle>Transactions</ListTitle>
          <SearchField value={search} onChange={setSearch} placeholder="Search reference, notes…" />
          {loanRefs.length > 1 && (
            <FilterSelect label="Loan" value={loanFilter} onChange={setLoanFilter}
              options={[{ value: "All", label: "All" }, ...loanRefs.map(r => ({ value: r, label: r }))]} />
          )}
          {txTypes.length > 1 && (
            <FilterSelect label="Type" value={typeFilter} onChange={setTypeFilter}
              options={[{ value: "All", label: "All" }, ...txTypes.map(t => ({ value: t, label: txLabel(t) }))]} />
          )}
          <ClearFilters show={filtering} onClear={() => { setTypeFilter("All"); setLoanFilter("All"); setSearch(""); }} />
        </div>

        <CardContent className="p-0">
          {filtered.length === 0 ? (
            <div className="border-t py-14 text-center">
              <p className="text-sm font-medium text-foreground">
                {timeline.length === 0 ? "No transactions yet" : "Nothing matches these filters"}
              </p>
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[960px] table-fixed text-sm">
                <colgroup>
                  <col className="w-[11%]" />
                  <col className="w-[13%]" />
                  <col className="w-[14%]" />
                  <col className="w-[8%]" />
                  <col className="w-[9%]" />
                  <col className="w-[13%]" />
                  <col className="w-[14%]" />
                  <col />
                </colgroup>
                <thead className="sticky top-0 z-10 bg-brand-primary">
                  <tr>
                    {["Date", "Loan", "Product", "Type", "Method", "Reference", "Amount", "Notes"].map(h => (
                      <th key={h}
                          className={cn("px-4 py-3 text-[11px] font-semibold capitalize text-white whitespace-nowrap",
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
                    return (
                      <tr key={tx.id} className="transition-colors hover:bg-muted/40">
                        <td className="whitespace-nowrap px-4 py-3 text-xs text-muted-foreground">{fmtDate(tx.date)}</td>
                        <td className="truncate px-4 py-3 text-xs font-semibold text-foreground" title={tx.loan_ref}>{tx.loan_ref}</td>
                        <td className="truncate px-4 py-3 text-xs text-muted-foreground" title={tx.loan_product}>{tx.loan_product}</td>
                        <td className="whitespace-nowrap px-4 py-3">
                          <span className={cn("text-xs font-semibold", tone)}>{txLabel(tx.type)}</span>
                        </td>
                        <td className="whitespace-nowrap px-4 py-3 text-xs text-muted-foreground">{tx.method || "—"}</td>
                        <td className="truncate px-4 py-3 text-xs text-muted-foreground" title={tx.reference}>{tx.reference || "—"}</td>
                        <td className={cn("whitespace-nowrap px-4 py-3 text-right font-semibold tabular-nums", tone)}>
                          {sign}{fmtMoney(tx.amount, currencySymbol)}
                        </td>
                        <td className="px-4 py-3 text-xs text-muted-foreground">
                          <span className="block truncate" title={tx.notes}>{tx.notes || "—"}</span>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>

        {filtered.length > 0 && (
          <div className="flex flex-wrap items-center justify-between gap-3 border-t bg-muted/30 px-5 py-3 text-xs">
            <span className="text-muted-foreground">
              {filtered.length} transaction{filtered.length !== 1 ? "s" : ""}{filtering ? " (filtered)" : ""}
            </span>
            <div className="flex flex-wrap items-center gap-5">
              {[
                ["Disbursed", sumOf("Disbursement"), "text-foreground"],
                ["Repaid", sumOf("Repayment"), "text-brand-primary dark:text-brand-secondary"],
                ["Penalties", sumOf("Penalty"), "text-red-600 dark:text-red-400"],
              ].filter(([, v]) => v > 0).map(([l, v, c]) => (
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
