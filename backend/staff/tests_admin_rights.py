"""
Per-admin rights (TenantUser.admin_restrictions) and the "new admin" alert.

An admin without "Manage other admins" can't add an admin or touch another
admin's details, phone, email, rights, password or account. Nobody can change
their own rights, and the organisation always keeps at least one admin who
can manage admins.
"""
from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.db import connection
from django.test import Client
from django.utils import timezone
from rest_framework_simplejwt.tokens import RefreshToken

from insights.tests import _MigratedTenantTestCase


class AdminRightsTests(_MigratedTenantTestCase):

    def setUp(self):
        from staff.models.staff import Staff
        from tenant_accounts.models.tenant_user import TenantUser

        self.schema = connection.schema_name
        make = TenantUser.objects.create_business_admin
        self.owner = make(first_name="Owner", last_name="A", phone_number="+254700000040",
                          email="owner.rights@example.com", password="TestPass123!")
        self.limited = make(first_name="Limited", last_name="B", phone_number="+254700000041",
                            email="limited.rights@example.com", password="TestPass123!")
        self.limited.admin_restrictions = ["admins.manage", "loans.approve"]
        self.limited.save()
        self.officer = TenantUser.objects.create_loan_officer(
            first_name="Officer", last_name="C", phone_number="+254700000042",
            email="officer.rights@example.com", password="TestPass123!")
        self.staff = {tu.pk: Staff.objects.get_or_create(tenant_user=tu, defaults={"job_title": "Staff"})[0]
                      for tu in (self.owner, self.limited, self.officer)}

        alerts = mock.patch("notifications.services.dispatcher.NotificationDispatcher.trigger", return_value={})
        self.trigger = alerts.start(); self.addCleanup(alerts.stop)

    def _call(self, actor, method, path, payload=None):
        refresh = RefreshToken.for_user(actor.user)
        refresh["schema"] = self.schema
        return getattr(Client(), method)(
            path, data=payload or {}, content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {refresh.access_token}", HTTP_X_TENANT=self.schema,
            HTTP_HOST="localhost", HTTP_X_FORWARDED_PROTO="https",
        )

    def _update(self, actor, target, payload):
        return self._call(actor, "patch", f"/api/v1/staff/{self.staff[target.pk].pk}/update/", payload)

    # ── what a restricted admin can't do ───────────────────────────────

    def test_restricted_admin_cannot_edit_another_admins_phone(self):
        r = self._update(self.limited, self.owner, {"phone_number": "+254799999999"})
        self.assertEqual(r.status_code, 403, r.content)
        self.owner.refresh_from_db()
        self.assertEqual(self.owner.phone_number, "+254700000040")

    def test_restricted_admin_can_still_edit_normal_staff_and_self(self):
        self.assertEqual(self._update(self.limited, self.officer, {"job_title": "Senior"}).status_code, 200)
        self.assertEqual(self._update(self.limited, self.limited, {"job_title": "Ops"}).status_code, 200)

    def test_admin_saves_own_record_with_permissions_as_loaded(self):
        # The edit form sends back the permissions it loaded, which include admins: ["manage"].
        sid = self.staff[self.owner.pk].pk
        loaded = self._call(self.owner, "get", f"/api/v1/staff/{sid}/").json()["permissions"]
        self.assertEqual(loaded.get("admins"), ["manage"])
        r = self._update(self.owner, self.owner, {"job_title": "Director", "permissions": loaded})
        self.assertEqual(r.status_code, 200, r.content)
        self.owner.refresh_from_db()
        self.assertNotIn("admins", self.owner.permissions or {})
        self.assertTrue(self.owner.can_manage_admins)

    def test_restricted_admin_cannot_promote_to_admin(self):
        r = self._update(self.limited, self.officer, {"role": "business_admin"})
        self.assertEqual(r.status_code, 403, r.content)

    def test_restricted_admin_cannot_add_admin(self):
        r = self._call(self.limited, "post", "/api/v1/staff/add/", {
            "first_name": "Evil", "last_name": "Admin", "phone_number": "+254711222333",
            "email": "evil@example.com", "role": "business_admin", "job_title": "Admin"})
        self.assertEqual(r.status_code, 403, r.content)

    def test_restricted_admin_cannot_reset_or_remove_another_admin(self):
        sid = self.staff[self.owner.pk].pk
        self.assertEqual(self._call(self.limited, "post", f"/api/v1/staff/{sid}/resend-credentials/").status_code, 403)
        self.assertEqual(self._call(self.limited, "delete", f"/api/v1/staff/{sid}/delete/").status_code, 403)
        self.assertEqual(self._update(self.limited, self.owner, {"is_suspended": True}).status_code, 403)

    def test_restricted_admin_cannot_approve_loans(self):
        self.assertFalse(self.limited.has_module_perm("loans", "approve"))
        self.assertTrue(self.limited.has_module_perm("loans", "disburse"))
        self.assertNotIn("approve", self.limited.effective_permissions()["loans"])
        self.assertNotIn("admins", self.limited.effective_permissions())

    # ── changing rights ───────────────────────────────────────────────

    def test_manager_can_change_another_admins_rights(self):
        r = self._update(self.owner, self.limited, {"admin_restrictions": ["loans.disburse"]})
        self.assertEqual(r.status_code, 200, r.content)
        self.limited.refresh_from_db()
        self.assertEqual(self.limited.admin_restrictions, ["loans.disburse"])
        self.assertTrue(self.limited.can_manage_admins)

    def test_nobody_changes_their_own_rights(self):
        r = self._update(self.owner, self.owner, {"admin_restrictions": ["loans.disburse"]})
        self.assertEqual(r.status_code, 400)
        r = self._update(self.limited, self.limited, {"admin_restrictions": []})
        self.assertEqual(r.status_code, 400)
        self.limited.refresh_from_db()
        self.assertIn("admins.manage", self.limited.admin_restrictions)

    def test_last_manager_keeps_manage_right(self):
        # Give limited the right, then try to take it from the owner: fine, one manager left.
        self._update(self.owner, self.limited, {"admin_restrictions": []})
        r = self._update(self.limited, self.owner, {"admin_restrictions": ["admins.manage"]})
        self.assertEqual(r.status_code, 200, r.content)
        # Now limited is the only manager: the owner (no longer a manager) can't strip them.
        r = self._update(self.owner, self.limited, {"admin_restrictions": ["admins.manage"]})
        self.assertEqual(r.status_code, 403)

    def test_only_manager_cannot_be_suspended(self):
        r = self._update(self.owner, self.limited, {"is_suspended": True})
        self.assertEqual(r.status_code, 200, r.content)   # limited can't manage, so owner stays
        from tenant_accounts.models.tenant_user import TenantUser
        other = TenantUser.objects.create_business_admin(
            first_name="Third", last_name="D", phone_number="+254700000043",
            email="third.rights@example.com", password="TestPass123!")
        other.admin_restrictions = ["admins.manage"]
        other.save()
        from staff.utils.access import last_admin_manager_guard
        self.assertIsNotNone(last_admin_manager_guard(self.owner, removing=True))

    # ── new admin alert ────────────────────────────────────────────────

    def test_new_admin_alerts_other_admins(self):
        with self.captureOnCommitCallbacks(execute=True), \
             mock.patch("staff.api.serializers.add_staff_serializer._send_credentials_sms"), \
             mock.patch("staff.api.serializers.add_staff_serializer._send_credentials_email"):
            r = self._call(self.owner, "post", "/api/v1/staff/add/", {
                "first_name": "Second", "last_name": "Admin", "phone_number": "+254711222444",
                "email": "second.admin@example.com", "role": "business_admin", "job_title": "Admin",
                "admin_restrictions": ["loans.disburse"]})
        self.assertEqual(r.status_code, 201, r.content)
        alerts = [c for c in self.trigger.call_args_list if c.kwargs.get("event") == "admin_added"]
        phones = {c.kwargs["recipient"]["phone_number"] for c in alerts}
        self.assertEqual(phones, {"+254700000040", "+254700000041"})
        self.assertIn("Second", alerts[0].kwargs["context"]["new_admin_name"])
        from tenant_accounts.models.tenant_user import TenantUser
        self.assertEqual(TenantUser.objects.get(email="second.admin@example.com").admin_restrictions,
                         ["loans.disburse"])

    def test_promotion_alerts_other_admins(self):
        with self.captureOnCommitCallbacks(execute=True):
            r = self._update(self.owner, self.officer, {"role": "business_admin"})
        self.assertEqual(r.status_code, 200, r.content)
        alerts = [c for c in self.trigger.call_args_list if c.kwargs.get("event") == "admin_added"]
        self.assertEqual({c.kwargs["recipient"]["phone_number"] for c in alerts},
                         {"+254700000040", "+254700000041"})
