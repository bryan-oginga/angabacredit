import { useState, useCallback, useEffect, useRef } from "react";
import { useAuth } from "@/hooks/auth/useAuth";
import { lastActivity, markActivity, useIdleTimer } from "@/hooks/auth/useIdleTimer";
import { LogOut, ShieldCheck } from "lucide-react";
import { cn } from "@/lib/utils";

const IDLE_MS       = 30 * 60 * 1000; // 30 minutes idle before prompt
const COUNTDOWN_SEC = 60;              // 60 seconds to respond before auto-logout

export default function IdleSessionGuard() {
  const { isAuthenticated, logout } = useAuth();
  const [showPrompt, setShowPrompt]     = useState(false);
  const [countdown, setCountdown]       = useState(COUNTDOWN_SEC);
  const countdownRef = useRef(null);

  const closePrompt = useCallback(() => {
    clearInterval(countdownRef.current);
    setShowPrompt(false);
  }, []);

  const handleIdle = useCallback(() => {
    if (!isAuthenticated) return;
    const openedAt = Date.now();
    setCountdown(COUNTDOWN_SEC);
    setShowPrompt(true);
    clearInterval(countdownRef.current);
    countdownRef.current = setInterval(() => {
      // Working in another tab, or "Stay signed in" pressed there.
      if (lastActivity() > openedAt) { closePrompt(); return; }
      // From the clock: browsers slow timers down in background tabs.
      const left = COUNTDOWN_SEC - Math.floor((Date.now() - openedAt) / 1000);
      if (left <= 0) { closePrompt(); logout(); return; }
      setCountdown(left);
    }, 1000);
  }, [isAuthenticated, logout, closePrompt]);

  useEffect(() => () => clearInterval(countdownRef.current), []);

  const handleStay = useCallback(() => {
    markActivity();
    closePrompt();
  }, [closePrompt]);

  const handleLeave = useCallback(() => {
    closePrompt();
    logout();
  }, [logout, closePrompt]);

  useIdleTimer({ idleMs: IDLE_MS, onIdle: handleIdle, paused: showPrompt });

  if (!showPrompt) return null;

  const RADIUS = 34;
  const CIRC   = 2 * Math.PI * RADIUS;
  const urgent = countdown <= 15;

  return (
    <div className="fixed inset-0 z-[9999] flex items-center justify-center">
      <div className="absolute inset-0 bg-black/60 backdrop-blur-sm" />
      <div
        role="alertdialog"
        aria-labelledby="idle-title"
        className="relative w-full max-w-sm mx-4 overflow-hidden rounded-2xl border border-border bg-card shadow-2xl"
      >
        <div className="h-1 bg-brand-secondary" />
        <div className="p-6 space-y-5 text-center">
          {/* Countdown ring */}
          <div className="relative mx-auto h-24 w-24">
            <svg className="h-24 w-24 -rotate-90" viewBox="0 0 80 80">
              <circle cx="40" cy="40" r={RADIUS} fill="none" strokeWidth="6" className="stroke-brand-primary/10" />
              <circle
                cx="40" cy="40" r={RADIUS} fill="none" strokeWidth="6" strokeLinecap="round"
                strokeDasharray={CIRC}
                strokeDashoffset={CIRC * (1 - countdown / COUNTDOWN_SEC)}
                className={cn("transition-[stroke-dashoffset] duration-1000 ease-linear",
                  urgent ? "stroke-red-500" : "stroke-brand-primary")}
              />
            </svg>
            <div className="absolute inset-0 flex flex-col items-center justify-center">
              <span className={cn("text-2xl font-bold tabular-nums leading-none",
                urgent ? "text-red-600" : "text-brand-primary dark:text-brand-secondary")}>
                {countdown}
              </span>
              <span className="mt-0.5 text-[10px] font-medium capitalize tracking-wide text-muted-foreground">sec</span>
            </div>
          </div>

          <div>
            <h2 id="idle-title" className="text-base font-bold text-foreground">Still there?</h2>
            <p className="mt-1.5 text-sm text-muted-foreground leading-relaxed">
              You've been idle for 30 minutes. For security we'll sign you out when the timer runs out.
            </p>
          </div>

          <div className="flex gap-2.5">
            <button
              onClick={handleLeave}
              className="flex flex-1 items-center justify-center gap-2 rounded-xl border border-border py-2.5 text-sm font-semibold text-muted-foreground hover:bg-muted transition-colors"
            >
              <LogOut className="h-4 w-4" /> Log out
            </button>
            <button
              onClick={handleStay}
              autoFocus
              className="flex flex-1 items-center justify-center gap-2 rounded-xl bg-brand-primary py-2.5 text-sm font-bold text-white hover:bg-brand-primary/90 transition-colors"
            >
              <ShieldCheck className="h-4 w-4" /> Stay signed in
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
