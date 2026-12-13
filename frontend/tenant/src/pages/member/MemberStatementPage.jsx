// Money borrowed and paid back, filtered by period. Like the Coffers Credit portal's statement.
import { useCallback, useState } from 'react';
import { CalendarBlankIcon, PrinterIcon } from '@phosphor-icons/react';
import { useAuth } from '@/hooks/auth/useAuth';
import { useCurrency } from '@/hooks/useCurrency';
import MemberPortalService from '@/services/api/MemberPortalService';
import { Select } from '@/portal/controls';
import { Empty, Field, LoadError, Loading, PageTitle, day, useLoad } from '@/portal/ui';
import { ORG_FALLBACK } from '@/portal/Brand';

const PERIODS = [['30d', 'Last 30 days'], ['3m', 'Last 3 months'], ['6m', 'Last 6 months'], ['year', 'This year'], ['all', 'All time']];

export default function MemberStatementPage() {
  const { user } = useAuth();
  const { fmt } = useCurrency();
  const [period, setPeriod] = useState('3m');
  const fetcher = useCallback(async () => {
    const data = await MemberPortalService.getStatement({ ...(period === 'all' ? {} : { range: period }), limit: 200 });
    return data.results ?? [];
  }, [period]);
  const { data: entries, error, load } = useLoad(fetcher);

  // "credit" is money to the client (a loan paid out), "debit" money from them (a payment).
  const total = (type) => fmt((entries || []).filter((e) => e.type === type).reduce((sum, e) => sum + Number(e.amount), 0));

  return (
    <>
      <PageTitle title="Statement" action={<button className="cp-btn print:hidden" onClick={() => window.print()}><PrinterIcon className="h-5 w-5" /> Print or save as PDF</button>}>
        Money you have borrowed and paid back.
      </PageTitle>
      <div className="hidden text-sm print:block">
        <p className="text-lg font-bold">{user?.organization_name || ORG_FALLBACK}</p>
        <p>{[user?.first_name, user?.last_name].filter(Boolean).join(' ')}</p>
        <p>{PERIODS.find(([v]) => v === period)[1]}. Printed {day(new Date().toISOString())}.</p>
      </div>
      <section className="cp-card !p-0">
        <div className="grid gap-4 p-5 print:hidden sm:grid-cols-2 sm:p-6 lg:grid-cols-4">
          <Field label="Period" icon={CalendarBlankIcon}><Select value={period} onChange={setPeriod} options={PERIODS} /></Field>
        </div>
        {error ? <div className="p-5"><LoadError error={error} retry={load} /></div> : !entries ? <Loading /> : (
          <>
            <dl className="grid grid-cols-2 pb-2">
              {[['Borrowed', total('credit')], ['Paid back', total('debit')]].map(([label, value]) => (
                <div key={label} className="px-5 py-4 sm:px-6"><dt className="text-sm text-stone-600">{label}</dt><dd className="mt-1 text-xl font-bold tabular-nums">{value}</dd></div>
              ))}
            </dl>
            {entries.length ? (
              <div className="overflow-x-auto">
                <table className="cp-table">
                  <thead><tr><th className="max-sm:!hidden">Date</th><th>Details</th><th className="max-sm:!hidden">Reference</th><th className="num">Borrowed</th><th className="num">Paid</th></tr></thead>
                  <tbody>
                    {entries.map((e) => (
                      <tr key={e.id}>
                        <td className="whitespace-nowrap max-sm:!hidden">{day(e.date)}</td>
                        <td><span className="font-semibold">{e.label}</span><span className="block text-xs text-stone-600 sm:hidden">{day(e.date)}</span></td>
                        <td className="max-sm:!hidden">{e.ref || '-'}</td>
                        <td className="num">{e.type === 'credit' && fmt(e.amount)}</td>
                        <td className="num">{e.type === 'debit' && fmt(e.amount)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : <Empty>Nothing in this period.</Empty>}
          </>
        )}
      </section>
    </>
  );
}
