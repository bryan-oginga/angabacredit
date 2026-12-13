/**
 * PaymentReceipt.jsx
 *
 * Routes: /receipts/:ledgerId — one loan repayment (GET loans/receipts/<id>/)
 *         /members/:memberId/registration-fee/:paymentId/receipt — one registration fee
 *         payment (GET members/<id>/registration-fee/receipts/<payment id>/)
 *
 * A printable payment receipt.
 * Half-A4 layout, so it also prints on a receipt-sized sheet.
 */
import { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import LoanService from "@/services/api/LoanService";
import MemberService from "@/services/api/MemberService";
import { Button } from "@/components/ui/button";
import { ArrowLeft, Loader2, Printer } from "lucide-react";

const fmtDateTime = (v) =>
  v ? new Date(v).toLocaleString("en-KE", { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" }) : "—";

const PRINT_CSS = `
@media print {
  @page { margin: 10mm; }
  body * { visibility: hidden !important; }
  #payment-receipt, #payment-receipt * { visibility: visible !important; }
  #payment-receipt { position: absolute; left: 0; top: 0; width: 100%; max-width: 148mm; box-shadow: none !important; border: 0 !important; }
}`;

function Line({ label, value, strong }) {
  return (
    <div className="flex justify-between gap-4 py-1 text-[13px]">
      <span className="text-neutral-500">{label}</span>
      <span className={`text-right ${strong ? "text-base font-bold" : "font-medium"}`}>{value || "—"}</span>
    </div>
  );
}

export default function PaymentReceiptPage() {
  const { ledgerId, memberId, paymentId } = useParams();
  const navigate = useNavigate();
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    (paymentId ? MemberService.getRegistrationFeeReceipt(memberId, paymentId) : LoanService.getPaymentReceipt(ledgerId))
      .then(setData)
      .catch((err) => setError(err?.response?.data?.detail || "Could not load the receipt."));
  }, [ledgerId, memberId, paymentId]);

  if (error) return <div className="p-8 text-sm text-destructive">{error}</div>;
  if (!data) return <div className="flex justify-center p-12"><Loader2 className="h-5 w-5 animate-spin text-muted-foreground" /></div>;

  const { organisation: org, borrower, loan, fee, currency } = data;
  const money = (v) => `${currency} ${Number(v ?? 0).toLocaleString("en-KE", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

  return (
    <div className="min-h-screen bg-muted/40 px-4 py-6">
      <style>{PRINT_CSS}</style>
      <div className="mx-auto mb-4 flex max-w-[148mm] items-center justify-between">
        <button onClick={() => navigate(-1)} className="flex items-center gap-1.5 text-xs font-semibold text-muted-foreground hover:text-brand-primary">
          <ArrowLeft className="h-3.5 w-3.5" /> Back
        </button>
        <Button size="sm" className="gap-1.5" onClick={() => window.print()}>
          <Printer className="h-3.5 w-3.5" /> Print / save as PDF
        </Button>
      </div>

      {/* Paper: always black on white, whatever the app theme. */}
      <article id="payment-receipt" className="mx-auto max-w-[148mm] rounded-lg border border-border bg-white p-6 text-neutral-900 shadow-sm">
        <header className="text-center">
          {org.logo_url && <img src={org.logo_url} alt="" className="mx-auto mb-2 h-10 w-auto object-contain" />}
          <p className="text-base font-bold">{org.legal_name || org.name}</p>
          {org.address && <p className="text-[11px] text-neutral-600">{org.address}</p>}
          <p className="text-[11px] text-neutral-600">{[org.phone, org.email].filter(Boolean).join(" · ")}</p>
          <p className="mt-3 text-sm font-bold uppercase tracking-[0.2em]">Payment receipt</p>
          <p className="text-[12px] text-neutral-600">{data.receipt_number}</p>
        </header>

        <div className="my-4 border-t border-dashed border-neutral-400" />

        <Line label="Date" value={fee ? new Date(data.date).toLocaleDateString("en-KE", { day: "numeric", month: "short", year: "numeric" }) : fmtDateTime(data.date)} />
        <Line label="Received from" value={borrower.name} />
        {borrower.phone && <Line label="Phone" value={borrower.phone} />}
        {fee && borrower.membership_number && <Line label="Client no." value={borrower.membership_number} />}
        {loan ? <Line label="Loan" value={`${loan.ref} · ${loan.product}`} /> : <Line label="For" value="Registration fee" />}
        <Line label="Payment method" value={data.method} />
        {data.reference && <Line label={data.method === "M-Pesa" || data.method === "Mobile money" ? "Transaction code" : data.method === "Cash" ? "Receipt no." : "Reference"} value={data.reference} />}

        <div className="my-3 border-t border-dashed border-neutral-400" />
        <Line label="Amount received" value={money(data.amount)} strong />
        <div className="my-3 border-t border-dashed border-neutral-400" />

        {loan && <>
          <Line label="Total payable on this loan" value={money(loan.total_repayment)} />
          <Line label="Paid to date (incl. this payment)" value={money(data.paid_to_date)} />
          <Line label={`Loan balance as at ${new Date().toLocaleDateString("en-KE")}`} value={money(loan.outstanding_balance)} />
        </>}
        {fee && <>
          {fee.amount != null && <Line label="Registration fee" value={money(fee.amount)} />}
          <Line label="Paid to date" value={money(fee.paid_to_date)} />
          {fee.amount != null && <Line label="Balance" value={money(Math.max(Number(fee.amount) - Number(fee.paid_to_date), 0))} />}
        </>}

        <div className="mt-8 grid grid-cols-2 gap-6 text-[11px] text-neutral-500">
          <div><div className="h-6 border-b border-neutral-400" /><p className="mt-1">Received by{data.printed_by ? `: ${data.printed_by}` : ""}</p></div>
          <div><div className="h-6 border-b border-neutral-400" /><p className="mt-1">Signature / stamp</p></div>
        </div>
        <p className="mt-6 text-center text-[11px] text-neutral-500">Thank you for your payment. Please keep this receipt.</p>
      </article>
    </div>
  );
}
