"""
Staff sign-in switch (TenantUser.login_enabled): off locks a staff member out of
the web and the app without suspending them; tokens already issued stop working.
Plus: only business admins may change organization settings.
"""
from unittest import mock

from django.db import connection
from django.test import Client, override_settings
from rest_framework_simplejwt.tokens import RefreshToken

from insights.tests import _MigratedTenantTestCase


class StaffLoginSwitchTests(_MigratedTenantTestCase):

    def setUp(self):
        from staff.models.staff import Staff
        from tenant_accounts.models.tenant_user import TenantUser

        self.schema = connection.schema_name
        self.admin = TenantUser.objects.create_business_admin(
            first_name="Ada", last_name="Admin", phone_number="+254700000060",
            email="ada.switch@example.com", password="TestPass123!")
        self.officer = TenantUser.objects.create_loan_officer(
            first_name="Otto", last_name="Officer", phone_number="+254700000061",
            email="otto.switch@example.com", password="TestPass123!")
        self.officer.otp_login_enabled = False
        self.officer.shift_enabled = False   # working hours are tested below, not here
        self.officer.save(update_fields=["otp_login_enabled", "shift_enabled"])
        self.staff = {tu.pk: Staff.objects.get_or_create(tenant_user=tu, defaults={"job_title": "Staff"})[0]
                      for tu in (self.admin, self.officer)}
        alerts = mock.patch("notifications.services.dispatcher.NotificationDispatcher.trigger", return_value={})
        alerts.start(); self.addCleanup(alerts.stop)

    def _call(self, actor, method, path, payload=None):
        refresh = RefreshToken.for_user(actor.user)
        refresh["schema"] = self.schema
        return getattr(Client(), method)(
            path, data=payload or {}, content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {refresh.access_token}", HTTP_X_TENANT=self.schema,
            HTTP_HOST="localhost", HTTP_X_FORWARDED_PROTO="https",
        )

    def _set_login(self, actor, target, on):
        return self._call(actor, "patch", f"/api/v1/staff/{self.staff[target.pk].pk}/update/", {"login_enabled": on})

    def _login(self, email):
        return Client().post("/api/v1/auth/login/", data={"email": email, "password": "TestPass123!"},
                             content_type="application/json", HTTP_HOST="localhost", HTTP_X_TENANT=self.schema)

    def test_switched_off_staff_cannot_sign_in_but_stay_active(self):
        self.assertEqual(self._login("otto.switch@example.com").status_code, 200)

        r = self._set_login(self.admin, self.officer, False)
        self.assertEqual(r.status_code, 200, r.content)
        self.officer.refresh_from_db()
        self.assertFalse(self.officer.login_enabled)
        self.assertTrue(self.officer.is_active)                       # not suspended
        self.assertFalse(self.staff[self.officer.pk].is_suspended)

        r = self._login("otto.switch@example.com")
        self.assertEqual(r.status_code, 401)
        self.assertIn("Sign-in has been switched off", r.content.decode())

        # A token issued before the switch no longer works.
        self.assertEqual(self._call(self.officer, "get", "/api/v1/auth/profile/").status_code, 401)

        self.assertEqual(self._set_login(self.admin, self.officer, True).status_code, 200)
        self.assertEqual(self._login("otto.switch@example.com").status_code, 200)

    def test_app_login_blocked(self):
        from accounts.services import mobile_session
        self.officer.login_enabled = False
        self.officer.save(update_fields=["login_enabled"])
        serializer = mock.Mock()
        tenant = mock.Mock(mobile_app_enabled=True)
        self.assertIn("switched off", mobile_session.access_error(serializer, self.officer.user, tenant))

    def test_cannot_switch_off_own_or_last_admin_sign_in(self):
        r = self._set_login(self.admin, self.admin, False)
        self.assertEqual(r.status_code, 400, r.content)
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.login_enabled)

    def test_list_shows_switch(self):
        r = self._call(self.admin, "get", "/api/v1/staff/staff-list/")
        self.assertEqual(r.status_code, 200, r.content)
        rows = r.json().get("results", r.json())
        self.assertTrue(all("login_enabled" in row for row in rows))

    def test_only_admins_change_organization_settings(self):
        payload = {"governance": {"interest_commission_enabled": True, "interest_commission_percent": "50"}}
        self.assertEqual(self._call(self.officer, "patch", "/api/v1/settings/organization-settings/", payload)
                         .status_code, 403)
        r = self._call(self.admin, "patch", "/api/v1/settings/organization-settings/", payload)
        self.assertEqual(r.status_code, 200, r.content)


@override_settings(STAFF_WORKING_HOURS_ENFORCED=True)
class WorkingHoursTests(_MigratedTenantTestCase):
    """Non-admin staff may be signed in only in their working hours (default Mon–Sat 08:00–18:00)."""

    def setUp(self):
        from tenant_accounts.models.tenant_user import TenantUser
        self.officer = TenantUser.objects.create_loan_officer(
            first_name="Hal", last_name="Hours", phone_number="+254700000062",
            email="hal.hours@example.com", password="TestPass123!")
        self.admin = TenantUser.objects.create_business_admin(
            first_name="Ann", last_name="Admin", phone_number="+254700000063",
            email="ann.hours@example.com", password="TestPass123!")

    def _at(self, iso):
        """A moment in the workspace's local time."""
        from datetime import datetime
        from zoneinfo import ZoneInfo
        from settings.utils import get_tenant_timezone_name
        return datetime.fromisoformat(iso).replace(tzinfo=ZoneInfo(get_tenant_timezone_name()))

    def test_default_monday_to_saturday_eight_to_six(self):
        o = self.officer
        self.assertEqual((o.shift_start.hour, o.shift_end.hour, o.shift_days), (8, 18, [0, 1, 2, 3, 4, 5]))
        self.assertIsNone(o.outside_shift_message(self._at("2026-12-14T09:30")))      # Monday
        self.assertIsNone(o.outside_shift_message(self._at("2026-12-19T17:59")))      # Saturday
        self.assertIn("outside your working hours", o.outside_shift_message(self._at("2026-12-14T07:59")))
        self.assertIsNotNone(o.outside_shift_message(self._at("2026-12-14T18:00")))
        self.assertIsNotNone(o.outside_shift_message(self._at("2026-12-20T10:00")))   # Sunday

    def test_admins_and_switched_off_hours_are_never_limited(self):
        self.assertIsNone(self.admin.outside_shift_message(self._at("2026-12-20T03:00")))
        self.officer.shift_enabled = False
        self.assertIsNone(self.officer.outside_shift_message(self._at("2026-12-20T03:00")))

    def test_overnight_shift(self):
        import datetime as dt
        o = self.officer
        o.shift_start, o.shift_end, o.shift_days = dt.time(22, 0), dt.time(6, 0), [0]   # Mon night
        self.assertIsNone(o.outside_shift_message(self._at("2026-12-14T23:00")))       # Mon 23:00
        self.assertIsNone(o.outside_shift_message(self._at("2026-12-15T05:00")))       # Tue 05:00, Mon's shift
        self.assertIsNotNone(o.outside_shift_message(self._at("2026-12-15T23:00")))    # Tue night: not a working day

    def test_login_refused_outside_hours(self):
        from unittest import mock
        self.officer.otp_login_enabled = False
        self.officer.save(update_fields=["otp_login_enabled"])
        login = lambda: Client().post(  # noqa: E731
            "/api/v1/auth/login/", data={"email": "hal.hours@example.com", "password": "TestPass123!"},
            content_type="application/json", HTTP_HOST="localhost", HTTP_X_TENANT=connection.schema_name)
        with mock.patch("django.utils.timezone.now", return_value=self._at("2026-12-20T10:00")):
            r = login()
        self.assertEqual(r.status_code, 401)
        self.assertIn("outside your working hours", r.content.decode())
        with mock.patch("django.utils.timezone.now", return_value=self._at("2026-12-14T10:00")):
            self.assertEqual(login().status_code, 200)
