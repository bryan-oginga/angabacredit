"""
Registration fee: recorded as income when paid upfront (members.services.registration_fee),
or taken through the client's first loan — deducted from a net payout, or added
to what they repay (first installment / spread).
"""
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db.models import Sum

from finance.models.accounting import JournalLine
from finance.services import accounting_service as acc
from loans.models.loan_application import LoanApplication
from loans.models.loan_product import LoanProduct
from loans.tests.test_reconciliation import _ReconFixture
from members.services import registration_fee as reg
from members.services.member_activation_service import activation_blockers
from settings.models.financial_settings import FinancialSettings

D = Decimal


class _FeeFixture(_ReconFixture):

    def setUp(self):
        super().setUp()
        acc.enable_for_new_tenant()
        self.fs = FinancialSettings.objects.filter(pk=1).first() or FinancialSettings.objects.create(pk=1)
        self._settings(registration_fee_enabled=True, membership_registration_fee=D("500"))

    def _settings(self, **fields):
        for k, v in fields.items():
            setattr(self.fs, k, v)
        self.fs.save()

    def _income(self, code):
        lines = JournalLine.objects.filter(account__code=code) if code else JournalLine.objects.none()
        agg = lines.aggregate(c=Sum("credit"), d=Sum("debit"))
        return (agg["c"] or D("0")) - (agg["d"] or D("0"))

    def _registration_income(self):
        from expenses.models import IncomeCategory
        cat = IncomeCategory.objects.get(name=reg.CATEGORY_NAME)
        return self._income(cat.account.code)

    def _assert_balanced(self):
        agg = JournalLine.objects.aggregate(d=Sum("debit"), c=Sum("credit"))
        self.assertEqual(agg["d"] or 0, agg["c"] or 0)

    def _reg_entry(self, loan):
        return next((f for f in loan.extra_fees if f.get("source") == "registration" and f.get("amount")), None)


class UpfrontTests(_FeeFixture):

    def test_unpaid_blocks_activation(self):
        codes = [b.code for b in activation_blockers(self.member)]
        self.assertIn("REGISTRATION_FEE_UNPAID", codes)

    def test_record_payment_books_income_and_unblocks(self):
        reg.record_payment(self.member, method="CASH", receipt="", recorded_by="Test")
        self.member.refresh_from_db()
        self.assertTrue(self.member.registration_fee_paid)
        self.assertEqual(self._registration_income(), D("500"))
        self.assertEqual(self._income(acc.CASH), D("-500"))   # cash up by 500 (debit)
        self._assert_balanced()
        self.assertNotIn("REGISTRATION_FEE_UNPAID", [b.code for b in activation_blockers(self.member)])
        s = reg.status(self.member)
        self.assertEqual(s["state"], "paid")
        self.assertEqual(len(s["payments"]), 1)
        with self.assertRaises(ValidationError):
            reg.record_payment(self.member, method="CASH")   # already paid

    def test_part_payments(self):
        reg.record_payment(self.member, D("200"), method="CASH")
        self.member.refresh_from_db()
        self.assertFalse(self.member.registration_fee_paid)
        self.assertEqual(reg.status(self.member)["outstanding"], "300.00")
        with self.assertRaises(ValidationError):
            reg.record_payment(self.member, D("400"), method="CASH")   # more than owed
        reg.record_payment(self.member, D("300"), method="CASH")
        self.member.refresh_from_db()
        self.assertTrue(self.member.registration_fee_paid)

    def test_from_unmatched_payment_not_counted_twice(self):
        from finance.models.reconciliation import SuspenseItem
        from finance.services import reconciliation_service as recon
        item = recon.record_unmatched_c2b(self._c2b("500", bill_ref="nobody"))
        cash_before = self._income(acc.MPESA)
        reg.record_payment(self.member, method="MPESA", receipt=item.receipt)
        item.refresh_from_db()
        self.assertEqual(item.status, SuspenseItem.Status.ALLOCATED)
        self.assertEqual(self._income(acc.MPESA), cash_before)   # M-Pesa not debited again
        self.assertEqual(self._registration_income(), D("500"))
        self._assert_balanced()
        with self.assertRaises(ValidationError):
            reg.record_payment(self.other, method="MPESA", receipt=item.receipt)

    def test_deleting_the_payment_reopens_the_fee(self):
        from expenses.models import OtherIncome
        from finance.models.reconciliation import SuspenseItem
        from finance.services import reconciliation_service as recon
        from expenses.api.views.other_income_views import OtherIncomeDetailView
        item = recon.record_unmatched_c2b(self._c2b("500", bill_ref="nobody"))
        income = reg.record_payment(self.member, method="MPESA", receipt=item.receipt)
        OtherIncomeDetailView().perform_destroy(OtherIncome.objects.get(pk=income.pk))
        self.member.refresh_from_db()
        item.refresh_from_db()
        self.assertFalse(self.member.registration_fee_paid)
        self.assertEqual(item.status, SuspenseItem.Status.OPEN)
        self.assertEqual(self._registration_income(), D("0"))

    def test_paybill_from_pending_client_matches(self):
        c2b = self._c2b("500", bill_ref="12345678")   # self.other's ID number
        self.assertTrue(reg.match_c2b(c2b))
        self.other.refresh_from_db()
        self.assertTrue(self.other.registration_fee_paid)
        # a different amount is left for staff
        self.member.id_number = "87654321"
        self.member.save(update_fields=["id_number"])
        self.assertFalse(reg.match_c2b(self._c2b("450", bill_ref="87654321", phone="254700000091")))

    def test_no_fee_when_switched_off(self):
        self._settings(registration_fee_enabled=False)
        self.assertIsNone(reg.status(self.member))
        with self.assertRaises(ValidationError):
            reg.record_payment(self.member, method="CASH")



class KycAndActivationTests(_FeeFixture):
    """Settings → Financial: fee only after KYC; paying the fee activates the client."""

    def setUp(self):
        super().setUp()
        type(self.other).objects.filter(pk=self.other.pk).update(is_activated=False, is_kyc_verified=False)
        self.other.refresh_from_db()

    def _verify(self):
        self.other.is_kyc_verified = True
        self.other.save(update_fields=["is_kyc_verified"])

    def test_fee_waits_for_kyc(self):
        self._settings(registration_fee_after_kyc=True)
        self.assertTrue(reg.status(self.other)["waiting_for_kyc"])
        with self.assertRaises(ValidationError):
            reg.record_payment(self.other, method="CASH")
        self.assertFalse(reg.match_c2b(self._c2b("500", bill_ref="12345678")))   # stays on Unmatched
        self._verify()
        self.assertFalse(reg.status(self.other)["waiting_for_kyc"])
        reg.record_payment(self.other, method="CASH")
        self.other.refresh_from_db()
        self.assertTrue(self.other.registration_fee_paid)
        self.assertFalse(self.other.is_activated)   # activation is still a separate step

    def test_without_the_setting_fee_can_come_first(self):
        reg.record_payment(self.other, method="CASH")
        self.other.refresh_from_db()
        self.assertTrue(self.other.registration_fee_paid)

    def test_full_payment_activates(self):
        self._settings(registration_fee_after_kyc=True, activate_on_registration_fee=True)
        self._verify()
        reg.record_payment(self.other, D("200"), method="CASH")
        self.other.refresh_from_db()
        self.assertFalse(self.other.is_activated)   # part payment
        with self.captureOnCommitCallbacks(execute=False) as callbacks:
            reg.record_payment(self.other, D("300"), method="CASH")
        self.other.refresh_from_db()
        self.assertTrue(self.other.is_activated)
        self.assertEqual(len(callbacks), 1)   # login sent

    def test_paybill_payment_activates(self):
        self._settings(activate_on_registration_fee=True)
        self._verify()
        self.assertTrue(reg.match_c2b(self._c2b("500", bill_ref="12345678")))
        self.other.refresh_from_db()
        self.assertTrue(self.other.is_activated)

    def test_not_activated_while_kyc_blocks(self):
        self._settings(activate_on_registration_fee=True)   # fee allowed before KYC
        reg.record_payment(self.other, method="CASH")
        self.other.refresh_from_db()
        self.assertTrue(self.other.registration_fee_paid)
        self.assertFalse(self.other.is_activated)   # KYC still needed — activate by hand later

    def test_receiving_fees_is_its_own_permission(self):
        from tenant_accounts.policy.role_policy import ROLE_PERMISSION_DEFAULTS
        self.assertIn("registration_fee", ROLE_PERMISSION_DEFAULTS["loan_officer"]["members"])
        staff = self.admin
        staff.role, staff.permissions = "loan_officer", {"members": ["view", "change"]}
        staff.save(update_fields=["role", "permissions"])
        self.assertFalse(staff.has_module_perm("members", "registration_fee"))
        staff.permissions = {"members": ["view", "registration_fee"]}   # the teller
        staff.save(update_fields=["permissions"])
        self.assertTrue(staff.has_module_perm("members", "registration_fee"))
        self.assertFalse(staff.has_module_perm("members", "change"))

class ThroughLoanTests(_FeeFixture):

    def setUp(self):
        super().setUp()
        self._settings(registration_fee_collection="loan")

    def test_can_activate_with_fee_owing(self):
        self.assertNotIn("REGISTRATION_FEE_UNPAID", [b.code for b in activation_blockers(self.member)])
        self.assertEqual(reg.status(self.member)["state"], "owing_loan")

    def test_deducted_from_net_payout(self):
        self.product.disbursement_type = LoanProduct.DisbursementType.NET
        self.product.save()
        loan = self._disbursed_loan("10000")
        entry = self._reg_entry(loan)
        self.assertTrue(entry["deduct"])
        self.assertEqual(loan.net_disbursement, D("9500.00"))
        self.member.refresh_from_db()
        self.assertTrue(self.member.registration_fee_paid)
        self.assertEqual(self.member.registration_fee_loan_id, loan.pk)
        self._assert_balanced()
        # the next loan doesn't carry it again
        loan.loan_status = "Closed"
        loan.save(update_fields=["loan_status"])
        second = self._disbursed_loan("10000")
        self.assertIsNone(self._reg_entry(second))

    def test_full_payout_adds_it_to_first_installment(self):
        self.product.disbursement_type = LoanProduct.DisbursementType.FULL
        self.product.save()
        plain = LoanApplication(loan_product=self.product, principal_amount=D("10000"),
                                interest_rate=self.product.interest_rate)
        plain._calculate_loan_details()
        loan = self._disbursed_loan("10000")
        entry = self._reg_entry(loan)
        self.assertFalse(entry["deduct"])
        self.assertEqual(loan.total_repayment, plain.total_repayment + D("500"))
        rows = list(loan.repayment_schedule.order_by("due_date"))
        self.assertEqual(rows[0].fee_due, D("500.00"))
        self.assertTrue(all(not r.fee_due for r in rows[1:]))
        self.member.refresh_from_db()
        self.assertFalse(self.member.registration_fee_paid)
        self.assertEqual(reg.status(self.member)["state"], "in_loan")
        self._repay(loan, str(rows[0].amount_due))
        self.member.refresh_from_db()
        self.assertEqual(reg.status(self.member)["state"], "paid")

    def test_spread_over_installments(self):
        self.product.disbursement_type = LoanProduct.DisbursementType.FULL
        self.product.save()
        self._settings(registration_fee_loan_placement="spread")
        loan = self._disbursed_loan("10000")
        rows = list(loan.repayment_schedule.order_by("due_date"))
        self.assertEqual(sum((r.fee_due or 0 for r in rows), D("0")), D("500.00"))
        self.assertEqual(len({r.fee_due for r in rows}), 1)

    def test_officer_can_leave_it_off_a_loan(self):
        loan = LoanApplication.objects.create(applicant=self.member, loan_product=self.product,
                                              principal_amount=D("10000"),
                                              extra_fees=[{"source": "registration", "skip": True}])
        loan._calculate_loan_details()
        self.assertIsNone(self._reg_entry(loan))
        self.assertTrue(any(f.get("skip") for f in loan.extra_fees))

    def test_rejected_loan_gives_it_back(self):
        first = LoanApplication.objects.create(applicant=self.member, loan_product=self.product,
                                               principal_amount=D("10000"))
        first._calculate_loan_details()
        first.save()
        self.member.refresh_from_db()
        self.assertEqual(self.member.registration_fee_loan_id, first.pk)
        first.loan_status = "Rejected"
        first.save(update_fields=["loan_status"])
        nxt = LoanApplication(applicant=self.member, loan_product=self.product, principal_amount=D("5000"),
                              interest_rate=self.product.interest_rate)
        nxt._calculate_loan_details()
        self.assertIsNotNone(self._reg_entry(nxt))

    def test_existing_borrower_is_not_charged_later(self):
        self._settings(registration_fee_collection="upfront", registration_fee_enabled=False)
        old = self._disbursed_loan("10000")             # borrowed before the fee was tracked
        old.loan_status = "Closed"
        old.save(update_fields=["loan_status"])
        self._settings(registration_fee_collection="loan", registration_fee_enabled=True)
        nxt = self._disbursed_loan("10000")
        self.assertIsNone(self._reg_entry(nxt))
        self.assertEqual(reg.status(self.member)["state"], "unpaid")

    def test_either_follows_the_client_choice(self):
        self._settings(registration_fee_collection="either")
        self.assertEqual(reg.mode_for(self.member), "upfront")
        self.assertIn("REGISTRATION_FEE_UNPAID", [b.code for b in activation_blockers(self.member)])
        self.member.registration_fee_mode = "loan"
        self.member.save(update_fields=["registration_fee_mode"])
        self.assertNotIn("REGISTRATION_FEE_UNPAID", [b.code for b in activation_blockers(self.member)])

    def test_upfront_only_rejects_loan_choice(self):
        self._settings(registration_fee_collection="upfront")
        with self.assertRaises(ValidationError):
            reg.validate_mode("loan")
