"""
Monthly rollover on the same loan (at-maturity actions "cycle" / "cycle_carry"), as Mint Mine runs
bullet loans: 7 grace days to pay the period's interest; then the principal carries to the next
month with new interest on the principal only; unpaid interest stays owed; "cycle" adds one 1%-of-
principal penalty per period when interest is still unpaid, "cycle_carry" never does.
"""
from datetime import date, timedelta
from decimal import Decimal
from unittest import mock

from loans.models import LoanAuditLog
from loans.models.loan_application import LoanApplication
from loans.services import maturity_service
from loans.services.repayment_schedule_service import LoanScheduleService
from loans.tests.test_accounting import _LoanFixture

D = Decimal
DUE = date(2026, 12, 9)
_quiet = [
    mock.patch("loans.tasks.repayment_notification.send_repayment_confirmation_task.delay"),
    mock.patch("loans.tasks.loan_completion_notification.send_loan_completion_notification_task.delay"),
]


class _Fixture(_LoanFixture):
    def setUp(self):
        super().setUp()
        for p in _quiet:
            p.start()
            self.addCleanup(p.stop)
        self.product.maturity_grace_days = 7
        self.product.maturity_penalty_basis = "principal"
        self.product.maturity_penalty_value = D("1")
        self.product.max_auto_rollovers = 0
        self.product.save()
        loan = self._disbursed_loan("7000")
        loan.repayment_schedule.all().delete()
        loan.repayment_schedule.create(installment_number=1, due_date=DUE, principal_due=D("7000"),
                                       interest_due=D("2100"), fee_due=D("0"), amount_due=D("9100"),
                                       penalty_amount=D("0"), row_type="installment")
        LoanApplication.objects.filter(pk=loan.pk).update(due_date=DUE, cycle_rate=D("30"), imported_from="loandisk",
                                                          penalty_waived=True, maturity_action="cycle")
        loan.refresh_from_db()
        loan.recalculate_outstanding_balance()
        self.loan = loan

    def run_on(self, day):
        return maturity_service.run_for_tenant(today=day)

    def pay(self, amount, on):
        LoanScheduleService.allocate_payment(loan=self.loan, amount=D(amount))
        self.loan.refresh_from_db()

    def rows(self):
        return list(self.loan.repayment_schedule.order_by("due_date", "installment_number"))


class CycleTests(_Fixture):

    def test_nothing_during_grace(self):
        self.run_on(DUE + timedelta(days=7))
        self.loan.refresh_from_db()
        self.assertEqual(self.loan.due_date, DUE)
        self.assertEqual(len(self.rows()), 1)

    def test_interest_unpaid_penalty_once_and_principal_carries(self):
        self.run_on(DUE + timedelta(days=8))
        self.loan.refresh_from_db()
        self.assertEqual(self.loan.due_date, date(2027, 1, 9))
        self.assertIsNone(self.loan.maturity_actioned_on)
        rows = self.rows()
        new = rows[-1]
        self.assertEqual((new.due_date, new.principal_due, new.interest_due), (date(2027, 1, 9), D("7000.00"), D("2100.00")))
        old_interest = sum(r.interest_due for r in rows[:-1])
        penalty = sum(r.penalty_amount for r in rows)
        self.assertEqual(old_interest, D("2100.00"))            # last month's interest still owed
        self.assertEqual(penalty, D("70.00"))                   # 1% of 7,000, once
        self.assertEqual(self.loan.outstanding_balance, D("11270.00"))
        # Same day again: nothing more (next period waits for 9 Jan + grace).
        self.run_on(DUE + timedelta(days=8))
        self.loan.refresh_from_db()
        self.assertEqual(self.loan.outstanding_balance, D("11270.00"))
        self.assertTrue(self.loan.audit_logs.filter(metadata__cycle=True).exists())

    def test_interest_paid_in_grace_no_penalty(self):
        self.pay("2100", DUE)
        self.run_on(DUE + timedelta(days=8))
        self.loan.refresh_from_db()
        self.assertEqual(sum(r.penalty_amount for r in self.rows()), D("0.00"))
        self.assertEqual(self.loan.outstanding_balance, D("9100.00"))   # 7,000 + new 2,100

    def test_partial_interest_still_penalised(self):
        self.pay("1000", DUE)
        self.run_on(DUE + timedelta(days=8))
        self.loan.refresh_from_db()
        self.assertEqual(sum(r.penalty_amount for r in self.rows()), D("70.00"))
        self.assertEqual(self.loan.outstanding_balance, D("1100.00") + D("70.00") + D("9100.00"))

    def test_interest_on_remaining_principal_after_part_principal_paid(self):
        self.pay("4850", DUE)                                   # 2,100 interest + 2,750 principal
        self.run_on(DUE + timedelta(days=8))
        self.loan.refresh_from_db()
        new = self.rows()[-1]
        self.assertEqual((new.principal_due, new.interest_due), (D("4250.00"), D("1275.00")))   # 30% of 4,250

    def test_carry_never_penalises(self):
        LoanApplication.objects.filter(pk=self.loan.pk).update(maturity_action="cycle_carry")
        self.run_on(DUE + timedelta(days=8))
        self.loan.refresh_from_db()
        self.assertEqual(sum(r.penalty_amount for r in self.rows()), D("0.00"))
        self.assertEqual(self.loan.outstanding_balance, D("2100.00") + D("9100.00"))

    def test_client_setting_applies_to_their_loans(self):
        LoanApplication.objects.filter(pk=self.loan.pk).update(maturity_action="")
        self.member.maturity_action = "cycle_carry"
        self.member.save(update_fields=["maturity_action"])
        self.run_on(DUE + timedelta(days=8))
        self.loan.refresh_from_db()
        self.assertEqual(self.loan.due_date, date(2027, 1, 9))
        self.assertEqual(sum(r.penalty_amount for r in self.rows()), D("0.00"))


class ReleaseDayTests(_LoanFixture):
    """Count the release day as day 1 (Loandisk's way): day/week terms end a day earlier."""

    def test_days_term(self):
        from settings.models.governance_settings import GovernanceSettings
        self.product.loan_duration = 15
        self.product.save()
        released = date(2026, 11, 20)
        self.assertEqual(self.product.calculate_due_date(released), date(2026, 12, 5))
        GovernanceSettings.objects.update_or_create(id=1, defaults={"count_release_day": True})
        self.assertEqual(self.product.calculate_due_date(released), date(2026, 12, 4))


class GuardAndPreviewTests(_Fixture):

    def test_daily_penalty_rules_skip_rollover_loans(self):
        from loans.models import PenaltyRule
        from loans.services.penalty_rules import apply_penalty_rules
        LoanApplication.objects.filter(pk=self.loan.pk).update(penalty_waived=False)
        PenaltyRule.objects.create(product=self.product, name="Late", basis="fixed", amount=D("500"),
                                   frequency="once", grace_days=0, is_active=True)
        self.assertEqual(apply_penalty_rules(DUE + timedelta(days=3)), 0)          # rollover loan: skipped
        LoanApplication.objects.filter(pk=self.loan.pk).update(maturity_action="none")
        self.assertGreater(apply_penalty_rules(DUE + timedelta(days=3)), 0)       # otherwise the rule applies

    def test_preview_and_api(self):
        from loans.services.cycle_service import preview
        p = preview(self.loan)
        self.assertEqual((p["rolls_on"], p["next_due_date"]), (DUE + timedelta(days=8), date(2027, 1, 9)))
        self.assertEqual((p["principal"], p["interest_next"], p["penalty_if_unpaid"]), ("7000.00", "2100.00", "70.00"))
        self.assertEqual(p["interest_unpaid_now"], "2100.00")
        LoanApplication.objects.filter(pk=self.loan.pk).update(maturity_action="cycle_carry")
        self.loan.refresh_from_db()
        self.assertEqual(preview(self.loan)["penalty_if_unpaid"], "0.00")


class ProductDefaultsTests(_Fixture):
    """A 15-day item loan at 15% that rolls monthly at 30% once its first term is up (product defaults)."""

    def test_product_rate_and_monthly_period(self):
        LoanApplication.objects.filter(pk=self.loan.pk).update(cycle_rate=None, imported_from="")
        self.product.cycle_rate = D("30")
        self.product.cycle_monthly = True
        self.product.save()
        self.loan.refresh_from_db()
        self.run_on(DUE + timedelta(days=8))
        self.loan.refresh_from_db()
        new = self.rows()[-1]
        self.assertEqual((new.due_date, new.interest_due), (date(2027, 1, 9), D("2100.00")))   # 30% monthly


class MigratedRateTests(_Fixture):
    """A migrated loan without its own period rate uses its monthly rate, not total interest ÷ principal."""

    def test_uses_interest_rate_not_accumulated_yield(self):
        LoanApplication.objects.filter(pk=self.loan.pk).update(cycle_rate=None, interest_rate=D("25"),
                                                              loan_yield=D("375000"), maturity_action="cycle_carry")
        self.run_on(DUE + timedelta(days=8))
        self.loan.refresh_from_db()
        self.assertEqual(self.rows()[-1].interest_due, D("1750.00"))     # 25% of 7,000
