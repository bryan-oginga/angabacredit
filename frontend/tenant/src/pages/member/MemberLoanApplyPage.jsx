// Apply for a loan: choose a loan, then the amount and details. Like the
// Coffers Credit portal's apply page, on LendPoint's /portal/loans/apply/.
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowLeftIcon, ArrowRightIcon, CheckCircleIcon, ClockIcon, CoinsIcon } from '@phosphor-icons/react';
import { apiErrorMessage } from '@/utils/apiError';
import { useCurrency } from '@/hooks/useCurrency';
import MemberPortalService from '@/services/api/MemberPortalService';
import CustomFieldInput from '@/components/loans/CustomFieldInput';
import { Alert, Empty, Field, LoadError, Loading, PageTitle, useLoad } from '@/portal/ui';
import { most, owed } from '@/portal/loans';

// What each loan allows, less what the limit is already used for.
async function loadOptions() {
  const [options, loans] = await Promise.all([MemberPortalService.getApplyOptions(), MemberPortalService.listMyLoans()]);
  const used = owed(Array.isArray(loans) ? loans : []);
  const limit = Number(options.loan_limit) || 0;
  const products = (options.products || []).map((p) => ({ ...p, max_amount: most(p, limit, used) }));
  return { ...options, used, products };
}

export default function MemberLoanApplyPage() {
  const { data: options, error, load } = useLoad(loadOptions);
  const [product, setProduct] = useState(null);
  const [submitted, setSubmitted] = useState(null);

  if (error) return <><PageTitle title="Apply for a loan" /><LoadError error={error} retry={load} /></>;
  if (!options) return <><PageTitle title="Apply for a loan" /><Loading /></>;
  if (submitted) return <Submitted loan={submitted} />;

  if (!options.can_apply) {
    return (
      <>
        <PageTitle title="Apply for a loan" />
        <section className="cp-card flex flex-col items-center gap-3 !py-12 text-center">
          <ClockIcon className="h-10 w-10 text-cp" />
          <h2>{options.applications_open === false ? 'Applications are closed' : "Your account isn't approved yet"}</h2>
          <p className="max-w-md text-sm text-stone-600">
            {options.applications_open === false ? options.detail : 'We are checking your details. You can apply as soon as we finish.'}
          </p>
          <Link to="/member/support" className="cp-btn-light mt-2">Contact us</Link>
        </section>
      </>
    );
  }
  if (product) return <Application product={product} onBack={() => setProduct(null)} onDone={setSubmitted} />;
  return <Choose options={options} onChoose={setProduct} />;
}

const SHADES = [
  'linear-gradient(135deg, #eb292c, #a3181b)',
  'linear-gradient(135deg, #8c1215, #420709)',
  'linear-gradient(135deg, #3b3f4d, #1a1c23)',
  'linear-gradient(135deg, #c2410c, #7c2d12)',
];

function Choose({ options, onChoose }) {
  const { fmt } = useCurrency();
  const list = options.products || [];
  return (
    <>
      <PageTitle title="Apply for a loan">Choose the loan that suits you.</PageTitle>
      {!list.length && <Empty>No loans are available for you right now. Please contact us.</Empty>}
      {list.length > 0 && list.every((p) => p.max_amount < Number(p.min_amount)) && options.used > 0 && (
        <Alert tone="amber">You are using all of your loan limit. Pay back some of your loan to borrow again.</Alert>
      )}
      <ul className={`grid gap-4 sm:grid-cols-2 ${list.length % 4 === 0 ? 'xl:grid-cols-4' : 'xl:grid-cols-3'}`}>
        {list.map((p, i) => { const ok = p.eligible && p.max_amount >= Number(p.min_amount); return (
          <li key={p.id} style={{ background: SHADES[i % SHADES.length] }}
            className={`group relative overflow-hidden rounded-2xl p-5 text-white transition focus-within:ring-4 focus-within:ring-cp/40 ${ok ? 'hover:-translate-y-0.5 hover:shadow-pop' : 'opacity-60'}`}>
            <CoinsIcon aria-hidden="true" weight="fill" className="absolute -bottom-5 -right-5 h-28 w-28 text-white/10" />
            <h2>{/* The button covers the whole card. */}
              <button type="button" disabled={!ok} onClick={() => onChoose(p)} className="text-left outline-none after:absolute after:inset-0 disabled:cursor-not-allowed">{p.name}</button>
            </h2>
            {p.description && <p className="mt-1 line-clamp-2 text-xs text-white/80">{p.description}</p>}
            <p className="mt-4 text-xs text-white/80">Borrow up to</p>
            <p className="text-[26px] font-bold leading-tight tracking-tight tabular-nums">{fmt(p.max_amount, { minimumFractionDigits: 0, maximumFractionDigits: 0 })}</p>
            <p className="mt-1 text-xs text-white/80">{p.term_label} · {Number(p.interest_rate)}% {p.interest_rate_period?.toLowerCase()}</p>
            {ok
              ? <span aria-hidden="true" className="mt-5 inline-flex items-center gap-2 rounded-lg bg-white px-4 py-2 text-sm font-bold text-ink">Apply <ArrowRightIcon weight="bold" className="h-4 w-4 transition group-hover:translate-x-0.5" /></span>
              : <p className="mt-5 text-xs text-white/90">{p.eligible ? 'Not available until you pay back more of your loan.' : `Needs a credit score of ${p.minimum_credit_score}. Yours is ${options.credit_score ?? 0}.`}</p>}
          </li>
        ); })}
      </ul>
    </>
  );
}

const NEXT = [
  ['We review it', 'We check your application and may call you.'],
  ['We confirm the cost', 'You see the full amount to repay.'],
  ['You get the money', 'Once everything is agreed.'],
];

function Application({ product, onBack, onDone }) {
  const { fmt, sym } = useCurrency();
  const [amount, setAmount] = useState('');
  const [term, setTerm] = useState('');
  const [itemType, setItemType] = useState(null);
  const [custom, setCustom] = useState({});
  const [fieldErrors, setFieldErrors] = useState({});
  const [message, setMessage] = useState(null);
  const [busy, setBusy] = useState(false);

  const low = Math.ceil(Number(product.min_amount) || 0);
  const high = Math.floor(Number(product.max_amount) || 0);
  const flexibleTerm = product.min_term != null || product.max_term != null;
  const itemTypes = product.categories || [];
  // A field shows when it's for every item type or for the one chosen.
  const loanFields = (product.loan_fields || []).filter((f) => !(f.categories || []).length || f.categories.includes(itemType));

  // The slider moves in round steps, but always reaches the highest amount.
  const step = high - low > 2000000 ? 50000 : high - low > 200000 ? 10000 : 1000;
  const slide = (value) => setAmount(String(Number(value) >= high - step / 2 ? high : Math.max(low, Math.round(value / step) * step)));
  const at = Math.min(high, Math.max(low, Number(amount) || low));
  const percent = high > low ? ((at - low) / (high - low)) * 100 : 100;
  const money = (v) => fmt(v, { minimumFractionDigits: 0, maximumFractionDigits: 0 });

  const submit = async (e) => {
    e.preventDefault();
    if (busy) return;
    const value = Number(amount);
    if (!value || value < low || value > high) return setMessage(`Enter an amount between ${money(low)} and ${money(high)}.`);
    if (itemTypes.length && !itemType) return setMessage('Choose what the loan is for.');
    const keys = new Set(loanFields.map((f) => f.key));
    setBusy(true);
    setMessage(null);
    setFieldErrors({});
    try {
      onDone(await MemberPortalService.applyForLoan({
        loan_product: product.id,
        principal_amount: value,
        term_override: flexibleTerm && term ? Number(term) : undefined,
        custom_fields: Object.fromEntries(Object.entries(custom).filter(([k]) => keys.has(k))),
        product_category: itemType || undefined,
      }));
    } catch (err) {
      const cf = err?.response?.data?.errors?.custom_fields;
      if (cf && typeof cf === 'object' && !Array.isArray(cf)) setFieldErrors(cf);
      setMessage(apiErrorMessage(err, "We couldn't send your application. Please try again."));
      setBusy(false);
    }
  };

  const facts = [
    ['Loan', product.name],
    ['Loan period', term && flexibleTerm ? `${term} ${product.term_unit}` : product.term_label],
    ['Interest', `${Number(product.interest_rate)}% ${product.interest_rate_period?.toLowerCase() || ''}`.trim()],
  ];

  return (
    <>
      <div>
        <button type="button" onClick={onBack} className="mb-3 inline-flex items-center gap-1.5 text-sm font-medium text-stone-600 hover:text-cp"><ArrowLeftIcon className="h-4 w-4" /> All loans</button>
        <PageTitle title={product.name}>Complete your application below.</PageTitle>
      </div>
      <Alert>{message}</Alert>
      <form onSubmit={submit} className="grid gap-6 lg:grid-cols-3">
        <div className="cp-card min-w-0 !p-0 lg:col-span-2">
          <section className="p-5 sm:px-7 sm:py-6">
            <h2>How much do you need?</h2>
            <div className="mt-4">
              <Field label="Amount" icon={({ className }) => <span aria-hidden="true" className={`${className} flex items-center text-[11px] font-bold`}>{sym}</span>}>
                <input type="number" inputMode="numeric" required step="1" min={low} max={high} placeholder={String(low)} value={amount} onChange={(e) => setAmount(e.target.value)} />
              </Field>
            </div>
            {high > low && (
              <input type="range" aria-label="Amount slider" aria-valuetext={money(at)} className="cp-slider mt-5" min={low} max={high} step="1" value={at}
                style={{ '--filled': `${percent}%` }} onChange={(e) => slide(e.target.value)}
                onKeyDown={(e) => { const by = { ArrowRight: step, ArrowUp: step, ArrowLeft: -step, ArrowDown: -step }[e.key]; if (by) { e.preventDefault(); slide(Math.min(high, at + by)); } }} />
            )}
            <div className="mt-2 flex justify-between text-xs font-medium text-stone-600"><span>{money(low)}</span><span>{money(high)}</span></div>
          </section>

          {(flexibleTerm || itemTypes.length > 0 || loanFields.length > 0) && (
            <section className="space-y-5 border-t border-stone-100 px-5 py-5 sm:px-7 sm:py-6">
              <h2>About the loan</h2>
              {flexibleTerm && (
                <Field label={`Loan period, in ${product.term_unit}`} optional hint={`If you leave it empty: ${product.term_label}.`}>
                  <input type="number" inputMode="numeric" min={product.min_term ?? 1} max={product.max_term ?? undefined} value={term} onChange={(e) => setTerm(e.target.value)} />
                </Field>
              )}
              {itemTypes.length > 0 && (
                <div>
                  <p className="mb-1.5 text-[13px] font-semibold">What is it for?</p>
                  <div className="flex flex-wrap gap-2">
                    {itemTypes.map((t) => (
                      <button key={t.id} type="button" onClick={() => setItemType(t.id)} aria-pressed={itemType === t.id}
                        className={`min-h-10 rounded-full border px-4 text-sm font-semibold transition ${itemType === t.id ? 'border-cp bg-cp text-white' : 'border-stone-300 hover:border-cp hover:text-cp'}`}>{t.name}</button>
                    ))}
                  </div>
                </div>
              )}
              {loanFields.length > 0 && (
                <div className="grid gap-4 sm:grid-cols-2">
                  {loanFields.map((f) => (
                    <CustomFieldInput key={f.key} field={f} value={custom[f.key]} error={fieldErrors[f.key]} onChange={(k, v) => setCustom((c) => ({ ...c, [k]: v }))} />
                  ))}
                </div>
              )}
            </section>
          )}
        </div>

        <aside className="flex flex-col rounded-2xl bg-[#5c0b0d] p-6 text-white sm:px-7 lg:sticky lg:top-24 lg:self-start">
          <p className="text-sm text-white/80">You are asking for</p>
          <p className="mt-1 text-4xl font-bold tabular-nums tracking-tight">{money(Number(amount) || 0)}</p>
          <dl className="mt-4 text-sm">
            {facts.map(([label, value]) => <div key={label} className="flex justify-between gap-4 py-2"><dt className="text-white/80">{label}</dt><dd className="text-right font-semibold">{value}</dd></div>)}
          </dl>
          <ol className="mb-6 mt-4 space-y-2 border-t border-white/15 pt-4 text-xs text-white/80">
            {NEXT.map(([title, text], i) => <li key={title}><b className="text-white">{i + 1}. {title}.</b> {text}</li>)}
          </ol>
          <button className="inline-flex min-h-12 w-full items-center justify-center gap-2 rounded-xl bg-white px-5 text-sm font-bold text-cp-deep transition hover:bg-cp-soft focus:outline-none focus-visible:ring-4 focus-visible:ring-white/40 disabled:opacity-60" disabled={busy}>
            {busy ? 'Sending…' : 'Send application'}
          </button>
        </aside>
      </form>
    </>
  );
}

function Submitted({ loan }) {
  return (
    <>
      <PageTitle title="Apply for a loan" />
      <section className="cp-card flex flex-col items-center gap-3 !py-12 text-center">
        <CheckCircleIcon weight="fill" className="h-12 w-12 text-green-700" />
        <h2 className="!text-lg">Application sent</h2>
        <p className="max-w-md text-sm text-stone-600">Your reference is <b className="text-ink">{loan.application_ref}</b>. We will let you know once we have reviewed it.</p>
        <Link to={`/member/loans/${loan.application_ref}/detail`} className="cp-btn mt-2">See your application</Link>
      </section>
    </>
  );
}
