"""Fixes from Mint Mine's go-live test (11 Dec 2026)."""
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest import mock

from django.core.exceptions import ValidationError
from rest_framework.test import APIRequestFactory, force_authenticate

from analytics.services.dashboard_overview import DashboardOverview
from finance.models.accounting import JournalEntry
from finance.models.general_ledger import GeneralLedger
from finance.services import accounting_service as acc
from lendpoint.common.scoping import scope_to_branch
from loans.api.permissions.loan_permissions import CanViewLoan
from loans.models.loan_application import LoanApplication
from loans.models.repayment_schedule import LoanRepaymentSchedule
from loans.services.approval_service import LoanApprovalService
from loans.services.disbursement_correction import correct
from loans.services.disbursement_service import LoanDisbursementService
from loans.tests.test_accounting import _balance, _LoanFixture
from settings.utils import tenant_localdate

D = Decimal


class GoLiveTests(_LoanFixture):

    def _recorded(self, **kw):
        loan = LoanApplication.objects.create(applicant=self.member, loan_product=self.product,
                                              principal_amount=D("10000"))
        LoanApprovalService.approve(loan, approved_by=self.admin)
        LoanDisbursementService.disburse(loan, enqueue=False, disbursed_by=self.admin, **kw)
        loan.refresh_from_db()
        return loan

    def _entry(self, loan):
        return GeneralLedger.objects.get(loan_application=loan, transaction_type="DISBURSEMENT")

    def test_officer_sees_unassigned_loans_of_clients_they_manage(self):
        from settings.models.tenant_features import TenantFeatures
        from tenant_accounts.models.tenant_user import TenantUser
        tf = TenantFeatures.for_tenant()
        tf.features = {**tf.features, "officer_assignment": True, "multi_branch": False}
        tf.save()
        mary, otto = (TenantUser.objects.create_loan_officer(
            first_name=n, last_name="O", phone_number=f"+25470000018{i}", email=f"{n}@example.com",
            password="TestPass123!") for i, n in enumerate(("mary", "otto")))
        loan = self._disbursed_loan()
        LoanApplication.objects.filter(pk=loan.pk).update(assigned_officer=None)
        self.member.account_manager = mary
        self.member.save(update_fields=["account_manager"])
        loan = LoanApplication.objects.get(pk=loan.pk)
        seen = lambda who: scope_to_branch(LoanApplication.objects.all(), who).count()
        opens = lambda who: CanViewLoan().has_object_permission(
            SimpleNamespace(user=SimpleNamespace(tenant_profile=who)), None, loan)
        self.assertEqual((seen(mary), seen(otto)), (1, 0))
        self.assertEqual((opens(mary), opens(otto)), (True, False))
        # Ledger paths too.
        ledger = lambda who: scope_to_branch(GeneralLedger.objects.all(), who, "loan_application__branch",
                                             "loan_application__assigned_officer").count()
        self.assertEqual((ledger(mary), ledger(otto)), (1, 0))
        # Assigned to someone else: no longer hers.
        LoanApplication.objects.filter(pk=loan.pk).update(assigned_officer=otto)
        self.assertEqual((seen(mary), seen(otto)), (0, 1))

    def test_due_today_ignores_a_penalty_row(self):
        loan = self._disbursed_loan()
        today = tenant_localdate()
        LoanRepaymentSchedule.objects.create(
            loan=loan, installment_number=99, due_date=today, amount_due=0, penalty_amount=D("200"),
            row_type="penalty")
        stats = DashboardOverview.get_today_stats()
        self.assertEqual((stats["today_due"], stats["today_due_count"]), (0, 0))
        row = loan.repayment_schedule.filter(row_type="installment").first()
        LoanRepaymentSchedule.objects.filter(pk=row.pk).update(due_date=today, amount_paid=D("500"))
        stats = DashboardOverview.get_today_stats()
        self.assertEqual((stats["today_due"], stats["today_due_count"]), (row.amount_due - 500, 1))

    def test_dashboard_overview_serializes(self):
        from analytics.api.views.dashboard_overview import DashboardOverviewView
        loan = self._disbursed_loan()
        loan.repayment_schedule.filter(installment_number=1).update(due_date=tenant_localdate() - timedelta(days=3))
        req = APIRequestFactory().get("/")
        force_authenticate(req, user=self.admin.user)
        res = DashboardOverviewView.as_view()(req)
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data["overdue_loans_count"], 1)
        self.assertEqual(res.data["clients_active"] + res.data["clients_inactive"], 1)

    def test_payout_code_and_method_reach_the_ledger(self):
        from loans.api.views.loan_transactions import _ledger_to_event
        loan = self._recorded(payment_reference="UL7LI4USJ3", payment_method="mpesa", payment_account="5600956002")
        event = _ledger_to_event(self._entry(loan))
        self.assertEqual((event["method"], event["reference"]), ("M-Pesa", "UL7LI4USJ3"))
        self.assertIn("5600956002", event["notes"])
        self.assertEqual(acc.cash_account_for(self._entry(loan)), acc.MPESA)

    def test_older_payouts_show_the_code_kept_on_the_loan(self):
        loan = self._recorded()
        entry = self._entry(loan)
        self.assertEqual(entry.payment_reference, loan.application_ref)     # no code was given
        LoanApplication.objects.filter(pk=loan.pk).update(disbursement_reference="ULAD55LVO0")
        self.assertEqual(self._entry(loan).payment_reference, "ULAD55LVO0")

    def test_correct_date_and_code(self):
        loan = self._recorded(payment_reference="WRONG1")
        due, owed = loan.due_date, loan.outstanding_balance
        day = tenant_localdate() - timedelta(days=2)
        loan = correct(loan, date=str(day), reference="UL7LI4USJ3", method="mpesa", account="5600956002",
                       reason="Entered late", corrected_by="Admin")
        loan.refresh_from_db()
        self.assertEqual(loan.due_date, due - timedelta(days=2))
        self.assertEqual(loan.outstanding_balance, owed)
        entry = self._entry(loan)
        from django.utils import timezone
        self.assertEqual(timezone.localtime(entry.transaction_date).date(), day)
        self.assertEqual(entry.payment_reference, "UL7LI4USJ3")
        with self.assertRaises(ValidationError):
            correct(loan, date=str(day), reason="again")            # nothing to change
        self._repay(loan, "500")
        with self.assertRaises(ValidationError):
            correct(loan, date=str(tenant_localdate()), reason="x")  # paid since
        correct(loan, reference="ULAD5SLVQC", reason="typo")         # the code still can

    def test_correction_moves_the_books(self):
        from finance.models.accounting import LedgerSettings
        acc.seed_chart_of_accounts()
        LedgerSettings.objects.create(pk=1, enabled=True)
        loan = self._recorded(payment_reference="A1")
        day = tenant_localdate() - timedelta(days=2)
        correct(loan, date=str(day), reason="late", method="mpesa")
        live = JournalEntry.objects.get(source_type="disbursement", is_reversed=False, reversal_of__isnull=True)
        self.assertEqual(live.date, day)
        self.assertEqual(_balance(acc.CASH), 0)
        self.assertEqual(_balance(acc.MPESA), D("-10000"))

    def test_loan_numbers_are_not_reused(self):
        loan = LoanApplication.objects.create(applicant=self.member, loan_product=self.product,
                                              principal_amount=D("10000"))
        first = loan.application_ref
        loan.delete()
        again = LoanApplication.objects.create(applicant=self.member, loan_product=self.product,
                                               principal_amount=D("10000"))
        self.assertEqual(int(again.application_ref[4:]), int(first[4:]) + 1)

    def test_backdated_approval(self):
        loan = LoanApplication.objects.create(applicant=self.member, loan_product=self.product,
                                              principal_amount=D("10000"))
        with self.assertRaises(ValidationError):
            LoanApprovalService.approve(loan, approval_date=str(tenant_localdate() + timedelta(days=1)))
        day = tenant_localdate() - timedelta(days=4)
        loan.refresh_from_db()
        LoanApprovalService.approve(loan, approval_date=str(day))
        loan.refresh_from_db()
        from django.utils import timezone
        self.assertEqual(timezone.localtime(loan.approval_date).date(), day)

    def test_penalty_note_agrees_with_the_at_maturity_rule(self):
        from loans.api.serializers.loan_detail_serializer import LoanApplicationDetailSerializer
        from loans.api.views.penalty_waiver import _summary
        loan = self._disbursed_loan()
        loan.penalty_waived, loan.maturity_action = True, "cycle"
        loan.save(update_fields=["penalty_waived", "maturity_action"])
        self.assertTrue(_summary(loan)["penalties_stopped"])
        p = loan.loan_product
        p.maturity_penalty_value, p.maturity_penalty_basis, p.maturity_penalty_daily = D("1"), "principal", True
        p.save()
        loan = LoanApplication.objects.get(pk=loan.pk)
        self.assertFalse(_summary(loan)["penalties_stopped"])
        self.assertIn("1% of the principal owed a day", LoanApplicationDetailSerializer().get_penalty_terms(loan))

    def test_mpesa_code_required(self):
        from loans.api.views.manual_repayment import ManualRepaymentAPIView
        from settings.models.governance_settings import GovernanceSettings
        loan = self._disbursed_loan()
        GovernanceSettings.objects.update_or_create(pk=1, defaults={"require_mpesa_code": True})

        def pay(**kw):
            req = APIRequestFactory().post("/", {"amount": "500", "payment_date": str(tenant_localdate()), **kw},
                                           format="json")
            force_authenticate(req, user=self.admin.user)
            return ManualRepaymentAPIView.as_view()(req, pk=loan.pk)
        self.assertEqual(pay(payment_method="mpesa").status_code, 400)
        self.assertEqual(pay(payment_method="cash").status_code, 200)
        self.assertEqual(pay(payment_method="mpesa", reference="ULA1").status_code, 200)

    def test_bulk_activation(self):
        from members.api.views.bulk_activate import BulkActivateMembersView
        self.member.legacy_position, self.member.is_kyc_verified = "closed", False
        self.member.save()

        def call(method="post", data=None):
            req = getattr(APIRequestFactory(), method)("/", data or {}, **({"format": "json"} if method == "post" else {}))
            force_authenticate(req, user=self.admin.user)
            return BulkActivateMembersView.as_view()(req).data
        self.assertEqual(call("get")["waiting"], 1)
        first = call()
        with mock.patch("members.tasks.activation_notification.send_activation_notifications.apply_async") as sms:
            second = call(data={"verify_kyc": True}) if first["blocked"] else first
        self.assertEqual(second["activated"], 1, second)
        sms.assert_not_called()
        self.assertEqual(call("get")["waiting"], 0)


class DashboardCardTests(_LoanFixture):
    """The list a dashboard card opens adds up to the card's figure."""

    def _get(self, view, **params):
        req = APIRequestFactory().get("/", params)
        force_authenticate(req, user=self.admin.user)
        res = view.as_view()(req)
        self.assertEqual(res.status_code, 200, res.data)
        return res.data

    def test_loan_cards_match_their_lists(self):
        from analytics.api.views.dashboard_overview import DashboardOverviewView
        from loans.api.views.loan_applications import LoanApplicationsListView

        today = tenant_localdate()
        loan = self._disbursed_loan()
        rows = list(loan.repayment_schedule.filter(row_type="installment").order_by("installment_number"))
        for row, days in zip(rows, (40, 0)):     # one 40 days late, the next due today, part paid
            LoanRepaymentSchedule.objects.filter(pk=row.pk).update(due_date=today - timedelta(days=days))
        LoanRepaymentSchedule.objects.filter(pk=rows[1].pk).update(amount_paid=D("500"))

        ov = self._get(DashboardOverviewView)
        self.assertEqual(ov["today"], today.isoformat())
        cards = lambda key: self._get(LoanApplicationsListView, card=key)
        total = lambda key, col: sum((D(str(r[col])) for r in cards(key)), D("0"))
        self.assertEqual(total("approved_today", "principal_amount"), D(ov["today_approved"]))
        self.assertEqual(total("due_today", "card_amount"), D(ov["today_due"]))
        self.assertEqual(total("running", "outstanding_balance"), D(ov["olb"]))
        self.assertEqual(total("overdue", "outstanding_balance"), D(ov["overdue_loans_balance"]))
        self.assertEqual(total("arrears", "card_amount"), D(ov["total_arrears"]))
        self.assertEqual(total("par30", "outstanding_balance"), D(ov["par30_amount"]))
        for key in ("approved_today", "due_today", "running", "overdue", "arrears", "par30"):
            self.assertEqual([r["id"] for r in cards(key)], [loan.pk], key)
        self.assertNotIn("card_amount", self._get(LoanApplicationsListView)[0])

        LoanRepaymentSchedule.objects.filter(loan=loan).update(due_date=today + timedelta(days=5))
        for key in ("due_today", "overdue", "arrears", "par30"):
            self.assertEqual(cards(key), [], key)
        LoanApplication.objects.filter(pk=loan.pk).update(loan_status="Written_Off")
        self.assertEqual(cards("running"), [])

    def test_reactivated_card_matches_its_list(self):
        from analytics.api.views.dashboard_overview import DashboardOverviewView
        from members.api.views.list_members import MemberListView
        self.assertEqual(self._get(MemberListView, reactivated="month")["count"], 0)
        with mock.patch("analytics.services.dashboard_cards.reactivated_this_month",
                        return_value={self.member.pk}):
            self.assertEqual(self._get(MemberListView, reactivated="month")["count"], 1)
            self.assertEqual(self._get(DashboardOverviewView)["clients_reactivated"], 1)
