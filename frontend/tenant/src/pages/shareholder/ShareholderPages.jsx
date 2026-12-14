// The shareholders' portal pages: My shares, Dividends & payments, Password.
import { useState } from 'react';
import { Link } from 'react-router-dom';
import ShareholderService from '@/services/api/ShareholderService';
import AuthService from '@/services/api/AuthServices';
import { useCurrency } from '@/hooks/useCurrency';
import { apiErrorMessage } from '@/utils/apiError';
import { Alert, Empty, Field, Key, LoadError, Loading, PageTitle, Ring, Status, useLoad } from '@/portal/ui';

const fetchMe = () => ShareholderService.me();

const date = (d) => (d ? new Date(`${String(d).slice(0, 10)}T00:00:00`).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' }) : '—');
const num = (n) => Number(n || 0).toLocaleString();

function useMe() {
  const { data, error, load } = useLoad(fetchMe);
  const { fmt } = useCurrency();
  const money = (v) => fmt(v, { minimumFractionDigits: 0, maximumFractionDigits: 2 });
  return { data, error, load, money };
}

export function ShareholderDashboardPage() {
  const { data, error, load, money } = useMe();
  if (error) return <LoadError error={error} retry={load} />;
  if (!data) return <Loading />;
  const { holder: h, statement: s } = data;
  const owed = Number(s.owed);

  return (
    <>
      <PageTitle title={`Hello, ${h.name.split(' ')[0]}`}>{h.holder_no} · shareholder since {date(h.joined_on)}</PageTitle>
      {h.status !== 'active' && <Alert tone="amber">Our records show you're no longer a shareholder. Your history is below.</Alert>}

      <div className="grid gap-6 lg:grid-cols-2">
        <section className="cp-card flex flex-wrap items-center gap-6">
          <Ring percent={Number(s.percent)} label={`${s.percent}% of the company`}>
            <b className="text-2xl tabular-nums">{Number(s.percent).toFixed(2)}%</b>
            <span className="text-[11px] text-stone-500">of the company</span>
          </Ring>
          <Key rows={[
            ['#eb292c', 'Your shares', num(s.shares)],
            ['#fad4d5', 'All shares issued', num(s.total_shares)],
            [null, 'You paid in', money(s.paid_in)],
            [null, 'Nominal value', `${money(s.nominal_value)} (${money(s.par_value)} a share)`],
          ]} />
        </section>

        <section className="cp-card space-y-4">
          <div>
            <p className="text-sm text-stone-600">Owed to you now</p>
            <p className="mt-1 text-3xl font-bold tabular-nums">{money(owed)}</p>
          </div>
          <dl className="grid grid-cols-2 gap-4 text-sm">
            <div><dt className="text-stone-600">You're paid</dt><dd className="mt-0.5 font-bold">{s.payout_frequency_display}</dd></div>
            <div><dt className="text-stone-600">Next payment</dt><dd className="mt-0.5 font-bold">{date(s.next_payout_date)}</dd></div>
            <div><dt className="text-stone-600">Declared to you</dt><dd className="mt-0.5 font-bold tabular-nums">{money(s.total_declared)}</dd></div>
            <div><dt className="text-stone-600">Paid to you</dt><dd className="mt-0.5 font-bold tabular-nums">{money(s.total_paid)}</dd></div>
          </dl>
          <p className="text-xs text-stone-500">Paid by {h.payment_method_display}{h.pay_to ? ` to ${h.pay_to}` : ''}. To change this, contact us.</p>
          <Link to="/shareholder/dividends" className="cp-link text-sm font-semibold">See every dividend and payment</Link>
        </section>
      </div>

      <section className="space-y-3">
        <h2 className="text-lg font-bold">Your shares over time</h2>
        {s.transactions.length === 0 ? <Empty>No share records yet.</Empty> : (
          <div className="cp-card overflow-x-auto !p-0">
            <table className="cp-table w-full text-sm">
              <thead><tr><th className="text-left">Date</th><th className="text-left">What happened</th><th className="text-right">Shares</th><th className="text-right">Amount</th></tr></thead>
              <tbody>
                {s.transactions.map((t) => (
                  <tr key={t.id}>
                    <td>{date(t.date)}</td>
                    <td>{t.kind === 'transfer_in' ? `Bought from ${t.counterparty}` : t.kind === 'transfer_out' ? `Sold to ${t.counterparty}` : t.kind_display}</td>
                    <td className="text-right tabular-nums">{t.shares > 0 ? '+' : ''}{num(t.shares)}</td>
                    <td className="text-right tabular-nums">{Number(t.amount) ? money(t.amount) : '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
      {data.statement_note && <p className="text-xs text-stone-500">{data.statement_note}</p>}
    </>
  );
}

export function ShareholderDividendsPage() {
  const { data, error, load, money } = useMe();
  if (error) return <LoadError error={error} retry={load} />;
  if (!data) return <Loading />;
  const s = data.statement;
  return (
    <>
      <PageTitle title="Dividends & payments" action={<button className="cp-btn-light print:hidden" onClick={() => window.print()}>Print</button>}>
        Each dividend is shared out by the shares you held on its record date, then paid {s.payout_frequency_display.toLowerCase()}.
      </PageTitle>
      <div className="grid gap-4 sm:grid-cols-3">
        <div className="cp-card"><p className="text-sm text-stone-600">Declared to you</p><p className="mt-1 text-2xl font-bold tabular-nums">{money(s.total_declared)}</p></div>
        <div className="cp-card"><p className="text-sm text-stone-600">Paid to you</p><p className="mt-1 text-2xl font-bold tabular-nums">{money(s.total_paid)}</p></div>
        <div className="cp-card"><p className="text-sm text-stone-600">Still owed</p><p className="mt-1 text-2xl font-bold tabular-nums">{money(s.owed)}</p>
          <p className="text-xs text-stone-500">next payment {date(s.next_payout_date)}</p></div>
      </div>

      <section className="space-y-3">
        <h2 className="text-lg font-bold">Dividends</h2>
        {s.dividends.length === 0 ? <Empty>No dividends have been declared to you yet.</Empty> : (
          <div className="cp-card overflow-x-auto !p-0">
            <table className="cp-table w-full text-sm">
              <thead><tr><th className="text-left">Dividend</th><th className="text-left">Record date</th><th className="text-right">Your shares</th><th className="text-right">Your share</th><th className="text-right">Amount</th></tr></thead>
              <tbody>{s.dividends.map((d) => (
                <tr key={d.id}>
                  <td><b>{d.title}</b><span className="block text-xs text-stone-500">profits {date(d.period_start)} – {date(d.period_end)}</span></td>
                  <td>{date(d.record_date)}</td>
                  <td className="text-right tabular-nums">{num(d.shares)}</td>
                  <td className="text-right tabular-nums">{Number(d.percent).toFixed(2)}%</td>
                  <td className="text-right font-bold tabular-nums">{money(d.amount)}</td>
                </tr>))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="space-y-3">
        <h2 className="text-lg font-bold">Payments to you</h2>
        {s.payments.length === 0 ? <Empty>Nothing has been paid to you yet.</Empty> : (
          <div className="cp-card overflow-x-auto !p-0">
            <table className="cp-table w-full text-sm">
              <thead><tr><th className="text-left">Date</th><th className="text-left">Paid by</th><th className="text-left">Reference</th><th className="text-right">Amount</th></tr></thead>
              <tbody>{s.payments.map((p) => (
                <tr key={p.id}>
                  <td>{date(p.pay_date)}</td><td>{p.method_display}</td><td>{p.reference || '—'}</td>
                  <td className="text-right font-bold tabular-nums">{money(p.amount)}</td>
                </tr>))}
              </tbody>
            </table>
          </div>
        )}
      </section>
      {Number(s.owed) > 0 && <Status tone="amber">{money(s.owed)} will be paid on or after {date(s.next_payout_date)}</Status>}
    </>
  );
}

export function ShareholderAccountPage() {
  const [form, setForm] = useState({ old_password: '', new_password: '', confirm: '' });
  const [state, setState] = useState({});
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));
  const submit = async (e) => {
    e.preventDefault();
    if (form.new_password !== form.confirm) { setState({ error: "The new passwords don't match." }); return; }
    setState({ busy: true });
    try {
      await AuthService.change_password({ old_password: form.old_password, new_password: form.new_password });
      setForm({ old_password: '', new_password: '', confirm: '' });
      setState({ done: true });
    } catch (err) {
      setState({ error: apiErrorMessage(err, "Your password couldn't be changed.") });
    }
  };
  return (
    <>
      <PageTitle title="Password">Change the password you log in with.</PageTitle>
      <form onSubmit={submit} className="cp-card max-w-md space-y-4">
        <Field label="Current password"><input type="password" value={form.old_password} onChange={set('old_password')} required autoComplete="current-password" /></Field>
        <Field label="New password" hint="At least 8 characters."><input type="password" value={form.new_password} onChange={set('new_password')} required minLength={8} autoComplete="new-password" /></Field>
        <Field label="New password again"><input type="password" value={form.confirm} onChange={set('confirm')} required autoComplete="new-password" /></Field>
        <Alert>{state.error}</Alert>
        {state.done && <Alert tone="green">Password changed.</Alert>}
        <button className="cp-btn" disabled={state.busy}>{state.busy ? 'Saving…' : 'Change password'}</button>
      </form>
    </>
  );
}
