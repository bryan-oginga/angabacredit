import { useEffect, useState } from 'react';
import { usePhoneExample } from "@/hooks/usePhoneExample";
import { useSearchParams } from 'react-router-dom';
import MemberService from '@/services/api/MemberService';
import { AlertCircle, Building2, CheckCircle2, Loader2, Lock } from 'lucide-react';

const EMPTY = {
  first_name: '', last_name: '', phone_number: '', email: '',
  id_number: '', town: '', referrer: '', website: '',
};

/* Public (no login) sign-up form: https://clients.<domain>/register/
   Open only while Governance → Allow Self-Registration is on. A submission is
   a pending member (a lead) that staff follow up and activate. */
export default function MemberRegistrationPage() {
  const phoneExample = usePhoneExample();
  const [params] = useSearchParams();
  const ref = params.get('ref') || '';

  const [info, setInfo] = useState(null);
  const [loadError, setLoadError] = useState(false);
  // ?ref= is the referrer's code (client member number or staff ID), sent as-is.
  const [form, setForm] = useState(EMPTY);
  const [errors, setErrors] = useState({});
  const [formError, setFormError] = useState(null);
  const [submitting, setSubmitting] = useState(false);
  const [done, setDone] = useState(null); // { message, activated }

  useEffect(() => {
    MemberService.getPublicRegistration(ref ? { ref } : {})
      .then((d) => {
        setInfo(d);
        if (d.organization_name) document.title = `Join ${d.organization_name}`;
      })
      .catch(() => setLoadError(true));
  }, [ref]);

  const set = (key) => (e) => {
    setForm((f) => ({ ...f, [key]: e.target.value }));
    if (errors[key]) setErrors((x) => ({ ...x, [key]: undefined }));
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setFormError(null);
    const missing = {};
    if (!form.first_name.trim()) missing.first_name = ['First name is required.'];
    if (!form.last_name.trim()) missing.last_name = ['Last name is required.'];
    if (!form.phone_number.trim()) missing.phone_number = ['Phone number is required.'];
    if (Object.keys(missing).length) { setErrors(missing); return; }

    setSubmitting(true);
    try {
      // form_token: handed out with the page info; a script POSTing straight
      // to the API has none (backend abuse_guard).
      const payload = { ...form, form_token: info?.form_token, ...(ref ? { ref } : {}) };
      const res = await MemberService.submitPublicRegistration(payload);
      setDone({ message: res.message, activated: !!res.activated });
    } catch (err) {
      const data = err?.response?.data;
      if (err?.response?.status === 429) setFormError('Too many attempts. Please try again later.');
      else {
        setErrors(data?.errors || {});
        setFormError(data?.message || 'Something went wrong. Please try again.');
      }
    } finally {
      setSubmitting(false);
    }
  };

  const orgName = info?.organization_name || 'our organization';

  return (
    <div className="min-h-screen bg-gradient-to-br from-[#194335] via-[#14362b] to-[#0d241d] px-4 py-8 sm:py-14">
      <div className="mx-auto w-full max-w-lg">
        <div className="mb-6 flex flex-col items-center text-center">
          {info?.logo ? (
            <img src={info.logo} alt="" className="mb-3 h-16 w-16 rounded-2xl bg-white object-contain p-1.5" />
          ) : (
            <div className="mb-3 rounded-2xl bg-white/10 p-3"><Building2 className="h-8 w-8 text-white" /></div>
          )}
          <h1 className="text-2xl font-bold tracking-tight text-white">
            {info ? `Join ${orgName}` : 'Member Registration'}
          </h1>
          <p className="mt-1 text-sm text-white/70">Leave your details and our team will contact you to complete your membership.</p>
        </div>

        <div className="rounded-2xl bg-card p-5 shadow-2xl sm:p-7">
          {!info && !loadError && (
            <div className="flex justify-center py-12"><Loader2 className="h-6 w-6 animate-spin text-[#194335]" /></div>
          )}

          {loadError && (
            <State icon={AlertCircle} title="This page isn't available"
              text="Open the registration link exactly as it was shared with you, or contact the organization." />
          )}

          {info && !info.enabled && (
            <State icon={Lock} title="Registration is closed"
              text={`${orgName} is not accepting online registrations right now. Please contact them directly.`} />
          )}

          {done && (
            <State icon={CheckCircle2} tone="success"
              title={done.activated ? `Welcome to ${orgName}!` : 'Registration received'} text={done.message} />
          )}

          {info?.enabled && !done && (
            <form onSubmit={handleSubmit} noValidate className="space-y-4">
              <div className="grid gap-4 sm:grid-cols-2">
                <Field label="First name" required value={form.first_name} onChange={set('first_name')} error={errors.first_name} autoComplete="given-name" />
                <Field label="Last name" required value={form.last_name} onChange={set('last_name')} error={errors.last_name} autoComplete="family-name" />
              </div>
              <Field label="Phone number" required type="tel" placeholder={phoneExample} value={form.phone_number}
                onChange={set('phone_number')} error={errors.phone_number} autoComplete="tel" inputMode="tel" />
              <Field label="Email" type="email" placeholder="Optional" value={form.email} onChange={set('email')} error={errors.email} autoComplete="email" />
              <div className="grid gap-4 sm:grid-cols-2">
                <Field label="ID number" placeholder="Optional" value={form.id_number} onChange={set('id_number')} error={errors.id_number} />
                <Field label="Town" placeholder="Optional" value={form.town} onChange={set('town')} error={errors.town} autoComplete="address-level2" />
              </div>
              {info?.referrer_name ? (
                <p className="rounded-lg bg-[#194335]/5 px-3 py-2 text-sm text-gray-700">
                  Referred by <strong>{info.referrer_name}</strong>
                </p>
              ) : (
              <Field
                label="Who referred you?"
                placeholder="Member's name, phone or member number"
                value={form.referrer}
                onChange={set('referrer')}
                error={errors.referrer}
                hint="Optional"
              />
              )}

              {/* Honeypot — hidden from people, bots tend to fill it. */}
              <input type="text" name="website" tabIndex={-1} autoComplete="off" value={form.website}
                onChange={set('website')} className="absolute left-[-9999px] h-0 w-0 opacity-0" aria-hidden="true" />

              {formError && (
                <div className="flex items-center gap-2 rounded-lg border border-destructive/20 bg-destructive/10 px-3 py-2 text-sm text-destructive">
                  <AlertCircle className="h-4 w-4 shrink-0" /><span>{formError}</span>
                </div>
              )}

              <button type="submit" disabled={submitting}
                className="flex h-11 w-full items-center justify-center gap-2 rounded-lg bg-[#194335] text-sm font-semibold text-white transition hover:bg-[#14362b] disabled:opacity-60">
                {submitting && <Loader2 className="h-4 w-4 animate-spin" />}
                {submitting ? 'Submitting…' : 'Register'}
              </button>
              <p className="text-center text-xs text-muted-foreground">
                Your details are shared only with {orgName}.
              </p>
            </form>
          )}
        </div>

        <p className="mt-6 text-center text-xs text-white/50">
          Powered by Lend<span className="text-[#9AD147]">Point</span>
        </p>
      </div>
    </div>
  );
}

function Field({ label, required, error, hint, ...props }) {
  const id = `reg-${label.replace(/\W+/g, '-').toLowerCase()}`;
  return (
    <div className="space-y-1.5">
      <label htmlFor={id} className="text-sm font-medium text-foreground">
        {label}{required && <span className="text-destructive"> *</span>}
      </label>
      <input
        id={id}
        {...props}
        aria-invalid={!!error}
        className={`h-11 w-full rounded-lg border bg-background px-3 text-sm text-foreground outline-none transition focus:ring-2 focus:ring-[#194335]/25 ${error ? 'border-destructive' : 'border-border'}`}
      />
      {error ? <p className="text-xs text-destructive">{[].concat(error)[0]}</p>
        : hint ? <p className="text-xs text-muted-foreground">{hint}</p> : null}
    </div>
  );
}

function State({ icon: Icon, title, text, tone }) {
  return (
    <div className="flex flex-col items-center py-8 text-center">
      <Icon className={`mb-3 h-10 w-10 ${tone === 'success' ? 'text-emerald-600' : 'text-muted-foreground'}`} />
      <h2 className="text-lg font-semibold text-foreground">{title}</h2>
      <p className="mt-1 max-w-sm text-sm text-muted-foreground">{text}</p>
    </div>
  );
}
