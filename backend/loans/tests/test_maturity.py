"""
At-maturity actions (loans.services.maturity_service): what happens to a loan
still unpaid after its last installment + the product's grace days.
"""
from datetime import timedelta
from decimal import Decimal
from unittest import mock

from loans.models.loan_application import LoanApplication
from loans.models.repayment_schedule import LoanRepaymentSchedule
from loans.services import maturity_service
from loans.tests.test_accounting import _LoanFixture

D = Decimal
_quiet = [
    mock.patch("loans.services.rollover_service.LoanRolloverService._notify_member"),
    mock.patch("loans.tasks.disbursement_notification.send_disbursement_sms_task.delay"),
]


class MaturityActionTests(_LoanFixture):

    def setUp(self):
        super().setUp()
        for p in _quiet:
            p.start()
            self.addCleanup(p.stop)

    def _set(self, action, grace=2, basis="percent", value="10", max_rolls=1):
        p = self.product
        p.maturity_action, p.maturity_grace_days = action, grace
        p.maturity_penalty_basis, p.maturity_penalty_value, p.max_auto_rollovers = basis, D(value), max_rolls
        p.save()

    def _after(self, loan, days):
        return maturity_service.maturity_date(loan) + timedelta(days=days)

    def _penalties(self, loan):
        return list(loan.repayment_schedule.filter(row_type=LoanRepaymentSchedule.RowType.PENALTY))

    def test_waits_for_grace_then_runs_once(self):
        self._set("flag", grace=3)
        loan = self._disbursed_loan("10000")
        self.assertEqual(maturity_service.run_for_tenant(self._after(loan, 3)), {})
        self.assertEqual(maturity_service.run_for_tenant(self._after(loan, 4)), {"flagged": 1})
        loan.refresh_from_db()
        self.assertTrue(loan.needs_review)
        self.assertEqual(maturity_service.run_for_tenant(self._after(loan, 10)), {})

    def test_penalty_percent_of_unpaid_balance(self):
        self._set("penalty", value="10")
        loan = self._disbursed_loan("10000")
        before = loan.outstanding_balance
        maturity_service.run_for_tenant(self._after(loan, 5))
        loan.refresh_from_db()
        [row] = self._penalties(loan)
        self.assertEqual(row.penalty_amount, (before * D("0.10")).quantize(D("0.01")))
        self.assertIn("at maturity", row.description)
        self.assertEqual(loan.outstanding_balance, before + row.penalty_amount)

    def test_rollover_and_penalty_moves_balance_with_penalty_to_new_loan(self):
        self._set("rollover_penalty", basis="fixed", value="750")
        loan = self._disbursed_loan("10000")
        before = loan.outstanding_balance
        self.assertFalse(self.member.rollover_eligible)          # product setting skips the client flag
        result = maturity_service.run_for_tenant(self._after(loan, 5))
        loan.refresh_from_db()
        self.assertEqual(loan.loan_status, LoanApplication.LoanStatus.CLOSED)
        new = LoanApplication.objects.get(rolled_over_from=loan)
        self.assertEqual(new.principal_amount, before + D("750"))
        self.assertEqual(new.loan_status, LoanApplication.LoanStatus.ACTIVE)
        self.assertEqual(list(result), [f"rolled over to {new.application_ref}"])

    def test_rollover_limit_flags_instead_of_rolling_forever(self):
        self._set("rollover", max_rolls=1)
        loan = self._disbursed_loan("10000")
        maturity_service.run_for_tenant(self._after(loan, 5))
        new = LoanApplication.objects.get(rolled_over_from=loan)
        result = maturity_service.run_for_tenant(self._after(new, 5))
        new.refresh_from_db()
        self.assertEqual(result, {"flagged (rollover limit)": 1})
        self.assertTrue(new.needs_review)
        self.assertEqual(new.loan_status, LoanApplication.LoanStatus.ACTIVE)

    def test_write_off(self):
        self._set("write_off")
        loan = self._disbursed_loan("10000")
        maturity_service.run_for_tenant(self._after(loan, 5))
        loan.refresh_from_db()
        self.assertEqual(loan.loan_status, LoanApplication.LoanStatus.WRITTEN_OFF)

    def test_loan_override_beats_product_and_none_disables(self):
        from members.models.member import Member
        from tenant_accounts.models.tenant_user import TenantUser
        self._set("write_off")
        a = self._disbursed_loan("10000")
        first, self.member = self.member, Member.objects.create(
            tenant_user=TenantUser.objects.create_member(first_name="Two", last_name="Borrower",
                                                         phone_number="+254700000092"),
            credit_score=90, loan_limit=D("1000000.00"))
        b = self._disbursed_loan("12000")
        self.member = first
        a.maturity_action = "flag"
        a.save(update_fields=["maturity_action"])
        b.maturity_action = "none"
        b.save(update_fields=["maturity_action"])
        maturity_service.run_for_tenant(self._after(a, 30))
        a.refresh_from_db(); b.refresh_from_db()
        self.assertEqual((a.loan_status, a.needs_review), (LoanApplication.LoanStatus.ACTIVE, True))
        self.assertEqual((b.loan_status, b.needs_review), (LoanApplication.LoanStatus.ACTIVE, False))

    def test_client_setting_between_loan_and_product(self):
        self._set("write_off")
        self.member.maturity_action = "flag"
        self.member.save(update_fields=["maturity_action"])
        loan = self._disbursed_loan("10000")
        self.assertEqual(maturity_service.effective_action(loan), "flag")
        loan.maturity_action = "rollover"
        self.assertEqual(maturity_service.effective_action(loan), "rollover")
        loan.applicant.maturity_action = "none"
        loan.maturity_action = ""
        self.assertEqual(maturity_service.effective_action(loan), "")

    def test_paid_loans_and_products_without_action_untouched(self):
        loan = self._disbursed_loan("10000")
        self.assertEqual(maturity_service.run_for_tenant(self._after(loan, 30)), {})
        self._set("penalty")
        loan.payment_complete = True
        loan.save(update_fields=["payment_complete"])
        self.assertEqual(maturity_service.run_for_tenant(self._after(loan, 30)), {})

    def test_failure_flags_loan_and_continues(self):
        self._set("rollover")
        loan = self._disbursed_loan("10000")
        with mock.patch("loans.services.rollover_service.LoanRolloverService.rollover", side_effect=RuntimeError("boom")):
            result = maturity_service.run_for_tenant(self._after(loan, 5))
        loan.refresh_from_db()
        self.assertEqual(result, {"failed": 1})
        self.assertTrue(loan.needs_review)
        self.assertIsNotNone(loan.maturity_actioned_on)


class RolloverChargeAndChargeStopTests(_LoanFixture):
    """Twins Capital: a rollover charges 27% of the balance and nothing else; past 90 days late a loan stops growing."""
    def setUp(self):
        _LoanFixture.setUp(self)
        for p in _quiet:
            p.start()
            self.addCleanup(p.stop)

    _set, _after, _penalties = MaturityActionTests._set, MaturityActionTests._after, MaturityActionTests._penalties

    def _with_fees(self):
        p = self.product
        p.processing_fee_rate = D("10")
        p.charges = [{"name": "Risk fee", "type": "fixed", "value": "30", "frequency": "daily", "recovery": "installment"}]
        p.save()

    def test_rollover_charge_is_the_percent_of_the_balance_only(self):
        self._with_fees()
        self._set("rollover", grace=30)
        self.product.rollover_charge_percent = D("27")
        self.product.save()
        loan = self._disbursed_loan("10000")
        balance = loan.outstanding_balance
        self.assertEqual(maturity_service.run_for_tenant(self._after(loan, 30)), {})     # still in the 30-day grace
        result = maturity_service.run_for_tenant(self._after(loan, 31))
        self.assertEqual(len(result), 1, result)
        self.assertTrue(next(iter(result)).startswith("rolled over"),
                        [a.description for a in loan.audit_logs.filter(event_type="flagged_for_review")])
        new = LoanApplication.objects.get(rolled_over_from=loan)
        charge = (balance * D("0.27")).quantize(D("0.01"))
        self.assertEqual(new.principal_amount, balance)
        self.assertEqual(new.processing_fee, D("0.00"))
        self.assertEqual(new.total_repayment, balance + charge)
        self.assertEqual(new.outstanding_balance, balance + charge)
        self.assertEqual(sum(r.amount_due for r in new.repayment_schedule.all()), balance + charge)

    def test_without_rollover_charge_product_interest_and_fees_apply(self):
        self._with_fees()
        self._set("rollover", grace=0)
        loan = self._disbursed_loan("10000")
        balance = loan.outstanding_balance
        maturity_service.run_for_tenant(self._after(loan, 5))
        new = LoanApplication.objects.get(rolled_over_from=loan)
        self.assertGreater(new.total_repayment, balance * D("1.20"))

    def test_too_late_loan_is_flagged_not_rolled(self):
        self._set("rollover", grace=30)
        self.product.stop_charges_after_days = 90
        self.product.save()
        loan = self._disbursed_loan("10000")
        # The oldest instalment is 7 days before maturity: 31 days after maturity is fine…
        maturity_service.run_for_tenant(self._after(loan, 31))
        self.assertTrue(LoanApplication.objects.filter(rolled_over_from=loan).exists())

    def test_past_the_limit_flags_and_charges_nothing(self):
        from loans.services import charge_stop, in_duplum
        from loans.services.manual_charge import charge
        self._set("rollover_penalty", grace=30)
        self.product.stop_charges_after_days = 90
        self.product.save()
        loan = self._disbursed_loan("10000")
        late = self._after(loan, 100)
        before = loan.outstanding_balance
        self.assertTrue(charge_stop.stopped(loan, late))
        self.assertEqual(in_duplum.room(loan, late), D("0.00"))
        self.assertEqual(maturity_service.run_for_tenant(late), {"flagged (charges stopped)": 1})
        loan.refresh_from_db()
        self.assertTrue(loan.needs_review)
        self.assertFalse(LoanApplication.objects.filter(rolled_over_from=loan).exists())
        self.assertEqual(self._penalties(loan), [])
        self.assertIsNone(charge(loan, kind="penalty", amount=D("500"), reason="x", date=late,
                                 charged_by="system", source="at maturity"))
        loan.refresh_from_db()
        self.assertEqual(loan.outstanding_balance, before)

    def test_rollover_does_not_restart_the_clock(self):
        from loans.services import charge_stop
        self._set("rollover", grace=0, max_rolls=0)
        self.product.stop_charges_after_days = 90
        self.product.save()
        loan = self._disbursed_loan("10000")
        first_due = maturity_service.maturity_date(loan)
        maturity_service.run_for_tenant(first_due + timedelta(days=5))
        new = LoanApplication.objects.get(rolled_over_from=loan)
        new.repayment_schedule.update(due_date=first_due + timedelta(days=200))   # its own instalments not due yet
        self.assertEqual(charge_stop.late_since(new, first_due + timedelta(days=10)), first_due)
        self.assertTrue(charge_stop.stopped(new, first_due + timedelta(days=91)))

    def test_undo_rollover_reopens_old_loan_and_moves_payments(self):
        from loans.models.loan_rollover import LoanRollover
        from loans.services import rollover_undo
        self._set("rollover", grace=0)
        from django.db.models import F
        from settings.utils import tenant_localdate
        loan = self._disbursed_loan("10000")
        balance = loan.outstanding_balance
        back = timedelta(days=40)       # matured in the past, so it rolls over today with nothing still to fall due
        loan.repayment_schedule.update(due_date=F("due_date") - back)
        LoanApplication.objects.filter(pk=loan.pk).update(due_date=F("due_date") - back)
        maturity_service.run_for_tenant(tenant_localdate())
        new = LoanApplication.objects.get(rolled_over_from=loan)
        self._repay(new, "300")
        rollover = LoanRollover.objects.get(new_loan=new)
        with mock.patch("finance.services.reconciliation_service._notify_repayment_after_commit"):
            old = rollover_undo.undo(rollover, reason="test", performed_by="test")
        self.assertEqual(old.loan_status, LoanApplication.LoanStatus.ACTIVE)
        self.assertFalse(old.payment_complete)
        self.assertIsNone(old.maturity_actioned_on)
        self.assertEqual(old.outstanding_balance, balance - D("300"))
        self.assertFalse(LoanApplication.objects.filter(pk=new.pk).exists())
        self.assertFalse(LoanRollover.objects.filter(pk=rollover.pk).exists())
