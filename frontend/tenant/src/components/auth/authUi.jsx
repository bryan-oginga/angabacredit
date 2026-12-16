import { useRef, useState } from "react";
import { AlertCircle, Clock } from "lucide-react";
import { cn } from "@/lib/utils";

/* Shared look for the sign-in, verification and password-reset cards. */

export const AUTH_WIDTH = "w-full max-w-[440px]";
export const CARD =
  "bg-card rounded-3xl border border-border/70 px-7 py-10 sm:px-10 sm:py-14 " +
  "shadow-[0_1px_2px_rgba(16,24,40,0.04),0_12px_32px_-8px_rgba(16,24,40,0.10)]";
export const HEADER = "text-center mb-10";
export const TITLE = "text-[22px] leading-tight font-semibold tracking-tight text-foreground";
export const SUBTITLE = "mt-2 text-sm leading-relaxed text-muted-foreground";
export const FORM = "space-y-7";
export const LABEL = "block text-[13px] font-medium text-foreground mb-1.5";
export const INPUT =
  "auth-input block w-full h-12 px-3.5 rounded-xl border border-border bg-card text-sm text-foreground outline-none transition " +
  "shadow-[0_1px_2px_rgba(16,24,40,0.05)] placeholder:text-muted-foreground/60 hover:border-foreground/25 " +
  "focus:border-[#c81e21] focus:ring-4 focus:ring-[#c81e21]/10 dark:focus:border-[#ff9a9c] dark:focus:ring-[#ff9a9c]/15";
/* An icon inside an input (wrap the two in a "group relative" div): turns brand green while the field has focus. */
export const INPUT_ICON =
  "pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 h-[18px] w-[18px] text-muted-foreground/70 transition-colors " +
  "group-focus-within:text-[#c81e21] dark:group-focus-within:text-[#ff9a9c]";
export const BUTTON =
  "group w-full h-12 inline-flex items-center justify-center gap-2 rounded-xl px-4 text-sm font-semibold text-white " +
  "bg-gradient-to-b from-[#eb292c] to-[#c81e21] shadow-[0_1px_2px_rgba(16,24,40,0.1),0_6px_16px_-6px_rgba(200,30,33,0.45)] " +
  "transition hover:from-[#d42326] hover:to-[#a5181b] active:scale-[0.99] " +
  "focus:outline-none focus-visible:ring-4 focus-visible:ring-[#c81e21]/20 " +
  "disabled:opacity-50 disabled:cursor-not-allowed disabled:active:scale-100";
export const LINK_BUTTON =
  "w-full inline-flex items-center justify-center gap-1.5 text-sm font-medium text-muted-foreground " +
  "hover:text-[#c81e21] dark:hover:text-[#ff9a9c] transition";
export const ERROR_BOX =
  "flex items-start gap-2.5 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm leading-relaxed text-red-800 " +
  "dark:border-red-900/50 dark:bg-red-950/30 dark:text-red-300";

export function ErrorBox({ children }) {
  return (
    <div role="alert" className={ERROR_BOX}>
      <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-red-600 dark:text-red-400" />
      <span>{children}</span>
    </div>
  );
}

export const WARNING_BOX =
  "flex items-start gap-2.5 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm leading-relaxed text-amber-900 " +
  "dark:border-amber-900/50 dark:bg-amber-950/30 dark:text-amber-200";

// Sign-in refused because of the staff member's working hours or a switched-off
// sign-in: a warning, not an error (nothing they typed was wrong).
export const isAccessWarning = (msg) => typeof msg === "string"
  && /outside your working hours|sign-in has been switched off/i.test(msg);

export function WarningBox({ children }) {
  return (
    <div role="alert" className={WARNING_BOX}>
      <Clock className="mt-0.5 h-4 w-4 shrink-0 text-amber-600 dark:text-amber-400" />
      <span>{children}</span>
    </div>
  );
}

/** ErrorBox, or WarningBox for an access warning. */
export function AuthMessage({ children }) {
  return isAccessWarning(children) ? <WarningBox>{children}</WarningBox> : <ErrorBox>{children}</ErrorBox>;
}

/**
 * What to tell the person when an auth request fails. A bare network error
 * (offline, or a blocked request the browser hid) must not read as "wrong
 * password" — that just sends people back to retrying until they're locked out.
 */
export function authErrorMessage(err, fallback = "Something went wrong. Please try again.") {
  const res = err?.response;
  if (!res) return "We couldn't reach Angaba Credit. Check your internet connection and try again.";
  const data = res.data || {};
  if (data.code === "ip_blocked") return data.detail;
  if (res.status === 429) {
    return data.detail && !/throttled/i.test(data.detail)
      ? data.detail
      : "Too many attempts. Please wait a few minutes and try again.";
  }
  if (res.status >= 500) return "Our server ran into a problem. Please try again in a moment.";
  return data.detail || data.error || data.message || fallback;
}

/**
 * Six separate digit boxes backed by one real input, so typing, backspace,
 * paste and the phone's "fill code from SMS" (autocomplete=one-time-code)
 * all behave like a normal field.
 */
export function OtpInput({ value, onChange, length = 6, autoFocus = false, disabled = false }) {
  const inputRef = useRef(null);
  const [focused, setFocused] = useState(false);
  const active = Math.min(value.length, length - 1);

  return (
    <div className="relative" onClick={() => inputRef.current?.focus()}>
      <input
        ref={inputRef}
        type="text"
        inputMode="numeric"
        autoComplete="one-time-code"
        aria-label="Verification code"
        maxLength={length}
        required
        disabled={disabled}
        autoFocus={autoFocus}
        value={value}
        onChange={(e) => onChange(e.target.value.replace(/\D/g, "").slice(0, length))}
        onFocus={() => setFocused(true)}
        onBlur={() => setFocused(false)}
        className="absolute inset-0 h-full w-full cursor-text opacity-0"
      />
      <div className="grid gap-2.5 sm:gap-3" style={{ gridTemplateColumns: `repeat(${length}, minmax(0, 1fr))` }} aria-hidden="true">
        {Array.from({ length }, (_, i) => {
          const digit = value[i];
          const isActive = focused && i === active;
          return (
            <div
              key={i}
              className={cn(
                "flex h-14 items-center justify-center rounded-xl border bg-card text-2xl font-semibold tabular-nums text-foreground transition",
                isActive
                  ? "border-[#c81e21] ring-4 ring-[#c81e21]/10 dark:border-[#ff9a9c] dark:ring-[#ff9a9c]/15"
                  : digit ? "border-foreground/25" : "border-border",
              )}
            >
              {digit || (isActive && <span className="h-6 w-px animate-pulse bg-foreground/70" />)}
            </div>
          );
        })}
      </div>
    </div>
  );
}
