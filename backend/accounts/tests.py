"""
Regression coverage for the EXECUTION_PLAYBOOK.md §4 "go beyond the written
brief" check: LendPoint's /super-admin/ Django admin panel had the identical
gap ChamaPoint's audit found — django-axes was a pinned dependency
(requirements.txt) but never wired into INSTALLED_APPS/AUTHENTICATION_BACKENDS/
MIDDLEWARE, so repeated bad-password attempts against a real admin account
were never locked out. Fixed by mirroring ChamaPoint's proven axes config
(lendpoint/settings/base.py).

Exercises the real django.contrib.auth.authenticate() entry point (not axes
internals directly) so the signal wiring that axes depends on is actually
proven live, not just "present in settings".
"""
import json
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import authenticate, get_user_model
from django.core.cache import cache
from django.db import connection
from django.test import TestCase, RequestFactory, Client, override_settings

from insights.tests import _MigratedTenantTestCase

User = get_user_model()


class SuperAdminBruteForceLockoutTests(TestCase):
    """
    Runs in the public schema — GlobalUser/axes are both SHARED_APPS.

    SMSService.send_raw is patched for the whole class: SecurityAlertService
    always sends through the platform's real Intouch VAS account by design
    (see lendpoint/common/security_alerts.py's own docstring) — there is no
    test/sandbox mode, so leaving this unpatched sends a real SMS on every
    run against an environment with real provider credentials (confirmed
    the hard way — see conversation).
    """

    def setUp(self):
        # SecurityAlertService's cooldown lives in Redis, which (unlike the
        # test DB) is NOT rolled back between tests — a real send from an
        # earlier run leaves a 15-minute suppression key that would make
        # this test see 0 calls and look like the wiring is broken.
        cache.clear()
        self.factory = RequestFactory()
        self.user = User.objects.create_super_admin(
            email="super.admin@example.com", password="CorrectHorseBatteryStaple1!",
        )
        sms_patcher = patch("notifications.services.sms_service.SMSService.send_raw")
        self.mock_send_raw = sms_patcher.start()
        self.addCleanup(sms_patcher.stop)

    def _attempt(self, password):
        request = self.factory.post("/super-admin/login/")
        request.META["REMOTE_ADDR"] = "203.0.113.7"
        return authenticate(request, username="super.admin@example.com", password=password)

    def test_locked_out_after_failure_limit(self):
        # AXES_FAILURE_LIMIT = 5 — the 5 wrong attempts below all correctly fail;
        # the exploit this closes is that a 6th attempt with the CORRECT
        # password used to still succeed. It must not once locked out.
        for _ in range(4):
            self.assertIsNone(self._attempt("wrong-password"))

        # The 5th failure crosses AXES_FAILURE_LIMIT and must fire the
        # security alert (accounts/signals.py) — not just log-and-hope.
        self.assertIsNone(self._attempt("wrong-password"))
        self.mock_send_raw.assert_called_once()
        self.assertIn("account_lockout", self.mock_send_raw.call_args.kwargs["message"])

        self.assertIsNone(self._attempt("CorrectHorseBatteryStaple1!"))

    def test_correct_password_still_works_below_the_limit(self):
        """The fix must not break normal login."""
        for _ in range(3):
            self.assertIsNone(self._attempt("wrong-password"))

        self.assertEqual(self._attempt("CorrectHorseBatteryStaple1!"), self.user)

    def test_password_reset_lifts_the_lockout(self):
        """2026-12-06 (Nyambura): a reset used to leave the account locked for the rest
        of the hour, so the NEW password kept failing too."""
        from django.contrib.auth.tokens import PasswordResetTokenGenerator
        from django.utils.encoding import force_bytes
        from django.utils.http import urlsafe_base64_encode
        for _ in range(5):
            self._attempt("wrong-password")
        self.assertIsNone(self._attempt("CorrectHorseBatteryStaple1!"))  # locked

        res = Client().post(
            "/api/v1/auth/password/reset/confirm/",
            data={"uid": urlsafe_base64_encode(force_bytes(self.user.pk)),
                  "token": PasswordResetTokenGenerator().make_token(self.user),
                  "new_password": "BrandNewPassword456!"},
            content_type="application/json",
            HTTP_HOST="localhost", HTTP_X_TENANT="public", HTTP_X_FORWARDED_PROTO="https",
        )
        self.assertEqual(res.status_code, 200, res.content)
        self.user.refresh_from_db()
        self.assertEqual(
            authenticate(self._req(), username="super.admin@example.com", password="BrandNewPassword456!"),
            self.user,
        )

    def _req(self):
        request = self.factory.post("/super-admin/login/")
        request.META["REMOTE_ADDR"] = "203.0.113.7"
        return request

    def test_login_warns_before_pausing_and_says_how_to_get_back_in(self):
        from django.conf import settings as dj_settings
        def login(pw):
            return Client().post(
                "/api/v1/auth/login/", data={"email": "super.admin@example.com", "password": pw},
                content_type="application/json",
                HTTP_HOST="localhost", HTTP_X_TENANT="public", HTTP_X_FORWARDED_PROTO="https",
            ).content.decode()
        bodies = [login("wrong-password") for _ in range(5)]
        self.assertNotIn("tries left", bodies[1])
        self.assertIn("2 tries left", bodies[2])
        self.assertIn("1 try left", bodies[3])
        self.assertIn("Forgot password", bodies[3])
        self.assertIn("paused for an hour", login("CorrectHorseBatteryStaple1!"))
        self.assertIn("Forgot password", dj_settings.AXES_COOLOFF_MESSAGE)


class LoginOTPFlowTests(TestCase):
    """
    Real end-to-end coverage of the login second-factor feature (login
    itself, not axes) — TenantTokenObtainPairSerializer._requires_otp,
    LoginOTPService, LoginView/LoginOTPVerifyView. Runs in the public
    schema: super-admin login is the simplest case that requires OTP
    (is_superuser=True) with no tenant schema needed at all.

    EmailService/SMSService mocked throughout — NotificationDispatcher
    sends through both real providers with no sandbox mode.
    """

    def setUp(self):
        cache.clear()
        email_patcher = patch("notifications.services.email_service.EmailService.send_raw")
        self.mock_send_email = email_patcher.start()
        self.addCleanup(email_patcher.stop)
        sms_patcher = patch("notifications.services.sms_service.SMSService.send_raw")
        self.mock_send_sms = sms_patcher.start()
        self.addCleanup(sms_patcher.stop)

        self.user = User.objects.create_super_admin(
            email="otp.admin@example.com", password="CorrectHorseBatteryStaple1!",
        )

    def _login(self, password="CorrectHorseBatteryStaple1!"):
        return Client().post(
            "/api/v1/auth/login/",
            data={"email": "otp.admin@example.com", "password": password},
            content_type="application/json",
            HTTP_HOST="localhost", HTTP_X_TENANT="public",
        )

    def _extract_code(self):
        """Pull the real, randomly-generated OTP code from the mocked send
        instead of guessing it — this is what a real email/SMS would have
        carried."""
        email_body = self.mock_send_email.call_args.kwargs["body"]
        import re
        match = re.search(r">(\d{6})<", email_body)
        return match.group(1)

    def _verify(self, login_ref, code):
        return Client().post(
            "/api/v1/auth/login/verify-otp/",
            data={"login_ref": login_ref, "code": code},
            content_type="application/json",
            HTTP_HOST="localhost", HTTP_X_TENANT="public",
        )

    def test_superadmin_login_requires_otp_not_direct_tokens(self):
        response = self._login()
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertTrue(body["otp_required"])
        self.assertIn("login_ref", body)
        self.assertNotIn("access", body)
        self.mock_send_email.assert_called_once()
        # No SMS: this test user has no phone_number set, and the
        # dispatcher correctly skips a channel with no valid recipient —
        # confirmed separately (test_correct_code_completes_login...) that
        # the email channel alone is enough to complete the flow.
        self.mock_send_sms.assert_not_called()

    def test_correct_code_completes_login_with_real_tokens(self):
        login_response = self._login()
        login_ref = login_response.json()["login_ref"]
        code = self._extract_code()

        verify_response = self._verify(login_ref, code)
        self.assertEqual(verify_response.status_code, 200)
        body = verify_response.json()
        self.assertIn("access", body)
        self.assertIn("refresh", body)
        self.assertEqual(body["schema"], "public")

    def test_wrong_code_rejected_without_issuing_tokens(self):
        login_response = self._login()
        login_ref = login_response.json()["login_ref"]

        verify_response = self._verify(login_ref, "000000")
        self.assertEqual(verify_response.status_code, 400)
        self.assertNotIn("access", verify_response.json())

    def test_five_wrong_codes_lock_out_and_alert_even_with_correct_code_after(self):
        login_response = self._login()
        login_ref = login_response.json()["login_ref"]
        real_code = self._extract_code()

        # MAX_ATTEMPTS=5 is checked as a guard ("attempts >= 5") BEFORE the
        # password check on each call, so it takes 5 calls to record 5
        # failures and a 6th to actually trip the guard and lock out.
        for _ in range(6):
            self._verify(login_ref, "000000")

        # 5 wrong attempts on a password-verified login is a strong
        # brute-force/compromised-password signal — must alert.
        alert_calls = [
            c for c in self.mock_send_sms.call_args_list
            if "Login OTP brute-force lockout" in c.kwargs.get("message", "")
        ]
        self.assertTrue(alert_calls, "expected a SecurityAlertService SMS for the lockout")

        # Even the real code must now be rejected — the ref was invalidated.
        final = self._verify(login_ref, real_code)
        self.assertEqual(final.status_code, 400)

    def test_email_provider_down_and_no_phone_gives_clear_503_not_500(self):
        # The dev/prod failure this guards: the email provider rejecting the
        # send used to escape as a 500, shown by the SPA as "check your credentials".
        self.mock_send_email.side_effect = RuntimeError("email provider 401")
        response = self._login()
        self.assertEqual(response.status_code, 503)
        self.assertIn("couldn't send your login code", response.json()["detail"])
        self.assertNotIn("access", response.json())
        self.assertNotIn("login_ref", response.json())

    def test_email_provider_down_falls_back_to_sms(self):
        # Previously the dispatcher raised on the email failure before it
        # ever reached the SMS step, so a working phone never got the code.
        self.user.phone_number = "+254700000555"
        self.user.save(update_fields=["phone_number"])
        self.mock_send_email.side_effect = RuntimeError("email provider down")
        # Single-code mode (dual off) is where one channel may stand in for the other.
        with patch("notifications.services.sms_service.SMSService._get_system_config", return_value=object()), \
                patch.dict("os.environ", {"PLATFORM_LOGIN_DUAL_OTP": "0"}):
            response = self._login()
        self.assertEqual(response.status_code, 200, response.content)
        self.assertTrue(response.json()["otp_required"])
        self.mock_send_sms.assert_called_once()

    def test_platform_staff_login_requires_otp_too(self):
        """
        Every public-schema (platform) login needs the code. This used to
        be superuser-only, so a platform_staff password alone minted tokens;
        tightened after the 2026-11-19 brute-force attempt.
        """
        User.objects.create_platform_staff(
            email="platform.staff@example.com", password="CorrectHorseBatteryStaple1!",
        )
        response = Client().post(
            "/api/v1/auth/login/",
            data={"email": "platform.staff@example.com", "password": "CorrectHorseBatteryStaple1!"},
            content_type="application/json",
            HTTP_HOST="localhost", HTTP_X_TENANT="public",
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.assertTrue(response.json()["otp_required"])
        self.assertNotIn("access", response.json())

    # ── 2026-11-19: dual codes, resend cooldown, send cap ──────────────────

    def _with_phone(self):
        self.user.phone_number = "+254799043853"
        self.user.save(update_fields=["phone_number"])
        p = patch("notifications.services.sms_service.SMSService._get_system_config", return_value=object())
        p.start()
        self.addCleanup(p.stop)

    def _sms_code(self):
        import re
        messages = [c.kwargs.get("message", "") for c in self.mock_send_sms.call_args_list]
        return re.search(r"\b(\d{6})\b", messages[-1]).group(1)

    def test_platform_login_with_phone_needs_both_codes(self):
        self._with_phone()
        body = self._login().json()
        self.assertTrue(body["otp_dual"])
        email_code, sms_code = self._extract_code(), self._sms_code()
        self.assertNotEqual(email_code, sms_code)

        ref = body["login_ref"]
        verify = lambda **d: Client().post(
            "/api/v1/auth/login/verify-otp/", data={"login_ref": ref, **d},
            content_type="application/json", HTTP_HOST="localhost", HTTP_X_TENANT="public")
        # Either code alone — i.e. one compromised channel — is not enough.
        self.assertEqual(verify(code=email_code).status_code, 400)
        self.assertEqual(verify(code=sms_code, sms_code=sms_code).status_code, 400)
        self.assertEqual(verify(code=sms_code, sms_code=email_code).status_code, 400)
        ok = verify(code=email_code, sms_code=sms_code)
        self.assertEqual(ok.status_code, 200, ok.content)
        self.assertIn("access", ok.json())

    def test_dual_login_fails_closed_when_sms_cannot_send(self):
        self._with_phone()
        self.mock_send_sms.side_effect = RuntimeError("sms provider down")
        response = self._login()
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("login_ref", response.json())

    def test_repeat_login_within_a_minute_reuses_pending_code(self):
        # A password manager auto-submitting on page load must not text a
        # fresh code every time.
        first = self._login().json()["login_ref"]
        second = self._login().json()["login_ref"]
        self.assertEqual(first, second)
        self.mock_send_email.assert_called_once()

    def test_send_cap_per_hour(self):
        from accounts.services import login_otp_service as svc
        for _ in range(svc.MAX_SENDS_PER_HOUR):
            self.assertEqual(self._login().status_code, 200)
            cache.delete(f"login_otp_last:public:{self.user.pk}")  # step past the cooldown
        response = self._login()
        self.assertEqual(response.status_code, 429)
        self.assertEqual(self.mock_send_email.call_count, svc.MAX_SENDS_PER_HOUR)


class LoginHoneypotTests(TestCase):
    """
    Regression coverage for the honeypot field added to both login
    surfaces (API login used by both SPAs, and the Django /super-admin/
    login form) — catches scripted submitters that fill every input
    blindly, including hidden ones a real user never sees. See
    TenantTokenObtainPairSerializer._check_honeypot and
    GlobalUserLoginForm._alert_honeypot.
    """

    def setUp(self):
        cache.clear()
        sms_patcher = patch("notifications.services.sms_service.SMSService.send_raw")
        self.mock_send_sms = sms_patcher.start()
        self.addCleanup(sms_patcher.stop)
        email_patcher = patch("notifications.services.email_service.EmailService.send_raw")
        self.mock_send_email = email_patcher.start()
        self.addCleanup(email_patcher.stop)

        self.user = User.objects.create_super_admin(
            email="hp.admin@example.com", password="CorrectHorseBatteryStaple1!",
        )

    def _honeypot_alert_calls(self):
        return [
            c for c in self.mock_send_sms.call_args_list
            if "honeypot" in c.kwargs.get("message", "").lower()
        ]

    def test_api_login_with_honeypot_filled_is_rejected_and_alerts(self):
        response = Client().post(
            "/api/v1/auth/login/",
            data={
                "email": "hp.admin@example.com",
                "password": "CorrectHorseBatteryStaple1!",
                "hp_website": "http://spam.example",
            },
            content_type="application/json",
            HTTP_HOST="localhost", HTTP_X_TENANT="public",
        )
        self.assertEqual(response.status_code, 401)
        body = response.json()
        self.assertNotIn("otp_required", body)
        self.assertNotIn("access", body)
        self.assertTrue(self._honeypot_alert_calls(), "expected a honeypot SMS alert")

    def test_api_login_without_honeypot_still_works_normally(self):
        """The field is fully optional — correct credentials with no hp
        value at all must behave exactly as before (goes to OTP)."""
        response = Client().post(
            "/api/v1/auth/login/",
            data={"email": "hp.admin@example.com", "password": "CorrectHorseBatteryStaple1!"},
            content_type="application/json",
            HTTP_HOST="localhost", HTTP_X_TENANT="public",
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json().get("otp_required"))
        self.assertFalse(self._honeypot_alert_calls())


class DjangoAdminRemovedTests(TestCase):
    """
    The Django /super-admin/ panel was unrouted on 2026-11-19. The operator
    uses admin.lendpoint.africa (API login + OTP) only, and /super-admin/
    was the target of ~800 password attempts that night. It must stay gone.
    """

    def test_super_admin_and_admin_paths_are_not_served(self):
        for path in ("/super-admin/", "/super-admin/login/", "/admin/"):
            with self.subTest(path=path):
                response = self.client.get(path, HTTP_HOST="localhost")
                self.assertNotIn(response.status_code, (200, 301, 302), path)


class PasswordResetFlowTests(TestCase):
    """
    Regression coverage for the self-service "forgot password" flow the
    operator reported as completely broken (finpoint.lendpoint.africa/
    forgot-password 404'd). Root cause was two-fold: the frontend linked
    to /forgot-password while the only registered route was /reset-password,
    and even that route rendered an unimplemented stub — the backend
    request view (PasswordResetRequestView) never actually looked up the
    user, generated a token, or sent anything; it just returned a canned
    message. PasswordResetConfirmView was real but would 500 on a
    malformed uid instead of a clean 400.
    """

    def setUp(self):
        email_patcher = patch("notifications.services.email_service.EmailService.send_raw")
        self.mock_send_email = email_patcher.start()
        self.addCleanup(email_patcher.stop)

        self.user = User.objects.create_super_admin(
            email="reset.me@example.com", password="OldPassword123!",
        )

    def _request_reset(self, email, origin="https://finpoint.lendpoint.africa"):
        return Client().post(
            "/api/v1/auth/password/reset/",
            data={"email": email},
            content_type="application/json",
            HTTP_HOST="localhost", HTTP_X_TENANT="public",
            HTTP_ORIGIN=origin,
            # Matches how nginx really talks to Django in prod
            # (SECURE_PROXY_SSL_HEADER) — needed under prod settings, where
            # SECURE_SSL_REDIRECT would otherwise 301 a plain-HTTP test
            # request before it ever reaches the view.
            HTTP_X_FORWARDED_PROTO="https",
        )

    def _confirm_reset(self, uid, token, new_password):
        return Client().post(
            "/api/v1/auth/password/reset/confirm/",
            data={"uid": uid, "token": token, "new_password": new_password},
            content_type="application/json",
            HTTP_HOST="localhost", HTTP_X_TENANT="public",
            HTTP_X_FORWARDED_PROTO="https",
        )

    def _extract_reset_link(self):
        body = self.mock_send_email.call_args.kwargs["body"]
        import re
        match = re.search(r'href="([^"]+)"', body)
        # The template autoescapes "&" to "&amp;" inside the href (mail
        # clients decode it) — undo that before parsing the query string.
        import html
        return html.unescape(match.group(1))

    def _uid_and_token_from_link(self, link):
        from urllib.parse import urlparse, parse_qs
        query = parse_qs(urlparse(link).query)
        return query["uid"][0], query["token"][0]

    def test_request_for_registered_email_sends_a_working_reset_link(self):
        response = self._request_reset("reset.me@example.com")
        self.assertEqual(response.status_code, 200)
        self.assertIn("If that email is registered", response.json()["message"])
        self.mock_send_email.assert_called_once()

        link = self._extract_reset_link()
        # The link must point back to whichever app actually made the
        # request (via Origin), never a hardcoded domain.
        self.assertTrue(link.startswith("https://finpoint.lendpoint.africa/reset-password?"))

    def test_reset_link_falls_back_to_default_origin_for_untrusted_origin(self):
        self._request_reset("reset.me@example.com", origin="https://evil.example.com")
        link = self._extract_reset_link()
        self.assertTrue(link.startswith("https://www.lendpoint.africa/reset-password?"))

    def test_request_for_unregistered_email_gives_same_response_and_sends_nothing(self):
        """Must not leak whether an email is actually registered."""
        response = self._request_reset("nobody.here@example.com")
        self.assertEqual(response.status_code, 200)
        self.assertIn("If that email is registered", response.json()["message"])
        self.mock_send_email.assert_not_called()

    def test_full_flow_actually_changes_the_password(self):
        self._request_reset("reset.me@example.com")
        uid, token = self._uid_and_token_from_link(self._extract_reset_link())

        confirm_response = self._confirm_reset(uid, token, "BrandNewPassword456!")
        self.assertEqual(confirm_response.status_code, 200)

        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("BrandNewPassword456!"))
        self.assertFalse(self.user.check_password("OldPassword123!"))

    def test_token_cannot_be_reused_after_a_successful_reset(self):
        self._request_reset("reset.me@example.com")
        uid, token = self._uid_and_token_from_link(self._extract_reset_link())
        self._confirm_reset(uid, token, "FirstNewPassword456!")

        second_attempt = self._confirm_reset(uid, token, "SecondNewPassword789!")
        self.assertEqual(second_attempt.status_code, 400)

        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("FirstNewPassword456!"))

    def test_wrong_token_is_rejected(self):
        self._request_reset("reset.me@example.com")
        uid, _ = self._uid_and_token_from_link(self._extract_reset_link())

        response = self._confirm_reset(uid, "not-a-real-token", "WhateverPassword456!")
        self.assertEqual(response.status_code, 400)

    def test_malformed_uid_returns_a_clean_400_not_a_crash(self):
        response = self._confirm_reset("not-valid-base64!!", "some-token", "WhateverPassword456!")
        self.assertEqual(response.status_code, 400)


class TenantStaffLoginOTPTests(_MigratedTenantTestCase):
    """
    Same feature, tenant-schema side: business_admin (otp_login_enabled=
    True by default) vs member (never OTP-gated) vs the Profile → Security
    self-service toggle actually taking effect on the next login.
    """

    def setUp(self):
        self.schema = connection.schema_name
        cache.clear()
        email_patcher = patch("notifications.services.email_service.EmailService.send_raw")
        self.mock_send_email = email_patcher.start()
        self.addCleanup(email_patcher.stop)
        sms_patcher = patch("notifications.services.sms_service.SMSService.send_raw")
        self.mock_send_sms = sms_patcher.start()
        self.addCleanup(sms_patcher.stop)

        from tenant_accounts.models.tenant_user import TenantUser
        self.admin_tenant_user = TenantUser.objects.create_business_admin(
            first_name="Staff", last_name="Otp", phone_number="+254700000090",
            email="staff.otp@example.com", password="TestPass123!",
        )
        self.member_tenant_user = TenantUser.objects.create_member(
            first_name="Member", last_name="Otp", phone_number="+254700000091",
        )
        from members.models.member import Member
        from members.models.member_access_channel import MemberAccessChannel, AccessChannel
        member = Member.objects.create(
            tenant_user=self.member_tenant_user, credit_score=90,
            loan_limit=Decimal("100000.00"), is_activated=True,
        )
        MemberAccessChannel.objects.create(member=member, channel=AccessChannel.WEB, is_enabled=True)

    def _login(self, email, password):
        return Client().post(
            "/api/v1/auth/login/",
            data={"email": email, "password": password},
            content_type="application/json",
            HTTP_HOST="localhost", HTTP_X_TENANT=self.schema,
        )

    def test_business_admin_requires_otp_by_default(self):
        response = self._login("staff.otp@example.com", "TestPass123!")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["otp_required"])

    def test_member_role_never_requires_otp(self):
        """
        Members normally authenticate via PIN on a different endpoint, not
        password on this one — going through the full HTTP login flow here
        would just test credential-type mismatch, not the OTP gate itself.
        Call _requires_otp() directly against the real member account.
        """
        from accounts.api.serializers.login import TenantTokenObtainPairSerializer
        serializer = TenantTokenObtainPairSerializer()
        self.assertFalse(serializer._requires_otp(self.member_tenant_user.user))

    def test_disabling_otp_via_profile_skips_it_on_next_login(self):
        from rest_framework_simplejwt.tokens import RefreshToken
        refresh = RefreshToken.for_user(self.admin_tenant_user.user)
        # Real login tokens carry the tenant's schema; /auth/profile/ now runs
        # TenantJWTAuthentication, which checks it.
        refresh["schema"] = self.schema
        token = str(refresh.access_token)

        update_response = Client().put(
            "/api/v1/auth/profile/",
            data=json.dumps({"otp_login_enabled": False}),
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {token}",
            HTTP_X_TENANT=self.schema, HTTP_HOST="localhost",
        )
        self.assertEqual(update_response.status_code, 200)

        login_response = self._login("staff.otp@example.com", "TestPass123!")
        self.assertEqual(login_response.status_code, 200)
        body = login_response.json()
        self.assertNotIn("otp_required", body)
        self.assertIn("access", body)
