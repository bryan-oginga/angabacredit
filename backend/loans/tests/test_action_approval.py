# loans/tests/test_action_approval.py
"""
Maker-checker on write-offs, charges, cash disbursements, collateral release
and limit changes: when the organisation lists an action in
approval_required_actions, a loan officer's attempt is held and nothing
changes until someone with loans.verify_actions approves it.
"""
import json
from decimal import Decimal

from django.db import connection
from django.test import Client
from rest_framework_simplejwt.tokens import RefreshToken

from loans.models.action_approval import ActionApproval
from loans.models.loan_application import LoanApplication
from loans.models.loan_collateral import LoanCollateral
from loans.services.approval_service import LoanApprovalService
from loans.tests.test_accounting import _LoanFixture
from settings.models.governance_settings import GovernanceSettings

D = Decimal
Kind = ActionApproval.Kind


class ActionApprovalTests(_LoanFixture):

    def setUp(self):
        super().setUp()
        from tenant_accounts.models.tenant_user import TenantUser
        from tenant_accounts.policy.role_policy import get_role_permission_defaults
        self.officer = TenantUser.objects.create_loan_officer(
            first_name="Lo", last_name="Officer", phone_number="+254700000095",
            email="officer@example.com", password="TestPass123!",
        )
        perms = get_role_permission_defaults("loan_officer")
        perms["loans"] = sorted(set(perms["loans"]) | {"write_off", "charge", "disburse", "waive_penalty"})
        self.officer.permissions = perms
        self.officer.save(update_fields=["permissions"])
        # One branch for the officer, the client and their loans (branch scoping).
        from branch.utils import get_or_create_main_branch
        self.branch = get_or_create_main_branch()
        for tu in (self.officer, self.member.tenant_user):
            tu.branch = self.branch
            tu.save(update_fields=["branch"])
        self.loan = self._disbursed_loan("10000")
        self.loan.assigned_officer = self.officer
        self.loan.branch = self.branch
        self.loan.save(update_fields=["assigned_officer", "branch"])
        GovernanceSettings.objects.update_or_create(id=1, defaults={
            "approval_required_actions": [k.value for k in Kind], "allow_multiple_active_loans": True})


    def _call(self, user, method, path, data=None):
        refresh = RefreshToken.for_user(user.user)
        refresh["schema"] = connection.schema_name
        body = {} if method == "get" else {"data": json.dumps(data or {}), "content_type": "application/json"}
        return getattr(Client(), method)(
            f"/api/v1/{path}", **body,
            HTTP_AUTHORIZATION=f"Bearer {refresh.access_token}", HTTP_X_TENANT=connection.schema_name,
            HTTP_HOST="localhost", HTTP_X_FORWARDED_PROTO="https",
        )

    def _approve(self, approval, user=None):
        return self._call(user or self.admin, "post", f"loans/action-approvals/{approval.pk}/approve/")

    def test_write_off_held_then_approved(self):
        r = self._call(self.officer, "post", f"loans/loan-applications/{self.loan.pk}/write-off/", {"reason": "Absconded"})
        self.assertEqual(r.status_code, 202, r.content)
        self.loan.refresh_from_db()
        self.assertNotEqual(self.loan.loan_status, LoanApplication.LoanStatus.WRITTEN_OFF)
        approval = ActionApproval.objects.get(kind=Kind.WRITE_OFF)

        self.assertEqual(self._approve(approval, self.officer).status_code, 403)   # no verify right
        r = self._approve(approval)
        self.assertEqual(r.status_code, 200, r.content)
        self.loan.refresh_from_db()
        self.assertEqual(self.loan.loan_status, LoanApplication.LoanStatus.WRITTEN_OFF)
        approval.refresh_from_db()
        self.assertEqual(approval.status, ActionApproval.Status.APPROVED)
        self.assertEqual(self._approve(approval).status_code, 400)                  # only once

    def test_charge_held_and_rejected(self):
        before = self.loan.outstanding_balance
        r = self._call(self.officer, "post", f"loans/loan-applications/{self.loan.pk}/charges/",
                       {"kind": "fee", "amount": "500", "reason": "Visit"})
        self.assertEqual(r.status_code, 202, r.content)
        approval = ActionApproval.objects.get(kind=Kind.CHARGE)
        self.assertEqual(approval.amount, D("500"))
        r = self._call(self.admin, "post", f"loans/action-approvals/{approval.pk}/reject/", {"reason": "No visit made"})
        self.assertEqual(r.status_code, 200, r.content)
        self.loan.refresh_from_db()
        self.assertEqual(self.loan.outstanding_balance, before)

    def test_charge_approved_adds_it(self):
        before = self.loan.outstanding_balance
        self._call(self.officer, "post", f"loans/loan-applications/{self.loan.pk}/charges/",
                   {"kind": "fee", "amount": "500", "reason": "Visit"})
        r = self._approve(ActionApproval.objects.get(kind=Kind.CHARGE))
        self.assertEqual(r.status_code, 200, r.content)
        self.loan.refresh_from_db()
        self.assertEqual(self.loan.outstanding_balance, before + D("500"))

    def test_admin_goes_straight_through_and_unlisted_actions_are_direct(self):
        r = self._call(self.admin, "post", f"loans/loan-applications/{self.loan.pk}/charges/",
                       {"kind": "fee", "amount": "100", "reason": "Admin"})
        self.assertEqual(r.status_code, 201, r.content)
        GovernanceSettings.objects.filter(id=1).update(approval_required_actions=[])
        r = self._call(self.officer, "post", f"loans/loan-applications/{self.loan.pk}/charges/",
                       {"kind": "fee", "amount": "100", "reason": "Officer"})
        self.assertEqual(r.status_code, 201, r.content)
        self.assertFalse(ActionApproval.objects.exists())

    def test_rollover_held_then_approved(self):
        from settings.models.financial_settings import FinancialSettings
        FinancialSettings.objects.update_or_create(id=1, defaults={"rollover_enabled": True})
        self.member.rollover_eligible = True
        self.member.save(update_fields=["rollover_eligible"])
        self.officer.permissions["loans"] = sorted(set(self.officer.permissions["loans"]) | {"rollover"})
        self.officer.save(update_fields=["permissions"])

        r = self._call(self.officer, "post", "loans/loan-applications/rollover/",
                       {"loan_id": self.loan.pk, "notes": "Harvest delayed"})
        self.assertEqual(r.status_code, 202, r.content)
        self.loan.refresh_from_db()
        self.assertEqual(self.loan.loan_status, LoanApplication.LoanStatus.ACTIVE)   # nothing changed yet
        approval = ActionApproval.objects.get(kind=Kind.ROLLOVER)

        r = self._approve(approval)
        self.assertEqual(r.status_code, 200, r.content)
        self.loan.refresh_from_db()
        self.assertNotEqual(self.loan.loan_status, LoanApplication.LoanStatus.ACTIVE)
        self.assertTrue(LoanApplication.objects.filter(rolled_over_from=self.loan).exists())

    def test_manual_disbursement_held(self):
        loan = LoanApplication.objects.create(applicant=self.member, loan_product=self.product,
                                              principal_amount=D("5000"), assigned_officer=self.officer,
                                              branch=self.branch)
        LoanApprovalService.approve(loan, approved_by=self.admin)
        r = self._call(self.officer, "patch", f"loans/loan-applications/{loan.pk}/disburse/",
                       {"disbursement_method": "manual", "payment_reference": "CASH-9"})
        self.assertEqual(r.status_code, 202, r.content)
        loan.refresh_from_db()
        self.assertEqual(loan.loan_status, LoanApplication.LoanStatus.APPROVED)
        r = self._approve(ActionApproval.objects.get(kind=Kind.MANUAL_DISBURSEMENT))
        self.assertEqual(r.status_code, 200, r.content)
        loan.refresh_from_db()
        self.assertIn(loan.loan_status, (LoanApplication.LoanStatus.DISBURSED, LoanApplication.LoanStatus.ACTIVE))

    def test_collateral_release_held(self):
        item = LoanCollateral.objects.create(loan=self.loan, name="Logbook KDA 1", custody=LoanCollateral.Custody.HELD)
        r = self._call(self.officer, "patch", f"loans/loan-applications/{self.loan.pk}/collateral/{item.pk}/",
                       {"custody": "released"})
        self.assertEqual(r.status_code, 202, r.content)
        item.refresh_from_db()
        self.assertEqual(item.custody, LoanCollateral.Custody.HELD)
        r = self._approve(ActionApproval.objects.get(kind=Kind.COLLATERAL_RELEASE))
        self.assertEqual(r.status_code, 200, r.content)
        item.refresh_from_db()
        self.assertEqual(item.custody, LoanCollateral.Custody.RELEASED)

    def test_limit_change_split_from_the_rest_of_the_edit(self):
        r = self._call(self.officer, "patch", f"members/{self.member.pk}/", {"loan_limit": "5000000", "town": "Thika"})
        self.assertEqual(r.status_code, 200, r.content)
        self.assertTrue(r.json()["pending_approval"])
        self.member.refresh_from_db()
        self.assertEqual(self.member.town, "Thika")                       # the rest saved
        self.assertEqual(self.member.loan_limit, D("1000000.00"))        # limit held
        r = self._approve(ActionApproval.objects.get(kind=Kind.LIMIT_CHANGE))
        self.assertEqual(r.status_code, 200, r.content)
        self.member.refresh_from_db()
        self.assertEqual(self.member.loan_limit, D("5000000.00"))

    def test_counts_and_list(self):
        self._call(self.officer, "post", f"loans/loan-applications/{self.loan.pk}/write-off/", {"reason": "x"})
        r = self._call(self.admin, "get", "loans/approvals/counts/")
        self.assertEqual(r.json()["actions"], 1)
        r = self._call(self.officer, "get", "loans/action-approvals/")
        rows = r.json().get("results", r.json())
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["kind"], "write_off")
