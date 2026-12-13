import { useEffect, useRef, useState } from 'react';
import { usePhoneExample } from "@/hooks/usePhoneExample";
import { Link, useSearchParams } from 'react-router-dom';
import MemberService from '@/services/api/MemberService';
import {
  AlertCircle, ArrowLeft, ArrowRight, Building2, CheckCircle2, IdCard, Loader2, Lock, Mail, MapPin, Phone, User, UserPlus,
} from 'lucide-react';
import AuthSidePanel from '@/components/auth/AuthSidePanel';
import { Alert, Field } from '@/portal/ui';
import '@/portal/portal.css';

const EMPTY = {
  first_name: '', last_name: '', phone_number: '', email: '',
  id_number: '', town: '', referrer: '', website: '',
};

const STEPS = ['About you', 'Where you are'];
// The step each detail is on, so a refused one can be shown.
const STEP_OF = { town: 1, referrer: 1 };
const REQUIRED = [
  { first_name: 'Fill this in', last_name: 'Fill this in', phone_number: 'Fill this in' },
  { consent: 'Please agree before continuing' },
];
// Two columns; on a phone only the names share a row. Email, town and referrer get a row each.
const half = (name) => (['first_name', 'last_name'].includes(name) ? '' : ['email', 'town', 'referrer'].includes(name) ? 'col-span-2' : 'col-span-2 sm:col-span-1');

/* Public (no login) sign-up form: https://clients.<domain>/register/
   Open only while Governance → Allow Self-Registration is on. A submission is
   a pending member (a lead) that staff follow up and activate. */
export default function MemberRegistrationPage() {
  const phoneExample = usePhoneExample();
  const [params] = useSearchParams();
  const ref = params.get('ref') || '';
  const formRef = useRef(null);

  const [info, setInfo] = useState(null);
  const [loadError, setLoadError] = useState(false);
  // ?ref= is the referrer's code (client member number or staff ID), sent as-is.
  const [form, setForm] = useState(EMPTY);
  const [consent, setConsent] = useState(false);
  const [step, setStep] = useState(0);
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

  useEffect(() => { formRef.current?.querySelector('[aria-invalid=true]')?.focus(); }, [errors, step]);

  const set = (key) => (e) => {
    setForm((f) => ({ ...f, [key]: e.target.value }));
    if (errors[key]) setErrors((x) => ({ ...x, [key]: undefined }));
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setFormError(null);
    const values = { ...form, consent };
    const missing = {};
    for (const [name, text] of Object.entries(REQUIRED[step])) {
      if (!(typeof values[name] === 'string' ? values[name].trim() : values[name])) missing[name] = text;
    }
    setErrors(missing);
    if (Object.keys(missing).length) return;
    if (step < STEPS.length - 1) { setStep(step + 1); return; }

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
        const fieldErrors = data?.errors || {};
        setErrors(fieldErrors);
        setFormError(data?.message || 'Something went wrong. Please try again.');
        const field = Object.keys(fieldErrors)[0];
        if (field) setStep(STEP_OF[field] || 0);
      }
    } finally {
      setSubmitting(false);
    }
  };

  const orgName = info?.organization_name || 'our organization';
  const error = (name) => errors[name] && [].concat(errors[name])[0];

  const input = (name, label, icon, { optional, ...props } = {}) => (
    <div key={name} className={half(name)}>
      <Field label={label} icon={icon} optional={optional} error={error(name)}>
        <input name={name} value={form[name]} onChange={set(name)} {...props} />
      </Field>
    </div>
  );

  return (
    <div className="min-h-screen flex">
      <AuthSidePanel variant="client" />

      <main className="flex flex-1 items-center justify-center bg-white px-4 py-8 sm:px-6">
        <div className="w-full max-w-[540px] rounded-3xl border border-stone-200/80 bg-white px-6 py-8 text-ink shadow-soft sm:px-10 sm:py-10">
          {/* Mobile logo: the red panel carries it on large screens. */}
          <div className="mb-6 flex items-center justify-center gap-3 lg:hidden">
            <Building2 className="h-8 w-8 text-cp" />
            <span className="text-xl font-bold">Angaba <span className="text-cp">Credit</span></span>
          </div>

          {!info && !loadError && (
            <div className="flex justify-center py-12"><Loader2 className="h-6 w-6 animate-spin text-cp" /></div>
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
              title={done.activated ? `Welcome to ${orgName}!` : 'Registration received'} text={done.message}>
              <Link to="/login" className="cp-btn mt-7 w-full">Go to sign in <ArrowRight className="h-4 w-4" /></Link>
            </State>
          )}

          {info?.enabled && !done && (
            <>
              <div className="mb-7 text-center">
                <h1 className="text-[22px] font-bold tracking-tight">Create your account</h1>
                <p className="mt-2 text-sm text-stone-600">Step {step + 1} of {STEPS.length}: {STEPS[step]}</p>
              </div>
              <div className="-mt-3 mb-6 grid grid-cols-2 gap-2" aria-hidden="true">
                {STEPS.map((s, i) => <span key={s} className={`h-1.5 rounded-full ${i <= step ? 'bg-cp' : 'bg-stone-200'}`} />)}
              </div>

              <form key={step} ref={formRef} onSubmit={handleSubmit} noValidate className="space-y-5">
                <Alert>{formError}</Alert>

                <div className="grid grid-cols-2 gap-x-4 gap-y-5 sm:gap-x-5">
                  {step === 0 && (
                    <>
                      {input('first_name', 'First name', User, { autoComplete: 'given-name', placeholder: 'Grace', maxLength: 60 })}
                      {input('last_name', 'Last name', User, { autoComplete: 'family-name', placeholder: 'Nakato', maxLength: 60 })}
                      {input('phone_number', 'Phone number', Phone, { type: 'tel', autoComplete: 'tel', inputMode: 'tel', placeholder: phoneExample })}
                      {input('id_number', 'National ID number', IdCard, { optional: true, placeholder: 'As on your ID' })}
                      {input('email', 'Personal email', Mail, { optional: true, type: 'email', autoComplete: 'email', maxLength: 150, placeholder: 'grace@gmail.com' })}
                    </>
                  )}

                  {step === 1 && (
                    <>
                      {input('town', 'Town', MapPin, { optional: true, autoComplete: 'address-level2', placeholder: 'Kampala' })}
                      {info?.referrer_name ? (
                        <div className="col-span-2 sm:col-span-1">
                          <p className="mb-1.5 text-[13px] font-semibold">Referred by</p>
                          <p className="flex h-12 items-center gap-2.5 rounded-xl bg-stone-100 px-3.5 text-sm font-medium">
                            <UserPlus className="h-[18px] w-[18px] text-stone-400" />{info.referrer_name}
                          </p>
                        </div>
                      ) : (
                        input('referrer', 'Who referred you?', UserPlus, { optional: true, placeholder: "Member's name, phone or number" })
                      )}
                      <div className="col-span-2">
                        <label className="flex cursor-pointer items-center gap-2.5 text-[13px]">
                          <input type="checkbox" className="cp-check !rounded-[5px]" aria-invalid={!!errors.consent} checked={consent}
                            onChange={(e) => { setConsent(e.target.checked); setErrors((x) => ({ ...x, consent: undefined })); }} />
                          <span>I agree that {orgName} may keep and use my details to contact me.</span>
                        </label>
                        {errors.consent && <p role="alert" className="mt-1 text-xs text-cp">{errors.consent}</p>}
                      </div>
                    </>
                  )}
                </div>

                {/* Honeypot — hidden from people, bots tend to fill it. */}
                <input type="text" name="website" tabIndex={-1} autoComplete="off" value={form.website}
                  onChange={set('website')} className="absolute left-[-9999px] h-0 w-0 opacity-0" aria-hidden="true" />

                <div className={`grid gap-x-4 sm:gap-x-5 ${step > 0 ? 'grid-cols-2' : ''}`}>
                  {step > 0 && (
                    <button type="button" className="cp-btn-light !min-h-12" onClick={() => { setFormError(null); setStep(step - 1); }}>
                      <ArrowLeft className="h-4 w-4" /> Back
                    </button>
                  )}
                  <button className="cp-btn" disabled={submitting}>
                    {submitting ? 'Please wait…' : <>{step < STEPS.length - 1 ? 'Next' : 'Create account'} <ArrowRight className="h-4 w-4" /></>}
                  </button>
                </div>
              </form>
            </>
          )}

          {!done && (
            <p className="mt-5 text-center text-sm text-stone-600">
              Already have an account? <Link to="/login" className="cp-link">Log in</Link>
            </p>
          )}
        </div>
      </main>
    </div>
  );
}

function State({ icon: Icon, title, text, tone, children }) {
  return (
    <div className="flex flex-col items-center py-4 text-center">
      <Icon className={`mb-3 h-10 w-10 ${tone === 'success' ? 'text-emerald-600' : 'text-stone-400'}`} />
      <h1 className="text-[22px] font-bold tracking-tight">{title}</h1>
      <p className="mt-2 max-w-sm text-sm text-stone-600">{text}</p>
      {children}
    </div>
  );
}
