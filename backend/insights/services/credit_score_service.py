from typing import List, Dict, Tuple, Any, Optional
from datetime import datetime, timedelta
from collections import defaultdict
import math
import re

from django.conf import settings


# ── Transaction classification ────────────────────────────────────────────────
# M-Pesa wallets are pass-through accounts: money in ≈ money out by design, and
# Fuliza is ordinary working capital for most Kenyan borrowers. The engine
# scores *behaviour* (regular income, how often Fuliza is needed, repaying
# credit, keeping a buffer, paying bills, saving) and penalises genuine red
# flags (daily Fuliza dependence, gambling share, digital loans left unpaid).

_FULIZA_RE = re.compile(r"overdraft of credit party|fuliza|\bod loan\b|overdraw", re.I)
_REVERSAL_RE = re.compile(r"\breversal\b|\breversed\b", re.I)
_SAVINGS_RE = re.compile(
    r"m-?shwari(?! loan)|kcb m-?pesa(?! loan)|lock savings|\bsacco\b|\bchama\b|"
    r"\bmali\b|ziidi|money market",
    re.I,
)

# Lender names only count when the line looks like a business payment —
# otherwise a customer named "Saida" or "Tala" would be flagged as a lender.
_LENDER_CONTEXT_RE = re.compile(r"business payment|pay ?bill|via api|\bb2c\b|\bloan\b", re.I)
_LENDERS = {
    "Tala":          r"\btala\b",
    "Branch":        r"\bbranch (international|microfinance|kenya)\b",
    "Zenka":         r"\bzenka\b",
    "Okash":         r"\bokash\b",
    "Saida":         r"\bsaida\b",
    "M-Shwari Loan": r"m-?shwari loan",
    "KCB M-Pesa Loan": r"kcb m-?pesa loan",
    "Hustler Fund":  r"hustler fund",
    "Timiza":        r"\btimiza\b",
    "Zash":          r"\bzash\b",
    "Opesa":         r"\bopesa\b",
    "Haraka":        r"\bharaka\b",
    "Okolea":        r"\bokolea\b",
    "iPesa":         r"\bipesa\b",
    "MCo-op Cash":   r"mco-?op cash",
}
_LENDER_RES = {name: re.compile(p, re.I) for name, p in _LENDERS.items()}

# Bank-issued digital / mobile loans. Explicit enough to need no business-payment
# context ("Disbursement Credit -DIGITAL" on I&M, "LOAN REPAYMENT", Eazzy/Equitel).
BANK_LOAN = "Bank digital loan"
_BANK_LOAN_RE = re.compile(
    r"disbursement credit|loan disburs|digital loan|loan repay|loan instal|loan drawdown|"
    r"eazzy ?loan|equitel loan|mobile loan|mco-?op cash loan|loan (credit|debit)",
    re.I,
)

# On a BANK statement, money moving to or from the customer's mobile money
# wallet (M-Pesa withdrawals to bank arrive as "RTGS .../SAFARICOM PLC" or
# "MMP/Mpesa Ref ...") is the same person's money changing accounts, not income
# or spending. Their mobile money statement shows where it was earned.
_WALLET_TRANSFER_RE = re.compile(
    r"safaricom|m-?pesa|mmp/|airtel money|mtn|momo|mobile money|orange money|"
    r"tigo ?pesa|mixx|halopesa|telebirr|wave transfer|b2c",
    re.I,
)

_MOBILE_MONEY_PROVIDER_RE = re.compile(
    r"m-?pesa|safaricom|airtel|mtn|momo|orange money|tigo|mixx|halopesa|telebirr|"
    r"wave|vodacom|ecocash|mobile money|wallet",
    re.I,
)


def statement_source(provider_name: str) -> str:
    """'mobile_money' for M-Pesa / Airtel / MTN ... statements, else 'bank'."""
    return "mobile_money" if _MOBILE_MONEY_PROVIDER_RE.search(provider_name or "") else "bank"

_GAMBLING_RE = re.compile(
    r"sportpesa|betika|shabiki|mozzart|odibets|betway|\b22bet\b|\b1xbet\b|melbet|betpawa|"
    r"sportybet|bangbet|\bbetin\b|kwikbet|helabet|chezacash|dafabet|betlion|mcheza|aviator",
    re.I,
)
_BILLS_RE = re.compile(
    r"kplc|kenya power|\bwater\b|zuku|safaricom home|home fibre|dstv|gotv|startimes|"
    r"\bnhif\b|social health|\bsha\b|\bnssf\b|school|academy|college|university|\bfees?\b|\brent\b",
    re.I,
)

# Recommended limit is the SMALLEST of:
#   • affordability — real monthly income × the band's income multiplier
#   • proven credit — PROOF_MULTIPLIER × the largest loan/Fuliza balance the
#     borrower has already repaid, never below the band's starter amount
#   • band ceiling — so a lower score can't out-borrow a higher one on the
#     strength of one large Fuliza balance
# rounded down to the nearest 500, never below MIN_LIMIT. This mirrors how
# Fuliza/Tala size limits: on repayment evidence, not on money passing through.
# Starter amounts and ceilings are fractions of the first-loan cap
# (INSIGHTS_FIRST_LOAN_CAP), so a tenant scales them all with one setting.
# Nobody is outright rejected: the lowest band gets a small starter amount
# flagged for officer review.
_BANDS = [
    # (min score, decision label, income multiplier, starter, ceiling) — starter/ceiling × first-loan cap
    (75, "Recommended",            0.25, 0.50, 1.00),
    (60, "Recommended",            0.20, 0.40, 0.60),
    (45, "Recommended – Cautious", 0.12, 0.20, 0.30),
    (35, "Starter Loan",           0.06, 0.06, 0.10),
    (0,  "Manual Review",          0.03, 0.02, 0.04),
]


class CreditScoreService:
    """
    Deterministic credit scoring engine for M-Pesa / bank transaction lists.
    Input: List[Dict] where each transaction dict ideally contains:
      - 'receipt' (str)
      - 'datetime' (str like 'YYYY-MM-DD HH:MM:SS') optional
      - 'details' (str)
      - 'paid_in' (float)
      - 'paid_out' (float)
      - 'balance' (float)

    Output: Dict containing:
      - score / clamped_score (int, 20..100)
      - decision (str)
      - loan_amount (str) + recommended_loan_limit (float) + limit_basis (str)
      - breakdown (dict)  # per-component points
      - metrics (dict)    # the numbers each component was scored on
      - totals: total_in, total_out, final_balance, tx_count
    """

    MIN_SCORE = 20
    MAX_SCORE = 100
    BASE_SCORE = 25
    MIN_LIMIT = 1000.0
    PROOF_MULTIPLIER = 1.5

    # Fallbacks when the caller doesn't pass the tenant's own values
    # (GovernanceSettings.insights_first_loan_cap / insights_monthly_interest_rate).
    @staticmethod
    def first_loan_cap() -> float:
        return float(getattr(settings, "INSIGHTS_FIRST_LOAN_CAP", 50000))

    @staticmethod
    def monthly_interest_rate() -> float:
        """Interest on the one-month loan the limit is sized for (0.20 = 20%)."""
        return float(getattr(settings, "INSIGHTS_MONTHLY_INTEREST_RATE", 0.20))

    @staticmethod
    def _safe_float(x: Any) -> float:
        """Convert to float safely, handling commas and None."""
        try:
            if x is None or x == "":
                return 0.0
            if isinstance(x, (int, float)):
                return float(x)
            s = str(x).replace(",", "").strip()
            s = re.sub(r"[^\d\.\-]", "", s)
            return float(s) if s != "" else 0.0
        except Exception:
            return 0.0

    @staticmethod
    def _parse_datetime(dt_str: str):
        """Try multiple datetime formats; return None if parse fails."""
        if not dt_str:
            return None
        fmt_candidates = ['%Y-%m-%d %H:%M:%S', '%Y-%m-%d', '%d-%m-%Y %H:%M:%S', '%d-%m-%Y']
        for fmt in fmt_candidates:
            try:
                return datetime.strptime(dt_str, fmt)
            except Exception:
                continue
        return None

    @staticmethod
    def _lender_of(details: str) -> Optional[str]:
        if _BANK_LOAN_RE.search(details):
            return BANK_LOAN
        if not _LENDER_CONTEXT_RE.search(details):
            return None
        for name, rx in _LENDER_RES.items():
            if rx.search(details):
                return name
        return None

    @staticmethod
    def calculate_score(
        transactions: List[Dict],
        currency: str = "KES",
        first_loan_cap: Optional[float] = None,
        monthly_interest_rate: Optional[float] = None,
        source: str = "mobile_money",
    ) -> Dict:
        """
        Primary entrypoint. Returns a detailed scoring result.
        source: "mobile_money" (M-Pesa etc.) or "bank" (see statement_source) —
        on bank statements, transfers to/from mobile money aren't income or spending.
        """
        txs = transactions or []

        if not txs:
            return {
                'score':                  0,
                'clamped_score':          CreditScoreService.MIN_SCORE,
                'decision':               'Manual Review',
                'loan_amount':            f'{currency} 0',
                'recommended_loan_limit': 0.0,
                'limit_basis':            '',
                'breakdown':              {},
                'metrics':                {},
                'total_in':               0.0,
                'total_out':              0.0,
                'final_balance':          0.0,
                'tx_count':               0,
            }

        # Work on copies: callers save the original dicts to a JSONField, which
        # can't hold the parsed datetime.
        txs = [
            {
                'paid_in':  CreditScoreService._safe_float(t.get('paid_in', 0)),
                'paid_out': CreditScoreService._safe_float(t.get('paid_out', 0)),
                'balance':  CreditScoreService._safe_float(t.get('balance', 0)),
                'details':  (t.get('details') or '').strip(),
                '_dt':      CreditScoreService._parse_datetime(t.get('datetime') or t.get('date') or ""),
            }
            for t in txs
        ]

        # Parsers return newest-first; scoring needs chronological order so the
        # last row is the closing balance. sorted() is stable for undated rows.
        txs = sorted(txs, key=lambda t: t['_dt'] or datetime.min)

        total_in = sum(t['paid_in'] for t in txs)
        total_out = sum(t['paid_out'] for t in txs)
        final_balance = txs[-1]['balance']
        tx_count = len(txs)

        m = CreditScoreService._compute_metrics(txs, source)

        breakdown = {
            'income_component':     CreditScoreService._score_income_level(m['monthly_income']),
            'regularity_component': CreditScoreService._score_regularity(m['income_week_share']),
            'activity_component':   CreditScoreService._score_activity(m['tx_per_month']),
            'cashflow_component':   CreditScoreService._score_cashflow(m['spend_ratio']),
            'balance_component':    CreditScoreService._score_balance(m['avg_daily_balance'], m['monthly_income'], m['empty_day_share']),
            'fuliza_component':     CreditScoreService._score_fuliza(m['fuliza_drawn'], m['fuliza_repaid'], m['fuliza_days_per_month']),
            'lenders_component':    CreditScoreService._score_lenders(m['lenders_repaid'], m['lenders_unpaid'], m['lenders_all']),
            'gambling_component':   CreditScoreService._score_gambling(m['gambling_share']),
            'bills_component':      CreditScoreService._score_bills(m['bill_month_share'], m['bill_months']),
            'savings_component':    CreditScoreService._score_savings(m['savings_out'], m['real_in']),
            'history_component':    CreditScoreService._score_history(m['months']),
        }

        raw_score = CreditScoreService.BASE_SCORE + sum(breakdown.values())
        if not isinstance(raw_score, (int, float)) or math.isnan(raw_score):
            raw_score = CreditScoreService.BASE_SCORE

        clamped = int(round(max(CreditScoreService.MIN_SCORE, min(CreditScoreService.MAX_SCORE, raw_score))))

        decision, recommended_limit, limit_basis = CreditScoreService._make_decision_and_limit(
            clamped, m['monthly_income'], m['largest_repaid_credit'], currency,
            first_loan_cap, monthly_interest_rate,
        )

        return {
            'score':                   raw_score,
            'clamped_score':           clamped,
            'decision':                decision,
            'loan_amount':             f'{currency} {recommended_limit:,.0f}',
            'recommended_loan_limit':  recommended_limit,
            'limit_basis':             limit_basis,
            'breakdown':               breakdown,
            'metrics':                 m,
            'total_in':                total_in,
            'total_out':               total_out,
            'final_balance':           final_balance,
            'tx_count':                tx_count,
        }

    # ---------------- metrics ----------------

    @staticmethod
    def _compute_metrics(txs: List[Dict], source: str = "mobile_money") -> Dict:
        real_in = real_out = 0.0
        transfers_in = transfers_out = 0.0
        fuliza_drawn = fuliza_repaid = 0.0
        largest_fuliza_repayment = 0.0
        fuliza_days = set()
        savings_out = gambling_out = 0.0
        lender_in = defaultdict(float)
        lender_out = defaultdict(float)
        lender_largest_in = defaultdict(float)
        lender_largest_out = defaultdict(float)
        lender_last_in = {}
        income_weeks = set()
        bill_months = set()

        dated = [t['_dt'] for t in txs if t['_dt']]
        start = min(dated) if dated else None
        end = max(dated) if dated else None
        span_days = max(1, (end - start).days + 1) if dated else 30
        months = span_days / 30.4

        for t in txs:
            d = t['details']
            dt = t['_dt']
            paid_in, paid_out = t['paid_in'], t['paid_out']

            if _REVERSAL_RE.search(d):
                continue
            if _FULIZA_RE.search(d):
                fuliza_drawn += paid_in
                fuliza_repaid += paid_out
                # Fuliza is cleared automatically from the next inflow, so the
                # largest single repayment ≈ the largest balance they repaid.
                largest_fuliza_repayment = max(largest_fuliza_repayment, paid_out)
                if dt:
                    fuliza_days.add(dt.date())
                continue
            lender = CreditScoreService._lender_of(d)
            if lender:
                if paid_in:
                    lender_in[lender] += paid_in
                    if dt:
                        lender_last_in[lender] = dt
                lender_out[lender] += paid_out
                lender_largest_in[lender] = max(lender_largest_in[lender], paid_in)
                lender_largest_out[lender] = max(lender_largest_out[lender], paid_out)
                continue
            if _SAVINGS_RE.search(d):
                savings_out += paid_out
                continue
            if source == "bank" and _WALLET_TRANSFER_RE.search(d) and not (paid_out and _BILLS_RE.search(d)):
                transfers_in += paid_in
                transfers_out += paid_out
                continue

            if paid_in > 0:
                real_in += paid_in
                if dt:
                    income_weeks.add(dt.isocalendar()[:2])
            if paid_out > 0:
                real_out += paid_out
                if _GAMBLING_RE.search(d):
                    gambling_out += paid_out
                elif _BILLS_RE.search(d) and dt:
                    bill_months.add((dt.year, dt.month))

        # A digital loan taken in the last 30 days may simply not be due yet.
        lenders_repaid, lenders_unpaid = [], []
        for name in set(lender_in) | set(lender_out):
            borrowed, repaid = lender_in[name], lender_out[name]
            recent = end and name in lender_last_in and lender_last_in[name] > end - timedelta(days=30)
            if borrowed == 0 or repaid >= borrowed * 0.8:
                lenders_repaid.append(name)
            elif not recent and repaid < borrowed * 0.5:
                lenders_unpaid.append(name)

        # Proven credit: the biggest amount already borrowed and repaid. Use the
        # disbursement (repayments include interest); fall back to the largest
        # repayment when the loan was taken before the statement period.
        fuliza_cover = (fuliza_repaid / fuliza_drawn) if fuliza_drawn else (1.0 if fuliza_repaid else 0.0)
        largest_repaid_credit = max(
            [lender_largest_in[n] or lender_largest_out[n] for n in lenders_repaid]
            # Fuliza is deducted automatically, so for someone on it most days
            # its balance is weaker evidence than a loan they chose to repay.
            + [largest_fuliza_repayment * (0.5 if len(fuliza_days) / max(months, 1) > 10 else 1.0)
               if fuliza_cover >= 0.7 else 0.0]
        )

        total_weeks = max(1, math.ceil(span_days / 7))
        total_months = len({(d.year, d.month) for d in dated}) or 1
        avg_balance, empty_day_share = CreditScoreService._daily_balance_stats(txs)

        return {
            'source':                source,
            'transfers_in':          transfers_in,
            'transfers_out':         transfers_out,
            'months':                round(months, 1),
            'span_days':             span_days,
            'real_in':               real_in,
            'real_out':              real_out,
            'monthly_income':        real_in / max(months, 1),
            'spend_ratio':           (real_out / real_in) if real_in > 0 else None,
            'income_week_share':     min(1.0, len(income_weeks) / total_weeks),
            'tx_per_month':          len(txs) / max(months, 1),
            'avg_daily_balance':     avg_balance,
            'empty_day_share':       empty_day_share,
            'fuliza_drawn':          fuliza_drawn,
            'fuliza_repaid':         fuliza_repaid,
            'fuliza_days_per_month': len(fuliza_days) / max(months, 1),
            'lenders_all':           sorted(set(lender_in) | set(lender_out)),
            'lenders_repaid':        sorted(lenders_repaid),
            'lenders_unpaid':        sorted(lenders_unpaid),
            'largest_repaid_credit': largest_repaid_credit,
            'gambling_out':          gambling_out,
            'gambling_share':        (gambling_out / real_out) if real_out > 0 else 0.0,
            'bill_months':           len(bill_months),
            'bill_month_share':      len(bill_months) / total_months,
            'savings_out':           savings_out,
        }

    @staticmethod
    def _daily_balance_stats(txs: List[Dict]) -> Tuple[float, float]:
        """
        End-of-day balance carried forward over every day in the period.
        Returns (average balance, share of days ending below KES 100).
        """
        eod = {}
        for t in txs:
            if t['_dt']:
                eod[t['_dt'].date()] = t['balance']
        if not eod:
            return txs[-1]['balance'], 0.0
        day, last = min(eod), max(eod)
        total, n, empty, bal = 0.0, 0, 0, 0.0
        while day <= last:
            bal = eod.get(day, bal)
            total += bal
            empty += bal < 100
            n += 1
            day += timedelta(days=1)
        return total / n, empty / n

    # ---------------- component scoring helpers ----------------

    @staticmethod
    def _score_income_level(monthly_income: float) -> int:
        """0..+10 — capacity: real income per month (loans/Fuliza/own transfers excluded)."""
        for floor, pts in ((200000, 10), (100000, 8), (50000, 6), (20000, 4), (8000, 2)):
            if monthly_income >= floor:
                return pts
        return 0

    @staticmethod
    def _score_regularity(week_share: float) -> int:
        """0..+15 — share of weeks with any income. Rewards traders, not just salaried."""
        if week_share >= 0.85:
            return 15
        if week_share >= 0.65:
            return 10
        if week_share >= 0.45:
            return 5
        return 0

    @staticmethod
    def _score_activity(tx_per_month: float) -> int:
        """0..+5 — an actively used wallet."""
        if tx_per_month >= 60:
            return 5
        if tx_per_month >= 20:
            return 3
        if tx_per_month >= 8:
            return 1
        return 0

    @staticmethod
    def _score_cashflow(spend_ratio: Optional[float]) -> int:
        """
        -6..+8 — spending vs real income. Spending ≈ income is normal for a
        pass-through wallet, so it is neutral; only money left over earns points.
        """
        if spend_ratio is None:
            return -5
        if spend_ratio <= 0.8:
            return 8
        if spend_ratio <= 0.9:
            return 4
        if spend_ratio <= 1.1:
            return 0
        if spend_ratio <= 1.25:
            return -3
        return -6

    @staticmethod
    def _score_balance(avg_balance: float, monthly_income: float, empty_day_share: float) -> int:
        """
        -3..+10 — average daily balance relative to monthly income (a 50k
        balance is a buffer for a 100k earner, not for a 2M one), minus a little
        when most days end with an empty wallet.
        """
        rel = avg_balance / monthly_income if monthly_income > 0 else 0
        if rel >= 0.10:
            pts = 10
        elif rel >= 0.05:
            pts = 6
        elif rel >= 0.02:
            pts = 3
        else:
            pts = 0
        if empty_day_share > 0.5:
            pts -= 3
        return pts

    @staticmethod
    def _score_fuliza(drawn: float, repaid: float, days_per_month: float) -> int:
        """
        -5..+6 — Fuliza repaid is normal working capital, but how often it is
        needed matters: a few days a month is fine, almost every day is
        dependence even when it is always cleared.
        """
        if drawn <= 0 and repaid <= 0:
            return 6
        if drawn > 0 and repaid / drawn < 0.5:
            return -5
        if days_per_month <= 4:
            return 4
        if days_per_month <= 10:
            return 0
        if days_per_month <= 20:
            return -3
        return -5

    @staticmethod
    def _score_lenders(repaid: List[str], unpaid: List[str], all_lenders: List[str]) -> int:
        """-10..+5 — repaid digital loans are a plus; loans left unpaid are the real flag."""
        pts = 5 if repaid and not unpaid else 0
        pts -= min(len(unpaid) * 4, 10)
        if len(all_lenders) >= 5:
            pts -= 3
        return max(pts, -10)

    @staticmethod
    def _score_gambling(share: float) -> int:
        """-15..0 — by share of spending, so an occasional small bet costs little."""
        if share <= 0:
            return 0
        if share < 0.02:
            return -2
        if share < 0.05:
            return -5
        if share < 0.10:
            return -10
        return -15

    @staticmethod
    def _score_bills(month_share: float, months_with_bills: int) -> int:
        """0..+7 — rent, power, water, school fees, NHIF/SHA: signs of a stable household."""
        if month_share >= 0.7:
            return 7
        if month_share >= 0.4:
            return 4
        if months_with_bills:
            return 2
        return 0

    @staticmethod
    def _score_savings(savings_out: float, real_in: float) -> int:
        """0..+5 — money moved to M-Shwari, KCB M-Pesa, Sacco or chama."""
        if savings_out <= 0 or real_in <= 0:
            return 0
        share = savings_out / real_in
        if share >= 0.05:
            return 5
        if share >= 0.01:
            return 3
        return 1

    @staticmethod
    def _score_history(months: float) -> int:
        """-3..+3 — longer statements give more confidence."""
        if months >= 5:
            return 3
        if months >= 3:
            return 1
        if months < 1:
            return -3
        return 0

    # --------------- Decision mapping ---------------

    @staticmethod
    def _make_decision_and_limit(
        score: int, monthly_income: float, largest_repaid: float, currency: str = "KES",
        first_loan_cap: Optional[float] = None, monthly_interest_rate: Optional[float] = None,
    ) -> Tuple[str, float, str]:
        label, multiplier, starter_share, ceiling_share = next(
            (lbl, mult, st, ce) for floor, lbl, mult, st, ce in _BANDS if score >= floor
        )
        if first_loan_cap is None:
            first_loan_cap = CreditScoreService.first_loan_cap()
        starter = first_loan_cap * starter_share
        proven = largest_repaid * CreditScoreService.PROOF_MULTIPLIER
        # The limit is for a loan repaid within one month, so principal +
        # interest — not just principal — must fit the share of income.
        rate = (CreditScoreService.monthly_interest_rate()
                if monthly_interest_rate is None else monthly_interest_rate)
        caps = {
            "affordability": monthly_income * multiplier / (1 + rate),
            "proven":        max(proven, starter),
            "ceiling":       first_loan_cap * ceiling_share,
        }
        binding = min(caps, key=caps.get)
        limit = math.floor(caps[binding] / 500) * 500
        limit = float(max(CreditScoreService.MIN_LIMIT, limit))

        basis = {
            "affordability": (f"{multiplier:.0%} of average monthly income ({currency} {monthly_income:,.0f}) covering repayment with interest"
                              if monthly_income > 0 else
                              "starter amount — no income of the borrower's own shows on this statement"),
            # Fuliza is Kenyan (Safaricom M-Pesa); elsewhere it's an overdraft.
            "proven":        (f"1.5× the largest loan/{'Fuliza' if currency == 'KES' else 'overdraft'} balance "
                              f"already repaid ({currency} {largest_repaid:,.0f})"
                              if proven > starter else
                              "starter amount for this score — no larger repaid loan on the statement yet"),
            "ceiling":       ("maximum first loan; raise it as the borrower repays" if ceiling_share >= 1 else
                              f"maximum for a score of {score} — rises as the score improves"),
        }[binding]
        basis += f" · repay {currency} {limit * (1 + rate):,.0f} within 1 month at {rate:.0%} interest"
        return label, limit, basis


def statement_turnover(score_data: Dict) -> Dict:
    """
    Turnover for the Financial Insight page and PDF: all money paid into the
    account (gross credits, loans and Fuliza included) over the statement,
    and per month. A statement shorter than a month gets no monthly figure —
    scaling a few days up to a month would overstate it.
    """
    m = score_data.get('metrics') or {}
    total_in = float(score_data.get('total_in') or 0)
    total_out = float(score_data.get('total_out') or 0)
    days = int(m.get('span_days') or 0)
    months = days / 30.4 if days else 0
    return {
        'total':               round(total_in, 2),
        'monthly':             round(total_in / months, 2) if months >= 1 else None,
        'money_out':           round(total_out, 2),
        'real_income':         round(float(m.get('real_in') or 0), 2),
        'real_income_monthly': round(float(m.get('real_in') or 0) / months, 2) if months >= 1 else None,
        'avg_daily_balance':   round(float(m.get('avg_daily_balance') or 0), 2),
        'closing_balance':     round(float(score_data.get('final_balance') or 0), 2),
        'source':              m.get('source') or 'mobile_money',
        'transfers_in':        round(float(m.get('transfers_in') or 0), 2),
        'days':                days,
        'months':              round(months, 1),
    }
