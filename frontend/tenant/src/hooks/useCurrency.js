/**
 * useCurrency — workspace-aware currency formatting hook.
 *
 * Drop-in replacement for every file that has:
 *   const fmt = (n) => `KES ${Number(n || 0).toLocaleString("en-KE")}`;
 *
 * Usage:
 *   const { fmt, sym, code } = useCurrency();
 *   fmt(12500)         → "KSh 12,500.00"   (using workspace locale/symbol)
 *   fmt(12500, {minimumFractionDigits: 0})  → "KSh 12,500"
 *   sym                → "KSh"  (or "USh", "₦", etc.)
 *   code               → "KES"  (ISO 4217)
 */
import { useLocalization } from "@/contexts/localization/LocalizationContext";
import { formatCurrency } from "@/utils/localization";

export function useCurrency() {
  const loc = useLocalization();

  return {
    /** Format a number as currency using the workspace symbol and locale. */
    fmt: (value, opts) => formatCurrency(value, loc, opts),
    /** The workspace currency symbol, e.g. "KSh", "USh", "₦". */
    sym:  loc.currencySymbol,
    /** The ISO 4217 currency code, e.g. "KES", "UGX". */
    code: loc.currencyCode,
    /** The workspace locale tag, e.g. "en-KE", "en-UG". */
    locale: loc.locale,
  };
}
