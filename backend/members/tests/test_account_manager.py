"""
Account managers: each client can have a staff member who looks after them.
With the organisation's "Loan officers see only their own clients" on, a loan
officer sees only the clients they manage (plus unmanaged clients they
registered). Off — the default — nothing changes for anyone.
"""
from django.db import connection
from django.test import Client

from insights.tests import _MigratedTenantTestCase

PASSWORD = "AccMgr-Test-Pass-77!"


class AccountManagerTests(_MigratedTenantTestCase):

    def setUp(self):
        from members.models.member import Member
        from tenant_accounts.models.tenant_user import TenantUser

        self.schema = connection.schema_name
        self.admin = TenantUser.objects.create_business_admin(
            first_name="Org", last_name="Admin", phone_number="+254700000901",
            email="am.admin@example.com", password=PASSWORD)
        self.alice = TenantUser.objects.create_loan_officer(
            first_name="Alice", last_name="Officer", phone_number="+254700000902",
            email="alice@example.com", password=PASSWORD)
        self.bob = TenantUser.objects.create_loan_officer(
            first_name="Bob", last_name="Officer", phone_number="+254700000903",
            email="bob@example.com", password=PASSWORD)

        # One branch for everyone (branch scoping fails closed for staff without one).
        from branch.utils import get_or_create_main_branch
        branch = get_or_create_main_branch()
        for tu in (self.alice, self.bob):
            tu.branch = branch
            tu.save(update_fields=["branch"])

        def client(phone, **kw):
            tu = TenantUser.objects.create_member(first_name="C", last_name=phone[-3:], phone_number=phone)
            tu.branch = branch
            tu.save(update_fields=["branch"])
            return Member.objects.create(tenant_user=tu, **kw)
        self.alices = client("+254700000911", account_manager=self.alice)
        self.bobs = client("+254700000912", account_manager=self.bob)
        self.alice_registered = client("+254700000913", registered_by=self.alice)
        self.nobodys = client("+254700000914", registered_by=self.admin)

    def _call(self, method, path, tenant_user, payload=None):
        from rest_framework_simplejwt.tokens import RefreshToken
        refresh = RefreshToken.for_user(tenant_user.user)
        refresh["schema"] = self.schema
        kwargs = dict(HTTP_AUTHORIZATION=f"Bearer {refresh.access_token}", HTTP_X_TENANT=self.schema,
                      HTTP_HOST="localhost", HTTP_X_FORWARDED_PROTO="https")
        if method == "get":
            r = Client().get(path, **kwargs)
        else:
            r = Client().post(path, data=payload or {}, content_type="application/json", **kwargs)
        connection.set_tenant(self.tenant)
        return r

    def _ids(self, tenant_user, query=""):
        r = self._call("get", f"/api/v1/members/{query}", tenant_user)
        self.assertEqual(r.status_code, 200, r.content)
        data = r.json()
        rows = data["results"] if isinstance(data, dict) else data
        return {row["id"] for row in rows}

    def _switch(self, on):
        from settings.models.governance_settings import GovernanceSettings
        GovernanceSettings.objects.update_or_create(id=1, defaults={"officers_see_own_clients_only": on})

    def test_off_by_default_nothing_changes(self):
        everyone = {self.alices.id, self.bobs.id, self.alice_registered.id, self.nobodys.id}
        self.assertTrue(everyone <= self._ids(self.alice))

    def test_on_officer_sees_only_own_clients(self):
        self._switch(True)
        self.assertEqual(self._ids(self.alice), {self.alices.id, self.alice_registered.id})
        self.assertEqual(self._ids(self.bob), {self.bobs.id})
        self.assertEqual(self._call("get", f"/api/v1/members/{self.bobs.id}/detail/", self.alice).status_code, 404)
        self.assertTrue({self.alices.id, self.bobs.id, self.nobodys.id} <= self._ids(self.admin))

    def test_admin_sets_manager_and_officer_then_sees_client(self):
        self._switch(True)
        r = self._call("post", f"/api/v1/members/{self.nobodys.id}/account-manager/", self.admin,
                       {"account_manager": self.bob.id})
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()["account_manager"]["id"], self.bob.id)
        self.assertIn(self.nobodys.id, self._ids(self.bob))
        r = self._call("post", f"/api/v1/members/{self.nobodys.id}/account-manager/", self.admin,
                       {"account_manager": None})
        self.assertIsNone(r.json()["account_manager"])

    def test_filters_and_detail_show_manager_and_position(self):
        self.alices.legacy_position = "defaulted"
        self.alices.save(update_fields=["legacy_position"])
        self.assertEqual(self._ids(self.admin, "?position=defaulted"), {self.alices.id})
        self.assertEqual(self._ids(self.admin, f"?account_manager={self.bob.id}"), {self.bobs.id})
        r = self._call("get", f"/api/v1/members/{self.alices.id}/detail/", self.admin)
        body = r.json()
        self.assertEqual(body["account_manager"]["full_name"], "Alice Officer")
        self.assertEqual((body["legacy_position"], body["legacy_position_label"]), ("defaulted", "Defaulted"))
