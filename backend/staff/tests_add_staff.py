# staff/tests_add_staff.py
"""
Adding a staff member is all or nothing: if the photo upload fails, no login
or profile is left behind, and no credentials are sent.
"""
from unittest import mock

from django.test import RequestFactory

from insights.tests import _MigratedTenantTestCase


class AddStaffAtomicTests(_MigratedTenantTestCase):

    def setUp(self):
        from tenant_accounts.models.tenant_user import TenantUser
        self.admin = TenantUser.objects.create_business_admin(
            first_name="Add", last_name="Admin", phone_number="+254700000080",
            email="add.admin@example.com", password="TestPass123!",
        )

    def _serializer(self, **extra):
        from staff.api.serializers.add_staff_serializer import StaffAddSerializer
        request = RequestFactory().post("/api/v1/staff/add/")
        request.user = self.admin.user
        data = {"first_name": "New", "last_name": "Officer", "phone_number": "+254711000111",
                "email": "new.officer@example.com", "role": "auditor", "job_title": "Auditor", **extra}
        serializer = StaffAddSerializer(data=data, context={"request": request})
        self.assertTrue(serializer.is_valid(), serializer.errors)
        return serializer

    def test_failed_photo_upload_leaves_nothing_behind(self):
        from cloudinary.exceptions import Error as CloudinaryError
        from rest_framework.exceptions import ValidationError
        from accounts.models import GlobalUser
        from tenant_accounts.models.tenant_user import TenantUser

        serializer = self._serializer()
        with mock.patch("staff.api.serializers.add_staff_serializer.Staff.objects.create",
                        side_effect=CloudinaryError("Unknown API key")), \
             mock.patch("staff.api.serializers.add_staff_serializer._send_credentials_sms") as sms, \
             self.captureOnCommitCallbacks(execute=True):
            with self.assertRaises(ValidationError) as ctx:
                serializer.save()
        self.assertIn("profile_picture", ctx.exception.detail)
        self.assertFalse(GlobalUser.objects.filter(email="new.officer@example.com").exists())
        self.assertFalse(TenantUser.objects.filter(email="new.officer@example.com").exists())
        sms.assert_not_called()

    def test_success_sends_credentials_after_saving(self):
        from staff.models.staff import Staff
        serializer = self._serializer()
        with mock.patch("staff.api.serializers.add_staff_serializer._send_credentials_sms") as sms, \
             mock.patch("staff.api.serializers.add_staff_serializer._send_credentials_email"), \
             self.captureOnCommitCallbacks(execute=True):
            staff = serializer.save()
        self.assertTrue(Staff.objects.filter(pk=staff.pk).exists())
        sms.assert_called_once()


class StaffAvailabilityTests(_MigratedTenantTestCase):
    """The Add Staff form's check counts only this organisation: someone who is a client or staff in
    another organisation (Julius at Mint Mine, 16 Nov 2026) can still be added here."""

    def setUp(self):
        from tenant_accounts.models.tenant_user import TenantUser
        self.admin = TenantUser.objects.create_business_admin(
            first_name="Avail", last_name="Admin", phone_number="+254700000081",
            email="avail.admin@example.com", password="TestPass123!",
        )

    def _check(self, **params):
        from rest_framework.test import APIRequestFactory, force_authenticate
        from staff.api.views.check_availability import CheckStaffAvailabilityView
        request = APIRequestFactory().get("/api/v1/staff/check-availability/", params)
        force_authenticate(request, user=self.admin.user)
        return CheckStaffAvailabilityView.as_view()(request).data

    def test_user_in_another_organisation_is_available(self):
        from accounts.models import GlobalUser
        GlobalUser.objects.create(email="julius@example.com", phone_number="+254733202083",
                                  tenant_schema="some_other_org")
        data = self._check(email="julius@example.com", phone_number="+254733202083")
        self.assertTrue(data["available"], data)

    def test_user_here_is_taken(self):
        data = self._check(email="avail.admin@example.com", phone_number="+254700000081")
        self.assertFalse(data["available"])
        self.assertIn("email", data["errors"])
        self.assertIn("phone_number", data["errors"])


class CreditAdminTests(_MigratedTenantTestCase):
    """A credit admin runs credit across every branch: no branch needed, and nothing is branch-scoped."""

    def setUp(self):
        from settings.models.tenant_features import TenantFeatures
        from tenant_accounts.models.tenant_user import TenantUser
        tf = TenantFeatures.for_tenant()
        tf.features = {**tf.features, "multi_branch": True}
        tf.save()
        self.admin = TenantUser.objects.create_business_admin(
            first_name="Credit", last_name="Boss", phone_number="+254700000082",
            email="credit.boss@example.com", password="TestPass123!",
        )

    def test_added_without_a_branch_with_credit_defaults(self):
        from staff.api.serializers.add_staff_serializer import StaffAddSerializer
        request = RequestFactory().post("/api/v1/staff/add/")
        request.user = self.admin.user
        serializer = StaffAddSerializer(data={
            "first_name": "Cara", "last_name": "Credit", "phone_number": "+254711000222",
            "email": "cara@example.com", "role": "credit_admin", "job_title": "Head of Credit",
        }, context={"request": request})
        self.assertTrue(serializer.is_valid(), serializer.errors)
        with mock.patch("staff.api.serializers.add_staff_serializer._send_credentials_sms"), \
             mock.patch("staff.api.serializers.add_staff_serializer._send_credentials_email"), \
             self.captureOnCommitCallbacks(execute=True):
            staff = serializer.save()
        tu = staff.tenant_user
        self.assertEqual(tu.role, "credit_admin")
        self.assertIsNone(tu.branch_id)
        self.assertTrue(tu.has_module_perm("loans", "approve"))
        self.assertTrue(tu.has_module_perm("loans", "disburse"))
        self.assertFalse(tu.has_module_perm("staff", "add"))

    def test_sees_every_branch(self):
        from lendpoint.common.scoping import scope_to_branch
        from tenant_accounts.models.tenant_user import TenantUser
        credit = TenantUser.objects.create_credit_admin(
            first_name="Cal", last_name="Credit", phone_number="+254711000333",
            email="cal@example.com", password="TestPass123!",
        )
        officer = TenantUser.objects.create_loan_officer(
            first_name="Lou", last_name="Officer", phone_number="+254711000444",
            email="lou@example.com", password="TestPass123!",
        )
        qs = TenantUser.objects.all()
        self.assertEqual(scope_to_branch(qs, credit).count(), qs.count())
        self.assertEqual(scope_to_branch(qs, officer).count(), 0)   # no branch → fails closed
