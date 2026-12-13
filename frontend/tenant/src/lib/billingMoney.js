// LendPoint charges lenders outside Kenya in USD (Paystack), but shows them
// their plan and invoices in their own currency (backend: billing/fx.py).
// `display` is anything carrying { display_currency, display_rate }: the
// `payment` block of /billing/subscription/ or the /billing/plans/ response.
//
//   const money = billingMoney(payment);
//   money(62, "USD")          → "NGN 93,000"   (or "USD 62" with no local rate)
//   money.charged(62, "USD")  → "Charged as USD 62", or null when nothing differs
export function billingMoney(display) {
  const local = display?.display_currency;
  const rate = Number(display?.display_rate) || 0;
  const fmt = (code, n) => `${code} ${n.toLocaleString(undefined, { maximumFractionDigits: 2 })}`;
  const converts = (currency) => !!(local && rate && currency === "USD");

  const money = (amount, currency = "KES") => {
    const n = Number(amount || 0);
    if (!converts(currency)) return fmt(currency || "KES", n);
    const v = n * rate;
    return fmt(local, rate >= 10 ? Math.round(v) : Math.round(v * 100) / 100);
  };
  money.charged = (amount, currency = "KES") =>
    converts(currency) ? `Charged as ${fmt("USD", Number(amount || 0))}` : null;
  return money;
}
