"""
CreditScoreService calibration tests. The original engine scored nearly every
real M-Pesa statement 10–15 (rejected); the first fix overshot to 85–99 for
everyone and sized limits on turnover, so a daily-Fuliza trader got 4× the
limit of a saver with a repaid bank loan. These pin the middle ground: repaid
Fuliza is fine, daily dependence is not, and limits follow proven repayment.
"""
import json
from datetime import datetime, timedelta

from django.test import SimpleTestCase

from insights.services.credit_score_service import CreditScoreService


def _statement(days=180, daily_income=1500, spend_share=1.0, fuliza_every=3,
               fuliza_repaid=True, betting_share=0.0, unpaid_lender=False,
               bills=True, repaid_loan=0, savings_share=0.0, newest_first=True):
    """Build a synthetic M-Pesa statement with a running balance."""
    start = datetime(2026, 4, 27, 8, 0, 0)
    rows, bal = [], 500.0

    def add(dt, details, paid_in=0.0, paid_out=0.0):
        nonlocal bal
        bal += paid_in - paid_out
        rows.append({
            "receipt": f"R{len(rows):08d}",
            "datetime": dt.strftime("%Y-%m-%d %H:%M:%S"),
            "details": details,
            "paid_in": paid_in,
            "paid_out": paid_out,
            "balance": round(bal, 2),
        })

    if unpaid_lender:
        add(start, "Business Payment from 994470 - TALA via API", paid_in=8000)
    if repaid_loan:
        add(start, "Business Payment from 994470 - TALA via API", paid_in=repaid_loan)
        add(start + timedelta(days=20), "Pay Bill Online to 851900 - TALA Acc. 0722000000", paid_out=repaid_loan * 1.1)

    for d in range(days):
        day = start + timedelta(days=d)
        add(day + timedelta(hours=1), "Funds received from 0722000000 SAIDA ELIZABETH", paid_in=daily_income)
        spend = daily_income * spend_share
        if savings_share:
            add(day + timedelta(hours=2), "Transfer to M-Shwari Account", paid_out=daily_income * savings_share)
            spend -= daily_income * savings_share
        bet = spend * betting_share
        add(day + timedelta(hours=3), "Merchant Payment to 123456 - MAMA MBOGA", paid_out=spend - bet)
        if bet:
            add(day + timedelta(hours=4), "Pay Bill Online to 290290 - SPORTPESA Acc. 0722000000", paid_out=bet)
        if fuliza_every and d % fuliza_every == 0:
            add(day + timedelta(hours=5), "OverDraft of Credit Party", paid_in=400)
            add(day + timedelta(hours=5, minutes=1), "Customer Payment to Small Business to 0711 JOHN", paid_out=400)
            if fuliza_repaid:
                add(day + timedelta(hours=9), "OD Loan Repayment to 232323 - M-PESA Overdraw", paid_out=410)
                add(day + timedelta(hours=8), "Funds received from 0733000000 PETER", paid_in=410)
        if bills and d % 30 == 2:
            add(day + timedelta(hours=6), "Pay Bill Online to 888880 - KPLC PREPAID Acc. 1234", paid_out=0)
            add(day + timedelta(hours=6), "Pay Bill Online to 888880 - KPLC PREPAID Acc. 1234", paid_out=500)
            add(day + timedelta(hours=7), "Funds received from 0733000000 PETER", paid_in=500)

    if newest_first:
        rows.sort(key=lambda r: r["datetime"], reverse=True)
    return rows


class CreditScoreCalibrationTests(SimpleTestCase):

    def test_everyday_fuliza_user_is_lendable(self):
        r = CreditScoreService.calculate_score(_statement())
        self.assertGreaterEqual(r["clamped_score"], 50, r["breakdown"])
        self.assertLessEqual(r["clamped_score"], 75, r["breakdown"])
        self.assertTrue(r["decision"].startswith("Recommended"))
        self.assertGreater(r["recommended_loan_limit"], 0)

    def test_scores_spread_instead_of_bunching_at_the_top(self):
        saver = CreditScoreService.calculate_score(_statement(
            daily_income=5000, spend_share=0.85, fuliza_every=10, repaid_loan=20000, savings_share=0.05,
        ))
        daily_fuliza = CreditScoreService.calculate_score(_statement(daily_income=20000, fuliza_every=1))
        self.assertGreaterEqual(saver["clamped_score"], 75, saver["breakdown"])
        self.assertLess(daily_fuliza["clamped_score"], saver["clamped_score"] - 10, daily_fuliza["breakdown"])
        self.assertLess(daily_fuliza["breakdown"]["fuliza_component"], 0)

    def test_limit_follows_proven_repayment_not_turnover(self):
        # 600k/month through the wallet, Fuliza every day, no other credit…
        big_turnover = CreditScoreService.calculate_score(_statement(daily_income=20000, fuliza_every=1))
        # …vs 150k/month, saves, repaid a 20k digital loan.
        saver = CreditScoreService.calculate_score(_statement(
            daily_income=5000, spend_share=0.85, fuliza_every=10, repaid_loan=20000, savings_share=0.05,
        ))
        self.assertLess(big_turnover["recommended_loan_limit"], saver["recommended_loan_limit"])
        self.assertEqual(saver["recommended_loan_limit"], 30000)  # 1.5 × 20k repaid
        self.assertIn("already repaid", saver["limit_basis"])

    def test_first_loan_cap(self):
        r = CreditScoreService.calculate_score(_statement(
            daily_income=60000, spend_share=0.7, fuliza_every=0, repaid_loan=200000,
        ))
        self.assertEqual(r["recommended_loan_limit"], CreditScoreService.first_loan_cap())

    def test_lower_score_cannot_out_borrow_higher_score(self):
        # Real figures from two reports: 57 with a 20k Fuliza balance repaid and
        # 600k/month through the wallet, vs 73 with 7k repaid on 146k/month.
        # Before band ceilings the 57 got 30,500 and the 73 got 10,500.
        _, low_limit, low_basis = CreditScoreService._make_decision_and_limit(57, 594503, 20370)
        _, high_limit, _ = CreditScoreService._make_decision_and_limit(73, 146187, 7055)
        self.assertLess(low_limit, high_limit)
        self.assertEqual(low_limit, 15000)
        self.assertIn("maximum for a score of 57", low_basis)

    def test_tenant_cap_and_interest_rate_are_used(self):
        # Score 98, huge income: the tenant's own first-loan cap binds.
        _, limit, _ = CreditScoreService._make_decision_and_limit(98, 1922893, 40000, first_loan_cap=200000)
        self.assertEqual(limit, 100000)  # 75+ starter = 50% of the tenant's 200k cap (default cap: 50k)
        # Income-bound borrower: higher interest leaves room for a smaller principal.
        _, at_10, basis = CreditScoreService._make_decision_and_limit(63, 49652, 0, monthly_interest_rate=0.10)
        _, at_30, _ = CreditScoreService._make_decision_and_limit(63, 49652, 0, monthly_interest_rate=0.30)
        self.assertGreater(at_10, at_30)
        self.assertIn("at 10% interest", basis)

    def test_unpaid_fuliza_gambling_and_unpaid_lender_score_lower(self):
        good = CreditScoreService.calculate_score(_statement())
        risky = CreditScoreService.calculate_score(_statement(
            daily_income=300, fuliza_repaid=False, betting_share=0.15,
            unpaid_lender=True, bills=False,
        ))
        self.assertLess(risky["clamped_score"], 40, risky["breakdown"])
        self.assertLess(risky["clamped_score"], good["clamped_score"] - 15)
        self.assertEqual(risky["metrics"]["lenders_unpaid"], ["Tala"])
        # Nobody is flatly rejected — the lender still gets a starter figure.
        self.assertGreaterEqual(risky["recommended_loan_limit"], CreditScoreService.MIN_LIMIT)

    def test_customer_names_are_not_lenders_or_betting(self):
        r = CreditScoreService.calculate_score(_statement(fuliza_every=0))
        self.assertEqual(r["metrics"]["lenders_all"], [])
        self.assertEqual(r["breakdown"]["gambling_component"], 0)

    def test_closing_balance_is_newest_row_regardless_of_order(self):
        newest = _statement(newest_first=True)
        oldest = _statement(newest_first=False)
        expected = max(newest, key=lambda t: t["datetime"])["balance"]
        self.assertEqual(CreditScoreService.calculate_score(newest)["final_balance"], expected)
        self.assertEqual(CreditScoreService.calculate_score(oldest)["final_balance"], expected)

    def test_input_rows_stay_json_serializable(self):
        rows = _statement(days=10)
        CreditScoreService.calculate_score(rows)
        json.dumps(rows)

    def test_empty_statement(self):
        r = CreditScoreService.calculate_score([])
        self.assertEqual(r["decision"], "Manual Review")
        self.assertEqual(r["recommended_loan_limit"], 0.0)
