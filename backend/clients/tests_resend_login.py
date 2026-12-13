# clients/tests_resend_login.py
"""
Admin portal → Resend login: lists an organisation's admins, sets a new
password for the one picked and sends it by email and SMS. Platform admins only.
"""
from unittest import mock

from django.db import connection

from insights.tests import _MigratedTenantTestCase


class ResendLoginTests(_MigratedTenantTestCase):

    def setUp(self):
        from django.contrib.auth import get_user_model
        from tenant_accounts.models.tenant_user import TenantUser

        self.admin = TenantUser.objects.create_business_admin(
            first_name="Joel", last_name="Owner", phone_number="+254700000590",
            email="joel.owner@example.com", password="OldPass123!",
        )
        connection.set_schema_to_public()
        self.root = get_user_model().objects.create_superuser(email="root-resend@example.com", password="TestPass123!")
        connection.set_tenant(self.tenant)

    def _call(self, method, user, payload=None):
        from rest_framework.test import APIRequestFactory, force_authenticate
        from clients.api.views.lifecycle_views import ClientResendLoginView
        connection.set_schema_to_public()
        factory = APIRequestFactory()
        url = f"/api/v1/clients/{self.tenant.pk}/resend-login/"
        request = factory.get(url) if method == "get" else factory.post(url, payload or {}, format="json")
        force_authenticate(request, user=user)
        response = ClientResendLoginView.as_view()(request, id=self.tenant.pk)
        connection.set_tenant(self.tenant)
        return response

    def test_lists_admins(self):
        res = self._call("get", self.root)
        self.assertEqual(res.status_code, 200, res.data)
        row = next(a for a in res.data["data"] if a["id"] == self.admin.pk)
        self.assertEqual(row["email"], "joel.owner@example.com")
        self.assertEqual(row["also_used_in"], [])

    @mock.patch("notifications.services.sms_service.SMSService.send_raw")
    @mock.patch("notifications.services.dispatcher.NotificationDispatcher.trigger")
    def test_resend_sets_new_password_and_sends_it(self, trigger, send_raw):
        res = self._call("post", self.root, {"tenant_user_id": self.admin.pk})
        self.assertEqual(res.status_code, 200, res.data)
        self.assertTrue(res.data["data"]["email_sent"] and res.data["data"]["sms_sent"])

        password = trigger.call_args.kwargs["context"]["password"]
        self.assertIn(password, send_raw.call_args.args[1])
        self.assertIn("/login", send_raw.call_args.args[1])
        self.admin.user.refresh_from_db()
        self.assertTrue(self.admin.user.check_password(password))
        self.assertFalse(self.admin.user.check_password("OldPass123!"))

    def test_unknown_admin_is_404(self):
        self.assertEqual(self._call("post", self.root, {"tenant_user_id": 999999}).status_code, 404)

    def test_tenant_staff_cannot_use_it(self):
        res = self._call("post", self.admin.user, {"tenant_user_id": self.admin.pk})
        self.assertEqual(res.status_code, 403)
