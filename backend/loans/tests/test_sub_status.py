"""
Loan sub-statuses (loans.LoanSubStatus): a lender's own labels under the fixed
statuses — "Legal", "Collateral Sold" under Defaulted (written off),
"Restructured" under Closed.

They label a loan without changing how it behaves; a sub-status that no longer
fits the loan's status is cleared; write-off, rollover and collateral sale can
set one; staff need loans.change_sub_status; lenders with none see no change.
"""
import json
from decimal import Decimal
from unittest import mock

from django.core.exceptions import ValidationError
from django.db import connection
from django.test import Client
from rest_framework_simplejwt.tokens import RefreshToken

from loans.models import LoanAuditLog, LoanCollateral, LoanSubStatus
from loans.models.action_approval import ActionApproval
from loans.models.loan_application import LoanApplication
from loans.services import collateral_sale
from loans.services import sub_status as subs
from loans.services.write_off_service import write_off
from loans.tests.test_accounting import _LoanFixture
from settings.utils import tenant_localdate

D = Decimal
S = LoanApplication.LoanStatus
G = LoanSubStatus.Group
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
        from settings.models.governance_settings import GovernanceSettings
        GovernanceSettings.objects.update_or_create(id=1, defaults={"allow_multiple_active_loans": True})
        self.loan = self._disbursed_loan("10000")
        self.defaulted = LoanSubStatus.objects.create(name="Defaulted", group=G.WRITTEN_OFF)
        self.legal = LoanSubStatus.objects.create(name="Legal", group=G.WRITTEN_OFF, colour="red")
        self.promise = LoanSubStatus.objects.create(name="Promised to pay", group=G.ACTIVE, colour="amber")

    def _call(self, user, method, path, data=None):
        refresh = RefreshToken.for_user(user.user)
        refresh["schema"] = connection.schema_name
        body = {} if method in ("get", "delete") else {"data": json.dumps(data or {}),
                                                       "content_type": "application/json"}
        return getattr(Client(), method)(
            f"/api/v1/{path}", **body,
            HTTP_AUTHORIZATION=f"Bearer {refresh.access_token}", HTTP_X_TENANT=connection.schema_name,
            HTTP_HOST="localhost", HTTP_X_FORWARDED_PROTO="https",
        )


class SubStatusRuleTests(_Fixture):

    def test_set_and_change_is_audited(self):
        subs.set_sub_status(self.loan, self.promise, performed_by="admin", note="Will pay Friday")
        self.loan.refresh_from_db()
        self.assertEqual(self.loan.effective_sub_status, self.promise)
        self.assertEqual(self.loan.sub_status_set_on, tenant_localdate())
        log = self.loan.audit_logs.filter(event_type=LoanAuditLog.EventType.STATUS_CHANGED).first()
        self.assertIn("Promised to pay", log.description)
        self.assertIn("Will pay Friday", log.description)
        subs.set_sub_status(self.loan, None, performed_by="admin")
        self.loan.refresh_from_db()
        self.assertIsNone(self.loan.sub_status)

    def test_must_belong_to_the_loans_status(self):
        with self.assertRaises(ValidationError):
            subs.set_sub_status(self.loan, self.legal)        # Legal is a Defaulted sub-status; loan is active
        pending = LoanApplication.objects.create(applicant=self.member, loan_product=self.product,
                                                 principal_amount=D("5000"))
        with self.assertRaises(ValidationError):
            subs.set_sub_status(pending, self.promise)         # pending loans take none

    def test_switched_off_cannot_be_set(self):
        self.promise.is_active = False
        self.promise.save()
        with self.assertRaises(ValidationError):
            subs.set_sub_status(self.loan, self.promise)

    def test_cleared_when_the_status_changes(self):
        subs.set_sub_status(self.loan, self.promise)
        write_off(self.loan, reason="Absconded", performed_by="admin")
        self.loan.refresh_from_db()
        self.assertIsNone(self.loan.sub_status)
        self.assertTrue(self.loan.audit_logs.filter(description__contains="'Promised to pay' cleared").exists())

    def test_queryset_update_left_over_is_ignored(self):
        """Status changes made with .update() skip save(); the leftover sub-status doesn't count."""
        subs.set_sub_status(self.loan, self.promise)
        LoanApplication.objects.filter(pk=self.loan.pk).update(loan_status=S.CLOSED)
        self.loan.refresh_from_db()
        self.assertIsNone(self.loan.effective_sub_status)
        self.assertEqual(subs.usage(), {})
        self.assertFalse(subs.filter_loans(LoanApplication.objects.all(), self.promise.pk).exists())

    def test_engine_ignores_sub_status(self):
        """A sub-status doesn't change the balance, overdue state or schedule."""
        self.loan.recalculate_outstanding_balance()
        before = (self.loan.outstanding_balance, self.loan.is_overdue, self.loan.loan_status)
        subs.set_sub_status(self.loan, self.promise)
        self.loan.refresh_from_db()
        self.loan.recalculate_outstanding_balance()
        self.assertEqual((self.loan.outstanding_balance, self.loan.is_overdue, self.loan.loan_status), before)

    def test_usage_and_filter(self):
        other = self._disbursed_loan("8000")
        write_off(self.loan, reason="Court", performed_by="admin", sub_status=self.legal)
        used = subs.usage()
        self.assertEqual(used[self.legal.pk]["loans"], 1)
        qs = LoanApplication.objects.all()
        self.assertEqual(list(subs.filter_loans(qs, self.legal.pk)), [self.loan])
        self.assertIn(other, list(subs.filter_loans(qs, "none")))
        self.assertNotIn(self.loan, list(subs.filter_loans(qs, "none")))


class AutomaticTests(_Fixture):

    def test_write_off_with_sub_status(self):
        loan = write_off(self.loan, reason="Court case filed", performed_by="admin", sub_status=self.legal.pk)
        self.assertEqual(loan.loan_status, S.WRITTEN_OFF)
        self.assertEqual(loan.effective_sub_status, self.legal)

    def test_write_off_refuses_a_wrong_group_before_writing_off(self):
        with self.assertRaises(ValidationError):
            write_off(self.loan, reason="x", performed_by="admin", sub_status=self.promise)
        self.loan.refresh_from_db()
        self.assertEqual(self.loan.loan_status, S.ACTIVE)

    def test_rollover_sets_restructured(self):
        from loans.services.rollover_service import LoanRolloverService
        restructured = LoanSubStatus.objects.create(name="Restructured", group=G.CLOSED, auto_apply="rollover")
        self.member.rollover_eligible = True
        self.member.save(update_fields=["rollover_eligible"])
        LoanRolloverService.rollover(self.loan, performed_by="admin")
        self.loan.refresh_from_db()
        self.assertEqual(self.loan.loan_status, S.CLOSED)
        self.assertEqual(self.loan.effective_sub_status, restructured)

    def test_collateral_sale_sets_collateral_sold(self):
        sold = LoanSubStatus.objects.create(name="Collateral Sold", group=G.WRITTEN_OFF, auto_apply="collateral_sale")
        self.product.collateral_type = "electronics"
        self.product.save(update_fields=["collateral_type"])
        item = LoanCollateral.objects.create(loan=self.loan, type="electronics", name="TV", valuation=D("30000"),
                                             market_value=D("1000"))
        first = self.loan.repayment_schedule.order_by("due_date").first()
        from datetime import timedelta
        first.due_date = tenant_localdate() - timedelta(days=10)
        first.save(update_fields=["due_date"])
        collateral_sale.sell(item, sold_on=tenant_localdate(), sale_price="2000", write_off_shortfall=True)
        self.loan.refresh_from_db()
        self.assertEqual(self.loan.loan_status, S.WRITTEN_OFF)
        self.assertEqual(self.loan.effective_sub_status, sold)

    def test_nothing_automatic_without_a_sub_status(self):
        loan = subs.auto_apply(self.loan, "rollover")
        self.assertIsNone(loan.sub_status)


class ApiTests(_Fixture):

    def setUp(self):
        super().setUp()
        from tenant_accounts.models.tenant_user import TenantUser
        from tenant_accounts.policy.role_policy import get_role_permission_defaults
        from branch.utils import get_or_create_main_branch
        self.officer = TenantUser.objects.create_loan_officer(
            first_name="Lo", last_name="Officer", phone_number="+254700000095",
            email="officer@example.com", password="TestPass123!",
        )
        self.officer.permissions = get_role_permission_defaults("loan_officer")
        self.officer.save(update_fields=["permissions"])
        branch = get_or_create_main_branch()
        for tu in (self.officer, self.member.tenant_user):
            tu.branch = branch
            tu.save(update_fields=["branch"])
        self.loan.assigned_officer, self.loan.branch = self.officer, branch
        self.loan.save(update_fields=["assigned_officer", "branch"])

    def test_admin_manages_officer_cannot(self):
        r = self._call(self.admin, "post", "loans/sub-statuses/", {"name": "Fraud", "group": "written_off",
                                                                     "colour": "pink"})
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(self._call(self.officer, "post", "loans/sub-statuses/",
                                    {"name": "X", "group": "active", "colour": "red"}).status_code, 403)
        r = self._call(self.officer, "get", "loans/sub-statuses/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual({s["name"] for s in r.json()["results"]}, {"Defaulted", "Legal", "Promised to pay", "Fraud"})

    def test_duplicate_names_and_bad_auto_apply_refused(self):
        r = self._call(self.admin, "post", "loans/sub-statuses/", {"name": "legal", "group": "written_off",
                                                                     "colour": "red"})
        self.assertEqual(r.status_code, 400)
        r = self._call(self.admin, "post", "loans/sub-statuses/", {"name": "Rolled", "group": "active",
                                                                     "colour": "red", "auto_apply": "rollover"})
        self.assertEqual(r.status_code, 400)

    def test_cannot_delete_used_one(self):
        write_off(self.loan, reason="Court", performed_by="admin", sub_status=self.legal)
        r = self._call(self.admin, "delete", f"loans/sub-statuses/{self.legal.pk}/")
        self.assertEqual(r.status_code, 400)
        r = self._call(self.admin, "patch", f"loans/sub-statuses/{self.legal.pk}/", {"is_active": False})
        self.assertEqual(r.status_code, 200)
        r = self._call(self.admin, "delete", f"loans/sub-statuses/{self.promise.pk}/")
        self.assertEqual(r.status_code, 204)

    def test_set_on_loan_needs_permission(self):
        path = f"loans/loan-applications/{self.loan.pk}/sub-status/"
        self.assertEqual(self._call(self.officer, "post", path, {"sub_status": self.promise.pk}).status_code, 403)
        perms = dict(self.officer.permissions)
        perms["loans"] = sorted(set(perms["loans"]) | {"change_sub_status"})
        self.officer.permissions = perms
        self.officer.save(update_fields=["permissions"])
        r = self._call(self.officer, "post", path, {"sub_status": self.promise.pk, "note": "Promise for Friday"})
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()["sub_status"]["name"], "Promised to pay")
        r = self._call(self.officer, "post", path, {"sub_status": self.legal.pk})
        self.assertEqual(r.status_code, 400)

    def test_list_and_detail_show_it_and_filter(self):
        write_off(self.loan, reason="Court", performed_by="admin", sub_status=self.legal)
        r = self._call(self.admin, "get", f"loans/loan-applications/{self.loan.pk}/")
        self.assertEqual(r.json()["sub_status"]["name"], "Legal")
        r = self._call(self.admin, "get", f"loans/loan-applications/?sub_status={self.legal.pk}")
        rows = r.json() if isinstance(r.json(), list) else r.json()["results"]
        self.assertEqual([x["id"] for x in rows], [self.loan.pk])
        self.assertEqual(rows[0]["sub_status"]["name"], "Legal")

    def test_mark_defaulted_through_write_off_held_for_approval(self):
        from settings.models.governance_settings import GovernanceSettings
        GovernanceSettings.objects.update_or_create(id=1, defaults={
            "approval_required_actions": [ActionApproval.Kind.WRITE_OFF.value]})
        perms = dict(self.officer.permissions)
        perms["loans"] = sorted(set(perms["loans"]) | {"write_off"})
        self.officer.permissions = perms
        self.officer.save(update_fields=["permissions"])
        r = self._call(self.officer, "post", f"loans/loan-applications/{self.loan.pk}/write-off/",
                       {"reason": "Court case", "sub_status": self.legal.pk})
        self.assertEqual(r.status_code, 202, r.content)
        approval = ActionApproval.objects.get(kind=ActionApproval.Kind.WRITE_OFF)
        self.assertIn("as Legal", approval.summary)
        r = self._call(self.admin, "post", f"loans/action-approvals/{approval.pk}/approve/")
        self.assertEqual(r.status_code, 200, r.content)
        self.loan.refresh_from_db()
        self.assertEqual((self.loan.loan_status, self.loan.effective_sub_status), (S.WRITTEN_OFF, self.legal))

    def test_write_off_refuses_open_sub_status(self):
        r = self._call(self.admin, "post", f"loans/loan-applications/{self.loan.pk}/write-off/",
                       {"reason": "x", "sub_status": self.promise.pk})
        self.assertEqual(r.status_code, 400)


class NoSubStatusesTests(_LoanFixture):
    """A lender who never adds one: nothing changes."""

    def test_loans_show_none(self):
        loan = self._disbursed_loan("10000")
        write_off(loan, reason="Absconded", performed_by="admin")
        loan.refresh_from_db()
        self.assertIsNone(loan.effective_sub_status)
        self.assertEqual(subs.usage(), {})
