// One loan: balance, schedule, payments and its terms. Like the Coffers Credit portal's loan page.
import { useCallback } from 'react';
import { Link, useParams } from 'react-router-dom';
import { CalendarBlankIcon, PlusIcon } from '@phosphor-icons/react';
import { useCurrency } from '@/hooks/useCurrency';
import MemberPortalService from '@/services/api/MemberPortalService';
import { Alert, LoadError, Loading, day, isLive, loanStatus, useLoad } from '@/portal/ui';
import { Progress, Repayment, Schedule, isOverdue, repayment } from '@/portal/loans';

const PAYMENTS = ['REPAYMENT', 'MANUAL_REPAYMENT'];
const PERIOD = { day: 'a day', week: 'a week', month: 'a month', year: 'a year', loan: 'for the loan' };

export default function MemberLoanDetailPage() {
  const { loan_id: ref } = useParams();
  return <Details key={ref} ref_={ref} />;
}

function Details({ ref_ }) {
  const { fmt } = useCurrency();
  const fetcher = useCallback(() => MemberPortalService.getLoanDetail(ref_), [ref_]);
  const { data: loan, error, load } = useLoad(fetcher);
  if (error) return <LoadError error={error} retry={load} />;
  if (!loan) return <Loading />;

  const overdue = isOverdue(loan);
  const status = loanStatus(loan.status, overdue);
  const live = isLive(loan.status);
  const schedule = loan.schedule || [];
  const { percent } = repayment([loan]);
  const payments = (loan.transactions || []).filter((t) => PAYMENTS.includes(t.type));

  const figures = [
    ['Amount borrowed', fmt(loan.principal_amount)],
    loan.disbursement_date && ['Total to repay', fmt(loan.totalRepayment)],
    live && loan.nextDue && ['Next payment', fmt(loan.nextDueAmount), `Due ${day(loan.nextDue)}`],
  ].filter(Boolean);
  const facts = [
    ['Reference', loan.id],
    ['Interest', `${Number(loan.interest)}% ${PERIOD[loan.interestPeriod] || ''}`.trim()],
    loan.termLabel && ['Term', loan.termLabel],
    schedule.length > 0 && ['Instalments', `${schedule.length} of ${fmt(loan.monthlyRepayment)}`],
    loan.disbursement_date && ['Money sent', day(loan.disbursement_date)],
    loan.due_date && ['Last payment due', day(loan.due_date)],
    loan.guarantors?.length > 0 && ['Guarantors', loan.guarantors.join(', ')],
  ].filter(Boolean);
  const about = (
    <section className="cp-card">
      <h2 className="mb-3">Loan details</h2>
      <dl className="text-sm">{facts.map(([label, value]) => <div key={label} className="flex justify-between gap-4 py-2"><dt className="text-stone-600">{label}</dt><dd className="text-right font-semibold">{value}</dd></div>)}</dl>
    </section>
  );
  const button = 'inline-flex min-h-12 items-center justify-center gap-2 rounded-xl px-5 text-sm font-bold transition focus:outline-none focus-visible:ring-4 focus-visible:ring-white/40';

  return (
    <>
      <section className="relative overflow-hidden rounded-2xl bg-gradient-to-br from-[#8c1215] to-[#420709] p-6 text-white sm:p-8">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div><h1 className="!text-xl">{loan.type}</h1><p className="text-sm text-white/80">{loan.id}</p></div>
          <span className="rounded-lg bg-white px-3 py-1.5 text-sm font-bold text-cp-deep">{status.label}</span>
        </div>
        <div className="mt-7 flex flex-wrap items-end justify-between gap-6">
          <div>
            <p className="text-sm text-white/80">{live ? 'Balance to pay' : loan.status === 'Closed' ? 'You repaid' : 'You asked for'}</p>
            <p className="mt-1 text-4xl font-bold tabular-nums tracking-tight sm:text-5xl">{fmt(live ? loan.balance : loan.status === 'Closed' ? loan.totalRepayment : loan.principal_amount)}</p>
          </div>
          {live && <Link to="/member/apply" className={`${button} bg-white/15 hover:bg-white/25 max-sm:w-full`}><PlusIcon weight="bold" className="h-4 w-4" /> Apply for another loan</Link>}
        </div>
        {live && schedule.length > 0 && (
          <div className="mt-6">
            <div className="h-2 overflow-hidden rounded-full bg-white/20"><div className="h-full rounded-full bg-white transition-all duration-700" style={{ width: `${percent}%` }} /></div>
            <p className="mt-2 text-xs text-white/80">{percent}% paid</p>
          </div>
        )}
        {(live || loan.disbursement_date) && (
          <dl className="mt-6 flex flex-wrap gap-x-12 gap-y-4">
            {figures.map(([label, value, note]) => <div key={label}><dt className="text-xs text-white/80">{label}</dt><dd className="mt-0.5 text-lg font-bold tabular-nums">{value}</dd>{note && <dd className="text-xs text-white/80">{note}</dd>}</div>)}
          </dl>
        )}
      </section>

      {(overdue || ['Written_Off', 'Disbursement_Failed'].includes(loan.status)) && <Alert tone={status.tone === 'red' ? 'red' : 'amber'}>{status.note}</Alert>}

      {schedule.length > 0 ? (
        <div className="grid items-start gap-6 xl:grid-cols-3">
          <div className="min-w-0 space-y-6 xl:col-span-2">
            <section className="cp-card !p-0">
              <div className="p-5 sm:px-6"><h2>Repayment schedule</h2><p className="text-sm text-stone-600">{schedule.length} {schedule.length === 1 ? 'payment' : 'payments'}, the last on {day(schedule.at(-1).due_date)}</p></div>
              <Schedule loan={loan} />
            </section>
            <section className="cp-card">
              <h2 className="mb-3">Payments</h2>
              {payments.length
                ? <ul className="text-sm">{payments.map((p, i) => <li key={i} className="flex justify-between gap-4 py-2"><span className="min-w-0"><span className="block font-semibold">{day(p.date)}</span><span className="block truncate text-xs text-stone-500">{p.ref}</span></span><b className="whitespace-nowrap tabular-nums">{fmt(p.amount)}</b></li>)}</ul>
                : <p className="text-sm text-stone-600">No payments yet.</p>}
            </section>
          </div>
          <div className="space-y-6">
            {live && <section className="cp-card"><h2 className="mb-4">Paid so far</h2><Repayment loans={[loan]} /></section>}
            {about}
          </div>
        </div>
      ) : (
        <div className="grid items-stretch gap-6 xl:grid-cols-3">
          <section className="cp-card xl:col-span-2">
            <h2 className="mb-5">{loan.status === 'Rejected' ? 'Our decision' : 'Where your loan is'}</h2>
            {loan.status === 'Rejected' ? <p className="text-sm text-stone-600">{status.note}</p> : <Progress status={loan.status} />}
          </section>
          <div className="grid content-start gap-6 md:grid-cols-2 xl:grid-cols-1">
            {about}
            {loan.status !== 'Rejected' && (
              <section className="cp-card flex items-center gap-4">
                <CalendarBlankIcon weight="light" className="h-10 w-10 shrink-0 text-cp" />
                <div><h2>Repayment schedule</h2><p className="mt-0.5 text-sm text-stone-600">It will show here once we send your money.</p></div>
              </section>
            )}
          </div>
        </div>
      )}
    </>
  );
}
