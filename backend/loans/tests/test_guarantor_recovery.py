"""
Guarantor recovery (loans.services.guarantor_recovery): installments unpaid
N days past due are paid from guarantors' accounts — only when the setting is
on, only from guarantors who are clients, never more than they hold or
guaranteed, and the books stay balanced.
"""
from datetime import timedelta
from decimal import Decimal

from finance.models.accounting import LedgerSettings
from finance.services import accounting_service as acc
from finance.services.member_accounts import account_for
from finance.services.wallet_service import WalletService
from finance.models.member_wallet import MemberAccountType
from loans.models.guarantor_recovery import GuarantorRecovery
from loans.models.loan_audit_log import LoanAuditLog
from loans.models.loan_gaurantor import LoanGuarantor
from loans.services import agreement
from loans.services.guarantor_recovery import run_for_tenant
from loans.tests.test_accounting import _balance
from loans.tests.test_member_accounts import _AccountsFixture
from settings.models.financial_settings import FinancialSettings

D = Decimal


class _RecoveryFixture(_AccountsFixture):

    def setUp(self):
        super().setUp()
        self.fs, _ = FinancialSettings.objects.get_or_create(id=1)
        self.fs.guarantor_recovery_enabled = True
        self.fs.guarantor_recovery_after_days = 7
        self.fs.save()
        self.loan = self._disbursed_loan("10000")          # 4 weekly installments of 3,000
        self.first_due = self.loan.repayment_schedule.order_by("due_date").first().due_date

    def _guarantee(self, member, amount=None):
        return LoanGuarantor.objects.create(loan_application=self.loan, member=member, full_name=member.full_name,
                                            guaranteed_amount=D(amount) if amount else None)

    def _fund(self, member, amount, account_type=None):
        WalletService.credit_wallet(account=account_for(member, account_type), amount=D(amount), description="test")

    def _run(self, days_after_first_due):
        return run_for_tenant(today=self.first_due + timedelta(days=days_after_first_due))


class GuarantorRecoveryTests(_RecoveryFixture):

    def test_off_does_nothing(self):
        self.fs.guarantor_recovery_enabled = False
        self.fs.save()
        self._guarantee(self.other)
        self._fund(self.other, "5000")
        self.assertEqual(self._run(30), {})
        self.assertEqual(self._held(self.other), D("5000"))

    def test_not_before_the_preset_days(self):
        self._guarantee(self.other)
        self._fund(self.other, "5000")
        self._run(6)
        self.assertEqual(self._held(self.other), D("5000"))
        self.assertEqual(self._paid(self.loan), D("0"))

    def test_pays_only_installments_in_default(self):
        self._guarantee(self.other)
        self._fund(self.other, "10000")
        out = self._run(7)                              # 2nd installment is due but only 0 days late
        self.assertEqual(out["recovered"], 1)
        self.assertEqual(self._held(self.other), D("7000"))
        self.assertEqual(self._paid(self.loan), D("3000"))
        row = GuarantorRecovery.objects.get()
        self.assertEqual((row.member, row.amount, row.days_late), (self.other, D("3000"), 7))
        self.assertTrue(LoanAuditLog.objects.filter(loan=self.loan,
                                                    event_type=LoanAuditLog.EventType.GUARANTOR_RECOVERY).exists())
        self._run(7)                                    # nothing left in default: no second take
        self.assertEqual(self._held(self.other), D("7000"))

    def test_never_more_than_held_or_guaranteed(self):
        self._guarantee(self.other, amount="1000")
        self._fund(self.other, "5000")
        self._run(7)
        self._run(8)
        self.assertEqual(self._held(self.other), D("4000"))
        self.assertEqual(self._paid(self.loan), D("1000"))

    def test_guarantors_in_turn(self):
        from members.models.member import Member
        from tenant_accounts.models.tenant_user import TenantUser
        third = Member.objects.create(
            tenant_user=TenantUser.objects.create_member(first_name="Tom", last_name="Third",
                                                         phone_number="+254700000093"),
            credit_score=90, loan_limit=D("1000000.00"),
        )
        self._guarantee(self.other)
        self._guarantee(third)
        self._fund(self.other, "1000")
        self._fund(third, "5000")
        self._run(7)
        self.assertEqual((self._held(self.other), self._held(third)), (D("0"), D("3000")))
        self.assertEqual(self._paid(self.loan), D("3000"))

    def test_non_client_and_borrower_as_guarantor_skipped(self):
        LoanGuarantor.objects.create(loan_application=self.loan, full_name="Outside Person", phone_number="0711000000")
        self._guarantee(self.member)                    # the borrower named as their own guarantor
        self._fund(self.member, "5000")
        self._run(7)
        self.assertEqual(self._held(self.member), D("5000"))
        self.assertFalse(GuarantorRecovery.objects.exists())

    def test_takes_from_the_chosen_account_type(self):
        self.fs.guarantor_recovery_account_type = self.sav
        self.fs.save()
        self._guarantee(self.other)
        self._fund(self.other, "5000")                  # Client balance: not touched
        self._fund(self.other, "2000", self.sav)
        self._run(7)
        self.assertEqual((self._held(self.other), self._held(self.other, self.sav)), (D("5000"), D("0")))
        self.assertEqual(self._paid(self.loan), D("2000"))

    def test_agreement_states_it_while_on(self):
        self._guarantee(self.other)
        terms = agreement.build(self.loan)["terms"]
        self.assertIn("9. Each guarantor agrees that if an installment is still unpaid 7 days", terms)
        self.fs.guarantor_recovery_enabled = False
        self.fs.save()
        self.assertNotIn("Each guarantor agrees", agreement.build(self.loan)["terms"])


class GuarantorRecoveryBooksTests(_RecoveryFixture):

    def setUp(self):
        super().setUp()
        acc.seed_chart_of_accounts()
        LedgerSettings.objects.create(pk=1, enabled=True)

    def test_books_balance(self):
        from django.db.models import Sum
        from finance.models.accounting import JournalLine
        self.fs.guarantor_recovery_account_type = self.sav
        self.fs.save()
        self._guarantee(self.other)
        from finance.services.member_accounts import deposit
        deposit(self.other, self.sav, D("2000"), cash_account=acc.MPESA, description="test", reference="T1")
        self.sav.refresh_from_db()
        self.assertEqual(_balance(self.sav.ledger_account_code), D("-2000"))   # held for the guarantor
        self._run(7)
        self.assertEqual(self._paid(self.loan), D("2000"))
        self.assertEqual(_balance(self.sav.ledger_account_code), D("0"))       # drawn down to pay the loan
        agg = JournalLine.objects.aggregate(d=Sum("debit"), c=Sum("credit"))
        self.assertEqual(agg["d"], agg["c"])
