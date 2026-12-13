"""
Backend endpoints the LendPoint mobile app depends on, exercised end to
end through APITenantMiddleware + TenantJWTAuthentication with real HTTP
requests (django.test.Client), not by calling views directly:

- /auth/identity-login/ (no subdomain): phone normalization, MOBILE channel
  gate, channel claim enforced on later requests, staff still get the OTP
- /auth/password/reset-otp/* (phone OTP reset)
- /notifications/devices/* (Expo push tokens)
- /portal/loans/<id>/repay/request/ + status (member STK repayment)
- /auth/delete-account/ — deletes the app account but keeps the
  institution's client record (KYC/loan data) intact

Outbound SMS/email/M-Pesa calls are mocked — nothing leaves the machine.
"""
import uuid
from decimal import Decimal
from unittest import mock

from django.db import connection
from django.test import Client

from insights.tests import _MigratedTenantTestCase

PASSWORD = "Mobile-Test-Pass-91!"


class _MobileFixture(_MigratedTenantTestCase):

    def setUp(self):
        # New institutions start with the app switched off (licence check).
        type(self.tenant).objects.filter(pk=self.tenant.pk).update(mobile_app_enabled=True)
        self.tenant.mobile_app_enabled = True
        from loans.models.loan_product import LoanProduct
        from members.models.member import Member
        from members.models.member_access_channel import AccessChannel, MemberAccessChannel
        from tenant_accounts.models.tenant_user import TenantUser

        self.schema = connection.schema_name

        self.member_tu = TenantUser.objects.create_member(
            first_name="Mobile", last_name="Borrower", phone_number="+254700000301",
        )
        self.member_tu.user.set_password(PASSWORD)
        self.member_tu.user.save()
        self.member = Member.objects.create(
            tenant_user=self.member_tu, credit_score=90, loan_limit=Decimal("100000.00"),
            is_activated=True, id_number="29384756",
        )
        self.mobile_channel, _ = MemberAccessChannel.objects.update_or_create(
            member=self.member, channel=AccessChannel.MOBILE, defaults={"is_enabled": True},
        )

        self.admin = TenantUser.objects.create_business_admin(
            first_name="Mobile", last_name="Admin", phone_number="+254700000302",
            email="mobile.admin@example.com", password=PASSWORD,
        )

        self.product = LoanProduct.objects.create(
            name="Mobile Product", interest_rate=Decimal("20.00"), loan_duration=28, installment_frequency=7,
            loan_type=LoanProduct.LoanType.INSTALLMENT, max_amount=Decimal("100000"), min_amount=Decimal("1000"),
            minimum_credit_score=0, legal_fee_rate=Decimal("0.00"), processing_fee=Decimal("0.00"),
        )

    # ── helpers ──────────────────────────────────────────────────────────

    def _public_post(self, path, payload):
        return Client().post(path, data=payload, content_type="application/json",
                             HTTP_X_TENANT="public", HTTP_HOST="localhost")

    def _call(self, method, path, token, payload=None):
        kwargs = dict(HTTP_AUTHORIZATION=f"Bearer {token}", HTTP_X_TENANT=self.schema, HTTP_HOST="localhost")
        if method == "get":
            return Client().get(path, **kwargs)
        return Client().post(path, data=payload or {}, content_type="application/json", **kwargs)

    def _login(self, identifier, password=PASSWORD):
        response = self._public_post("/api/v1/auth/identity-login/",
                                     {"identifier": identifier, "password": password, "channel": "MOBILE"})
        # The view switched the connection to the tenant; later ORM calls in
        # the test expect to still be on it, so restore explicitly.
        connection.set_tenant(self.tenant)
        return response

    def _member_token(self):
        response = self._login("0700000301")
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()["access"]

    def _disbursed_loan(self, principal="10000"):
        from loans.models.loan_application import LoanApplication
        from loans.services.approval_service import LoanApprovalService
        from loans.services.disbursement_service import LoanDisbursementService

        loan = LoanApplication.objects.create(
            applicant=self.member, loan_product=self.product, principal_amount=Decimal(principal),
        )
        LoanApprovalService.approve(loan, approved_by=self.admin)
        LoanDisbursementService.disburse(loan, enqueue=False, disbursed_by=self.admin)
        loan.refresh_from_db()
        return loan


class IdentityLoginTests(_MobileFixture):

    def test_member_logs_in_with_local_phone_format(self):
        response = self._login("0700000301")
        self.assertEqual(response.status_code, 200, response.content)
        body = response.json()
        self.assertEqual(body["schema"], self.schema)
        self.assertEqual(body["user"]["tenant_profile"]["role"], "member")

        from rest_framework_simplejwt.tokens import AccessToken
        self.assertEqual(AccessToken(body["access"])["channel"], "MOBILE")

        dashboard = self._call("get", "/api/v1/portal/dashboard/", body["access"])
        self.assertEqual(dashboard.status_code, 200, dashboard.content)

    def test_dashboard_with_a_running_loan(self):
        """Regression: /portal/dashboard/ used to KeyError on 'savings' for every member."""
        self._disbursed_loan()
        data = self._call("get", "/api/v1/portal/dashboard/", self._member_token()).json()
        self.assertEqual(data["active_loans"], 1)
        self.assertGreater(Decimal(data["loan_balance"]), 0)
        self.assertIsNotNone(data["upcoming_payment"])
        self.assertTrue(data["recent_transactions"])
        self.assertEqual(data["recent_transactions"][0]["type"], "credit")  # disbursement = money in

    def test_wrong_password_gets_generic_401(self):
        response = self._login("0700000301", password="nope-nope-123")
        self.assertEqual(response.status_code, 401)

    def test_unknown_phone_gets_same_401(self):
        self.assertEqual(self._login("0799999999").status_code, 401)

    def test_member_without_mobile_channel_is_refused(self):
        self.mobile_channel.is_enabled = False
        self.mobile_channel.save()
        self.assertEqual(self._login("0700000301").status_code, 401)

    def test_disabling_mobile_channel_revokes_existing_token(self):
        token = self._member_token()
        self.mobile_channel.is_enabled = False
        self.mobile_channel.save()
        response = self._call("get", "/api/v1/portal/dashboard/", token)
        self.assertEqual(response.status_code, 401)

    def test_mobile_token_does_not_need_web_channel(self):
        """A mobile-only member (no WEB channel row) can use the API with a MOBILE token."""
        from members.models.member_access_channel import MemberAccessChannel
        self.assertFalse(MemberAccessChannel.objects.filter(member=self.member, channel="WEB").exists())
        token = self._member_token()
        self.assertEqual(self._call("get", "/api/v1/portal/loans/", token).status_code, 200)

    def test_staff_login_still_requires_otp(self):
        with mock.patch("accounts.api.views.identity_login.LoginOTPService.request_otp", return_value="ref-123") as req:
            response = self._login("mobile.admin@example.com")
        self.assertEqual(response.status_code, 200, response.content)
        body = response.json()
        self.assertTrue(body["otp_required"])
        self.assertEqual(body["login_ref"], "ref-123")
        self.assertNotIn("access", body)
        req.assert_called_once()

    def test_requires_public_tenant_header(self):
        response = Client().post("/api/v1/auth/identity-login/",
                                 data={"identifier": "0700000301", "password": PASSWORD},
                                 content_type="application/json",
                                 HTTP_X_TENANT=self.schema, HTTP_HOST="localhost")
        connection.set_tenant(self.tenant)
        self.assertEqual(response.status_code, 400)


class MobileAppSwitchTests(_MobileFixture):
    """Client.mobile_app_enabled: per-institution, controlled by the platform."""

    def _switch(self, enabled):
        type(self.tenant).objects.filter(pk=self.tenant.pk).update(mobile_app_enabled=enabled)
        self.tenant.mobile_app_enabled = enabled

    def test_sign_in_refused_when_institution_is_switched_off(self):
        self._switch(False)
        response = self._login("0700000301")
        self.assertEqual(response.status_code, 401, response.content)
        self.assertIn("doesn't use the LendPoint app", response.content.decode())
        self._switch(True)

    def test_signed_in_phone_is_cut_off_when_switched_off(self):
        token = self._member_token()
        self.assertEqual(self._call("get", "/api/v1/portal/dashboard/", token).status_code, 200)
        self._switch(False)
        self.assertEqual(self._call("get", "/api/v1/portal/dashboard/", token).status_code, 401)
        self._switch(True)

    def test_new_institutions_start_switched_on(self):
        from clients.models import Client
        self.assertTrue(Client._meta.get_field("mobile_app_enabled").default)


class PasswordResetOTPTests(_MobileFixture):

    def test_reset_by_phone_code(self):
        sent = {}

        def capture(*args, **kwargs):
            sent.update(kwargs["context"])
            return {"sms": True}

        with mock.patch("notifications.services.dispatcher.NotificationDispatcher.trigger", side_effect=capture):
            response = self._public_post("/api/v1/auth/password/reset-otp/request/", {"phone_number": "0700000301"})
        connection.set_tenant(self.tenant)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertIn("otp_code", sent)

        response = self._public_post("/api/v1/auth/password/reset-otp/confirm/", {
            "phone_number": "0700000301", "code": sent["otp_code"], "new_password": "Brand-New-Pass-77!",
        })
        connection.set_tenant(self.tenant)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(self._login("0700000301", password="Brand-New-Pass-77!").status_code, 200)

    def test_unknown_phone_gets_generic_response(self):
        with mock.patch("notifications.services.dispatcher.NotificationDispatcher.trigger") as trigger:
            response = self._public_post("/api/v1/auth/password/reset-otp/request/", {"phone_number": "0799999999"})
        connection.set_tenant(self.tenant)
        self.assertEqual(response.status_code, 200)
        trigger.assert_not_called()

    def test_wrong_code_rejected(self):
        with mock.patch("notifications.services.dispatcher.NotificationDispatcher.trigger", return_value={"sms": True}):
            self._public_post("/api/v1/auth/password/reset-otp/request/", {"phone_number": "0700000301"})
        response = self._public_post("/api/v1/auth/password/reset-otp/confirm/", {
            "phone_number": "0700000301", "code": "000000", "new_password": "Brand-New-Pass-77!",
        })
        connection.set_tenant(self.tenant)
        self.assertEqual(response.status_code, 400)


class DeviceTokenTests(_MobileFixture):

    def test_register_and_unregister(self):
        from notifications.models.device_token import DeviceToken

        token = self._member_token()
        push = "ExponentPushToken[abc123]"
        response = self._call("post", "/api/v1/notifications/devices/register/", token,
                              {"token": push, "platform": "android"})
        self.assertEqual(response.status_code, 200, response.content)
        self.assertTrue(DeviceToken.objects.filter(token=push, user_id=self.member_tu.user_id, is_active=True).exists())

        response = self._call("post", "/api/v1/notifications/devices/unregister/", token, {"token": push})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(DeviceToken.objects.get(token=push).is_active)


class LoanRepaymentTests(_MobileFixture):

    def _fake_push(self, **kwargs):
        from finance.models.mpesa_stk_transaction import MpesaSTKTransaction
        return MpesaSTKTransaction.objects.create(
            loan_application_id=kwargs["loan_id"], member_id=kwargs["member_id"],
            phone_number=kwargs["phone_number"], amount=kwargs["amount"],
            repayment_type=kwargs["repayment_type"],
            status=MpesaSTKTransaction.TransactionStatus.PROCESSING,
            checkout_request_id=f"ws_CO_TEST_{uuid.uuid4().hex[:12]}",
        )

    def test_request_then_poll_status(self):
        from finance.models.mpesa_stk_transaction import MpesaSTKTransaction

        loan = self._disbursed_loan()
        token = self._member_token()

        with mock.patch("integrations.services.mpesa_stk_service.MpesaSTKService.initiate_stk_push",
                        side_effect=self._fake_push) as push:
            response = self._call("post", f"/api/v1/portal/loans/{loan.pk}/repay/request/", token, {"amount": "500"})
        self.assertEqual(response.status_code, 202, response.content)
        self.assertEqual(push.call_args.kwargs["phone_number"], "+254700000301")
        self.assertEqual(push.call_args.kwargs["repayment_type"], "partial")
        tx_id = response.json()["id"]

        status = self._call("get", f"/api/v1/portal/loans/repay/{tx_id}/status/", token)
        self.assertEqual(status.status_code, 200)
        self.assertEqual(status.json()["status"], "processing")

        MpesaSTKTransaction.objects.get(pk=tx_id).mark_failed(1032, "Request cancelled by user")
        status = self._call("get", f"/api/v1/portal/loans/repay/{tx_id}/status/", token).json()
        self.assertEqual(status["status"], "failed")
        self.assertEqual(status["reason"], "cancelled")

    def _aged_tx(self, seconds):
        """A PROCESSING push created `seconds` ago, plus the tenant's M-Pesa config."""
        from django.core.cache import cache
        from django.utils import timezone
        from finance.models.mpesa_stk_transaction import MpesaSTKTransaction
        from integrations.models.mpesa_config import TenantMpesaConfig

        TenantMpesaConfig.objects.get_or_create(defaults=dict(
            shortcode="174379", consumer_key="k", consumer_secret="s", stk_passkey="p",
            initiator_name="i", initiator_password="pw",
        ))
        loan = self._disbursed_loan()
        tx = self._fake_push(loan_id=loan.pk, member_id=self.member.pk, phone_number="+254700000301",
                             amount=Decimal("100"), repayment_type="partial")
        MpesaSTKTransaction.objects.filter(pk=tx.pk).update(
            created_at=timezone.now() - timezone.timedelta(seconds=seconds))
        # Targeted deletes: the test cache is the shared Redis, never clear() it.
        for prefix in ("stk:paid", "stk:queried"):
            cache.delete(f"{prefix}:{connection.schema_name}:MpesaSTKTransaction:{tx.pk}")
        return tx

    def test_query_says_paid_reports_completed_without_crediting(self):
        # Callback lost/late, but M-Pesa's STK query says paid: the app shows
        # success; the row stays PROCESSING for the callback to credit.
        tx = self._aged_tx(30)
        token = self._member_token()
        with mock.patch("integrations.services.mpesa_service.MpesaClient.query_stk_status",
                        return_value={"ResultCode": "0", "ResultDesc": "The service request is processed successfully."}):
            status = self._call("get", f"/api/v1/portal/loans/repay/{tx.pk}/status/", token).json()
        self.assertEqual(status["status"], "completed")
        self.assertEqual(status["reason"], "confirmed")
        tx.refresh_from_db()
        self.assertEqual(tx.status, "PROCESSING")

    def test_query_confirmed_payment_is_credited_when_callback_never_comes(self):
        from django.core.cache import cache
        tx = self._aged_tx(60)
        cache.delete(f"stk:credit-queued:{connection.schema_name}:MpesaSTKTransaction:{tx.pk}")
        token = self._member_token()
        with mock.patch("integrations.services.mpesa_service.MpesaClient.query_stk_status",
                        return_value={"ResultCode": "0", "ResultDesc": "The service request is processed successfully."}), \
             mock.patch("ussd.tasks.process_stk_repayment.process_stk_repayment_task.delay") as delay:
            self._call("get", f"/api/v1/portal/loans/repay/{tx.pk}/status/", token)
            self._call("get", f"/api/v1/portal/loans/repay/{tx.pk}/status/", token)  # queued once only
        delay.assert_called_once()
        items = delay.call_args.kwargs["callback_data"]["CallbackMetadata"]["Item"]
        self.assertIn({"Name": "MpesaReceiptNumber", "Value": f"QRY-{tx.checkout_request_id}"}, items)

    def test_late_real_callback_replaces_provisional_receipt_without_double_credit(self):
        from finance.models.general_ledger import GeneralLedger
        from ussd.tasks.process_stk_repayment import process_stk_repayment_task

        tx = self._aged_tx(60)
        provisional = f"QRY-{tx.checkout_request_id}"

        def callback(receipt):
            return {"ResultCode": 0, "ResultDesc": "ok", "CallbackMetadata": {"Item": [
                {"Name": "MpesaReceiptNumber", "Value": receipt}, {"Name": "Amount", "Value": 100}]}}

        process_stk_repayment_task.apply(kwargs=dict(
            checkout_request_id=tx.checkout_request_id, callback_data=callback(provisional),
            schema_name=connection.schema_name)).get()
        result = process_stk_repayment_task.apply(kwargs=dict(
            checkout_request_id=tx.checkout_request_id, callback_data=callback("UJL4ABC123"),
            schema_name=connection.schema_name)).get()

        self.assertEqual(result["status"], "skipped")
        entries = GeneralLedger.objects.filter(transaction_type=GeneralLedger.TransactionType.REPAYMENT,
                                               loan_application=tx.loan_application)
        self.assertEqual(entries.count(), 1)
        self.assertEqual(entries.get().mpesa_receipt, "UJL4ABC123")
        tx.refresh_from_db()
        self.assertEqual(tx.mpesa_receipt, "UJL4ABC123")

    def test_expired_push_with_no_answer_reports_unknown(self):
        # Past the prompt's lifetime and M-Pesa unreachable: a final answer,
        # never "processing" forever — and never "no money was taken".
        tx = self._aged_tx(120)
        token = self._member_token()
        with mock.patch("integrations.services.mpesa_service.MpesaClient.query_stk_status",
                        side_effect=Exception("403 Forbidden")):
            status = self._call("get", f"/api/v1/portal/loans/repay/{tx.pk}/status/", token).json()
        self.assertEqual(status["status"], "unknown")
        self.assertEqual(status["reason"], "no_reply")
        tx.refresh_from_db()
        self.assertEqual(tx.status, "PROCESSING")

    def test_access_token_is_cached(self):
        from django.core.cache import cache
        from integrations.models.mpesa_config import TenantMpesaConfig
        from integrations.services.mpesa_service import MpesaClient

        self._aged_tx(0)
        client = MpesaClient(TenantMpesaConfig.objects.first())
        cache.delete(client._token_cache_key())
        fake = mock.Mock(status_code=200)
        fake.json.return_value = {"access_token": "tok", "expires_in": "3599"}
        with mock.patch.object(client.session, "get", return_value=fake) as get:
            self.assertEqual(client.get_access_token(), "tok")
            self.assertEqual(MpesaClient(TenantMpesaConfig.objects.first()).get_access_token(), "tok")
        self.assertEqual(get.call_count, 1)

    def test_payer_phone_is_ignored(self):
        # No "pay from another number": the prompt always goes to the
        # member's own registered phone, whatever the request says.
        loan = self._disbursed_loan()
        token = self._member_token()
        with mock.patch("integrations.services.mpesa_stk_service.MpesaSTKService.initiate_stk_push",
                        side_effect=self._fake_push) as push:
            response = self._call("post", f"/api/v1/portal/loans/{loan.pk}/repay/request/", token,
                                  {"amount": "100", "payer_phone": "0711 222 333"})
        self.assertEqual(response.status_code, 202, response.content)
        self.assertEqual(push.call_args.kwargs["phone_number"], "+254700000301")

    def test_amount_above_outstanding_rejected(self):
        loan = self._disbursed_loan()
        token = self._member_token()
        too_much = str(loan.outstanding_balance + Decimal("1"))
        with mock.patch("integrations.services.mpesa_stk_service.MpesaSTKService.initiate_stk_push") as push:
            response = self._call("post", f"/api/v1/portal/loans/{loan.pk}/repay/request/", token, {"amount": too_much})
        self.assertEqual(response.status_code, 400)
        push.assert_not_called()

    def test_cannot_repay_someone_elses_loan(self):
        from members.models.member import Member
        from tenant_accounts.models.tenant_user import TenantUser
        from loans.models.loan_application import LoanApplication

        other = Member.objects.create(
            tenant_user=TenantUser.objects.create_member(first_name="Other", last_name="Person",
                                                         phone_number="+254700000303"),
            credit_score=90, loan_limit=Decimal("100000.00"),
        )
        loan = LoanApplication.objects.create(applicant=other, loan_product=self.product,
                                              principal_amount=Decimal("5000"))
        token = self._member_token()
        response = self._call("post", f"/api/v1/portal/loans/{loan.pk}/repay/request/", token, {"amount": "100"})
        self.assertEqual(response.status_code, 404)

    def test_staff_token_cannot_use_member_endpoint(self):
        loan = self._disbursed_loan()
        from rest_framework_simplejwt.tokens import RefreshToken
        refresh = RefreshToken.for_user(self.admin.user)
        refresh["schema"] = self.schema
        response = self._call("post", f"/api/v1/portal/loans/{loan.pk}/repay/request/",
                              str(refresh.access_token), {"amount": "100"})
        self.assertEqual(response.status_code, 403)


class DeleteAccountTests(_MobileFixture):

    def test_wrong_password_keeps_account(self):
        token = self._member_token()
        response = self._call("post", "/api/v1/auth/delete-account/", token, {"password": "wrong-one-123"})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self._login("0700000301").status_code, 200)

    def test_deletes_app_account_but_keeps_client_record(self):
        from notifications.models.device_token import DeviceToken

        token = self._member_token()
        self._call("post", "/api/v1/notifications/devices/register/", token,
                   {"token": "ExponentPushToken[del]", "platform": "android"})

        response = self._call("post", "/api/v1/auth/delete-account/", token, {"password": PASSWORD})
        self.assertEqual(response.status_code, 200, response.content)

        # Can't sign in again; the old token is dead too.
        self.assertEqual(self._login("0700000301").status_code, 401)
        self.assertEqual(self._call("get", "/api/v1/portal/dashboard/", token).status_code, 401)

        # App-only data gone.
        self.assertFalse(DeviceToken.objects.filter(user_id=self.member_tu.user_id).exists())
        self.mobile_channel.refresh_from_db()
        self.assertFalse(self.mobile_channel.is_enabled)

        # The institution's client record (identity/KYC) is kept.
        self.member.refresh_from_db()
        self.member_tu.refresh_from_db()
        self.assertEqual(self.member.id_number, "29384756")
        self.assertEqual(self.member_tu.phone_number, "+254700000301")
        self.assertEqual(self.member_tu.first_name, "Mobile")
        self.assertFalse(self.member.is_activated)


class MemberCannotReachStaffLoanDataTests(_MobileFixture):
    """
    Regression: these were IsAuthenticated-only, so any member token (now
    on members' phones via the app) could list every client's loans, pull
    the loan-book report with every borrower's phone number, read another
    member's transactions, and POST a loan application. Staff-only now.
    """

    STAFF_ONLY_GETS = [
        "/api/v1/loans/loan-applications/",
        "/api/v1/loans/loan-applications/add/",
        "/api/v1/loans/repayments/",
        # The fixture's real member: an unknown id is a 404 since the view's scope check.
        "/api/v1/loans/transactions/?member={member}",
        "/api/v1/loans/reports/loan-book/",
        "/api/v1/loans/reports/collections/",
        "/api/v1/loans/reports/arrears/",
        "/api/v1/loans/reports/summary/",
    ]

    def _staff_token(self):
        from rest_framework_simplejwt.tokens import RefreshToken
        refresh = RefreshToken.for_user(self.admin.user)
        refresh["schema"] = self.schema
        return str(refresh.access_token)

    def test_member_gets_403(self):
        self._disbursed_loan()
        token = self._member_token()
        for path in self.STAFF_ONLY_GETS:
            path = path.format(member=self.member.pk)
            with self.subTest(path=path):
                self.assertEqual(self._call("get", path, token).status_code, 403)

    def test_member_cannot_create_a_loan_application(self):
        from loans.models.loan_application import LoanApplication
        token = self._member_token()
        payload = {"applicant": self.member.pk, "loan_product": self.product.pk, "principal_amount": "5000"}
        for path in ("/api/v1/loans/loan-applications/add/", "/api/v1/loans/loan-applications/"):
            with self.subTest(path=path):
                self.assertEqual(self._call("post", path, token, payload).status_code, 403)
        self.assertFalse(LoanApplication.objects.exists())

    def test_staff_still_allowed(self):
        self._disbursed_loan()
        token = self._staff_token()
        for path in self.STAFF_ONLY_GETS:
            path = path.format(member=self.member.pk)
            with self.subTest(path=path):
                self.assertEqual(self._call("get", path, token).status_code, 200, path)


class MemberCannotReachOtherClientsTests(_MobileFixture):
    """
    Regression: /members/<id>/detail/ and the collateral, guarantor and
    next-of-kin endpoints let any member token read (and for guarantors/next
    of kin, write) ANY client's records — scope_to_branch() doesn't restrict
    the member role, and the guarantor/next-of-kin views had no permission
    classes at all. Staff only now.
    """

    def setUp(self):
        super().setUp()
        from members.models.member import Member
        from tenant_accounts.models.tenant_user import TenantUser
        self.other = Member.objects.create(
            tenant_user=TenantUser.objects.create_member(first_name="Other", last_name="Client",
                                                         phone_number="+254700000399"),
            credit_score=90, loan_limit=Decimal("100000"), id_number="11112222",
        )

    def _paths(self):
        return [
            f"/api/v1/members/{self.other.pk}/detail/",
            f"/api/v1/members/{self.other.pk}/collaterals/",
            f"/api/v1/members/{self.other.pk}/guarantors/",
            f"/api/v1/members/{self.other.pk}/next-of-kin/",
        ]

    def test_member_gets_403(self):
        token = self._member_token()
        for path in self._paths():
            with self.subTest(path=path):
                self.assertEqual(self._call("get", path, token).status_code, 403)

    def test_member_cannot_add_next_of_kin_to_someone_else(self):
        from members.models.member_next_of_kin import MemberNextOfKin
        token = self._member_token()
        response = self._call("post", f"/api/v1/members/{self.other.pk}/next-of-kin/", token,
                              {"full_name": "Injected", "relationship": "Other", "phone_number": "+254700000398"})
        self.assertEqual(response.status_code, 403)
        self.assertFalse(MemberNextOfKin.objects.filter(member=self.other).exists())

    def test_staff_still_allowed(self):
        from rest_framework_simplejwt.tokens import RefreshToken
        refresh = RefreshToken.for_user(self.admin.user)
        refresh["schema"] = self.schema
        token = str(refresh.access_token)
        for path in self._paths():
            with self.subTest(path=path):
                self.assertEqual(self._call("get", path, token).status_code, 200, path)


class ProfileUsesTenantAuthTests(_MobileFixture):
    """
    Regression: /auth/profile/ overrode authentication with plain
    JWTAuthentication, skipping TenantJWTAuthentication's checks — a member
    whose app access was switched off (or who deleted their account) could
    still read their profile with an old token.
    """

    def test_member_reads_own_profile(self):
        response = self._call("get", "/api/v1/auth/profile/", self._member_token())
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["first_name"], "Mobile")

    def test_disabled_channel_blocks_profile(self):
        token = self._member_token()
        self.mobile_channel.is_enabled = False
        self.mobile_channel.save()
        self.assertEqual(self._call("get", "/api/v1/auth/profile/", token).status_code, 401)

    def test_profile_needs_matching_tenant_header(self):
        token = self._member_token()
        response = Client().get("/api/v1/auth/profile/", HTTP_AUTHORIZATION=f"Bearer {token}",
                                HTTP_X_TENANT="public", HTTP_HOST="localhost")
        connection.set_tenant(self.tenant)
        # Public schema has no such tenant profile for this token's user.
        self.assertNotEqual(response.status_code, 200)

    def test_staff_reads_profile(self):
        from rest_framework_simplejwt.tokens import RefreshToken
        refresh = RefreshToken.for_user(self.admin.user)
        refresh["schema"] = self.schema
        response = self._call("get", "/api/v1/auth/profile/", str(refresh.access_token))
        self.assertEqual(response.status_code, 200, response.content)


class TenantTokenCannotReachPlatformTests(_MobileFixture):
    """
    Regression (same class as ChamaPoint's Oct-2026 CRITICAL audit finding):
    TenantJWTAuthentication skipped every check on the public schema, so a
    member's token + X-Tenant: public reached platform endpoints — and
    /clients/<id>/activity/ (IsAuthenticated only) returned ANY tenant's
    audit log. Now tenant tokens are refused on the public schema, and the
    view is platform-admin only.
    """

    def _public_get(self, path, token):
        response = Client().get(path, HTTP_AUTHORIZATION=f"Bearer {token}",
                                HTTP_X_TENANT="public", HTTP_HOST="localhost")
        connection.set_tenant(self.tenant)
        return response

    def test_member_token_refused_on_public_schema(self):
        token = self._member_token()
        for path in (f"/api/v1/clients/{self.tenant.pk}/activity/", "/api/v1/auth/profile/"):
            with self.subTest(path=path):
                self.assertEqual(self._public_get(path, token).status_code, 401)

    def test_staff_token_refused_on_public_schema(self):
        from accounts.api.serializers.login import TenantTokenObtainPairSerializer
        token = str(TenantTokenObtainPairSerializer.get_token(self.admin.user).access_token)
        self.assertEqual(self._public_get(f"/api/v1/clients/{self.tenant.pk}/activity/", token).status_code, 401)


class MobileJoinTests(_MobileFixture):
    """The app's lean sign-up: org code + name + phone → PENDING client."""

    def setUp(self):
        super().setUp()
        from clients.models.client import Client
        if not self.tenant.organization_code:
            Client.objects.filter(pk=self.tenant.pk).update(organization_code="482913")
            self.tenant.refresh_from_db()
        self.code = self.tenant.organization_code

    def _join(self, **overrides):
        payload = {"organization_code": self.code.lower(), "first_name": "New",
                   "last_name": "Client", "phone_number": "0711223344", **overrides}
        response = self._public_post("/api/v1/auth/join/", payload)
        connection.set_tenant(self.tenant)
        return response

    def test_lookup_shows_organization_name(self):
        response = Client().get(f"/api/v1/auth/join/?organization_code={self.code}",
                                HTTP_X_TENANT="public", HTTP_HOST="localhost")
        connection.set_tenant(self.tenant)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["organization_name"], self.tenant.organization_name)

    def test_join_creates_pending_client_without_login(self):
        from members.models.member import Member
        with mock.patch("notifications.services.dispatcher.NotificationDispatcher.trigger") as trigger:
            response = self._join()
        self.assertEqual(response.status_code, 201, response.content)
        self.assertFalse(response.json()["activated"])
        member = Member.objects.get(tenant_user__phone_number="+254711223344")
        self.assertFalse(member.is_activated)
        self.assertEqual(member.registration_source, Member.RegistrationSource.MOBILE_SELF)
        self.assertTrue(member.access_channels.filter(channel="MOBILE", is_enabled=True).exists())
        self.assertFalse(member.tenant_user.user.has_usable_password())
        trigger.assert_not_called()  # no SMS until staff activate
        # Can't sign in yet.
        self.assertEqual(self._login("0711223344", password="anything-123").status_code, 401)

    def test_new_codes_are_six_digits(self):
        self.assertRegex(self.tenant._generate_organization_code(), r"^[1-9]\d{5}$")

    def test_unknown_code(self):
        self.assertEqual(self._join(organization_code="NOPE").status_code, 404)

    def test_duplicate_phone_rejected(self):
        self.assertEqual(self._join(phone_number="0700000301").status_code, 409)

    def test_closed_when_self_registration_off(self):
        with mock.patch("members.services.member_approval.self_registration_enabled", return_value=False):
            self.assertEqual(self._join().status_code, 403)


class ExistingClientScenariosTests(_MobileFixture):
    """Clients onboarded on the web: re-signup, new password, channel off."""

    def setUp(self):
        super().setUp()
        from clients.models.client import Client
        if not self.tenant.organization_code:
            Client.objects.filter(pk=self.tenant.pk).update(organization_code="482913")
            self.tenant.refresh_from_db()

    def _staff_token(self):
        from accounts.api.serializers.login import TenantTokenObtainPairSerializer
        return str(TenantTokenObtainPairSerializer.get_token(self.admin.user).access_token)

    def test_active_client_signing_up_again_is_told_to_sign_in(self):
        response = self._public_post("/api/v1/auth/join/", {
            "organization_code": self.tenant.organization_code, "first_name": "Mobile",
            "last_name": "Borrower", "phone_number": "0700000301",
        })
        connection.set_tenant(self.tenant)
        self.assertEqual(response.status_code, 409)
        self.assertIn("already have an account", response.json()["error"])
        self.assertIn("Forgot password", response.json()["error"])

    def test_staff_send_new_password(self):
        with mock.patch("members.tasks.activation_notification.send_activation_notifications.apply_async") as queued, \
             self.captureOnCommitCallbacks(execute=True):
            response = self._call("post", f"/api/v1/members/{self.member.pk}/resend-credentials/", self._staff_token())
        self.assertEqual(response.status_code, 200, response.content)
        kwargs = queued.call_args.kwargs["kwargs"]
        self.assertEqual(kwargs["event"], "member_credentials_resent")
        # The old password no longer works; the new one does.
        self.assertEqual(self._login("0700000301").status_code, 401)
        self.assertEqual(self._login("0700000301", password=kwargs["temp_password"]).status_code, 200)

    def test_member_cannot_send_new_password(self):
        response = self._call("post", f"/api/v1/members/{self.member.pk}/resend-credentials/", self._member_token())
        self.assertEqual(response.status_code, 403)

    def test_resend_sms_contains_password(self):
        from django.template.loader import render_to_string
        text = render_to_string("tenants/sms/member_credentials_resent.txt", {
            "member_full_name": "Jane", "organization_name": "Org", "raw_password": "Xk29#pq7",
            "app_download_link": "https://lendpoint.africa/app", "brand_signature": "- Org"})
        self.assertIn("Xk29#pq7", text)
        self.assertIn("LendPoint app", text)
        self.assertIn("https://lendpoint.africa/app", text)

    def test_activation_sms_links_app_not_portal(self):
        from django.template.loader import render_to_string
        text = render_to_string("tenants/sms/member_activation.txt", {
            "member_full_name": "Jane", "organization_name": "Org", "raw_password": "Xk29#pq7",
            "app_download_link": "https://lendpoint.africa/app", "brand_signature": "- Org"})
        self.assertIn("https://lendpoint.africa/app", text)
        self.assertNotIn(".lendpoint.africa", text)

    def test_channel_off_message_on_sign_in(self):
        self.mobile_channel.is_enabled = False
        self.mobile_channel.save()
        response = self._login("0700000301")
        self.assertEqual(response.status_code, 401)
        self.assertIn("App access hasn't been enabled", response.json()["detail"])


class NotificationChannelsTests(_MobileFixture):
    """Login details and reset codes go by SMS and, when on file, email."""

    def test_reset_code_goes_to_email_too(self):
        self.member_tu.email = "client@example.com"
        self.member_tu.save()
        with mock.patch("notifications.services.dispatcher.NotificationDispatcher.trigger",
                        return_value={"sms": True, "email": True}) as trigger:
            self._public_post("/api/v1/auth/password/reset-otp/request/", {"phone_number": "0700000301"})
        connection.set_tenant(self.tenant)
        recipient = trigger.call_args.kwargs["recipient"]
        self.assertEqual(recipient["email"], "client@example.com")
        self.assertEqual(recipient["phone_number"], "+254700000301")

    def test_failed_email_does_not_stop_sms(self):
        from notifications.services.dispatcher import NotificationDispatcher
        with mock.patch("notifications.services.dispatcher.EmailService.send_raw", side_effect=RuntimeError("smtp down")), \
             mock.patch("notifications.services.dispatcher.SMSService.send_raw") as sms:
            result = NotificationDispatcher().trigger(
                event="member_credentials_resent",
                recipient={"email": "client@example.com", "phone_number": "+254700000301", "name": "Mobile"},
                context={"raw_password": "Xk29#pq7", "member_full_name": "Mobile", "organization_name": "Org",
                         "app_download_link": "https://lendpoint.africa/app", "brand_signature": "-"},
            )
        sms.assert_called_once()
        self.assertTrue(result["sms"])
        self.assertFalse(result["email"])


class ContactChangeFirstEmailTests(_MobileFixture):
    """A first email is saved straight away; changes still need a code."""

    def _staff_token(self):
        from accounts.api.serializers.login import TenantTokenObtainPairSerializer
        return str(TenantTokenObtainPairSerializer.get_token(self.admin.user).access_token)

    def _request(self, field, value):
        with mock.patch("notifications.services.dispatcher.NotificationDispatcher.trigger") as trigger:
            response = self._call("post", f"/api/v1/members/{self.member.pk}/contact-change/request/",
                                  self._staff_token(), {"field": field, "value": value})
        return response, trigger

    def test_first_email_saved_without_code(self):
        response, trigger = self._request("email", "first@example.com")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertTrue(response.json()["applied"])
        trigger.assert_not_called()
        self.member_tu.refresh_from_db()
        self.assertEqual(self.member_tu.email, "first@example.com")

    def test_changing_existing_email_needs_code(self):
        self.member_tu.email = "old@example.com"
        self.member_tu.save()
        response, trigger = self._request("email", "new@example.com")
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("applied", response.json())
        trigger.assert_called_once()
        self.member_tu.refresh_from_db()
        self.assertEqual(self.member_tu.email, "old@example.com")

    def test_phone_change_always_needs_code(self):
        response, trigger = self._request("phone_number", "+254700000377")
        self.assertNotIn("applied", response.json())
        trigger.assert_called_once()

    def test_invalid_first_email_rejected(self):
        response, _ = self._request("email", "not-an-email")
        self.assertEqual(response.status_code, 400)


class LoanEventsReachInAppInboxTests(_MobileFixture):
    """Regression: loan events were email/SMS only — the app's Alerts were empty."""

    def _trigger(self, event):
        from notifications.services.dispatcher import NotificationDispatcher
        with mock.patch("notifications.services.dispatcher.EmailService.send_raw"), \
             mock.patch("notifications.services.dispatcher.SMSService.send_raw"), \
             mock.patch("notifications.services.push_service._push_to_channel"), \
             mock.patch("notifications.services.expo_push_service.send_expo_push"):
            NotificationDispatcher().trigger(
                event=event,
                recipient={"email": None, "phone_number": "+254700000301", "name": "Mobile Borrower"},
                context={"member_name": "Mobile", "member_first_name": "Mobile", "loan_ref": "LN26001",
                         "amount_paid": "100", "outstanding_balance": "500", "next_due_date": "-",
                         "brand_signature": "-", "organization_name": "Org"},
            )

    def test_disbursement_creates_in_app_notification(self):
        from notifications.models.in_app import InAppNotification
        self._trigger("loan_disbursement")
        note = InAppNotification.objects.get(user_id=self.member_tu.user_id)
        self.assertEqual(note.event_type, "loan_disbursed")
        self.assertEqual(note.title, "Disbursement")

        token = self._member_token()
        listed = self._call("get", "/api/v1/notifications/", token).json()
        items = listed.get("results", listed) if isinstance(listed, dict) else listed
        self.assertTrue(any(n["title"] == "Disbursement" for n in items))

    def test_staff_only_event_is_not_put_in_member_inbox(self):
        from notifications.models.in_app import InAppNotification
        self._trigger("collection_target_set")
        self.assertFalse(InAppNotification.objects.filter(user_id=self.member_tu.user_id).exists())


class ActivityIncludesLoanEventsTests(_MobileFixture):
    """Rollovers/penalties move no ledger money but belong in the client's Activity."""

    def test_rollover_listed_once_and_no_application_events(self):
        from loans.models.loan_audit_log import LoanAuditLog
        loan = self._disbursed_loan()
        LoanAuditLog.record(loan=loan, event_type=LoanAuditLog.EventType.ROLLED_OVER,
                            description="Loan rolled over.", amount=Decimal("300"),
                            metadata={"new_loan_ref": "LN99999"})
        LoanAuditLog.record(loan=loan, event_type=LoanAuditLog.EventType.ROLLED_OVER,
                            description="Created from rollover.", amount=Decimal("300"),
                            metadata={"original_loan_ref": "LN00000"})
        token = self._member_token()

        lines = self._call("get", "/api/v1/portal/statements/?include_events=1", token).json()["results"]
        labels = [l["label"] for l in lines]
        self.assertEqual(labels.count("Rolled over to LN99999"), 1)
        self.assertIn("Disbursement", labels)
        # The approval recorded by _disbursed_loan() is application workflow — not shown.
        self.assertFalse(any("approv" in l.lower() for l in labels))

        # Without the flag (web portal) the statement is the plain ledger.
        plain = self._call("get", "/api/v1/portal/statements/", token).json()["results"]
        self.assertFalse(any(l["label"].startswith("Rolled over") for l in plain))


class StaffOverviewAndTransactionsTests(_MobileFixture):

    def _staff_token(self):
        from accounts.api.serializers.login import TenantTokenObtainPairSerializer
        return str(TenantTokenObtainPairSerializer.get_token(self.admin.user).access_token)

    def test_outstanding_is_what_open_loans_still_owe(self):
        """Regression: disbursed − repaid went negative once interest was paid."""
        loan = self._disbursed_loan("10000")
        data = self._call("get", "/api/v1/analytics/overview/", self._staff_token()).json()
        self.assertEqual(Decimal(data["outstanding_balance"]), loan.outstanding_balance)

    def test_transactions_feed_has_labels_names_and_filters(self):
        self._disbursed_loan()
        token = self._staff_token()
        rows = self._call("get", "/api/v1/analytics/transactions/?range=today", token).json()["results"]
        self.assertTrue(rows)
        self.assertEqual(rows[0]["label"], "Disbursement")
        self.assertEqual(rows[0]["member_name"], "Mobile Borrower")
        recent = self._call("get", "/api/v1/analytics/recent-transactions/", token).json()
        self.assertEqual(recent[0]["label"], "Disbursement")

    def test_members_cannot_use_staff_transactions(self):
        self.assertEqual(self._call("get", "/api/v1/analytics/transactions/", self._member_token()).status_code, 403)


class StaffDeleteAccountTests(_MobileFixture):

    def _admin_token(self, tenant_user):
        from accounts.api.serializers.login import TenantTokenObtainPairSerializer
        return str(TenantTokenObtainPairSerializer.get_token(tenant_user.user).access_token)

    def test_only_admin_cannot_delete_themselves(self):
        r = self._call("post", "/api/v1/auth/delete-account/", self._admin_token(self.admin), {"password": PASSWORD})
        self.assertEqual(r.status_code, 400)
        self.assertIn("only admin", r.json()["error"])

    def test_admin_can_delete_when_another_admin_exists(self):
        from tenant_accounts.models.tenant_user import TenantUser
        TenantUser.objects.create_business_admin(
            first_name="Second", last_name="Admin", phone_number="+254700000304",
            email="second.admin@example.com", password=PASSWORD,
        )
        r = self._call("post", "/api/v1/auth/delete-account/", self._admin_token(self.admin), {"password": PASSWORD})
        self.assertEqual(r.status_code, 200, r.content)
        self.admin.user.refresh_from_db()
        self.assertFalse(self.admin.user.is_active)


class InAppMessageTests(_MigratedTenantTestCase):
    """The inbox gets one-liners, not the long signed SMS text."""

    def test_disbursement_is_short_and_never_mentions_approval(self):
        from notifications.in_app_messages import in_app_message
        text = in_app_message("loan_disbursement", {
            "disbursed_amount": "500.0", "loan_ref": "LN26004", "total_repayment": "600.0",
            "due_date": "20 Nov 2026", "member_name": "Jane",
        }, fallback="SMS")
        self.assertEqual(text, "KSh 500 sent for LN26004. Repay KSh 600 by 20 Nov 2026.")
        self.assertNotIn("approved", text.lower())

    def test_missing_context_falls_back_to_sms_text(self):
        from notifications.in_app_messages import in_app_message
        self.assertEqual(in_app_message("loan_overdue", {}, fallback="SMS"), "SMS")
        self.assertEqual(in_app_message("unknown_event", {"x": 1}, fallback="SMS"), "SMS")


class AdminPortalMobileAppSwitchTests(_MigratedTenantTestCase):
    """The platform admin portal turns the app on/off per institution
    (PATCH /clients/<id>/ {mobile_app_enabled})."""

    def _patch(self, user, payload):
        from rest_framework.test import APIRequestFactory, force_authenticate
        from clients.api.views.client_views import ClientDetailView
        connection.set_schema_to_public()
        request = APIRequestFactory().patch(f"/api/v1/clients/{self.tenant.pk}/", payload, format="json")
        force_authenticate(request, user=user)
        response = ClientDetailView.as_view()(request, id=self.tenant.pk)
        connection.set_tenant(self.tenant)
        return response

    def test_platform_admin_switches_app_on_and_off(self):
        from django.contrib.auth import get_user_model
        root = get_user_model().objects.create_superuser(email="root-app@example.com", password="TestPass123!")
        on = self._patch(root, {"mobile_app_enabled": True})
        self.assertEqual(on.status_code, 200, on.data)
        self.assertTrue(on.data["data"]["mobile_app_enabled"])
        off = self._patch(root, {"mobile_app_enabled": False})
        self.assertFalse(off.data["data"]["mobile_app_enabled"])
        self.tenant.refresh_from_db()
        self.assertFalse(self.tenant.mobile_app_enabled)

    def test_rejects_non_boolean(self):
        from django.contrib.auth import get_user_model
        root = get_user_model().objects.create_superuser(email="root-app2@example.com", password="TestPass123!")
        self.assertEqual(self._patch(root, {"mobile_app_enabled": "yes"}).status_code, 400)
