import { useEffect, useRef, useState } from "react";
import { ChevronDown, FileText } from "lucide-react";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { AmountInput } from "@/components/ui/amount-input";

const filled = (v) => v !== "" && v != null && Number(v) > 0;

/**
 * One processing-fee input with a currency / % picker, on the loan product
 * forms. It writes the same fields the backend has always taken:
 *   flat    → processing_fee_fixed = amount, no rate
 *   percent → processing_fee_rate = amount, processing_fee_fixed = 0 (so the
 *             organisation's flat default isn't added on top), plus an
 *             optional minimum
 *   blank   → both blank = use the organisation's default
 * A product saved earlier with both a flat fee and a % keeps its flat part.
 */
export default function ProcessingFeeField({ watch, setValue, register, currencySymbol, defaultLabel }) {
  const fixed = watch("processing_fee_fixed");
  const rate = watch("processing_fee_rate");
  const [type, setType] = useState("flat");
  const [amount, setAmount] = useState("");
  const [keepFlat, setKeepFlat] = useState("");
  const loaded = useRef(false);

  // Take the saved values once (edit page loads them after mount).
  useEffect(() => {
    if (loaded.current) return;
    if (filled(rate)) {
      loaded.current = true;
      setType("percent");
      setAmount(String(Number(rate)));
      if (filled(fixed)) setKeepFlat(String(fixed));
    } else if (fixed !== "" && fixed != null) {
      loaded.current = true;
      setType("flat");
      setAmount(String(fixed));
    }
  }, [fixed, rate]);

  const write = (nextType, value) => {
    loaded.current = true;
    const opts = { shouldDirty: true };
    if (value === "") {
      setValue("processing_fee_fixed", "", opts);
      setValue("processing_fee_rate", "", opts);
      setValue("processing_fee_min", "", opts);
      return;
    }
    if (nextType === "percent") {
      setValue("processing_fee_rate", value, opts);
      setValue("processing_fee_fixed", keepFlat || "0", opts);
    } else {
      setValue("processing_fee_fixed", value, opts);
      setValue("processing_fee_rate", "", opts);
    }
  };

  const onType = (e) => { setType(e.target.value); write(e.target.value, amount); };
  const onAmount = (e) => { setAmount(e.target.value); write(type, e.target.value); };
  const isPercent = type === "percent";
  const tooBig = isPercent && Number(amount) > 100;

  // A full row of the fee grid: the fee and its minimum, half each.
  return (
    <div className="grid gap-4 sm:grid-cols-2 md:col-span-3">
      <div className="space-y-2">
        <Label htmlFor="processing_fee_amount" className="flex items-center gap-2">
          <FileText className="h-4 w-4" />
          Processing Fee
        </Label>
        <div className={`flex h-10 overflow-hidden rounded-md border bg-background focus-within:ring-2 focus-within:ring-ring ${tooBig ? "border-red-500" : "border-input"}`}>
          <div className="relative shrink-0 border-r border-input bg-muted">
            <select aria-label="Processing fee type" value={type} onChange={onType}
              className="h-full cursor-pointer appearance-none bg-transparent pl-3 pr-7 text-sm font-medium text-foreground outline-none">
              <option value="flat">{currencySymbol}</option>
              <option value="percent">%</option>
            </select>
            <ChevronDown className="pointer-events-none absolute right-2 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted-foreground" />
          </div>
          <AmountInput unstyled decimals={isPercent ? 3 : 2} id="processing_fee_amount" min="0" step={isPercent ? "0.001" : "0.01"}
            max={isPercent ? "100" : undefined}
            value={amount} onChange={onAmount}
            placeholder={`Default ${defaultLabel}`}
            className="h-full w-full min-w-0 bg-transparent px-3 text-sm outline-none placeholder:text-muted-foreground" />
        </div>
        {tooBig && <p className="text-xs text-red-500">A percentage can't be more than 100.</p>}
        {isPercent && filled(keepFlat) && (
          <p className="text-xs text-muted-foreground">Plus {currencySymbol} {keepFlat} flat, set earlier.</p>
        )}
        {!amount && <p className="text-xs text-muted-foreground">Leave blank to use the organisation's default.</p>}
        <input type="hidden" {...register("processing_fee_fixed")} />
        <input type="hidden" {...register("processing_fee_rate")} />
      </div>

      <div className="space-y-2">
        <Label htmlFor="processing_fee_min" className="flex items-center gap-2 whitespace-nowrap">
          Minimum fee
        </Label>
        <AmountInput id="processing_fee_min" step="0.01" min="0" placeholder={`${currencySymbol} optional`}
          {...register("processing_fee_min", { min: { value: 0, message: "Must be 0 or greater" } })} />
        <p className="text-xs text-muted-foreground">e.g. 10%, at least {currencySymbol} 500.</p>
      </div>
    </div>
  );
}
