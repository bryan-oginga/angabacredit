"""
Field agents: a staff role that recruits clients in the field.

- registering needs only members.add (it used to also demand change and
  delete, which locked loan officers out)
- an agent's registrations always wait for approval, land in the agent's
  branch, carry registered_by/AGENT, and alert the approvers
- an agent can't set credit score / loan limit / KYC flags at registration
- an agent sees only the clients they registered, and none of the
  organisation-wide dashboard totals
- approval stays with members.activate; an admin can hand it to an agent
"""
from decimal import Decimal
from unittest import mock

from django.db import connection
from django.test import Client

from insights.tests import _MigratedTenantTestCase

PASSWORD = "Agent-Test-Pass-91!"


class FieldAgentTests(_MigratedTenantTestCase):

    def setUp(self):
        from members.models.member import Member
        from tenant_accounts.models.tenant_user import TenantUser

        self.schema = connection.schema_name
        self.admin = TenantUser.objects.create_business_admin(
            first_name="Org", last_name="Admin", phone_number="+254700000801",
            email="agent.admin@example.com", password=PASSWORD,
        )
        self.agent = TenantUser.objects.create_agent(
            first_name="Field", last_name="Agent", phone_number="+254700000802",
            email="field.agent@example.com", password=PASSWORD,
        )
        self.officer = TenantUser.objects.create_loan_officer(
            first_name="Loan", last_name="Officer", phone_number="+254700000803",
            email="loan.officer@example.com", password=PASSWORD,
        )
        # A client somebody else registered — the agent must not see it.
        other_tu = TenantUser.objects.create_member(
            first_name="Someone", last_name="Else", phone_number="+254700000804",
        )
        self.other_client = Member.objects.create(tenant_user=other_tu, registered_by=self.admin)

    # ── helpers ──────────────────────────────────────────────────────────

    def _token(self, tenant_user):
        from rest_framework_simplejwt.tokens import RefreshToken
        refresh = RefreshToken.for_user(tenant_user.user)
        refresh["schema"] = self.schema
        return str(refresh.access_token)

    def _call(self, method, path, tenant_user, payload=None):
        kwargs = dict(HTTP_AUTHORIZATION=f"Bearer {self._token(tenant_user)}",
                      HTTP_X_TENANT=self.schema, HTTP_HOST="localhost")
        if method == "get":
            response = Client().get(path, **kwargs)
        else:
            response = Client().post(path, data=payload or {}, content_type="application/json", **kwargs)
        connection.set_tenant(self.tenant)
        return response

    def _register(self, tenant_user, phone, **extra):
        payload = {"first_name": "New", "last_name": "Recruit", "phone_number": phone, **extra}
        with mock.patch("members.services.member_approval.notify_approvers") as notify:
            with self.captureOnCommitCallbacks(execute=True):
                response = self._call("post", "/api/v1/members/add/", tenant_user, payload)
        return response, notify

    # ── role & defaults ──────────────────────────────────────────────────

    def test_agent_role_defaults(self):
        self.assertEqual(self.agent.get_role_display(), "Field Agent")
        self.assertTrue(self.agent.staff_id.startswith("AG-"))
        self.assertEqual(self.agent.permissions, {"members": ["view", "add"]})

    # ── registering ──────────────────────────────────────────────────────

    def test_agent_registration_waits_for_approval_and_alerts_approvers(self):
        from members.models.member import Member
        response, notify = self._register(self.agent, "0700000811")
        self.assertEqual(response.status_code, 201, response.content)
        self.assertIn("waiting for approval", response.json()["message"])

        member = Member.objects.get(pk=response.json()["data"]["id"])
        self.assertFalse(member.is_activated)
        self.assertEqual(member.registered_by, self.agent)
        self.assertEqual(member.registration_source, "AGENT")
        notify.assert_called_once()

    def test_agent_cannot_set_financial_fields(self):
        from members.models.member import Member
        response, _ = self._register(self.agent, "0700000813", credit_score=95, loan_limit="500000",
                                     is_kyc_verified=True, registration_fee_paid=True)
        self.assertEqual(response.status_code, 201, response.content)
        member = Member.objects.get(pk=response.json()["data"]["id"])
        self.assertEqual(member.credit_score, 0)
        self.assertEqual(member.loan_limit, Decimal("0.00"))
        self.assertFalse(member.is_kyc_verified)
        self.assertFalse(member.registration_fee_paid)

    def test_loan_officer_can_register_without_delete_permission(self):
        self.assertNotIn("delete", self.officer.permissions.get("members", []))
        response, notify = self._register(self.officer, "0700000814", credit_score=70)
        self.assertEqual(response.status_code, 201, response.content)
        from members.models.member import Member
        member = Member.objects.get(pk=response.json()["data"]["id"])
        self.assertEqual(member.registration_source, "STAFF")
        self.assertEqual(member.registered_by, self.officer)
        self.assertEqual(member.credit_score, 70)  # officers hold members.change
        notify.assert_not_called()

    def test_admin_can_switch_agent_registration_off(self):
        self.agent.permissions = {"members": ["view"]}
        self.agent.save()
        response, _ = self._register(self.agent, "0700000815")
        self.assertEqual(response.status_code, 403)

    # ── what an agent can see ────────────────────────────────────────────

    def test_agent_sees_only_own_recruits(self):
        response, _ = self._register(self.agent, "0700000816")
        own_id = response.json()["data"]["id"]

        listing = self._call("get", "/api/v1/members/", self.agent)
        self.assertEqual(listing.status_code, 200, listing.content)
        rows = listing.json().get("results", listing.json())
        self.assertEqual([r["id"] for r in rows], [own_id])
        self.assertEqual(rows[0]["registered_by_name"], "Field Agent")

        for path in ("/api/v1/members/{}/detail/", "/api/v1/members/{}/"):
            with self.subTest(path=path):
                self.assertEqual(self._call("get", path.format(own_id), self.agent).status_code, 200)
                self.assertEqual(self._call("get", path.format(self.other_client.pk), self.agent).status_code, 404)

        # Staff still see everyone.
        admin_rows = self._call("get", "/api/v1/members/", self.admin).json()
        admin_rows = admin_rows.get("results", admin_rows)
        self.assertEqual(len(admin_rows), 2)

    def test_agent_gets_no_organisation_totals(self):
        self.assertEqual(self._call("get", "/api/v1/analytics/overview/", self.agent).status_code, 403)
        self.assertEqual(self._call("get", "/api/v1/analytics/overview/", self.officer).status_code, 200)

    # ── approving ────────────────────────────────────────────────────────

    def test_approvers_are_admins_and_activators(self):
        from members.models.member import Member
        from members.services.member_approval import approvers_for
        response, _ = self._register(self.agent, "0700000817")
        member = Member.objects.get(pk=response.json()["data"]["id"])
        approvers = approvers_for(member)
        self.assertIn(self.admin, approvers)
        self.assertNotIn(self.agent, approvers)
        self.assertNotIn(self.officer, approvers)  # officers can't activate by default

    def test_agent_cannot_activate_unless_granted(self):
        response, _ = self._register(self.agent, "0700000818")
        member_id = response.json()["data"]["id"]
        kwargs = dict(HTTP_AUTHORIZATION=f"Bearer {self._token(self.agent)}",
                      HTTP_X_TENANT=self.schema, HTTP_HOST="localhost")
        denied = Client().patch(f"/api/v1/members/{member_id}/activate/", data={},
                                content_type="application/json", **kwargs)
        connection.set_tenant(self.tenant)
        self.assertEqual(denied.status_code, 403)

    def test_agent_cannot_open_other_clients_documents(self):
        path = f"/api/v1/members/{self.other_client.pk}/documents/identification_document/"
        self.assertEqual(self._call("get", path, self.agent).status_code, 404)
