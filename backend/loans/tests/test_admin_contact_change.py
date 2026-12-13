"""Business admin can correct a client's phone without the OTP; other staff can't."""
from rest_framework.test import APIRequestFactory, force_authenticate

from loans.tests.test_accounting import _LoanFixture
from members.api.views.contact_change import AdminMemberContactChangeView


class AdminContactChangeTests(_LoanFixture):

    def _post(self, staff, value="+254711222333"):
        request = APIRequestFactory().post("/x/", {"field": "phone_number", "value": value}, format="json")
        force_authenticate(request, user=staff.user)
        return AdminMemberContactChangeView.as_view()(request, member_id=self.member.id)

    def test_admin_changes_phone_without_code_and_it_is_audited(self):
        from tenantaudit.models import TenantAuditLog

        res = self._post(self.admin)
        self.assertEqual(res.status_code, 200, res.data)
        self.member.tenant_user.refresh_from_db()
        self.assertEqual(self.member.tenant_user.phone_number, "+254711222333")
        log = TenantAuditLog.objects.filter(metadata__event="contact_change_admin_override").get()
        self.assertEqual(log.metadata["old_value"], "+254700000091")

    def test_non_admin_is_refused(self):
        from tenant_accounts.models.tenant_user import TenantUser
        manager = TenantUser.objects.create_branch_manager(
            first_name="Mary", last_name="Manager", phone_number="+254700000071",
            email="mary@example.com", password="TestPass123!",
        )
        self.assertEqual(self._post(manager).status_code, 403)
        self.member.tenant_user.refresh_from_db()
        self.assertEqual(self.member.tenant_user.phone_number, "+254700000091")

    def test_number_taken_by_another_account_is_refused(self):
        res = self._post(self.admin, value="+254700000090")  # the admin's own number
        self.assertEqual(res.status_code, 400)
