"""
Mobile app PIN sign-in for clients (accounts.services.pin_login_service),
end to end through the real HTTP stack: phone → SMS code → trusted phone →
create PIN → PIN sign-in, plus the guards that make a 4-digit PIN safe.
SMS is mocked — nothing leaves the machine.
"""
from unittest import mock

from django.core.cache import cache
from django.db import connection
from django.test import Client

from accounts.services.pin_login_service import weak_pin_reason
from portal.test_mobile_app import _MobileFixture

PHONE = "0700000301"   # the fixture's client
GOOD_PIN = "4826"


class WeakPinTests(_MobileFixture):
    def test_weak_pins_refused(self):
        for pin in ("1111", "1234", "9876", "2580", "0301", "12a4", "123", "12345"):
            self.assertIsNotNone(weak_pin_reason(pin, "+254700000301"), pin)
        self.assertIsNone(weak_pin_reason(GOOD_PIN, "+254700000301"))


class _PinBase(_MobileFixture):
    def setUp(self):
        super().setUp()
        # Only this test's own counter — the cache may be shared with dev.
        cache.delete(f"pin_login_count:{self.member_tu.user.phone_number}")

    def _post(self, path, payload):
        response = Client().post(path, data=payload, content_type="application/json",
                                 HTTP_X_TENANT="public", HTTP_HOST="localhost")
        connection.set_tenant(self.tenant)
        return response

    def _start(self, phone=PHONE):
        sent = {}

        def capture(*args, **kwargs):
            sent.update(kwargs)
            return {"sms": True}

        with mock.patch("notifications.services.dispatcher.NotificationDispatcher.trigger", side_effect=capture):
            response = self._post("/api/v1/auth/pin/start/", {"phone": phone})
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()["ref"], sent.get("context", {}).get("otp_code")

    def _trusted_device(self):
        ref, code = self._start()
        response = self._post("/api/v1/auth/pin/verify/", {"ref": ref, "code": code, "device_name": "Test phone"})
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()

    def _device_with_pin(self):
        device = self._trusted_device()
        response = self._post("/api/v1/auth/pin/set/", {"device_token": device["device_token"], "pin": GOOD_PIN})
        self.assertEqual(response.status_code, 200, response.content)
        return device["device_token"]


class PinSignInTests(_PinBase):
    def test_full_flow_and_tokens_work(self):
        device = self._trusted_device()
        self.assertFalse(device["pin_set"])
        response = self._post("/api/v1/auth/pin/set/", {"device_token": device["device_token"], "pin": GOOD_PIN})
        self.assertEqual(response.status_code, 200, response.content)
        response = self._post("/api/v1/auth/pin/login/", {"device_token": device["device_token"], "pin": GOOD_PIN})
        self.assertEqual(response.status_code, 200, response.content)
        access = response.json()["access"]
        me = self._call("get", "/api/v1/auth/profile/", access)
        self.assertEqual(me.status_code, 200, me.content)

    def test_unknown_number_gets_same_answer_and_no_sms(self):
        ref, code = self._start("0799999999")
        self.assertTrue(ref)
        self.assertIsNone(code)

    def test_staff_number_gets_no_code(self):
        _, code = self._start("0700000302")    # the fixture's business admin
        self.assertIsNone(code)

    def test_wrong_code_refused(self):
        ref, _ = self._start()
        response = self._post("/api/v1/auth/pin/verify/", {"ref": ref, "code": "000000"})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["code"], "wrong_code")

    def test_weak_pin_refused_on_set(self):
        device = self._trusted_device()
        response = self._post("/api/v1/auth/pin/set/", {"device_token": device["device_token"], "pin": "1234"})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["code"], "weak_pin")

    def test_pin_useless_without_trusted_device(self):
        self._device_with_pin()
        response = self._post("/api/v1/auth/pin/login/", {"device_token": "made-up", "pin": GOOD_PIN})
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["code"], "device_unknown")

    def test_pin_cannot_be_changed_later_without_a_new_code(self):
        token = self._device_with_pin()
        response = self._post("/api/v1/auth/pin/set/", {"device_token": token, "pin": "7391"})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["code"], "verify_again")

    def test_three_wrong_locks_and_second_lockout_needs_sms(self):
        from tenant_accounts.models.tenant_user import TenantUser
        token = self._device_with_pin()
        for left in (2, 1):
            response = self._post("/api/v1/auth/pin/login/", {"device_token": token, "pin": "0000"})
            self.assertEqual(response.status_code, 401)
            self.assertEqual(response.json()["attempts_left"], left)
        response = self._post("/api/v1/auth/pin/login/", {"device_token": token, "pin": "0000"})
        self.assertEqual(response.status_code, 423)
        self.assertEqual(response.json()["code"], "locked")
        # Even the right PIN waits out the lock.
        response = self._post("/api/v1/auth/pin/login/", {"device_token": token, "pin": GOOD_PIN})
        self.assertEqual(response.status_code, 423)

        # Lock expires; three more wrong → second lockout → phone no longer trusted.
        TenantUser.objects.filter(pk=self.member_tu.pk).update(pin_locked_until=None)
        for _ in range(3):
            response = self._post("/api/v1/auth/pin/login/", {"device_token": token, "pin": "0000"})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["code"], "reset_required")
        response = self._post("/api/v1/auth/pin/login/", {"device_token": token, "pin": GOOD_PIN})
        self.assertEqual(response.json()["code"], "device_unknown")

        # Forgot PIN: SMS again, new PIN, back in.
        device = self._trusted_device()
        self.assertFalse(device["pin_set"])
        response = self._post("/api/v1/auth/pin/set/", {"device_token": device["device_token"], "pin": "7391"})
        self.assertEqual(response.status_code, 200, response.content)

    def test_password_user_enrolls_without_sms(self):
        access = self._member_token()
        response = self._call("post", "/api/v1/auth/pin/enroll/", access, {"device_name": "Test phone"})
        self.assertEqual(response.status_code, 200, response.content)
        response = self._post("/api/v1/auth/pin/set/", {"device_token": response.json()["device_token"], "pin": GOOD_PIN})
        self.assertEqual(response.status_code, 200, response.content)

    def test_app_switched_off_blocks_pin_sign_in(self):
        token = self._device_with_pin()
        type(self.tenant).objects.filter(pk=self.tenant.pk).update(mobile_app_enabled=False)
        response = self._post("/api/v1/auth/pin/login/", {"device_token": token, "pin": GOOD_PIN})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["code"], "access_denied")

    def test_pin_client_can_delete_account_with_pin(self):
        token = self._device_with_pin()
        access = self._post("/api/v1/auth/pin/login/", {"device_token": token, "pin": GOOD_PIN}).json()["access"]
        wrong = self._call("post", "/api/v1/auth/delete-account/", access, {"pin": "0000"})
        self.assertEqual(wrong.status_code, 400)
        response = self._call("post", "/api/v1/auth/delete-account/", access, {"pin": GOOD_PIN})
        self.assertEqual(response.status_code, 200, response.content)
        response = self._post("/api/v1/auth/pin/login/", {"device_token": token, "pin": GOOD_PIN})
        self.assertEqual(response.json()["code"], "device_unknown")


class PinCodePolicyTests(_PinBase):
    """Settings → Notifications: the sign-in code on (asked again after a long break) or off."""

    def _capture_post(self, path, payload):
        sent = {}

        def capture(*args, **kwargs):
            sent.update(kwargs)
            return {"sms": True}

        with mock.patch("notifications.services.dispatcher.NotificationDispatcher.trigger", side_effect=capture):
            response = self._post(path, payload)
        return response, sent.get("context", {}).get("otp_code")

    def test_code_asked_again_after_a_long_break(self):
        from datetime import timedelta
        from django.utils import timezone
        from accounts.models import TrustedDevice
        token = self._device_with_pin()
        TrustedDevice.lookup(token).__class__.objects.filter(revoked_at__isnull=True).update(
            last_used_at=timezone.now() - timedelta(days=40))
        response = self._post("/api/v1/auth/pin/login/", {"device_token": token, "pin": GOOD_PIN})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["code"], "code_required")

        response, code = self._capture_post("/api/v1/auth/pin/reverify/", {"device_token": token})
        self.assertEqual(response.status_code, 200, response.content)
        response = self._post("/api/v1/auth/pin/verify/", {"ref": response.json()["ref"], "code": code})
        self.assertEqual(response.status_code, 200, response.content)
        self.assertTrue(response.json()["pin_set"])          # same PIN, no need to make a new one
        new_token = response.json()["device_token"]
        response = self._post("/api/v1/auth/pin/login/", {"device_token": new_token, "pin": GOOD_PIN})
        self.assertEqual(response.status_code, 200, response.content)
        # The old phone record was replaced.
        self.assertEqual(self._post("/api/v1/auth/pin/login/", {"device_token": token, "pin": GOOD_PIN}).json()["code"],
                         "device_unknown")

    def test_short_break_is_pin_only(self):
        token = self._device_with_pin()
        response = self._post("/api/v1/auth/pin/login/", {"device_token": token, "pin": GOOD_PIN})
        self.assertEqual(response.status_code, 200, response.content)

    def test_code_off_phone_and_pin(self):
        from settings.models.notification_prefferences import NotificationPreferences
        prefs = NotificationPreferences.for_tenant()
        prefs.client_login_code_required = False
        prefs.save()
        self.member_tu.set_pin(GOOD_PIN)

        response, code = self._capture_post("/api/v1/auth/pin/start/", {"phone": PHONE})
        self.assertEqual(response.json()["next"], "pin")
        self.assertIsNone(code)                               # no SMS sent

        wrong = self._post("/api/v1/auth/pin/login-phone/", {"phone": PHONE, "pin": "0000"})
        self.assertEqual(wrong.status_code, 401)
        response = self._post("/api/v1/auth/pin/login-phone/", {"phone": PHONE, "pin": GOOD_PIN})
        self.assertEqual(response.status_code, 200, response.content)
        token = response.json()["device"]["device_token"]
        self.assertEqual(self._post("/api/v1/auth/pin/login/", {"device_token": token, "pin": GOOD_PIN}).status_code, 200)

        # Forgot PIN still sends a code.
        response, code = self._capture_post("/api/v1/auth/pin/start/", {"phone": PHONE, "forgot": True})
        self.assertEqual(response.json()["next"], "code")
        self.assertIsNotNone(code)

    def test_code_on_refuses_phone_and_pin(self):
        self.member_tu.set_pin(GOOD_PIN)
        response = self._post("/api/v1/auth/pin/login-phone/", {"phone": PHONE, "pin": GOOD_PIN})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["code"], "code_required")
