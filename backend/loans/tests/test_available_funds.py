"""
Settings → Loan Rules → "Only lend available funds"
(GovernanceSettings.limit_disbursement_to_funds, loans.services.available_funds).

A lender records capital in the books; disbursements can't take out more than
the cash, bank and M-Pesa balances, less payouts still on their way out.
Repayments (interest included) raise the balance again.
"""
import datetime
from decimal import Decimal

from django.core.exceptions import ValidationError

from finance.models.accounting import LedgerSettings
from finance.services import accounting_service as acc
from loans.models.loan_application import LoanApplication
from loans.services.approval_service import LoanApprovalService
from loans.services.available_funds import available_funds
from loans.services.disbursement_service import LoanDisbursementService
from loans.tests.test_accounting import _LoanFixture
from settings.models.governance_settings import GovernanceSettings


class AvailableFundsTests(_LoanFixture):

    def setUp(self):
        super().setUp()
        acc.seed_chart_of_accounts()
        LedgerSettings.objects.create(pk=1, enabled=True)
        gov, _ = GovernanceSettings.objects.get_or_create(id=1)
        gov.limit_disbursement_to_funds = True
        gov.allow_multiple_active_loans = True
        gov.save()
        acc.post_capital(date=datetime.date.today(), cash_code="1030", amount=Decimal("15000"), memo="Owner capital")

    def _approved(self, principal):
        loan = LoanApplication.objects.create(applicant=self.member, loan_product=self.product,
                                              principal_amount=Decimal(principal))
        LoanApprovalService.approve(loan, approved_by=self.admin)
        loan.refresh_from_db()
        return loan

    def test_capital_counts_as_available(self):
        self.assertEqual(available_funds()["available"], Decimal("15000.00"))

    def test_lends_within_funds_then_refuses_beyond_them(self):
        LoanDisbursementService.disburse(self._approved("10000"), enqueue=False, disbursed_by=self.admin)
        self.assertEqual(available_funds()["available"], Decimal("5000.00"))

        second = self._approved("6000")
        with self.assertRaisesMessage(ValidationError, "Not enough funds"):
            LoanDisbursementService.disburse(second, enqueue=False, disbursed_by=self.admin)
        second.refresh_from_db()
        self.assertEqual(second.loan_status, LoanApplication.LoanStatus.APPROVED)   # nothing paid out

    def test_repayments_make_money_available_again(self):
        loan = self._disbursed_loan("12000")                     # 3,000 left
        self._repay(loan, "4000")                                # principal + interest back in cash
        self.assertEqual(available_funds()["available"], Decimal("7000.00"))
        LoanDisbursementService.disburse(self._approved("6000"), enqueue=False, disbursed_by=self.admin)

    def test_payouts_in_flight_are_reserved(self):
        pending = self._approved("10000")
        LoanApplication.objects.filter(pk=pending.pk).update(loan_status=LoanApplication.LoanStatus.DISBURSING)
        self.assertEqual(available_funds()["available"], Decimal("5000.00"))
        with self.assertRaisesMessage(ValidationError, "already being paid out"):
            LoanDisbursementService.disburse(self._approved("6000"), enqueue=False, disbursed_by=self.admin)

    def test_switched_off_changes_nothing(self):
        GovernanceSettings.objects.filter(id=1).update(limit_disbursement_to_funds=False)
        LoanDisbursementService.disburse(self._approved("40000"), enqueue=False, disbursed_by=self.admin)


class AvailableFundsSettingTests(_LoanFixture):
    def test_cannot_switch_on_without_accounting(self):
        from settings.api.serializers.organization_serializer import GovernanceSettingsSerializer
        gov, _ = GovernanceSettings.objects.get_or_create(id=1)
        ser = GovernanceSettingsSerializer(gov, data={"limit_disbursement_to_funds": True}, partial=True)
        self.assertFalse(ser.is_valid())
        self.assertIn("limit_disbursement_to_funds", ser.errors)


class AvailableFundsPreviewTests(AvailableFundsTests):
    """The application form's preview carries the funds, so it can warn while the amount is typed."""

    @staticmethod
    def _request(role):
        from types import SimpleNamespace
        return SimpleNamespace(user=SimpleNamespace(tenant_profile=SimpleNamespace(role=role)))

    def test_staff_see_what_is_available(self):
        from loans.api.views.loan_calculator import _available_funds_for
        self.assertEqual(_available_funds_for(self._request("loan_officer")), "15000.00")

    def test_clients_and_investors_never_see_the_cash(self):
        from loans.api.views.loan_calculator import _available_funds_for
        self.assertIsNone(_available_funds_for(self._request("member")))
        self.assertIsNone(_available_funds_for(self._request("investor")))

    def test_nothing_when_switched_off(self):
        from loans.api.views.loan_calculator import _available_funds_for
        GovernanceSettings.objects.filter(id=1).update(limit_disbursement_to_funds=False)
        self.assertIsNone(_available_funds_for(self._request("business_admin")))
