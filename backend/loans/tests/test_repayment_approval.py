# loans/tests/test_repayment_approval.py
"""
Maker-checker on hand-recorded repayments: with require_repayment_approval on,
a loan officer's repayment is held (loan untouched) until an approver posts or
rejects it. Off (the default), nothing changes.
"""
import json
from decimal import Decimal

from django.db import connection
from django.test import Client
from rest_framework_simplejwt.tokens import RefreshToken

from finance.models.general_ledger import GeneralLedger
from loans.models.loan_audit_log import LoanAuditLog
from loans.models.pending_repayment import PendingRepayment
from loans.tests.test_reconciliation import _ReconFixture
from settings.models.governance_settings import GovernanceSettings
from settings.utils import tenant_localdate

D = Decimal


class RepaymentApprovalTests(_ReconFixture):

    def setUp(self):
        super().setUp()
        from tenant_accounts.models.tenant_user import TenantUser
        self.officer = TenantUser.objects.create_loan_officer(
            first_name="Lo", last_name="Officer", phone_number="+254700000095",
            email="officer@example.com", password="TestPass123!",
        )
        from tenant_accounts.policy.role_policy import get_role_permission_defaults
        self.officer.permissions = get_role_permission_defaults("loan_officer")   # as Add Staff does
        self.officer.save(update_fields=["permissions"])
        self.loan = self._disbursed_loan("10000")
        self.loan.assigned_officer = self.officer      # officer_assignment scopes officers to their loans
        self.loan.save(update_fields=["assigned_officer"])
        GovernanceSettings.objects.update_or_create(id=1, defaults={"require_repayment_approval": True})

    def _call(self, user, method, path, data=None):
        refresh = RefreshToken.for_user(user.user)
        refresh["schema"] = connection.schema_name
        body = {} if method == "get" else {"data": json.dumps(data or {}), "content_type": "application/json"}
        return getattr(Client(), method)(
            f"/api/v1/loans/{path}", **body,
            HTTP_AUTHORIZATION=f"Bearer {refresh.access_token}", HTTP_X_TENANT=connection.schema_name,
            HTTP_HOST="localhost", HTTP_X_FORWARDED_PROTO="https",
        )

    def _repay(self, user, amount="3000", reference="CASH-1"):
        return self._call(user, "post", f"loan-applications/{self.loan.pk}/repay/", {
            "amount": amount, "payment_date": str(tenant_localdate()),
            "payment_method": "cash", "reference": reference,
        })

    def _manual_ledger_rows(self):
        return GeneralLedger.objects.filter(
            loan_application=self.loan, transaction_type=GeneralLedger.TransactionType.MANUAL_REPAYMENT).count()

    def test_officer_repayment_is_held_until_approved(self):
        r = self._repay(self.officer)
        self.assertEqual(r.status_code, 202, r.content)
        self.assertTrue(r.json()["pending_approval"])
        self.assertEqual(self._paid(self.loan), D("0"))
        self.assertEqual(self._manual_ledger_rows(), 0)
        pending = PendingRepayment.objects.get()
        self.assertEqual(pending.submitted_by, self.officer)
        self.assertTrue(LoanAuditLog.objects.filter(
            loan=self.loan, event_type=LoanAuditLog.EventType.REPAYMENT_SUBMITTED).exists())

        r = self._call(self.admin, "post", f"repayment-approvals/{pending.pk}/approve/")
        self.assertEqual(r.status_code, 200, r.content)
        pending.refresh_from_db()
        self.assertEqual(pending.status, PendingRepayment.Status.APPROVED)
        self.assertEqual(self._paid(self.loan), D("3000"))
        self.assertEqual(self._manual_ledger_rows(), 1)
        log = LoanAuditLog.objects.get(loan=self.loan, event_type=LoanAuditLog.EventType.REPAYMENT)
        self.assertEqual(log.performed_by, "officer@example.com")
        self.assertEqual(log.metadata["approved_by"], "acc.admin@example.com")

        # Approving twice can't post the money twice.
        r = self._call(self.admin, "post", f"repayment-approvals/{pending.pk}/approve/")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self._paid(self.loan), D("3000"))

    def test_reject_needs_a_reason_and_leaves_the_loan_alone(self):
        self._repay(self.officer)
        pending = PendingRepayment.objects.get()
        r = self._call(self.admin, "post", f"repayment-approvals/{pending.pk}/reject/", {"reason": ""})
        self.assertEqual(r.status_code, 400)
        r = self._call(self.admin, "post", f"repayment-approvals/{pending.pk}/reject/", {"reason": "No cash received"})
        self.assertEqual(r.status_code, 200, r.content)
        pending.refresh_from_db()
        self.assertEqual(pending.status, PendingRepayment.Status.REJECTED)
        self.assertEqual(pending.review_note, "No cash received")
        self.assertEqual(self._paid(self.loan), D("0"))

    def test_officer_cannot_approve_and_sees_only_own_submissions(self):
        self._repay(self.officer)
        pending = PendingRepayment.objects.get()
        r = self._call(self.officer, "post", f"repayment-approvals/{pending.pk}/approve/")
        self.assertEqual(r.status_code, 403)
        r = self._call(self.officer, "get", "repayment-approvals/")
        self.assertEqual(r.status_code, 200, r.content)
        body = r.json()
        rows = body.get("results", body)
        self.assertEqual([row["id"] for row in rows], [pending.pk])

    def test_officer_with_approval_right_cannot_approve_own(self):
        self.officer.permissions = {**(self.officer.permissions or {}),
                                    "loans": ["view", "add", "change", "repay", "verify_repayment"]}
        self.officer.save(update_fields=["permissions"])
        # With the right, their own repayments post straight away.
        r = self._repay(self.officer)
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(PendingRepayment.objects.count(), 0)

    def test_admin_posts_directly_and_switch_off_means_no_change(self):
        r = self._repay(self.admin)
        self.assertEqual(r.status_code, 200, r.content)
        GovernanceSettings.objects.filter(id=1).update(require_repayment_approval=False)
        r = self._repay(self.officer, reference="CASH-2")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(PendingRepayment.objects.count(), 0)
        self.assertEqual(self._paid(self.loan), D("6000"))

    def test_same_reference_cannot_wait_twice(self):
        self.assertEqual(self._repay(self.officer).status_code, 202)
        r = self._repay(self.officer)
        self.assertEqual(r.status_code, 400)
        self.assertEqual(PendingRepayment.objects.count(), 1)

    def test_reference_already_on_the_ledger_is_refused_everywhere(self):
        """A receipt pays once in the whole organisation: posted, waiting, any loan, any case."""
        GovernanceSettings.objects.filter(id=1).update(require_repayment_approval=False)
        r = self._repay(self.admin, reference="TKA1B2C3D4")
        self.assertEqual(r.status_code, 200, r.content)

        r = self._repay(self.admin, reference="tka1b2c3d4")              # same receipt, other case
        self.assertEqual(r.status_code, 409, r.content)
        self.assertIn("already exists", r.json()["detail"])
        self.assertEqual(self._manual_ledger_rows(), 1)

        other = self._disbursed_loan("5000")                              # another loan: still refused
        r = self._call(self.admin, "post", f"loan-applications/{other.pk}/repay/", {
            "amount": "100", "payment_date": str(tenant_localdate()), "payment_method": "mpesa",
            "reference": "TKA1B2C3D4"})
        self.assertEqual(r.status_code, 409, r.content)

        GovernanceSettings.objects.filter(id=1).update(require_repayment_approval=True)
        r = self._repay(self.officer, reference="TKA1B2C3D4")             # can't be sent for approval either
        self.assertEqual(r.status_code, 400, r.content)
        self.assertEqual(PendingRepayment.objects.count(), 0)

    def test_blank_reference_is_never_a_duplicate(self):
        GovernanceSettings.objects.filter(id=1).update(require_repayment_approval=False)
        self.assertEqual(self._repay(self.admin, reference="").status_code, 200)
        self.assertEqual(self._repay(self.admin, reference="").status_code, 200)

    def test_paybill_receipt_cannot_be_keyed_in_again(self):
        from finance.models.c2b_transactions import MpesaC2BTransaction
        GovernanceSettings.objects.filter(id=1).update(require_repayment_approval=False)
        MpesaC2BTransaction.objects.create(trans_id="UKS1234567", transaction_type="Pay Bill",
                                           trans_amount=D("2500"), business_short_code="600000",
                                           msisdn="254700000001")
        r = self._repay(self.admin, reference="UKS1234567")
        self.assertEqual(r.status_code, 409, r.content)
        self.assertIn("paybill", r.json()["detail"])
