# loans/tests/test_topup.py
"""
Loan top-up (loans.services.topup_service): a new loan that clears the running
loan's balance out of its payout and pays the borrower the rest.
"""
from datetime import date
from decimal import Decimal

from django.core.exceptions import ValidationError

from finance.models.accounting import LedgerSettings
from finance.services import accounting_service as acc
from insights.tests import _MigratedTenantTestCase
from loans.models.loan_application import LoanApplication
from loans.models.loan_product import LoanProduct
from loans.services import topup_service
from loans.services.approval_service import LoanApprovalService
from loans.services.disbursement_service import LoanDisbursementService
from settings.models.financial_settings import FinancialSettings


class TopUpTests(_MigratedTenantTestCase):

    def setUp(self):
        from members.models.member import Member
        from settings.models.governance_settings import GovernanceSettings
        from tenant_accounts.models.tenant_user import TenantUser

        self.admin = TenantUser.objects.create_business_admin(
            first_name="Top", last_name="Admin", phone_number="+254700000190",
            email="topup.admin@example.com", password="TestPass123!",
        )
        self.member = Member.objects.create(
            tenant_user=TenantUser.objects.create_member(
                first_name="Top", last_name="Borrower", phone_number="+254700000191",
            ),
            credit_score=90, loan_limit=Decimal("100000.00"),
        )
        # One loan at a time: the top-up must still be allowed alongside the loan it replaces.
        GovernanceSettings.objects.update_or_create(id=1, defaults={"allow_multiple_active_loans": False})
        FinancialSettings.objects.update_or_create(
            id=1, defaults={"processing_fee_enabled": True, "legal_fee_enabled": True})
        self.product = LoanProduct.objects.create(
            name="P", interest_rate=Decimal("30.00"), loan_duration=28, installment_frequency=7,
            loan_type=LoanProduct.LoanType.INSTALLMENT, max_amount=Decimal("100000"), min_amount=Decimal("100"),
            minimum_credit_score=0, legal_fee_rate=Decimal("4.00"), processing_fee=Decimal("500.00"),
        )

    def _disburse(self, loan):
        LoanApprovalService.approve(loan, approved_by=self.admin)
        LoanDisbursementService.disburse(loan, enqueue=False, disbursed_by=self.admin,
                                         disbursement_date=date(2026, 1, 31).isoformat())
        loan.refresh_from_db()
        return loan

    def _old_loan(self):
        # 10,000 at 30% → owes 13,000; fees withheld from its payout.
        return self._disburse(LoanApplication.objects.create(
            applicant=self.member, loan_product=self.product, principal_amount=Decimal("10000")))

    def _topup(self, old, principal="20000", mode="full"):
        return LoanApplication.objects.create(topup_payoff_mode=mode, applicant=self.member, loan_product=self.product,
                                              principal_amount=Decimal(principal), topup_of=old)

    def test_topup_clears_old_loan_and_pays_the_difference(self):
        old = self._old_loan()
        new = self._topup(old)                                   # no "already has an active loan" error
        self.assertEqual(topup_service.payoff_for(new), Decimal("13000.00"))
        new = self._disburse(new)

        # 20,000 − 500 processing − 800 legal = 18,700; less the 13,000 cleared.
        self.assertEqual(new.base_disbursement_amount, Decimal("18700.00"))
        self.assertEqual(new.disbursement_amount, Decimal("5700.00"))
        self.assertEqual(new.topup_payoff, Decimal("13000.00"))
        self.assertEqual(new.loan_status, LoanApplication.LoanStatus.ACTIVE)
        self.assertEqual(new.total_repayment, Decimal("26000.00"))  # the borrower repays the new loan in full

        old.refresh_from_db()
        self.assertEqual(old.loan_status, LoanApplication.LoanStatus.CLOSED)
        self.assertEqual(old.outstanding_balance, Decimal("0.00"))
        self.assertFalse(old.repayment_schedule.filter(is_paid=False).exists())

        from finance.models.general_ledger import GeneralLedger
        payout = GeneralLedger.objects.get(loan_application=new,
                                           transaction_type=GeneralLedger.TransactionType.DISBURSEMENT)
        self.assertEqual(payout.amount, Decimal("5700.00"))
        self.assertTrue(new.audit_logs.filter(event_type="topped_up").exists())
        self.assertTrue(old.audit_logs.filter(event_type="topped_up").exists())

    def test_topup_message_and_switches(self):
        from unittest import mock

        from django.db import connection
        from loans.tasks.disbursement_notification import send_disbursement_sms_task
        from notifications.services.template_loader import load_notification_templates
        from settings.models.notification_event_preference import NotificationEventPreference

        old = self._old_loan()
        new = self._disburse(self._topup(old))
        with mock.patch("loans.tasks.disbursement_notification.NotificationDispatcher") as dispatcher:
            send_disbursement_sms_task.run(tenant_schema=connection.schema_name, loan_id=new.pk, success=True)
        sent = dispatcher.return_value.trigger.call_args.kwargs
        self.assertEqual(sent["event"], "loan_topup")
        sms = load_notification_templates("loan_topup", sent["context"])[1]
        self.assertIn(f"13,000.0 cleared loan {old.application_ref}", sms)
        self.assertIn("5,700.0 has been sent to you", sms)

        # A lender with disbursement SMS off doesn't start sending top-up SMS.
        NotificationEventPreference.objects.filter(event_key="loan_topup").delete()
        NotificationEventPreference.objects.update_or_create(
            event_key="loan_disbursement", defaults={"sms_enabled": False})
        self.assertFalse(NotificationEventPreference.for_event("loan_topup").sms_enabled)

    def test_repayment_before_payout_reaches_the_borrower(self):
        old = self._old_loan()
        new = self._topup(old)
        first = old.repayment_schedule.order_by("installment_number").first()
        first.amount_paid, first.is_paid = first.amount_due, True   # 3,250 paid
        first.save()
        new = self._disburse(new)
        self.assertEqual(new.topup_payoff, Decimal("9750.00"))
        self.assertEqual(new.disbursement_amount, Decimal("8950.00"))

    def test_refused_when_the_old_balance_swallows_the_payout(self):
        old = self._old_loan()
        new = self._topup(old, principal="14000")                # pays out 12,940 < 13,000 owed
        LoanApprovalService.approve(new, approved_by=self.admin)
        with self.assertRaises(ValidationError):
            LoanDisbursementService.disburse(new, enqueue=False, disbursed_by=self.admin)
        old.refresh_from_db()
        self.assertEqual(old.loan_status, LoanApplication.LoanStatus.ACTIVE)

    def test_application_checks(self):
        old = self._old_loan()
        with self.assertRaises(ValidationError):                 # not more than what's owed
            topup_service.validate_application(old, self.member, Decimal("13000"), mode="full")
        topup_service.validate_application(old, self.member, Decimal("20000"))
        self._topup(old)
        with self.assertRaises(ValidationError):                 # one top-up in progress at a time
            topup_service.validate_application(old, self.member, Decimal("20000"))
        with self.assertRaises(ValidationError):                 # staff only
            topup_service.validate_application(old, self.member, Decimal("20000"),
                                               created_by=self.member.tenant_user)

    def test_books_clear_the_old_loan(self):
        LedgerSettings.objects.create(pk=1, enabled=True)
        acc.seed_chart_of_accounts()
        old = self._old_loan()
        new = self._disburse(self._topup(old))
        self.assertEqual(acc._account_balance(acc.PRINCIPAL, loan=old), Decimal("0.00"))
        self.assertEqual(acc._account_balance(acc.PRINCIPAL, loan=new), Decimal("20000.00"))
        # The old loan's unpaid interest is earned out of the top-up; the new loan's fees as usual.
        self.assertEqual(acc._account_balance(acc.INTEREST, loan=old), Decimal("-3000.00"))
        self.assertEqual(acc._account_balance(acc.FEE, loan=new), Decimal("-1300.00"))

    def test_new_application_keeps_the_old_terms(self):
        from loans.api.serializers.add_loan_serializer import AddLoanApplicationSerializer
        old = LoanApplication.objects.create(applicant=self.member, loan_product=self.product,
                                             principal_amount=Decimal("10000"), interest_rate=Decimal("25.00"))
        old = self._disburse(old)
        self.member.is_activated = True
        self.member.save(update_fields=["is_activated"])
        ser = AddLoanApplicationSerializer(data={
            "applicant": self.member.pk, "loan_product": self.product.pk, "principal_amount": "20000",
            "topup_of": old.pk,
        })
        self.assertTrue(ser.is_valid(), ser.errors)
        self.assertEqual(ser.validated_data["interest_rate"], Decimal("25.00"))
        self.assertEqual(ser.validated_data["topup_of"], old)

    def test_old_loans_future_instalments_are_not_left_due(self):
        from settings.utils import tenant_localdate
        old = LoanApplication.objects.create(applicant=self.member, loan_product=self.product,
                                             principal_amount=Decimal("10000"))
        LoanApprovalService.approve(old, approved_by=self.admin)
        LoanDisbursementService.disburse(old, enqueue=False, disbursed_by=self.admin,
                                         disbursement_date=tenant_localdate().isoformat())
        self._disburse(self._topup(old))
        future = old.repayment_schedule.filter(due_date__gt=tenant_localdate())
        self.assertTrue(future.exists())
        # Refinanced into the top-up: they ask for nothing more, so Collection Rate won't count them unpaid.
        for row in future:
            self.assertEqual(row.amount_due, row.amount_paid)
            self.assertTrue(row.is_paid)

    def _current_loan(self):
        """10,000 disbursed today: 13,000 owed, none of it due yet."""
        from settings.utils import tenant_localdate
        old = LoanApplication.objects.create(applicant=self.member, loan_product=self.product,
                                             principal_amount=Decimal("10000"))
        LoanApprovalService.approve(old, approved_by=self.admin)
        LoanDisbursementService.disburse(old, enqueue=False, disbursed_by=self.admin,
                                         disbursement_date=tenant_localdate().isoformat())
        old.refresh_from_db()
        return old

    def test_principal_mode_waives_interest_not_yet_due(self):
        LedgerSettings.objects.create(pk=1, enabled=True)
        acc.seed_chart_of_accounts()
        old = self._current_loan()
        new = self._disburse(self._topup(old, mode="principal"))
        self.assertEqual(new.topup_payoff, Decimal("10000.00"))
        self.assertEqual(new.disbursement_amount, Decimal("8700.00"))    # 18,700 - 10,000
        self.assertEqual(acc._account_balance(acc.PRINCIPAL, loan=old), Decimal("0.00"))
        self.assertEqual(acc._account_balance(acc.INTEREST, loan=old), Decimal("0.00"))

    def test_arrears_mode_adds_arrears(self):
        from datetime import timedelta
        from settings.utils import tenant_localdate
        old = self._current_loan()
        self.assertEqual(topup_service.old_balance(old, "principal"), Decimal("10000.00"))
        first = old.repayment_schedule.order_by("installment_number").first()
        first.due_date = tenant_localdate() - timedelta(days=1)
        first.save()
        self.assertEqual(topup_service.old_balance(old, "arrears"), Decimal("10000.00") + first.amount_due
                         - old.repayment_schedule.get(pk=first.pk).principal_due)
        self.assertEqual(topup_service.old_balance(old, "principal"), Decimal("10000.00"))

    def test_town_credit_figures(self):
        """140,000 less 66,619 principal, CRB 200, processing 7,000, NTSA 5,000 = 61,181."""
        from members.models.member import Member
        Member.objects.filter(pk=self.member.pk).update(loan_limit=Decimal("500000"))
        self.member.refresh_from_db()
        product = LoanProduct.objects.create(
            name="Tuk", interest_rate=Decimal("6.00"), loan_duration=28, installment_frequency=7,
            loan_type=LoanProduct.LoanType.INSTALLMENT, max_amount=Decimal("350000"), min_amount=Decimal("100"),
            minimum_credit_score=0, processing_fee=Decimal("0"), legal_fee_rate=Decimal("0"))
        FinancialSettings.objects.filter(id=1).update(processing_fee_enabled=False, legal_fee_enabled=False)
        self.product = product
        old = LoanApplication.objects.create(applicant=self.member, loan_product=product,
                                             principal_amount=Decimal("66619"))
        LoanApprovalService.approve(old, approved_by=self.admin)
        from settings.utils import tenant_localdate
        LoanDisbursementService.disburse(old, enqueue=False, disbursed_by=self.admin,
                                         disbursement_date=tenant_localdate().isoformat())
        new = self._topup(old, principal="140000", mode="principal")
        new.extra_fees = [{"name": n, "type": "fixed", "value": v, "deduct": True}
                          for n, v in (("CRB", "200"), ("Processing", "7000"), ("NTSA", "5000"))]
        new.save()
        new = self._disburse(new)
        self.assertEqual(new.disbursement_amount, Decimal("61181.00"))

    def test_needs_the_topup_permission(self):
        from types import SimpleNamespace
        from loans.api.serializers.add_loan_serializer import AddLoanApplicationSerializer
        from tenant_accounts.models.tenant_user import TenantUser
        from tenant_accounts.policy.role_policy import ROLE_PERMISSION_DEFAULTS
        old = self._current_loan()
        self.member.is_activated = True
        self.member.save(update_fields=["is_activated"])

        def check(me):
            ser = AddLoanApplicationSerializer(
                data={"applicant": self.member.pk, "loan_product": self.product.pk,
                      "principal_amount": "20000", "topup_of": old.pk},
                context={"request": SimpleNamespace(tenant_user=me, user=None)})
            return ser.is_valid(), ser.errors

        staff = TenantUser(role="credit_admin", permissions={"loans": ["view", "add"]})
        ok, errors = check(staff)
        self.assertFalse(ok)
        self.assertIn("topup_of", errors)
        self.assertFalse(check(None)[0])
        staff.permissions = {"loans": ["view", "add", "topup"]}
        self.assertTrue(check(staff)[0], check(staff)[1])
        self.assertTrue(check(self.admin)[0])                    # a business admin always can
        for role, perms in ROLE_PERMISSION_DEFAULTS.items():
            if role != "business_admin":
                self.assertNotIn("topup", perms.get("loans", []), role)

    def test_an_edit_cannot_change_the_topup(self):
        from loans.api.serializers.add_loan_serializer import AddLoanApplicationSerializer
        old = self._current_loan()
        new = self._topup(old, mode="full")
        self.member.is_activated = True
        self.member.save(update_fields=["is_activated"])
        ser = AddLoanApplicationSerializer(new, partial=True, data={
            "applicant": self.member.pk, "loan_product": self.product.pk, "principal_amount": "21000",
            "topup_of": None, "topup_payoff_mode": "principal"})
        self.assertTrue(ser.is_valid(), ser.errors)
        self.assertNotIn("topup_of", ser.validated_data)
        self.assertNotIn("topup_payoff_mode", ser.validated_data)
