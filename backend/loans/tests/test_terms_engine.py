# loans/tests/test_terms_engine.py
"""
The terms engine (loans/services/terms_engine.py), no database needed.

The legacy block is the guarantee that existing products are unaffected:
8,000 random flat and reducing-balance schedules built by the ORIGINAL code
(copied here verbatim) must come out identical — every date and every
installment amount, to the cent — from the engine with rate_period="loan".
"""
import random
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal as D

from django.test import SimpleTestCase

from loans.services import interest_calculator as ic
from loans.services import terms_engine as te

_C = D("0.01")


class TermsEngineTests(SimpleTestCase):

    def test_legacy_equivalence_and_new_methods(self):
        failed = []

        def check(name, cond):
            if not cond:
                failed.append(name)

        # ── Legacy reference implementations (copied from approval_service / loan_application) ──
        def legacy_flat(principal, rate, n, fees, freq, start):
            loan_yield = ic.simple_yield(principal, rate)
            total = (D(principal) + loan_yield + fees).quantize(_C, rounding=ROUND_HALF_UP)
            base = (total / D(n)).quantize(_C, rounding=ROUND_HALF_UP)
            out, acc = [], D("0.00")
            for i in range(1, n + 1):
                amt = total - acc if i == n else base
                if i != n:
                    acc += base
                out.append((start + timedelta(days=i * freq), amt))
            return loan_yield, total, out


        def legacy_reducing(principal, rate, n, fees, freq, start):
            loan_yield = ic.reducing_balance_yield(principal, rate, n)
            total = (D(principal) + loan_yield + fees).quantize(_C, rounding=ROUND_HALF_UP)
            rows = ic.reducing_balance_installments(principal, rate, n)
            out, acc = [], D("0.00")
            for i, (p, it) in enumerate(rows, start=1):
                if i == n:
                    amt = total - acc
                else:
                    amt = (p + it).quantize(_C, rounding=ROUND_HALF_UP)
                    acc += amt
                out.append((start + timedelta(days=i * freq), amt))
            return loan_yield, total, out


        random.seed(7)
        start = date(2026, 3, 15)
        cases = 0
        for _ in range(4000):
            principal = D(random.choice([1000, 2500, 5000, 7777, 10000, 12345.67, 50000, 99999.99, 150000]))
            rate = D(str(random.choice([0, 5, 7.5, 10, 12.25, 15, 20, 33.33, 48])))
            n = random.choice([1, 2, 3, 4, 6, 7, 8, 12, 24])
            freq = random.choice([1, 7, 14, 30])
            fees = D(str(random.choice([0, 0, 150, 333.33, 1000])))
            dates = te.due_dates(start, n, cycle_days=freq)
            for method, legacy in (("flat", legacy_flat), ("reducing_equal_principal", legacy_reducing)):
                y, total, expected = legacy(principal, rate, n, fees, freq, start)
                got_yield = te.total_interest(principal=principal, rate=rate, rate_period="loan", method=method, dates=dates)
                rows = te.build_schedule(principal=principal, rate=rate, rate_period="loan", method=method, dates=dates, total=total)
                cases += 1
                ok = (got_yield == y and [(r.due_date, r.amount) for r in rows] == expected
                      and sum(r.principal for r in rows) == te.q(principal))
                if not ok:
                    check(f"legacy {method} P={principal} r={rate} n={n} f={fees}", False)
                    break
        assert cases >= 8000

        # ── New behaviour ──
        P = D("100000")
        monthly = te.due_dates(date(2026, 1, 31), 12, cycle_months=1)
        check("monthly dates clamp month-end", monthly[0] == date(2026, 2, 28) and monthly[1] == date(2026, 3, 31))

        ann = te.build_schedule(principal=P, rate=D("2"), rate_period="month", method="reducing_equal_installment", dates=monthly, cycle_months=1)
        amounts = [r.amount for r in ann]
        check("annuity equal installments", len(set(amounts[:-1])) == 1 and abs(amounts[-1] - amounts[0]) <= D("0.05"))
        check("annuity principal exact", sum(r.principal for r in ann) == P)
        check("annuity known payment 9455.96", amounts[0] == D("9455.96"))   # 100k @2%/month x12
        check("annuity interest falls", ann[0].interest > ann[-1].interest)

        flat_m = te.build_schedule(principal=P, rate=D("2"), rate_period="month", method="flat", dates=monthly, cycle_months=1)
        check("flat per-month interest", sum(r.interest for r in flat_m) == D("24000.00"))

        io = te.build_schedule(principal=P, rate=D("3"), rate_period="month", method="interest_only", dates=monthly, cycle_months=1)
        check("interest-only principal at end", all(r.principal == 0 for r in io[:-1]) and io[-1].principal == P)
        check("interest-only interest each", all(r.interest == D("3000.00") for r in io))

        daily = te.due_dates(date(2026, 1, 1), 30, cycle_days=1)
        d = te.build_schedule(principal=D("3000"), rate=D("10"), rate_period="month", method="flat", dates=daily, cycle_days=1)
        check("daily @10%/month over 30 days = 300 interest", sum(r.interest for r in d) == D("300.00"))

        weekly = te.due_dates(date(2026, 1, 1), 4, cycle_days=7)
        w = te.build_schedule(principal=D("10000"), rate=D("52"), rate_period="year", method="flat", dates=weekly, cycle_days=7)
        check("52%/year weekly x4 = 4 weeks of interest", sum(r.interest for r in w) == te.q(D("10000") * D("52") * 7 * 4 / 365 / 100))

        r = te.build_schedule(principal=D("10000"), rate=D("10"), rate_period="loan", method="flat", dates=weekly, rounding=100)
        check("rounding: all but last are multiples of 100", all(x.amount % 100 == 0 for x in r[:-1]))
        check("rounding: total unchanged", sum(x.amount for x in r) == D("11000.00"))

        fees = te.build_schedule(principal=P, rate=D("2"), rate_period="month", method="reducing_equal_installment",
                                 dates=monthly, cycle_months=1, total=P + sum(x.interest for x in ann) + D("1200"))
        check("fees spread on annuity", sum(x.fee for x in fees) == D("1200.00") and fees[0].fee == D("100.00"))

        ls = te.lump_sum_schedule(principal=D("10000"), rate=D("10"), rate_period="month", method="flat",
                                  start=date(2026, 1, 1), due=date(2026, 3, 1), term_months=2)
        check("lump sum 2 months @10%/month", ls[0].interest == D("2000.00") and ls[0].amount == D("12000.00"))
        legacy_bullet = te.lump_sum_schedule(principal=D("10000"), rate=D("20"), rate_period="loan", method="flat",
                                             start=date(2026, 1, 1), due=date(2026, 1, 29))
        check("legacy bullet = P*rate", legacy_bullet[0].interest == D("2000.00"))


        self.assertEqual(failed, [])
