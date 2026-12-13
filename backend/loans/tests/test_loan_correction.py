"""Returning an approved loan for correction (loans.services.loan_correction)."""
import json
from decimal import Decimal
from unittest.mock import patch

from django.db import connection
from django.test import Client
from rest_framework_simplejwt.tokens import RefreshToken

from loans.models import LoanApplication
from loans.models.action_approval import ActionApproval
from loans.services.approval_service import LoanApprovalService
from loans.tests.test_accounting import _LoanFixture

S = LoanApplication.LoanStatus


class LoanCorrectionTests(_LoanFixture):

    def setUp(self):
        super().setUp()
        self.loan = LoanApplication.objects.create(
            applicant=self.member, loan_product=self.product, principal_amount=Decimal("10000"))
        LoanApprovalService.approve(self.loan, approved_by=self.admin)

    def _return(self, reason="NTSA missing", user=None):
        refresh = RefreshToken.for_user((user or self.admin).user)
        refresh["schema"] = connection.schema_name
        r = Client().patch(
            f"/api/v1/loans/loan-applications/{self.loan.pk}/return-for-correction/",
            data=json.dumps({"reason": reason}), content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {refresh.access_token}", HTTP_X_TENANT=connection.schema_name,
            HTTP_HOST="localhost", HTTP_X_FORWARDED_PROTO="https")
        self.loan = LoanApplication.objects.get(pk=self.loan.pk)
        return r

    def test_return_fix_and_approve_again(self):
        total, ref = self.loan.total_repayment, self.loan.application_ref
        self.assertEqual(self._return().status_code, 200)
        self.assertEqual((self.loan.loan_status, self.loan.approved_by, self.loan.total_repayment),
                         (S.PENDING, None, 0))
        self.assertIsNone(self.loan.processing_fee)
        self.loan.extra_fees = [{"name": "NTSA", "type": "fixed", "value": "400", "deduct": False}]
        self.loan.save(update_fields=["extra_fees"])
        with patch("loans.tasks.guarantor_notification.send_guarantor_notice_task.delay") as notice, \
                self.captureOnCommitCallbacks(execute=True):
            LoanApprovalService.approve(self.loan, approved_by=self.admin)
        notice.assert_called_once()                             # the figures changed
        self.assertEqual((self.loan.application_ref, self.loan.total_repayment), (ref, total + 400))
        log = self.loan.audit_logs.filter(event_type="approved").order_by("-pk").first()
        self.assertIn("NTSA 400.00", log.description)

    def test_unchanged_loan_does_not_message_guarantors_again(self):
        self._return()
        with patch("loans.tasks.guarantor_notification.send_guarantor_notice_task.delay") as notice, \
                self.captureOnCommitCallbacks(execute=True):
            LoanApprovalService.approve(self.loan, approved_by=self.admin)
        notice.assert_not_called()

    def test_needs_a_reason(self):
        self.assertEqual(self._return(reason=" ").status_code, 400)
        self.assertEqual(self.loan.loan_status, S.APPROVED)

    def test_only_before_payout(self):
        for status in (S.PENDING, S.DISBURSING, S.DISBURSEMENT_FAILED, S.ACTIVE, S.CLOSED):
            LoanApplication.objects.filter(pk=self.loan.pk).update(loan_status=status)
            self.assertEqual(self._return().status_code, 400, status)
            self.assertEqual(self.loan.loan_status, status)

    def test_not_while_a_disbursement_waits_for_approval(self):
        ActionApproval.objects.create(kind=ActionApproval.Kind.MANUAL_DISBURSEMENT, loan=self.loan)
        self.assertEqual(self._return().status_code, 400)
        self.assertEqual(self.loan.loan_status, S.APPROVED)

    def test_admins_only_and_can_be_switched_off(self):
        from tenant_accounts.models.tenant_user import TenantUser
        from tenant_accounts.policy.role_policy import get_role_permission_defaults
        credit = TenantUser.objects.create_loan_officer(
            first_name="Cr", last_name="Admin", phone_number="+254700000096",
            email="cr@example.com", password="TestPass123!")
        credit.role, credit.permissions = "credit_admin", get_role_permission_defaults("credit_admin")
        credit.save()
        self.assertEqual(self._return(user=credit).status_code, 403)
        self.admin.admin_restrictions = ["loans.correct_approved"]
        self.admin.save(update_fields=["admin_restrictions"])
        self.assertEqual(self._return().status_code, 403)
        self.assertEqual(self.loan.loan_status, S.APPROVED)
