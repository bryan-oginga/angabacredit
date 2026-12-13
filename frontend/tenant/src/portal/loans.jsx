// Pieces the dashboard and the loan pages share (from the Coffers Credit portal).
import { Link, useNavigate } from 'react-router-dom';
import { CheckIcon } from '@phosphor-icons/react';
import { useCurrency } from '@/hooks/useCurrency';
import { Key, Ring, Status, day, isLive, loanStatus } from './ui';

// What is still owed on one instalment.
export const rowLeft = (row) => Math.max(0, Number(row.total) + Number(row.penalty_amount || 0) - Number(row.amount_paid));
export const nextPayment = (loan) => (loan.schedule || []).find((row) => row.status !== 'paid');
export const isOverdue = (loan) => (loan.schedule || []).some((row) => row.status === 'overdue');

// What the loan limit is already used for (loans from /portal/loans/).
export const owed = (loans) => loans.reduce((sum, l) => sum + Number(
  isLive(l.loan_status) ? l.balance : ['Approved', 'Disbursing', 'Disbursement_Failed'].includes(l.loan_status) ? l.principal_amount : 0,
), 0);

// The most this client may ask for on a product. A limit of 0 means staff set none.
export const most = (product, limit, used) =>
  Math.floor(Math.max(0, Math.min(Number(product.max_amount) || Infinity, limit > 0 ? limit - used : Infinity)));

// Paid and still to pay, over one or more loans.
export function repayment(loans) {
  const rows = loans.flatMap((loan) => loan.schedule || []);
  const paid = rows.reduce((t, r) => t + Number(r.amount_paid), 0);
  const left = rows.reduce((t, r) => t + rowLeft(r), 0);
  return { paid, left, percent: paid + left ? Math.floor((paid / (paid + left)) * 100) : 0 };
}

export function Repayment({ loans }) {
  const { fmt } = useCurrency();
  const { paid, left, percent } = repayment(loans);
  return (
    <div className="flex items-center gap-5">
      <Ring percent={percent} label={`${fmt(paid)} paid, ${fmt(left)} left`}>
        <span className="text-2xl font-bold">{percent}%</span><span className="text-xs text-stone-600">paid</span>
      </Ring>
      <Key rows={[['#eb292c', 'Paid', fmt(paid)], ['#fad4d5', 'Left to pay', fmt(left)]]} />
    </div>
  );
}

// From application to money, before there is anything to repay.
export function Progress({ status, applied }) {
  const at = { Pending: 1, Approved: 2, Disbursing: 2, Disbursement_Failed: 2 }[status] ?? 3;
  const steps = [
    ['Application received', applied ? day(applied) : 'We have your application.'],
    [at > 1 ? 'Approved' : 'Under review', at > 1 ? 'Your loan is approved.' : 'We are checking your details and may call you.'],
    ['Money sent to you', at > 2 ? 'Your money has been sent.' : at === 2 ? 'We are sending your money.' : 'After your loan is approved.'],
  ];
  return (
    <ol>
      {steps.map(([title, text], i) => (
        <li key={title} aria-current={i === at ? 'step' : undefined} className="relative flex gap-4 pb-7 last:pb-0">
          {i < steps.length - 1 && <span className={`absolute bottom-0 left-[15px] top-8 w-0.5 ${i < at ? 'bg-cp' : 'bg-stone-200'}`} />}
          <span className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-full text-sm font-bold ${i < at ? 'bg-cp text-white' : i === at ? 'bg-cp-soft text-cp ring-2 ring-cp' : 'bg-stone-100 text-stone-500'}`}>{i < at ? <CheckIcon weight="bold" className="h-4 w-4" /> : i + 1}</span>
          <div className="pt-1"><p className={`text-sm font-bold ${i > at ? 'text-stone-500' : ''}`}>{title}</p><p className="mt-0.5 text-sm text-stone-600">{text}</p></div>
        </li>
      ))}
    </ol>
  );
}

function rowStatus(row, next) {
  if (row.status === 'paid') return ['green', 'Paid'];
  if (row.status === 'overdue') return ['red', 'Overdue'];
  if (Number(row.amount_paid) > 0) return ['amber', 'Part paid'];
  return row === next ? ['amber', 'Next'] : ['gray', 'Upcoming'];
}

// `few` shows the last payment made and the next five.
export function Schedule({ loan, few }) {
  const { fmt } = useCurrency();
  const schedule = loan.schedule || [];
  const next = nextPayment(loan);
  const start = few ? Math.max(0, (next ? schedule.indexOf(next) : schedule.length) - 1) : 0;
  return (
    <div className="overflow-x-auto">
      <table className="cp-table">
        <thead><tr><th>Due date</th><th className="num">Instalment</th><th className="num max-sm:!hidden">Paid</th><th className="num max-sm:!hidden">Balance</th><th>Status</th></tr></thead>
        <tbody>
          {schedule.slice(start, few ? start + 6 : undefined).map((row, i) => {
            const [tone, label] = rowStatus(row, next);
            return (
              <tr key={i}>
                <td className="whitespace-nowrap">{day(row.due_date)}</td>
                <td className="num">{fmt(row.total)}{row.status !== 'paid' && Number(row.amount_paid) > 0 && <span className="block text-xs text-stone-600 sm:hidden">{fmt(rowLeft(row))} left</span>}</td>
                <td className="num max-sm:!hidden">{fmt(row.amount_paid)}</td>
                <td className="num font-semibold max-sm:!hidden">{fmt(rowLeft(row))}</td>
                <td><Status tone={tone}>{label}</Status></td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

// Loans from /portal/loans/.
export function LoanTable({ loans }) {
  const { fmt } = useCurrency();
  const navigate = useNavigate();
  const to = (loan) => `/member/loans/${loan.application_ref}/detail`;
  return (
    <div className="overflow-x-auto">
      <table className="cp-table">
        <thead><tr><th>Loan</th><th className="num max-sm:!hidden">Amount</th><th className="num">Balance</th><th className="max-sm:!hidden">Applied</th><th>Status</th></tr></thead>
        <tbody>
          {loans.map((loan) => {
            const status = loanStatus(loan.loan_status);
            return (
              <tr key={loan.id} className="cursor-pointer hover:bg-stone-50" onClick={() => navigate(to(loan))}>
                <td><Link to={to(loan)} className="font-semibold hover:text-cp" onClick={(e) => e.stopPropagation()}>{loan.product_name}</Link><span className="block text-xs text-stone-500">{loan.application_ref}</span></td>
                <td className="num max-sm:!hidden">{fmt(loan.principal_amount)}</td>
                <td className="num font-semibold">{isLive(loan.loan_status) ? fmt(loan.balance) : '-'}</td>
                <td className="max-sm:!hidden">{day(loan.application_date)}</td>
                <td><Status tone={status.tone}>{status.label}</Status></td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
