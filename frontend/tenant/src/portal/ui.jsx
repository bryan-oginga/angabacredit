// Building blocks of the client portal, from the Coffers Credit portal.
import { cloneElement, useCallback, useEffect, useId, useState } from 'react';
import { apiErrorMessage } from '@/utils/apiError';

// `trailing`: a button inside the box, on the right (show password).
export function Field({ label, error, hint, optional, icon: Icon, trailing, children }) {
  const id = useId();
  const note = error || hint;
  return (
    <div>
      <label htmlFor={id} className="mb-1.5 block text-[13px] font-semibold">
        {label} {optional && <span className="font-normal text-stone-500">(optional)</span>}
      </label>
      <div className="group relative">
        {Icon && <Icon className="pointer-events-none absolute left-3.5 top-1/2 h-[18px] w-[18px] -translate-y-1/2 text-stone-400 transition group-focus-within:text-cp" />}
        {cloneElement(children, {
          id,
          className: `cp-input ${Icon ? '!pl-11' : ''} ${children.props.className || ''}`,
          'aria-invalid': !!error,
          'aria-describedby': note ? `${id}-note` : undefined,
        })}
        {trailing && <div className="absolute inset-y-0 right-2 flex items-center">{trailing}</div>}
      </div>
      {note && <p id={`${id}-note`} className={`mt-1 text-xs ${error ? 'text-cp' : 'text-stone-500'}`}>{note}</p>}
    </div>
  );
}

export function Alert({ children, tone = 'red' }) {
  if (!children) return null;
  const colors = {
    red: 'border-red-200 bg-red-50 text-red-900',
    amber: 'border-amber-200 bg-amber-50 text-amber-900',
    green: 'border-green-200 bg-green-50 text-green-900',
  };
  return <div role={tone === 'red' ? 'alert' : 'status'} className={`rounded-xl border px-4 py-3 text-sm ${colors[tone]}`}>{children}</div>;
}

// An icon in a thin circle.
export const Circle = ({ icon: Icon, className = 'h-10 w-10', size = 'h-5 w-5' }) => (
  <span aria-hidden="true" className={`flex shrink-0 items-center justify-center rounded-full border border-cp/25 text-cp ${className}`}><Icon className={size} /></span>
);

// A dot and a word.
export function Status({ tone, children }) {
  const [dot, text] = {
    green: ['bg-green-700', 'text-green-800'],
    amber: ['bg-amber-600', 'text-amber-800'],
    red: ['bg-cp', 'text-cp'],
    gray: ['bg-stone-400', 'text-stone-600'],
  }[tone] || ['bg-stone-400', 'text-stone-600'];
  return <span className={`inline-flex items-center gap-2 whitespace-nowrap text-sm font-semibold ${text}`}><span className={`h-2 w-2 rounded-full ${dot}`} />{children}</span>;
}

export function PageTitle({ title, action, children }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-3">
      <div><h1 className="sm:!text-[28px]">{title}</h1>{children && <p className="mt-1 text-sm text-stone-600">{children}</p>}</div>
      {action}
    </div>
  );
}

export const Empty = ({ children }) => <p className="cp-card !py-10 text-center text-sm text-stone-600">{children}</p>;

export const Loading = () => <p role="status" className="py-12 text-center text-stone-500">Loading…</p>;

export function LoadError({ error, retry }) {
  return (
    <div className="cp-card space-y-4 text-center">
      <p>{apiErrorMessage(error, 'We could not load this. Please try again.')}</p>
      <button className="cp-btn" onClick={retry}>Try again</button>
    </div>
  );
}

// Loads when the page opens, and again when the client comes back to the tab.
// `fetcher` must be made outside the component (or memoised).
export function useLoad(fetcher) {
  const [state, setState] = useState({});
  const load = useCallback(async () => {
    try {
      setState({ data: await fetcher() });
    } catch (error) {
      setState((s) => (s.data ? s : { error }));
    }
  }, [fetcher]);
  useEffect(() => {
    load();
    window.addEventListener('focus', load);
    return () => window.removeEventListener('focus', load);
  }, [load]);
  return { ...state, load };
}

// A share of a whole. Not for anything without a 100%.
export function Ring({ percent, label, color = '#eb292c', track = '#fad4d5', children }) {
  const length = 2 * Math.PI * 52;
  const shown = Math.max(0, Math.min(100, percent || 0));
  return (
    <div className="relative h-36 w-36 shrink-0" title={label}>
      <svg viewBox="0 0 120 120" className="h-full w-full -rotate-90" role="img" aria-label={label}>
        <circle cx="60" cy="60" r="52" fill="none" stroke={track} strokeWidth="10" />
        {shown > 0 && <circle cx="60" cy="60" r="52" fill="none" stroke={color} strokeWidth="10" strokeDasharray={`${(shown / 100) * length} ${length}`} />}
      </svg>
      <div className="absolute inset-0 flex flex-col items-center justify-center" aria-hidden="true">{children}</div>
    </div>
  );
}

export const Key = ({ rows }) => (
  <dl className="min-w-0 space-y-3 text-sm">
    {rows.map(([color, label, value]) => (
      <div key={label}>
        <dt className="flex items-center gap-2 text-stone-600">{color && <span className="h-2.5 w-2.5" style={{ background: color }} />} {label}</dt>
        <dd className="mt-0.5 font-bold tabular-nums">{value}</dd>
      </div>
    ))}
  </dl>
);

// The credit score dial.
const BANDS = [['Poor', '#dc2626', '#fff'], ['Fair', '#d97420', '#1a1c23'], ['Good', '#cdbf20', '#1a1c23'], ['V.Good', '#7cb91f', '#1a1c23'], ['Excl.', '#25a52b', '#1a1c23']];
const NAMES = ['Poor', 'Fair', 'Good', 'Very good', 'Excellent'];
const [CX, CY, OUT, IN] = [120, 116, 110, 64];
const point = (radius, percent) => {
  const angle = Math.PI * (1 - percent / 100);
  return `${CX + radius * Math.cos(angle)} ${CY - radius * Math.sin(angle)}`;
};

export function Gauge({ score, max = 100 }) {
  const value = Math.max(0, Math.min(100, ((score || 0) / (max || 100)) * 100));
  const name = NAMES[Math.min(4, Math.floor(value / 20))];
  const middle = (OUT + IN) / 2;
  return (
    <div className="mx-auto w-full max-w-[260px] text-center">
      <svg viewBox="0 0 240 126" role="img" aria-label={`Credit score ${score || 0} out of ${max}: ${name}`} className="w-full">
        {BANDS.map(([label, color, ink], i) => {
          const [from, to, mid] = [i * 20, i * 20 + 20, i * 20 + 10];
          return (
            <g key={label}>
              <title>{NAMES[i]}</title>
              <path d={`M${point(OUT, from)}A${OUT} ${OUT} 0 0 1 ${point(OUT, to)}L${point(IN, to)}A${IN} ${IN} 0 0 0 ${point(IN, from)}Z`} fill={color} stroke="#fff" strokeWidth="2" />
              <text transform={`translate(${point(middle, mid)}) rotate(${mid * 1.8 - 90})`} textAnchor="middle" dominantBaseline="central" fontSize="11" fontWeight="700" fill={ink}>{label}</text>
            </g>
          );
        })}
        <path d={`M${CX} ${CY - 5}L${CX - 68} ${CY}L${CX} ${CY + 5}Z`} fill="#1a1c23" transform={`rotate(${value * 1.8} ${CX} ${CY})`} />
        <circle cx={CX} cy={CY} r="7" fill="#1a1c23" />
      </svg>
      <p className="mt-1 text-3xl font-bold tabular-nums">{score || 0}</p>
      <p className="text-sm text-stone-600">out of {max}, <b className="text-ink">{name}</b></p>
    </div>
  );
}

// LendPoint's loan statuses, in the client's words.
const STATUS = {
  Pending: ['Under review', 'amber', 'We have your application and will get back to you soon.'],
  Approved: ['Approved', 'green', 'Your loan is approved. We are preparing to send the money.'],
  Disbursing: ['Sending money', 'green', 'Your money is on its way.'],
  Disbursed: ['Active', 'green', ''],
  Active: ['Active', 'green', ''],
  Rejected: ['Not approved', 'gray', 'We could not approve this application. Contact us to find out more.'],
  Closed: ['Fully paid', 'gray', 'You have paid this loan in full. Thank you.'],
  Disbursement_Failed: ['Payment delayed', 'amber', 'We had a problem sending your money and are working on it.'],
  Written_Off: ['Contact us', 'red', 'Please contact us about this loan.'],
};

export function loanStatus(status, overdue) {
  if (overdue) return { label: 'Overdue', tone: 'red', note: 'A payment is late. Please pay as soon as you can.' };
  const [label, tone, note] = STATUS[status] || [String(status || '').replace(/_/g, ' '), 'gray', ''];
  return { label, tone, note };
}

export const isLive = (status) => ['Disbursed', 'Active'].includes(status);
export const isOpen = (status) => ['Pending', 'Approved', 'Disbursing', 'Disbursement_Failed'].includes(status);

// LendPoint sends both "2026-12-08" and full times.
export const day = (value) =>
  value
    ? new Date(String(value).length === 10 ? `${value}T00:00` : value).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' })
    : '';
