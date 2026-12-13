"""
Suspend / unsuspend a staff member whose ID photo is already stored.

Uploads are kept without their file extension ("…/staff/<uuid>_fca7li"), and
Staff.save() used to re-check every file's extension on every save — so once
an ID photo was uploaded, every later edit, suspend and unsuspend crashed with
a 500 (Basiima, 2026-12-02). Extensions are now only checked on new uploads.
"""
from unittest import mock

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import Client
from rest_framework_simplejwt.tokens import RefreshToken

from insights.tests import _MigratedTenantTestCase


class SuspendWithStoredFilesTests(_MigratedTenantTestCase):

    def setUp(self):
        from staff.models.staff import Staff
        from tenant_accounts.models.tenant_user import TenantUser

        self.schema = connection.schema_name
        self.admin = TenantUser.objects.create_business_admin(
            first_name="Owner", last_name="A", phone_number="+254700000070",
            email="owner.suspend@example.com", password="TestPass123!")
        officer = TenantUser.objects.create_loan_officer(
            first_name="Esther", last_name="K", phone_number="+254700000071",
            email="esther.suspend@example.com", password="TestPass123!")
        Staff.objects.get_or_create(tenant_user=self.admin, defaults={"job_title": "Owner"})
        self.staff, _ = Staff.objects.get_or_create(tenant_user=officer, defaults={"job_title": "Officer"})
        # What the storage leaves behind after an upload: no extension.
        Staff.objects.filter(pk=self.staff.pk).update(
            id_document_back="media/lendpoint/basiima/staff/bca3cea0_fca7li")
        self.staff.refresh_from_db()

        alerts = mock.patch("notifications.services.dispatcher.NotificationDispatcher.trigger", return_value={})
        alerts.start()
        self.addCleanup(alerts.stop)

    def _patch(self, payload):
        refresh = RefreshToken.for_user(self.admin.user)
        refresh["schema"] = self.schema
        return Client().patch(
            f"/api/v1/staff/{self.staff.pk}/update/", data=payload, content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {refresh.access_token}", HTTP_X_TENANT=self.schema,
            HTTP_HOST="localhost", HTTP_X_FORWARDED_PROTO="https",
        )

    def test_suspend_then_unsuspend(self):
        r = self._patch({"is_suspended": True})
        self.assertEqual(r.status_code, 200, r.content)
        self.staff.refresh_from_db()
        self.assertTrue(self.staff.is_suspended)

        r = self._patch({"is_suspended": False})
        self.assertEqual(r.status_code, 200, r.content)
        self.staff.refresh_from_db()
        self.assertFalse(self.staff.is_suspended)

    def test_a_new_upload_is_still_checked(self):
        self.staff.id_document_front = SimpleUploadedFile("virus.exe", b"MZ")
        with self.assertRaises(ValidationError):
            self.staff.save()
