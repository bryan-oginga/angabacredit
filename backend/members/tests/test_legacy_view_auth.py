"""
Regression coverage for a finding beyond SECURITY_AUDIT.md's written brief
(audit #12 only flagged delete_member.py/activate_member.py as the legacy
surface, already fixed by an earlier pass): AddMemberView and
UpdateMemberView (members/views/add_member.py, update_member.py), routed at
/members/add/ and /members/update/<id>/ on every tenant subdomain, had NO
authentication or authorization check at all — not even @login_required.
Anyone, unauthenticated, could create members or overwrite an existing
member's credit_score/loan_limit/identification_document/financial_statement
by ID. Worse than SECURITY_AUDIT.md's #2 (self-service score/limit
inflation), which at least required a valid JWT.

Fixed by gating both behind the same members.can_add_member /
members.can_edit_member_financials permissions used by the DRF-side fixes.
"""
from decimal import Decimal

from django.db import connection
from django.test import Client
# Shared base: its teardown also clears onboarding CRM leads, which the
# old local copy didn't — leaving the test tenant behind for every later class.
from insights.tests import _MigratedTenantTestCase


class LegacyMemberViewAuthTests(_MigratedTenantTestCase):

    def setUp(self):
        from tenant_accounts.models.tenant_user import TenantUser
        from members.models.member import Member

        self.admin_tenant_user = TenantUser.objects.create_business_admin(
            first_name="Staff", last_name="Admin", phone_number="+254700000040",
            email="legacy.admin@example.com", password="TestPass123!",
        )
        self.target_tenant_user = TenantUser.objects.create_member(
            first_name="Target", last_name="Member", phone_number="+254700000041",
        )
        self.member = Member.objects.create(
            tenant_user=self.target_tenant_user,
            credit_score=10,
            loan_limit=Decimal("5000.00"),
            is_activated=True,
        )

    def test_anonymous_cannot_update_member_financials(self):
        """The exploit: no credentials at all, straight POST to the legacy view."""
        client = Client()
        response = client.post(
            f"/members/update/{self.member.id}/",
            HTTP_HOST="test.localhost",
            data={
                "first_name": "Target", "last_name": "Member",
                "email": "target.member@example.com", "phone_number": "+254700000041",
                "city": "Nairobi", "town": "CBD", "landmark": "x",
                "credit_score": 999, "loan_limit": "10000000.00",
            },
        )
        # Unauthenticated -> redirected to login, never reaches the view logic.
        self.assertEqual(response.status_code, 302)

        self.member.refresh_from_db()
        self.assertEqual(self.member.credit_score, 10)
        self.assertEqual(self.member.loan_limit, Decimal("5000.00"))

    def test_authenticated_non_privileged_member_cannot_update_financials(self):
        """A logged-in member-role session (not staff) must also be rejected."""
        client = Client()
        client.force_login(self.target_tenant_user.user)
        response = client.post(
            f"/members/update/{self.member.id}/",
            HTTP_HOST="test.localhost",
            data={
                "first_name": "Target", "last_name": "Member",
                "email": "target.member@example.com", "phone_number": "+254700000041",
                "city": "Nairobi", "town": "CBD", "landmark": "x",
                "credit_score": 999, "loan_limit": "10000000.00",
            },
        )
        self.assertEqual(response.status_code, 403)

        self.member.refresh_from_db()
        self.assertEqual(self.member.credit_score, 10)
        self.assertEqual(self.member.loan_limit, Decimal("5000.00"))

    def test_business_admin_can_still_update_member(self):
        """The fix must not lock out the legitimate staff workflow."""
        client = Client()
        client.force_login(self.admin_tenant_user.user)
        response = client.post(
            f"/members/update/{self.member.id}/",
            HTTP_HOST="test.localhost",
            data={
                "first_name": "Target", "last_name": "Member",
                "email": "target.member@example.com", "phone_number": "+254700000041",
                "city": "Nairobi", "town": "CBD", "landmark": "x",
                "credit_score": 777, "loan_limit": "20000.00",
            },
        )
        self.assertEqual(response.status_code, 302)  # redirect on success

        self.member.refresh_from_db()
        self.assertEqual(self.member.credit_score, 777)
        self.assertEqual(self.member.loan_limit, Decimal("20000.00"))

    def test_anonymous_cannot_add_member(self):
        client = Client()
        response = client.post(
            "/members/add/",
            HTTP_HOST="test.localhost",
            data={
                "first_name": "Fake", "last_name": "Member",
                "email": "fake.member@example.com", "phone_number": "+254700000099",
            },
        )
        self.assertEqual(response.status_code, 302)  # redirected to login
        from members.models.member import Member
        self.assertFalse(Member.objects.filter(tenant_user__email="fake.member@example.com").exists())
