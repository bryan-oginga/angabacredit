import * as React from "react";
import { cn } from "@/lib/utils";

/**
 * AmountInput — a money field that shows thousands separators while typing
 * (5000000 → 5,000,000) but always gives the plain number to the code:
 *
 *   e.target.value === "5000000"      (onChange / onBlur)
 *
 * Drop-in for <Input type="number"> on amounts. Works both ways:
 *   controlled:      <AmountInput value={amount} onChange={(e) => setAmount(e.target.value)} />
 *   react-hook-form: <AmountInput {...register("amount", { valueAsNumber: true })} />
 *
 * For react-hook-form it registers a small stable stand-in for the DOM
 * input whose .value is the raw number — RHF reads that (and applies
 * valueAsNumber), and writes to it on reset()/setValue(), which updates
 * what's shown.
 *
 * decimals: how many decimal places can be typed (default 2; 0 = whole numbers).
 * unstyled: skip the default box styling (for fields that bring their own classes).
 */

const clean = (input, decimals) => {
  let s = String(input ?? "").replace(/[^\d.]/g, "");
  if (decimals === 0) return s.replace(/\./g, "");
  const dot = s.indexOf(".");
  if (dot !== -1) s = s.slice(0, dot + 1) + s.slice(dot + 1).replace(/\./g, "").slice(0, decimals);
  return s;
};

// External values (API, defaults) are kept as given — "1500.00" stays two places.
const fromOutside = (value) => {
  if (value === null || value === undefined || (typeof value === "number" && Number.isNaN(value))) return "";
  return String(value).replace(/,/g, "").replace(/[^\d.]/g, "");
};

export const groupDigits = (raw) => {
  if (!raw) return "";
  const [whole, frac] = raw.split(".");
  const grouped = (whole || (frac !== undefined ? "0" : "")).replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  return frac !== undefined ? `${grouped}.${frac}` : grouped;
};

const AmountInput = React.forwardRef(function AmountInput(
  { value, defaultValue, onChange, onBlur, name, decimals = 2, className, disabled, readOnly, unstyled = false,
    type: _type, step: _step, min: _min, max: _max, ...props },
  forwardedRef,
) {
  const controlled = value !== undefined;
  const [inner, setInner] = React.useState(() => fromOutside(controlled ? value : defaultValue));
  const raw = controlled ? fromOutside(value) : inner;
  const rawRef = React.useRef(raw);
  rawRef.current = raw;
  const elRef = React.useRef(null);
  const caretDigits = React.useRef(null);

  // Stand-in element for react-hook-form (stable, so RHF doesn't re-register every render).
  const proxy = React.useMemo(() => ({
    type: "text",
    get name() { return name; },
    get value() { return rawRef.current; },
    set value(v) { setInner(fromOutside(v)); },
    get valueAsNumber() { return rawRef.current === "" ? NaN : Number(rawRef.current); },
    focus: () => elRef.current?.focus(),
    select: () => elRef.current?.select(),
    setCustomValidity: (m) => elRef.current?.setCustomValidity(m),
    reportValidity: () => elRef.current?.reportValidity(),
    get isConnected() { return !!elRef.current?.isConnected; },
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }), [name]);

  React.useImperativeHandle(forwardedRef, () => proxy, [proxy]);

  const display = groupDigits(raw);

  // Keep the caret after the same digit once commas are added or removed.
  React.useLayoutEffect(() => {
    const el = elRef.current;
    if (!el || caretDigits.current === null || document.activeElement !== el) return;
    let seen = 0, pos = 0;
    while (pos < display.length && seen < caretDigits.current) {
      if (/[\d.]/.test(display[pos])) seen++;
      pos++;
    }
    el.setSelectionRange(pos, pos);
    caretDigits.current = null;
  }, [display]);

  const handleChange = (e) => {
    const typed = e.target.value;
    const caret = e.target.selectionStart ?? typed.length;
    caretDigits.current = typed.slice(0, caret).replace(/[^\d.]/g, "").length;
    const next = clean(typed, decimals);
    rawRef.current = next;
    if (!controlled) setInner(next);
    onChange?.({ target: proxy, currentTarget: proxy, type: "change", nativeEvent: e.nativeEvent });
  };

  const handleBlur = (e) => {
    onBlur?.({ target: proxy, currentTarget: proxy, type: "blur", nativeEvent: e.nativeEvent });
  };

  return (
    <input
      {...props}
      ref={elRef}
      name={name}
      type="text"
      inputMode={decimals === 0 ? "numeric" : "decimal"}
      autoComplete="off"
      value={display}
      onChange={handleChange}
      onBlur={handleBlur}
      disabled={disabled}
      readOnly={readOnly}
      className={unstyled ? cn("tabular-nums", className) : cn(
        "flex h-9 w-full rounded-md border border-input bg-transparent px-3 py-1 text-base shadow-sm transition-colors placeholder:text-muted-foreground focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring disabled:cursor-not-allowed disabled:opacity-50 md:text-sm tabular-nums",
        className,
      )}
    />
  );
});

export { AmountInput };
export default AmountInput;
