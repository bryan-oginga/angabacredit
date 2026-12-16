/**
 * useCurrency — workspace-aware currency formatting hook.
 *
 * Drop-in replacement for every file that has:
 *   const fmt = (n) => `UGX ${Number(n || 0).toLocaleString("en-UG")}`;
 *
 * Usage:
 *   const { fmt, sym, code } = useCurrency();
 *   fmt(12500)         → "USh 12,500.00"   (using workspace locale/symbol)
 *   fmt(12500, {minimumFractionDigits: 0})  → "USh 12,500"
 *   sym                → "USh"
 *   code               → "UGX"  (ISO 4217)
 */
import { useLocalization } from "@/contexts/localization/LocalizationContext";
import { formatCurrency } from "@/utils/localization";

export function useCurrency() {
  const loc = useLocalization();

  return {
    /** Format a number as currency using the workspace symbol and locale. */
    fmt: (value, opts) => formatCurrency(value, loc, opts),
    /** The workspace currency symbol, e.g. "USh". */
    sym:  loc.currencySymbol,
    /** The ISO 4217 currency code, e.g. "UGX". */
    code: loc.currencyCode,
    /** The workspace locale tag, e.g. "en-UG". */
    locale: loc.locale,
  };
}
