import { ArrowDownLeft, ArrowUpRight, Wallet, AlertTriangle, RotateCcw, Circle, CircleHelp } from "lucide-react";
import { cn } from "@/lib/utils";

// Transaction type / purpose as a bare icon + label in the same colour (no
// background box around the icon): money out = maroon, money in = brand green,
// wallet = brand accent, unallocated = amber.
const STYLES = {
  out:         { icon: ArrowUpRight,  text: "text-[#7A1F2B] dark:text-rose-400" },
  in:          { icon: ArrowDownLeft, text: "text-brand-primary dark:text-brand-secondary" },
  wallet:      { icon: Wallet,        text: "text-brand-accent dark:text-brand-secondary" },
  charge:      { icon: AlertTriangle, text: "text-amber-700 dark:text-amber-400" },
  unallocated: { icon: CircleHelp,    text: "text-amber-700 dark:text-amber-400" },
  reverse:     { icon: RotateCcw,     text: "text-red-700 dark:text-red-400" },
  other:       { icon: Circle,        text: "text-muted-foreground" },
};

function kindOf(type) {
  const t = (type || "").toLowerCase();
  if (/revers|refund|write.?off/.test(t)) return "reverse";
  if (/unalloc|suspense/.test(t)) return "unallocated";
  if (/disburs|withdraw|payout/.test(t)) return "out";
  if (/penalt|fee|charge/.test(t)) return "charge";
  if (/wallet|balance|savings|deposit/.test(t)) return "wallet";
  if (/repay|payment|collection/.test(t)) return "in";
  return "other";
}

// "DISBURSEMENT" / "LOAN_REPAYMENT" → "Disbursement" / "Loan repayment". Mixed-case labels are kept.
function labelOf(type) {
  if (!type) return "—";
  if (type !== type.toUpperCase()) return type;
  const s = type.replace(/_/g, " ").toLowerCase();
  return s.charAt(0).toUpperCase() + s.slice(1);
}

export default function TransactionTypePill({ type, className }) {
  const { icon: Icon, text } = STYLES[kindOf(type)];
  return (
    <span className={cn("inline-flex items-center gap-1.5 whitespace-nowrap text-sm font-medium", text, className)}>
      <Icon className="h-4 w-4 flex-shrink-0" strokeWidth={2.25} />
      {labelOf(type)}
    </span>
  );
}
