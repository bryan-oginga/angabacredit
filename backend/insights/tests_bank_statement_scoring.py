"""Scoring bank statements (credit_score_service, source="bank")."""
from django.test import SimpleTestCase

from insights.services.credit_score_service import BANK_LOAN, CreditScoreService as C, statement_source


def _tx(day, details, paid_in=0, paid_out=0):
    return {"datetime": f"2026-05-{day:02d} 00:00:00", "details": details, "paid_in": paid_in, "paid_out": paid_out, "balance": 0}


ROWS = [
    _tx(1, "RTGS BO -1/SAFARICOM PLC", paid_in=50000),          # M-Pesa -> bank: own money
    _tx(2, "MMP/Mpesa Ref UIM5S7BEI4", paid_in=8000),
    _tx(3, "SALARY ACME LTD", paid_in=30000),                    # real income
    _tx(4, "Disbursement Credit -DIGITAL", paid_in=10000),       # bank digital loan
    _tx(5, "254703377788/MPESA Payment to 254703377788", paid_out=20000),
    _tx(6, "SAFARICOM HOME FIBRE", paid_out=3000),               # a bill, not a transfer
    _tx(20, "LOAN REPAYMENT", paid_out=10500),
]


class BankStatementScoringTests(SimpleTestCase):
    def test_source_from_provider_name(self):
        self.assertEqual(statement_source("I&M Bank"), "bank")
        self.assertEqual(statement_source("KCB Bank"), "bank")
        self.assertEqual(statement_source("M-Pesa"), "mobile_money")
        self.assertEqual(statement_source("MTN MoMo"), "mobile_money")

    def test_mobile_money_top_ups_are_not_income_on_a_bank_statement(self):
        m = C.calculate_score(ROWS, source="bank")["metrics"]
        self.assertEqual(m["real_in"], 30000)                    # salary only
        self.assertEqual(m["transfers_in"], 58000)
        self.assertEqual(m["transfers_out"], 20000)
        self.assertEqual(m["real_out"], 3000)                    # Safaricom Home stays a bill
        self.assertEqual(m["bill_months"], 1)

    def test_bank_digital_loans_are_loans(self):
        m = C.calculate_score(ROWS, source="bank")["metrics"]
        self.assertEqual(m["lenders_all"], [BANK_LOAN])
        self.assertEqual(m["lenders_repaid"], [BANK_LOAN])

    def test_mobile_money_statements_unchanged(self):
        m = C.calculate_score(ROWS)["metrics"]                   # default source
        self.assertEqual(m["transfers_in"], 0)
        self.assertEqual(m["real_in"], 88000)                    # everything but the loan
