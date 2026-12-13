import { useLocalization } from "@/contexts/localization/LocalizationContext";
import { formatCurrency } from "@/utils/localization";

/**
 * Inline currency display that automatically uses the workspace currency.
 *
 * Usage:
 *   <Currency value={12500} />
 *   <Currency value={loan.balance} className="font-bold text-red-600" />
 */
function Currency({ value, className }) {
  const localization = useLocalization();
  return (
    <span className={className}>
      {formatCurrency(value, localization)}
    </span>
  );
}

export default Currency;
