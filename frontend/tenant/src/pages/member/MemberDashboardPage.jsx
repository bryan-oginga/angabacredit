// The client's home: balance, next payment, credit score, what they can borrow
// and their repayment schedules. Laid out like the Coffers Credit portal.
import { Link } from 'react-router-dom';
import { PlusIcon, ReceiptIcon, ScrollIcon } from '@phosphor-icons/react';
import { useAuth } from '@/hooks/auth/useAuth';
import { useCurrency } from '@/hooks/useCurrency';
import MemberPortalService from '@/services/api/MemberPortalService';
import { Alert, Gauge, Key, LoadError, Loading, PageTitle, Ring, day, isLive, isOpen, useLoad } from '@/portal/ui';
import { LoanTable, Repayment, Schedule, isOverdue, most, owed } from '@/portal/loans';

// Live loans' schedules are only on each loan's own page, so they load one by one.
async function loadOverview() {
  const [dashboard, loans, apply] = await Promise.all([
    MemberPortalService.getDashboard(),
    MemberPortalService.listMyLoans(),
    MemberPortalService.getApplyOptions().catch(() => null), // the dashboard works without it
  ]);
  const list = Array.isArray(loans) ? loans : [];
  const live = await Promise.all(list.filter((l) => isLive(l.loan_status)).map((l) => MemberPortalService.getLoanDetail(l.application_ref)));
  return { dashboard, loans: list, live, apply };
}

const PAYMENTS = ['REPAYMENT', 'MANUAL_REPAYMENT'];

const PANEL = 'cp-card flex flex-col !p-0';
const HEAD = 'flex items-center justify-between px-5 pt-5 sm:px-6';

function Credit({ score, max, limit }) {
  const { fmt } = useCurrency();
  return (
    <section className={PANEL}>
      <div className={HEAD}><h2>Credit score</h2></div>
      <div className="flex flex-1 items-center p-5"><Gauge score={score} max={max} /></div>
      <p className="flex items-baseline justify-between gap-3 px-5 pb-5 text-sm sm:px-6"><span className="text-stone-600">Current limit</span><b className="text-lg tabular-nums">{limit ? fmt(limit, { minimumFractionDigits: 0, maximumFractionDigits: 0 }) : 'Not set yet'}</b></p>
    </section>
  );
}

// The limit, and how much of it can be borrowed now.
function Borrow({ limit, free, open, canApply }) {
  const { fmt } = useCurrency();
  const money = (v) => fmt(v, { minimumFractionDigits: 0, maximumFractionDigits: 0 });
  return (
    <section className={PANEL}>
      <div className={HEAD}><h2>Get a loan</h2></div>
      <div className="flex flex-1 flex-wrap items-center justify-center gap-x-5 gap-y-4 p-5">
        {limit > 0 ? (
          <>
            <Ring percent={(free / limit) * 100} label={`You can borrow ${money(free)} of your ${money(limit)} limit`}><span className="text-[11px] text-stone-600">You can borrow</span><span className="font-bold tabular-nums">{money(free)}</span></Ring>
            <Key rows={[['#eb292c', 'Can borrow', money(free)], ['#fad4d5', 'Loan limit', money(limit)]]} />
          </>
        ) : canApply
          ? <p className="text-center text-sm text-stone-600">You can borrow up to <b className="mt-1 block text-3xl text-ink">{money(free)}</b></p>
          : <p className="text-center text-sm text-stone-600">Once we have checked your details, you can apply for a loan here.</p>}
      </div>
      <div className="px-5 pb-5 sm:px-6">
        {open
          ? <Link to={`/member/loans/${open.application_ref}/detail`} className="cp-btn w-full">See your application</Link>
          : <Link to="/member/apply" className="cp-btn w-full">Apply for a loan</Link>}
      </div>
    </section>
  );
}

function Payments({ payments, wide }) {
  const { fmt } = useCurrency();
  return (
    <section className={`${PANEL} ${wide ? 'md:col-span-2 xl:col-span-1' : ''}`}>
      <div className={HEAD}><h2>Recent payments</h2><Link to="/member/statement" className="cp-link text-sm">See all</Link></div>
      {payments.length ? (
        <ul className="py-2">
          {payments.map((p, i) => (
            <li key={i} className="flex items-center justify-between gap-4 px-5 py-2.5 text-sm sm:px-6">
              <span className="min-w-0"><span className="block font-semibold">{day(p.date)}</span><span className="block truncate text-xs text-stone-500">{p.reference || p.description}</span></span>
              <b className="whitespace-nowrap tabular-nums">{fmt(p.amount)}</b>
            </li>
          ))}
        </ul>
      ) : (
        <div className="flex flex-1 flex-col items-center justify-center p-6 text-center">
          <ReceiptIcon weight="light" className="h-16 w-16 text-stone-400" />
          <p className="mt-4 text-sm text-stone-600">Your payments will show here.</p>
        </div>
      )}
    </section>
  );
}

function Overview() {
  const { fmt } = useCurrency();
  const { data, error, load } = useLoad(loadOverview);
  if (error) return <LoadError error={error} retry={load} />;
  if (!data) return <Loading />;

  const { dashboard, loans, live, apply } = data;
  const limit = Number(dashboard.loan_limit) || 0;
  const products = (apply?.products || []).filter((p) => p.eligible);
  const free = apply?.can_apply ? Math.max(0, ...products.map((p) => most(p, limit, owed(loans)))) : 0;
  const open = loans.filter((l) => isOpen(l.loan_status));
  const late = live.find(isOverdue);
  const next = dashboard.upcoming_payment;
  const payments = (dashboard.recent_transactions || []).filter((t) => PAYMENTS.includes(t.transaction_type)).slice(0, 5);
  const action = 'inline-flex min-h-11 items-center justify-center gap-2 rounded-lg px-4 text-sm font-semibold transition';

  return (
    <>
      {late && <Alert>A payment on your {late.type} is late. <Link to={`/member/loans/${late.id}/detail`} className="font-bold underline">See what is due</Link></Alert>}

      <section className="flex flex-wrap items-end justify-between gap-6 rounded-2xl bg-[#5c0b0d] p-6 text-white sm:p-8">
        <div className="flex flex-wrap gap-x-14 gap-y-5">
          <div><p className="text-sm text-white/80">Total balance</p><p className="mt-1 text-4xl font-bold tabular-nums tracking-tight">{fmt(dashboard.loan_balance || 0)}</p></div>
          <div className="sm:border-l sm:border-white/20 sm:pl-14">
            <p className="text-sm text-white/80">Next payment</p>
            <p className="mt-1 text-2xl font-bold tabular-nums">{next ? fmt(next.amount) : 'None'}</p>
            <p className="mt-1 text-sm text-white/80">{next ? `Due ${day(next.due_date)}` : 'Nothing is due'}</p>
          </div>
        </div>
        <div className="flex flex-wrap gap-3">
          {live.length === 1 && !open.length
            ? <Link to={`/member/loans/${live[0].id}/detail`} className={`${action} bg-white text-cp-deep hover:bg-cp-soft`}>See your loan</Link>
            : !open.length && <Link to="/member/apply" className={`${action} bg-white text-cp-deep hover:bg-cp-soft`}><PlusIcon weight="bold" className="h-4 w-4" /> Apply for a loan</Link>}
          <Link to="/member/statement" className={`${action} border border-white/40 hover:bg-white/10`}><ScrollIcon className="h-5 w-5" /> Statement</Link>
        </div>
      </section>

      <div className="grid gap-6 md:grid-cols-2 xl:grid-cols-3">
        <Credit score={dashboard.credit_score} max={dashboard.credit_max || 100} limit={limit} />
        <Borrow limit={limit} free={free} open={open[0]} canApply={apply?.can_apply} />
        {live.length
          ? <section className={`${PANEL} md:col-span-2 xl:col-span-1`}><div className={HEAD}><h2>Loan repayment</h2></div><div className="flex flex-1 items-center justify-center p-5"><Repayment loans={live} /></div></section>
          : <Payments payments={payments} wide />}
      </div>

      {open.length > 0 && <section className="cp-card !p-0"><h2 className="p-5 sm:px-6">Applications in progress</h2><LoanTable loans={open} /></section>}

      {live.length > 0 && (
        <div className="grid items-start gap-6 xl:grid-cols-3">
          <div className="min-w-0 space-y-6 xl:col-span-2">
            {live.map((loan) => (
              <section key={loan.id} className="cp-card !p-0">
                <div className="flex flex-wrap items-center justify-between gap-3 p-5 sm:px-6">
                  <div><h2>Repayment schedule</h2><p className="text-sm text-stone-600">{loan.type} {loan.id}</p></div>
                  <Link to={`/member/loans/${loan.id}/detail`} className="cp-link text-sm">See the loan</Link>
                </div>
                <Schedule loan={loan} few />
              </section>
            ))}
          </div>
          <Payments payments={payments} />
        </div>
      )}
    </>
  );
}

export default function MemberDashboardPage() {
  const { user } = useAuth();
  return (
    <>
      <PageTitle title={`Hello, ${user?.first_name || 'there'}`}>Here is an overview of your account.</PageTitle>
      <Overview />
    </>
  );
}
