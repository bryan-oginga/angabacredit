"""
Payout confirmation codes (loans.services.disbursement_otp): a stolen admin
session must not be able to send money through the API on its own.

Runs the real views with a real JWT. The Celery send and the SMS are mocked,
and the SMS mock captures the code.
"""
import re
from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.core.cache import cache
from django.db import connection
from django.test import Client, override_settings
from django.utils import timezone
from rest_framework_simplejwt.tokens import RefreshToken

from insights.tests import _MigratedTenantTestCase
from loans.models.loan_application import LoanApplication
from loans.models.loan_product import LoanProduct

LOCMEM = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "disb-otp-tests"}}


@override_settings(CACHES=LOCMEM)
class DisbursementOTPTests(_MigratedTenantTestCase):

    def setUp(self):
        from tenant_accounts.models.tenant_user import TenantUser
        from members.models.member import Member
        from loans.services.approval_service import LoanApprovalService

        cache.clear()
        self.schema = connection.schema_name
        self.admin = TenantUser.objects.create_business_admin(
            first_name="Owner", last_name="One", phone_number="+254700000030",
            email="owner.otp@example.com", password="TestPass123!",
        )
        # Back-date the owner so the newer admin below is the "recently added" one.
        TenantUser.objects.filter(pk=self.admin.pk).update(created_at=timezone.now() - timedelta(days=30))
        self.admin.refresh_from_db()
        self.new_admin = TenantUser.objects.create_business_admin(
            first_name="New", last_name="Admin", phone_number="+254700000031",
            email="new.otp@example.com", password="TestPass123!",
        )
        borrower = TenantUser.objects.create_member(first_name="Jane", last_name="Borrower",
                                                    phone_number="+254700000032")
        self.member = Member.objects.create(tenant_user=borrower, credit_score=90,
                                            loan_limit=Decimal("1000000"), is_activated=True)
        product = LoanProduct.objects.create(
            name="OTP Product", interest_rate=Decimal("20"), loan_duration=28, installment_frequency=7,
            loan_type=LoanProduct.LoanType.INSTALLMENT, max_amount=Decimal("100000"),
            min_amount=Decimal("1000"), minimum_credit_score=0, legal_fee_rate=Decimal("0"),
        )
        self.loan = LoanApplication.objects.create(applicant=self.member, loan_product=product,
                                                   principal_amount=Decimal("5000"))
        LoanApprovalService.approve(self.loan, approved_by=self.admin)

        self.sent = []
        trigger = mock.patch("notifications.services.dispatcher.NotificationDispatcher.trigger",
                             side_effect=self._fake_trigger)
        task = mock.patch("loans.tasks.disburse_loan.loan_disbursement_task.apply_async",
                          return_value=mock.Mock(id="task-123"))
        trigger.start(); self.addCleanup(trigger.stop)
        self.task = task.start(); self.addCleanup(task.stop)

    def _fake_trigger(self, event, recipient, context=None, send_sms=True, **kw):
        if event == "disbursement_otp":
            self.sent.append({"recipient": recipient, "context": context, "sms": send_sms})
            return {"sms": bool(send_sms and recipient.get("phone_number")),
                    "email": bool(recipient.get("email"))}
        return {}

    def _code(self):
        return self.sent[-1]["context"]["otp_code"]

    def _call(self, tenant_user, path, payload):
        refresh = RefreshToken.for_user(tenant_user.user)
        refresh["schema"] = self.schema
        return Client().patch(
            path, data=payload, content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {refresh.access_token}", HTTP_X_TENANT=self.schema,
            HTTP_HOST="localhost", HTTP_X_FORWARDED_PROTO="https",
        )

    def _disburse(self, payload=None, user=None):
        return self._call(user or self.admin, f"/api/v1/loans/loan-applications/{self.loan.pk}/disburse/",
                          {"disbursement_method": "auto", **(payload or {})})

    def _status(self):
        self.loan.refresh_from_db()
        return self.loan.loan_status

    # ── the step itself ────────────────────────────────────────────────

    def test_payout_without_code_sends_nothing(self):
        r = self._disburse()
        self.assertEqual(r.status_code, 428, r.content)
        body = r.json()
        self.assertEqual(body["code"], "otp_required")
        self.assertTrue(body["otp_ref"])
        self.assertIn("phone", body["sent_to"])
        self.assertEqual(self._status(), LoanApplication.LoanStatus.APPROVED)
        self.task.assert_not_called()
        # SMS to the acting admin, naming the amount and recipient
        self.assertEqual(len(self.sent), 1)
        self.assertTrue(self.sent[0]["sms"])
        self.assertEqual(self.sent[0]["recipient"]["phone_number"], "+254700000030")
        self.assertIn("+254700000032", self.sent[0]["context"]["summary"])
        self.assertTrue(re.fullmatch(r"\d{6}", self._code()))

    def test_correct_code_sends_payout_once(self):
        ref = self._disburse().json()["otp_ref"]
        r = self._disburse({"otp_ref": ref, "otp_code": self._code()})
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(self._status(), LoanApplication.LoanStatus.DISBURSING)
        self.task.assert_called_once()

    def test_code_is_single_use(self):
        ref = self._disburse().json()["otp_ref"]
        code = self._code()
        self.assertEqual(self._disburse({"otp_ref": ref, "otp_code": code}).status_code, 200)
        r = self._disburse({"otp_ref": ref, "otp_code": code})
        self.assertNotEqual(r.status_code, 200)

    @mock.patch("lendpoint.common.security_alerts.SecurityAlertService.alert")
    def test_wrong_code_then_lockout(self, alert):
        ref = self._disburse().json()["otp_ref"]
        wrong = "000000" if self._code() != "000000" else "111111"
        r = self._disburse({"otp_ref": ref, "otp_code": wrong})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()["code"], "otp_invalid")
        self.assertEqual(r.json()["attempts_left"], 4)
        for _ in range(4):
            r = self._disburse({"otp_ref": ref, "otp_code": wrong})
        self.assertEqual(r.json()["code"], "otp_locked")
        alert.assert_called_once()
        # even the right code is dead now
        r = self._disburse({"otp_ref": ref, "otp_code": self._code()})
        self.assertEqual(r.json()["code"], "otp_expired")
        self.task.assert_not_called()

    def test_repeat_request_reuses_pending_code(self):
        first = self._disburse().json()
        second = self._disburse().json()
        self.assertEqual(first["otp_ref"], second["otp_ref"])
        self.assertEqual(len(self.sent), 1)

    def test_resend_too_soon_is_refused(self):
        self._disburse()
        r = self._disburse({"otp_resend": True})
        self.assertEqual(r.status_code, 428)
        self.assertGreater(r.json()["resend_in"], 0)
        self.assertEqual(len(self.sent), 1)

    # ── what the code is bound to ──────────────────────────────────────

    def test_code_dies_if_recipient_phone_changes(self):
        ref = self._disburse().json()["otp_ref"]
        code = self._code()
        tu = self.member.tenant_user
        tu.phone_number = "+254700000099"
        tu.save()
        r = self._disburse({"otp_ref": ref, "otp_code": code})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()["code"], "otp_expired")
        self.task.assert_not_called()

    def test_code_is_bound_to_the_staff_member(self):
        from tenant_accounts.models.tenant_user import TenantUser
        TenantUser.objects.filter(pk=self.new_admin.pk).update(created_at=timezone.now() - timedelta(days=10))
        self.new_admin.refresh_from_db()
        ref = self._disburse().json()["otp_ref"]
        r = self._disburse({"otp_ref": ref, "otp_code": self._code()}, user=self.new_admin)
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()["code"], "otp_expired")
        self.task.assert_not_called()

    # ── changed or new contacts ────────────────────────────────────────

    def test_recently_added_admin_cannot_send(self):
        r = self._disburse(user=self.new_admin)
        self.assertEqual(r.status_code, 403, r.content)
        self.assertEqual(r.json()["code"], "otp_contact_hold")
        self.assertEqual(self.sent, [])

    def test_phone_change_starts_24h_hold(self):
        self.admin.phone_number = "+254711111111"
        self.admin.save()
        self.admin.refresh_from_db()
        self.assertIsNotNone(self.admin.contact_changed_at)
        r = self._disburse()
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.json()["code"], "otp_contact_hold")
        self.assertEqual(self.sent, [])

    def test_name_change_does_not_start_hold(self):
        self.admin.first_name = "Renamed"
        self.admin.save()
        self.admin.refresh_from_db()
        self.assertIsNone(self.admin.contact_changed_at)
        self.assertEqual(self._disburse().status_code, 428)

    # ── other paths ────────────────────────────────────────────────────

    def test_manual_disbursement_needs_no_code(self):
        r = self._disburse({"disbursement_method": "manual", "payment_reference": "CASH-1"})
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(self.sent, [])

    def test_retry_needs_code(self):
        LoanApplication.objects.filter(pk=self.loan.pk).update(
            loan_status=LoanApplication.LoanStatus.DISBURSEMENT_FAILED)
        path = f"/api/v1/loans/loan-applications/{self.loan.pk}/retry-disbursement/"
        r = self._call(self.admin, path, {})
        self.assertEqual(r.status_code, 428, r.content)
        self.task.assert_not_called()
        r = self._call(self.admin, path, {"otp_ref": r.json()["otp_ref"], "otp_code": self._code()})
        self.assertEqual(r.status_code, 200, r.content)
        self.task.assert_called_once()

    def test_switch_off(self):
        with mock.patch.dict("os.environ", {"DISBURSEMENT_OTP": "0"}):
            self.assertEqual(self._disburse().status_code, 200)
        self.assertEqual(self.sent, [])

    # ── service level: no code, no money, whatever the caller ─────────

    def test_service_refuses_payout_without_confirmed_code(self):
        from django.core.exceptions import ValidationError
        from loans.services.disbursement_service import LoanDisbursementService
        with self.assertRaises(ValidationError):
            LoanDisbursementService.disburse(self.loan, enqueue=True, disbursed_by=self.admin)
        self.assertEqual(self._status(), LoanApplication.LoanStatus.APPROVED)
        self.task.assert_not_called()

    def test_authorisation_is_single_use(self):
        from django.core.exceptions import ValidationError
        from loans.services import disbursement_otp
        disbursement_otp.authorize(self.loan, self.admin)
        disbursement_otp.consume_authorization(self.loan)
        with self.assertRaises(ValidationError):
            disbursement_otp.consume_authorization(self.loan)

    def test_authorisation_by_admin_without_disburse_right_is_refused(self):
        from django.core.exceptions import ValidationError
        from loans.services import disbursement_otp
        self.admin.admin_restrictions = ["loans.disburse"]
        self.admin.save()
        disbursement_otp.authorize(self.loan, self.admin)
        with self.assertRaises(ValidationError):
            disbursement_otp.consume_authorization(self.loan)

    def test_task_refuses_to_send_without_ticket(self):
        from loans.tasks.disburse_loan import loan_disbursement_task
        LoanApplication.objects.filter(pk=self.loan.pk).update(loan_status=LoanApplication.LoanStatus.DISBURSING)
        config = mock.Mock(base_url="https://sandbox.safaricom.co.ke")
        with mock.patch("integrations.models.TenantMpesaConfig.for_disbursement", return_value=config), \
             mock.patch("loans.tasks.disburse_loan.connections"), \
             mock.patch("loans.tasks.disburse_loan.MpesaClient") as client:
            result = loan_disbursement_task.run(loan_id=self.loan.pk, tenant_schema=self.schema)
        self.assertEqual(result["status"], "REFUSED")
        client.return_value.send_money.assert_not_called()
        self.assertEqual(self._status(), LoanApplication.LoanStatus.DISBURSEMENT_FAILED)
        self.loan.refresh_from_db()
        self.assertEqual(self.loan.disbursement_failure_code, "NOT_AUTHORISED")

    def test_confirmed_payout_issues_task_ticket(self):
        from loans.services import disbursement_otp
        ref = self._disburse().json()["otp_ref"]
        self._disburse({"otp_ref": ref, "otp_code": self._code()})
        self.assertTrue(disbursement_otp.consume_ticket(self.loan.pk))
        self.assertFalse(disbursement_otp.consume_ticket(self.loan.pk))

    # ── admin rights ───────────────────────────────────────────────────

    def test_admin_without_disburse_right_is_blocked(self):
        self.admin.admin_restrictions = ["loans.disburse"]
        self.admin.save()
        r = self._disburse()
        self.assertEqual(r.status_code, 403, r.content)
        self.assertEqual(self.sent, [])
        r = self._disburse({"disbursement_method": "manual", "payment_reference": "CASH-1"})
        self.assertEqual(r.status_code, 403)
