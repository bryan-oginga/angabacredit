import { useState } from 'react';
import { useSearchParams, Link } from 'react-router-dom';
import { Building2, ArrowLeft, ArrowRight, CheckCircle2 } from 'lucide-react';
import AuthService from '@/services/api/AuthServices';
import {
  AUTH_WIDTH, BUTTON, CARD, ErrorBox, FORM, authErrorMessage, HEADER, INPUT, LABEL, LINK_BUTTON, SUBTITLE, TITLE,
} from '@/components/auth/authUi';

export default function PasswordResetPage() {
  const [searchParams] = useSearchParams();
  const uid = searchParams.get('uid');
  const token = searchParams.get('token');
  const isConfirmStep = Boolean(uid && token);

  return (
    <div className="min-h-screen flex items-center justify-center px-6 py-12 bg-background">
      <div className={AUTH_WIDTH}>
        <div className="flex items-center justify-center gap-3 mb-10">
          <Building2 className="w-8 h-8 text-[#194335] dark:text-[#9AD147]" />
          <div className="text-left">
            <h1 className="text-xl font-bold text-foreground">Angaba Credit</h1>
            <p className="text-muted-foreground text-[10px] uppercase font-bold tracking-widest">Management Suite</p>
          </div>
        </div>

        <div className={CARD}>
          {isConfirmStep ? <ConfirmStep uid={uid} token={token} /> : <RequestStep />}
        </div>
      </div>
    </div>
  );
}

function Done({ title, children, action }) {
  return (
    <div className="text-center">
      <CheckCircle2 className="mx-auto mb-5 h-10 w-10 text-brand-primary dark:text-brand-secondary" />
      <h2 className={TITLE}>{title}</h2>
      <p className={`${SUBTITLE} mb-8`}>{children}</p>
      {action}
    </div>
  );
}

function RequestStep() {
  const [email, setEmail] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [sent, setSent] = useState(false);

  const handleSubmit = async (e) => {
    e.preventDefault();
    setLoading(true);
    setError(null);
    try {
      await AuthService.request_password_reset(email);
      setSent(true);
    } catch (err) {
      setError(authErrorMessage(err));
    } finally {
      setLoading(false);
    }
  };

  if (sent) {
    return (
      <Done
        title="Check your email"
        action={<Link to="/login" className={LINK_BUTTON}><ArrowLeft className="h-3.5 w-3.5" /> Back to login</Link>}
      >
        If an account exists for <span className="font-medium text-foreground">{email}</span>, a password
        reset link has been sent. It works once and expires after use.
      </Done>
    );
  }

  return (
    <>
      <div className={HEADER}>
        <h2 className={TITLE}>Reset your password</h2>
        <p className={SUBTITLE}>Enter your email and we'll send you a reset link.</p>
      </div>

      <form onSubmit={handleSubmit} className={FORM}>
        {error && <ErrorBox>{error}</ErrorBox>}

        <div>
          <label className={LABEL}>Email</label>
          <input
            type="email"
            required
            autoFocus
            autoComplete="email"
            className={INPUT}
            placeholder="name@institution.com"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
          />
        </div>

        <div className="space-y-4 pt-1">
          <button type="submit" disabled={loading} className={BUTTON}>
            {loading ? 'Sending…' : (<>Send Reset Link <ArrowRight className="h-4 w-4" /></>)}
          </button>
          <Link to="/login" className={LINK_BUTTON}>
            <ArrowLeft className="h-3.5 w-3.5" /> Back to login
          </Link>
        </div>
      </form>
    </>
  );
}

function ConfirmStep({ uid, token }) {
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [done, setDone] = useState(false);

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError(null);
    if (newPassword !== confirmPassword) {
      setError('Passwords do not match.');
      return;
    }
    setLoading(true);
    try {
      await AuthService.confirm_password_reset(uid, token, newPassword);
      setDone(true);
    } catch (err) {
      setError(authErrorMessage(err, 'This reset link is invalid or has expired.'));
    } finally {
      setLoading(false);
    }
  };

  if (done) {
    return (
      <Done
        title="Password reset"
        action={<Link to="/login" className={BUTTON}>Continue to login <ArrowRight className="h-4 w-4" /></Link>}
      >
        Your password has been changed. You can now log in with your new password.
      </Done>
    );
  }

  return (
    <>
      <div className={HEADER}>
        <h2 className={TITLE}>Choose a new password</h2>
        <p className={SUBTITLE}>Make it something you haven't used before.</p>
      </div>

      <form onSubmit={handleSubmit} className={FORM}>
        {error && <ErrorBox>{error}</ErrorBox>}

        <div className="space-y-5">
          <div>
            <label className={LABEL}>New password</label>
            <input
              type="password"
              required
              autoFocus
              autoComplete="new-password"
              className={INPUT}
              placeholder="Enter a new password"
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
            />
          </div>

          <div>
            <label className={LABEL}>Confirm password</label>
            <input
              type="password"
              required
              autoComplete="new-password"
              className={INPUT}
              placeholder="Re-enter the new password"
              value={confirmPassword}
              onChange={(e) => setConfirmPassword(e.target.value)}
            />
          </div>
        </div>

        <div className="pt-1">
          <button type="submit" disabled={loading} className={BUTTON}>
            {loading ? 'Resetting…' : (<>Reset Password <ArrowRight className="h-4 w-4" /></>)}
          </button>
        </div>
      </form>
    </>
  );
}
