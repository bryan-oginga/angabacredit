import { useEffect, useState } from 'react';
import { useNavigate, Navigate } from 'react-router-dom';
import { useAuth } from '@/hooks/auth/useAuth';
import { useLogin } from '@/hooks/auth/useLogin';
import apiClient from '@/services/api/apiClient';
import { Building2, Mail, Lock, Eye, EyeOff, ArrowLeft, ArrowRight, ShieldCheck, Users2, BarChart3 } from 'lucide-react';
import {
  AUTH_WIDTH, BUTTON, CARD, ErrorBox, FORM, HEADER, INPUT, INPUT_ICON, LABEL, LINK_BUTTON, OtpInput, SUBTITLE, TITLE,
} from '@/components/auth/authUi';


/* A logo is shown on the login card only when it has a transparent background:
   draw it small on a canvas and check the four corners for see-through pixels.
   A logo we can't read (wrong type, blocked cross-origin) counts as not transparent. */
const hasTransparentBackground = (url) =>
  new Promise((resolve) => {
    const img = new Image();
    img.crossOrigin = 'anonymous';
    img.onload = () => {
      try {
        const size = 48;
        const canvas = document.createElement('canvas');
        canvas.width = size; canvas.height = size;
        const ctx = canvas.getContext('2d');
        ctx.drawImage(img, 0, 0, size, size);
        const { data } = ctx.getImageData(0, 0, size, size);
        const alpha = (x, y) => data[(y * size + x) * 4 + 3];
        const corners = [alpha(0, 0), alpha(size - 1, 0), alpha(0, size - 1), alpha(size - 1, size - 1)];
        resolve(corners.filter((a) => a < 128).length >= 3);
      } catch {
        resolve(false);
      }
    };
    img.onerror = () => resolve(false);
    img.src = url;
  });

export default function LoginPage() {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [otpCode, setOtpCode] = useState('');
  // Honeypot — invisible to real users, only a scripted submitter that
  // fills every input blindly ever sets this. See backend HONEYPOT_FIELD.
  const [hp, setHp] = useState('');

  // null = still checking; then the logo url (transparent PNG) or false (show the icon).
  const [logo, setLogo] = useState(null);
  useEffect(() => {
    apiClient.get('settings/business-settings/')
      .then(async (r) => {
        const url = r.data?.logo_url;
        setLogo(url && (await hasTransparentBackground(url)) ? url : false);
      })
      .catch(() => setLogo(false));
  }, []);

  const { handleLogin, loading, error, clearError, otpRequired, otpMessage, handleVerifyOtp, cancelOtp } = useLogin();

  // useAuth owns the session: only used here for the redirect check
  const { isAuthenticated, isMember, loading: authLoading } = useAuth();

  // Still checking a saved session — don't show the form yet. Otherwise an
  // autofilled password can be submitted (sending a login code) before the
  // saved session finishes loading and redirects past the code screen.
  if (authLoading) {
    return (
      <div className="min-h-screen flex items-center justify-center">
        <div className="animate-spin rounded-full h-10 w-10 border-b-2 border-[#194335]" />
      </div>
    );
  }

  // Already logged in — redirect immediately
  if (isAuthenticated) {
    return <Navigate to={isMember ? "/member/dashboard" : "/dashboard"} replace />;
  }

  const handleSubmit = async (e) => {
    e.preventDefault();
    await handleLogin(email, password, hp);
    // No try/catch needed — useLogin handles loading and error internally
  };

  const handleOtpSubmit = async (e) => {
    e.preventDefault();
    await handleVerifyOtp(otpCode);
  };

  return (
    <div className="min-h-screen flex">
      {/* Left Side - Branding */}
       {/* Left Side - Branding */}
<div className="hidden lg:flex lg:w-5/12 bg-gradient-to-br from-[#194335] via-[#14362b] to-[#0d241d] p-10 pl-16 xl:pl-24 flex-col items-start justify-center relative overflow-hidden">

  <div className="absolute top-0 right-0 w-80 h-80 bg-[#9AD147] rounded-full mix-blend-multiply filter blur-3xl opacity-10 animate-pulse"></div>

  {/* Main content — centered */}
  <div className="relative z-10 w-full max-w-md">
    <div className="flex items-center gap-4 mb-12">
      <Building2 className="w-8 h-8 shrink-0 text-[#9AD147]" />
      <div>
        <h1 className="text-2xl font-bold text-white tracking-tight">Angaba <span className="text-[#9AD147]">Credit</span></h1>
        <p className="text-[#9AD147] text-[10px] uppercase font-bold tracking-widest">Institutional Core</p>
      </div>
    </div>

    <div className="space-y-6">
      <h2 className="text-3xl lg:text-4xl font-bold text-white leading-tight">
        Architecting
        <span className="block text-[#9AD147]">Financial Resilience</span>
      </h2>

      <p className="text-base text-blue-50/70">
        Professional infrastructure for credit lifecycle management and institutional scaling.
      </p>

      <div className="space-y-6 pt-6">
        <div className="flex items-start gap-4">
          <ShieldCheck className="w-8 h-6 shrink-0 mt-0.5 text-[#9AD147]" />
          <div>
            <h3 className="text-white font-semibold text-base">Fiduciary Safeguarding</h3>
            <p className="text-blue-50/60 text-sm leading-relaxed mt-0.5">Enterprise-grade encryption protecting institutional capital reserves.</p>
          </div>
        </div>

        <div className="flex items-start gap-4">
          <Users2 className="w-8 h-6 shrink-0 mt-0.5 text-[#9AD147]" />
          <div>
            <h3 className="text-white font-semibold text-base">Equity Administration</h3>
            <p className="text-blue-50/60 text-sm leading-relaxed mt-0.5">Centralized stakeholder management and credit risk assessment.</p>
          </div>
        </div>

        <div className="flex items-start gap-4">
          <BarChart3 className="w-8 h-6 shrink-0 mt-0.5 text-[#9AD147]" />
          <div>
            <h3 className="text-white font-semibold text-base">Operational Yields</h3>
            <p className="text-blue-50/60 text-sm leading-relaxed mt-0.5">Real-time portfolio analytics and automated distribution logic.</p>
          </div>
        </div>
      </div>
    </div>
  </div>

  {/* Footer — pinned to bottom */}
  <div className="absolute bottom-8 left-0 right-0 flex justify-center z-10">
    <p className="text-blue-50/40 text-[10px] uppercase tracking-widest font-bold">
      Authorized Personnel Only
    </p>
  </div>
</div> 
      {/* Right Side - Login Form */}
      <div className="flex-1 flex items-center justify-center px-6 py-12 bg-background">
        <div className={AUTH_WIDTH}>
          {/* Mobile Logo */}
          <div className="lg:hidden flex items-center justify-center gap-3 mb-10">
            <Building2 className="w-8 h-8 text-[#194335] dark:text-[#9AD147]" />
            <div className="text-left">
              <h1 className="text-xl font-bold text-foreground">Angaba Credit</h1>
              <p className="text-muted-foreground text-[10px] uppercase font-bold tracking-widest">Management Suite</p>
            </div>
          </div>

          <div className={CARD}>
            {/* The organisation's logo when it's a transparent PNG, else the building icon, in the same 36px-high slot. */}
            <div className="mb-4 flex h-9 items-center justify-center">
              {logo ? (
                <img src={logo} alt="Organization logo" className="h-9 max-w-[130px] object-contain" />
              ) : logo === false ? (
                <Building2 className="h-9 w-9 text-[#194335] dark:text-[#9AD147]" strokeWidth={1.6} />
              ) : null}
            </div>
            {otpRequired ? (
              <>
                <div className={HEADER}>
                  <h2 className={TITLE}>Verification Required</h2>
                  <p className={`${SUBTITLE} sm:whitespace-nowrap`}>{otpMessage || 'Enter the code sent to your email and phone.'}</p>
                </div>

                <form onSubmit={handleOtpSubmit} className={FORM}>
                  {error && <ErrorBox>{error}</ErrorBox>}

                  <div>
                    <label className={LABEL}>Verification code</label>
                    <OtpInput value={otpCode} onChange={setOtpCode} autoFocus />
                    <p className="mt-2.5 text-xs text-muted-foreground">The code is 6 digits and expires in 10 minutes.</p>
                  </div>

                  <div className="space-y-4 pt-1">
                    <button type="submit" disabled={loading || otpCode.length !== 6} className={BUTTON}>
                      {loading ? "Verifying…" : (<>Verify &amp; Continue <ArrowRight className="h-4 w-4 transition-transform group-hover:translate-x-0.5" /></>)}
                    </button>
                    <button type="button" onClick={cancelOtp} className={LINK_BUTTON}>
                      <ArrowLeft className="h-3.5 w-3.5" /> Back to login
                    </button>
                  </div>
                </form>
              </>
            ) : (
              <>
                <div className={HEADER}>
                  <h2 className={TITLE}>Secure Login</h2>
                  <p className={SUBTITLE}>Access the institutional portal.</p>
                </div>

                {/* Honeypot: rendered as a SIBLING of <form>, not inside it —
                    renaming the field (hp_confirm_email -> hp_website)
                    alone didn't stop Chrome from autofilling it, because
                    Chrome's autofill targeting on a login form is mostly
                    positional (first text input ahead of the password
                    field within the <form> boundary), not name/label-
                    based. Living outside the <form> element entirely keeps
                    it outside Chrome's form-scanning altogether. Still
                    works exactly the same — handleSubmit reads `hp` from
                    React state, not native form serialization, so form
                    membership was never functionally required. Off-screen
                    (not display:none, since some bots skip hidden fields),
                    no label. A filled value means the submission was
                    automated. */}
                <div
                  style={{ position: 'absolute', left: '-9999px', width: '1px', height: '1px', overflow: 'hidden' }}
                  aria-hidden="true"
                >
                  <input
                    type="text"
                    id="hp_website"
                    name="hp_website"
                    tabIndex={-1}
                    autoComplete="off"
                    value={hp}
                    onChange={(e) => setHp(e.target.value)}
                  />
                </div>

                <form onSubmit={handleSubmit} className={FORM}>
                  {error && <ErrorBox>{error}</ErrorBox>}

                  <div className="space-y-6">
                    <div>
                      <label className={LABEL}>Email</label>
                      <div className="group relative">
                        <Mail className={INPUT_ICON} />
                        <input
                          type="email"
                          required
                          autoComplete="email"
                          className={`${INPUT} pl-10`}
                          placeholder="name@institution.com"
                          value={email}
                          onChange={(e) => { setEmail(e.target.value); clearError(); }}
                        />
                      </div>
                    </div>

                    <div>
                      <label className={LABEL}>Password</label>
                      <div className="group relative">
                        <Lock className={INPUT_ICON} />
                        <input
                          type={showPassword ? "text" : "password"}
                          required
                          autoComplete="current-password"
                          className={`${INPUT} pl-10 pr-11`}
                          placeholder="Enter your password"
                          value={password}
                          onChange={(e) => { setPassword(e.target.value); clearError(); }}
                        />
                        <button type="button" onClick={() => setShowPassword((v) => !v)} tabIndex={-1}
                                aria-label={showPassword ? "Hide password" : "Show password"}
                                className="absolute right-2 top-1/2 -translate-y-1/2 rounded-lg p-1.5 text-muted-foreground/70 transition-colors hover:bg-muted hover:text-foreground">
                          {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                        </button>
                      </div>
                    </div>
                  </div>

                  <label className="flex items-center gap-2.5 cursor-pointer select-none">
                    <input type="checkbox" className="h-4 w-4 rounded border-border accent-[#194335]" />
                    <span className="text-sm text-muted-foreground">Trust device</span>
                  </label>

                  {/* loading comes from useLogin — no local loading state needed */}
                  <button type="submit" disabled={loading} className={BUTTON}>
                    {loading ? "Authenticating…" : (<>Initialize Session <ArrowRight className="h-4 w-4 transition-transform group-hover:translate-x-0.5" /></>)}
                  </button>

                  <p className="text-center text-sm text-muted-foreground">
                    Can&apos;t sign in?{" "}
                    <a href="/reset-password" className="font-medium text-[#194335] hover:underline dark:text-[#9AD147]">
                      Recovery Access
                    </a>
                  </p>
                </form>
              </>
            )}
          </div>

          <p className="mt-10 text-center text-[11px] text-muted-foreground/80 font-semibold uppercase tracking-[0.18em]">
            Encrypted · Audited · Isolated per institution
          </p>
        </div>
      </div>
    </div>
  );
}
