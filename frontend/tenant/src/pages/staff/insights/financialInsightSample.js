// Sample result for previewing the Financial Insight page in development
// (/insights/financial-insight?preview=1). Loaded only when
// import.meta.env.DEV, so it never ships in a production build.
// ?preview=month shows a 3-month statement (monthly figures filled in).

const base = {
  analysis_id: null,
  status: "complete",
  bank_name: "M-Pesa",
  currency: "KES",
  creditScore: 73,
  credit_score: 73,
  decision: "Approved",
  loan_amount: "KES 1,500",
  recommended_loan_limit: 1500,
  limit_basis: "2x the largest Fuliza balance already repaid (KES 750)",
  summary:
    "This borrower shows a steady income of KES 10,505 arriving in 100% of weeks, spends a healthy 57% of income, " +
    "and has fully repaid every Fuliza draw across roughly 2 days a month — a clean, consistent repayment record with " +
    "no betting activity. The main thing to watch is that 17% of days end with a near-empty wallet and there are no " +
    "recorded savings, which is common among active M-Pesa users. Weekly instalments timed to income days and a small " +
    "savings top-up would reduce strain. The suggested limit of KES 1,500 is set at 2x the Fuliza balance already repaid.",
  riskFactors: [
    { type: "positive", text: "Average real income of KES 10,505 (loans, Fuliza and own-account transfers excluded)" },
    { type: "positive", text: "Money comes in regularly — income received in 100% of weeks" },
    { type: "positive", text: "Spending is in line with income — normal for an active M-Pesa wallet" },
    { type: "positive", text: "Uses Fuliza on about 2 days a month and repays it — a proven repayment record" },
    { type: "positive", text: "No betting activity detected" },
    { type: "warning", text: "17% of days end with a near-empty wallet" },
    { type: "warning", text: "No savings recorded during the period" },
  ],
};

export const SAMPLE_SHORT = {
  ...base,
  period: "2025-11-20 to 2025-11-25",
  totals: { totalIncome: 11197, totalExpenses: 7671, netFlow: 3526, transactionCount: 60 },
  turnover: {
    total: 11197, monthly: null, money_out: 7671, real_income: 10505, real_income_monthly: null,
    avg_daily_balance: 2738, closing_balance: 3526, days: 6, months: 0.2,
  },
};

export const SAMPLE_MONTHS = {
  ...base,
  creditScore: 81,
  credit_score: 81,
  loan_amount: "KES 12,000",
  recommended_loan_limit: 12000,
  limit_basis: "60% of average monthly income (KES 21,400) covering repayment with interest",
  period: "2025-08-25 to 2025-11-25",
  totals: { totalIncome: 186450, totalExpenses: 171230, netFlow: 15220, transactionCount: 412 },
  turnover: {
    total: 186450, monthly: 61970, money_out: 171230, real_income: 64200, real_income_monthly: 21400,
    avg_daily_balance: 4120, closing_balance: 15220, days: 92, months: 3.0,
  },
};
