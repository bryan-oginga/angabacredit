/**
 * LoanAgreement.jsx
 *
 * Route: /loan-applications/:loanId/agreement
 *
 * The loan agreement for one loan, laid out as an A4 page to print (or save
 * as PDF from the print dialog) and sign. Content comes from
 * GET loans/loan-applications/<id>/agreement/ (loans.services.agreement);
 * the clauses are the product's own (Loan Products → Loan agreement clauses).
 */
import { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import LoanService from "@/services/api/LoanService";
import { Button } from "@/components/ui/button";
import { TAX_ID_LABEL } from "@/utils/localization";
import { ArrowLeft, Loader2, Printer } from "lucide-react";

const fmtDate = (v) =>
  v ? new Date(v).toLocaleDateString("en-KE", { day: "numeric", month: "long", year: "numeric" }) : "—";

// Printing shows only the agreement, whatever layout surrounds the page.
const PRINT_CSS = `
@media print {
  @page { size: A4; margin: 14mm; }
  body * { visibility: hidden !important; }
  #loan-agreement, #loan-agreement * { visibility: visible !important; }
  #loan-agreement { position: absolute; left: 0; top: 0; width: 100%; box-shadow: none !important; border: 0 !important; padding: 0 !important; }
  .agreement-avoid-break { break-inside: avoid; }
}`;

function Section({ title, children }) {
  return (
    <section className="agreement-avoid-break mt-6">
      <h2 className="mb-2 border-b border-neutral-300 pb-1 text-[11px] font-bold uppercase tracking-[0.12em] text-neutral-600">{title}</h2>
      {children}
    </section>
  );
}

function Row({ label, value }) {
  return (
    <div className="flex justify-between gap-4 py-0.5 text-[13px]">
      <span className="text-neutral-500">{label}</span>
      <span className="text-right font-medium">{value || "—"}</span>
    </div>
  );
}

function SignatureBlock({ role, name }) {
  return (
    <div className="agreement-avoid-break space-y-4 text-[12px]">
      <p className="font-semibold">{role}</p>
      <div><div className="h-6 border-b border-neutral-400" /><p className="mt-1 text-neutral-500">Name{name ? `: ${name}` : ""}</p></div>
      <div><div className="h-6 border-b border-neutral-400" /><p className="mt-1 text-neutral-500">Signature</p></div>
      <div><div className="h-6 border-b border-neutral-400" /><p className="mt-1 text-neutral-500">Date</p></div>
    </div>
  );
}

export default function LoanAgreementPage() {
  const { loanId } = useParams();
  const navigate = useNavigate();
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    LoanService.getLoanAgreement(loanId)
      .then(setData)
      .catch((err) => setError(err?.response?.data?.detail || "Could not load the agreement."));
  }, [loanId]);

  if (error) return <div className="p-8 text-sm text-destructive">{error}</div>;
  if (!data) return <div className="flex justify-center p-12"><Loader2 className="h-5 w-5 animate-spin text-muted-foreground" /></div>;

  const { organisation: org, loan, borrower, schedule, collateral, guarantors, currency } = data;
  const money = (v) => (v == null ? "—" : `${currency} ${Number(v).toLocaleString("en-KE", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`);
  const totals = schedule.reduce((t, r) => ({
    principal: t.principal + Number(r.principal || 0), interest: t.interest + Number(r.interest || 0),
    fee: t.fee + Number(r.fee || 0), amount: t.amount + Number(r.amount || 0),
  }), { principal: 0, interest: 0, fee: 0, amount: 0 });

  return (
    <div className="min-h-screen bg-muted/40 px-4 py-6">
      <style>{PRINT_CSS}</style>
      <div className="mx-auto mb-4 flex max-w-[210mm] items-center justify-between">
        <button onClick={() => navigate(-1)} className="flex items-center gap-1.5 text-xs font-semibold text-muted-foreground hover:text-brand-primary">
          <ArrowLeft className="h-3.5 w-3.5" /> Back
        </button>
        <Button size="sm" className="gap-1.5" onClick={() => window.print()}>
          <Printer className="h-3.5 w-3.5" /> Print / save as PDF
        </Button>
      </div>

      {/* Paper: always black on white, whatever the app theme. */}
      <article id="loan-agreement" className="mx-auto max-w-[210mm] rounded-lg border border-border bg-white p-6 text-neutral-900 shadow-sm sm:p-10">
        <header className="flex flex-wrap items-start justify-between gap-4 border-b-2 border-neutral-800 pb-4">
          <div className="flex items-center gap-3">
            {org.logo_url && <img src={org.logo_url} alt="" className="h-12 w-auto object-contain" />}
            <div>
              <p className="text-lg font-bold">{org.legal_name || org.name}</p>
              {org.address && <p className="text-[12px] text-neutral-600">{org.address}</p>}
              <p className="text-[12px] text-neutral-600">{[org.phone, org.email].filter(Boolean).join(" · ")}</p>
              {org.registration_number && <p className="text-[12px] text-neutral-600">Reg. no. {org.registration_number}</p>}
            </div>
          </div>
          <div className="text-right">
            <p className="text-xl font-bold uppercase tracking-wide">Loan agreement</p>
            <p className="text-[12px] text-neutral-600">Loan no. <b>{loan.ref}</b></p>
            <p className="text-[12px] text-neutral-600">Date: {fmtDate(data.date)}</p>
          </div>
        </header>

        <div className="mt-6 grid gap-6 sm:grid-cols-2">
          <Section title="Lender">
            <p className="text-[13px] font-semibold">{org.legal_name || org.name}</p>
            {org.address && <p className="text-[12px] text-neutral-600">{org.address}</p>}
          </Section>
          <Section title="Borrower">
            <p className="text-[13px] font-semibold">{borrower.name}</p>
            <p className="text-[12px] text-neutral-600">
              {[borrower.id_number && `ID ${borrower.id_number}`, borrower.phone, borrower.kra_pin && `${TAX_ID_LABEL} ${borrower.kra_pin}`].filter(Boolean).join(" · ")}
            </p>
            {borrower.business_name && <p className="text-[12px] text-neutral-600">{borrower.business_name}</p>}
            {borrower.address && <p className="text-[12px] text-neutral-600">{borrower.address}</p>}
          </Section>
        </div>

        <Section title="Loan details">
          <div className="grid gap-x-8 sm:grid-cols-2">
            <Row label="Product" value={loan.product} />
            <Row label="Amount borrowed" value={money(loan.principal)} />
            <Row label="Interest rate" value={loan.interest_rate} />
            <Row label="Term" value={loan.term} />
            <Row label="Processing fee" value={money(loan.processing_fee)} />
            <Row label="Amount paid out" value={money(loan.disbursement_amount)} />
            <Row label="Total to repay" value={money(loan.total_repayment)} />
            <Row label="Final due date" value={fmtDate(loan.due_date || schedule[schedule.length - 1]?.due_date)} />
            {loan.payee && <Row label="Paid to" value={loan.payee} />}
          </div>
        </Section>

        {schedule.length > 0 && (
          <Section title="Repayment schedule">
            <table className="w-full text-[12px]">
              <thead>
                <tr className="border-b border-neutral-300 text-left text-neutral-500">
                  <th className="py-1 pr-2 font-medium">#</th>
                  <th className="py-1 pr-2 font-medium">Due date</th>
                  <th className="py-1 pr-2 text-right font-medium">Principal</th>
                  <th className="py-1 pr-2 text-right font-medium">Interest</th>
                  <th className="py-1 pr-2 text-right font-medium">Fees</th>
                  <th className="py-1 text-right font-medium">Amount due</th>
                </tr>
              </thead>
              <tbody>
                {schedule.map((r, i) => (
                  <tr key={i} className="border-b border-neutral-100">
                    <td className="py-1 pr-2">{r.number || "—"}</td>
                    <td className="py-1 pr-2">{fmtDate(r.due_date)}{r.description && <span className="text-neutral-500"> · {r.description}</span>}</td>
                    <td className="py-1 pr-2 text-right tabular-nums">{money(r.principal)}</td>
                    <td className="py-1 pr-2 text-right tabular-nums">{money(r.interest)}</td>
                    <td className="py-1 pr-2 text-right tabular-nums">{money(r.fee)}</td>
                    <td className="py-1 text-right font-medium tabular-nums">{money(r.amount)}</td>
                  </tr>
                ))}
                <tr className="font-semibold">
                  <td className="py-1.5" colSpan={2}>Total</td>
                  <td className="py-1.5 pr-2 text-right tabular-nums">{money(totals.principal)}</td>
                  <td className="py-1.5 pr-2 text-right tabular-nums">{money(totals.interest)}</td>
                  <td className="py-1.5 pr-2 text-right tabular-nums">{money(totals.fee)}</td>
                  <td className="py-1.5 text-right tabular-nums">{money(totals.amount)}</td>
                </tr>
              </tbody>
            </table>
          </Section>
        )}

        {collateral.length > 0 && (
          <Section title="Security / collateral">
            {collateral.map((c, i) => (
              <div key={i} className="py-1 text-[13px]">
                <p><b>{c.name}</b> <span className="text-neutral-500">({c.type})</span>{c.valuation != null && <> · valued at {money(c.valuation)}</>}</p>
                {c.details && <p className="text-[12px] text-neutral-600">{c.details}</p>}
              </div>
            ))}
          </Section>
        )}

        {guarantors.length > 0 && (
          <Section title="Guarantors">
            {guarantors.map((g, i) => (
              <p key={i} className="py-0.5 text-[13px]">
                <b>{g.name}</b>{g.id_number && <> · ID {g.id_number}</>}{g.phone && <> · {g.phone}</>}
              </p>
            ))}
          </Section>
        )}

        <Section title="Terms and conditions">
          <div className="whitespace-pre-wrap text-[12.5px] leading-relaxed">{data.terms}</div>
        </Section>

        <Section title="Signatures">
          <p className="mb-4 text-[12px] text-neutral-600">
            By signing, the parties confirm they have read and understood this agreement and agree to its terms.
          </p>
          <div className="grid gap-8 sm:grid-cols-2">
            <SignatureBlock role="Borrower" name={borrower.name} />
            <SignatureBlock role={`For ${org.name || "the Lender"}`} />
            {guarantors.map((g, i) => <SignatureBlock key={i} role="Guarantor" name={g.name} />)}
            <SignatureBlock role="Witness" />
          </div>
        </Section>
      </article>
    </div>
  );
}
