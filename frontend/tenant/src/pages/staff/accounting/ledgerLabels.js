// Readable names for client-ledger transaction types (finance.GeneralLedger.TransactionType).
// SAVINGS / WITHDRAWAL are the stored values of member-balance (wallet) moves — kept from the
// removed savings feature so old rows still match; never show those words.
const LABELS = {
  DISBURSEMENT: "Disbursement",
  REPAYMENT: "Repayment",
  MANUAL_REPAYMENT: "Repayment",
  FEE: "Fee",
  REFUND: "Refund",
  ADJUSTMENT: "Adjustment",
  REVERSAL: "Reversal",
  SAVINGS: "Member balance credit",
  WITHDRAWAL: "Member balance debit",
};

export const ledgerTypeLabel = (type = "") => {
  if (LABELS[type]) return LABELS[type];
  const words = type.toLowerCase().split("_");
  return words.map((w, i) => (i === 0 ? w.charAt(0).toUpperCase() + w.slice(1) : w)).join(" ");
};
