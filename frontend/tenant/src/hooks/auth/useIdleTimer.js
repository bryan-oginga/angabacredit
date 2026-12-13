import { useEffect, useRef, useCallback } from "react";

const IDLE_EVENTS = ["mousemove", "mousedown", "keydown", "touchstart", "scroll", "click"];

// Last activity in ANY tab of this workspace. The session is shared between tabs, so a
// forgotten tab must not sign out someone working in another one.
const ACTIVITY_KEY   = "last_activity";
const WRITE_EVERY_MS = 2000;

export const lastActivity = () => Number(localStorage.getItem(ACTIVITY_KEY)) || 0;
export const markActivity = () => localStorage.setItem(ACTIVITY_KEY, String(Date.now()));

/**
 * Calls onIdle after `idleMs` with no activity in any tab. While `paused` (the "Still
 * there?" prompt is open) this tab's own activity doesn't count, so the prompt has to be answered.
 */
export function useIdleTimer({ idleMs, onIdle, paused = false }) {
  const onIdleRef = useRef(onIdle);
  useEffect(() => { onIdleRef.current = onIdle; }, [onIdle]);

  const onActivity = useCallback(() => {
    if (Date.now() - lastActivity() > WRITE_EVERY_MS) markActivity();
  }, []);

  useEffect(() => {
    if (paused) return undefined;
    onActivity();

    let timer;
    const check = () => {
      const left = idleMs - (Date.now() - lastActivity());
      if (left > 0) {
        timer = setTimeout(check, left);
      } else {
        onIdleRef.current?.();
        timer = setTimeout(check, idleMs);
      }
    };
    timer = setTimeout(check, idleMs);

    IDLE_EVENTS.forEach((e) => window.addEventListener(e, onActivity, { passive: true }));
    return () => {
      clearTimeout(timer);
      IDLE_EVENTS.forEach((e) => window.removeEventListener(e, onActivity));
    };
  }, [idleMs, paused, onActivity]);
}
