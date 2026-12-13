"""Every expense belongs to a branch: picked → own branch → branch being viewed → Main Branch."""
import json
from datetime import date
from decimal import Decimal as D

from django.db import connection
from django.test import Client
from rest_framework.request import Request
from rest_framework.test import APIRequestFactory
from rest_framework_simplejwt.tokens import RefreshToken

from branch.models import Branch
from branch.utils import MAIN_BRANCH_CODE
from expenses.models import Expense, ExpenseCategory
from expenses.services.expense_branch import resolve_expense_branch
from insights.tests import _MigratedTenantTestCase
from settings.models.tenant_features import TenantFeatures
from tenant_accounts.models.tenant_user import TenantUser


class ExpenseBranchTests(_MigratedTenantTestCase):

    def setUp(self):
        self._multi_branch(True)
        self.kisumu = Branch.objects.create(name="Kisumu", code="KSM")
        self.rodi = Branch.objects.create(name="Rodi", code="ROD")
        self.admin = TenantUser.objects.create_business_admin(
            first_name="Expense", last_name="Admin", phone_number="+254700000081",
            email="expense.admin@example.com", password="TestPass123!",
        )
        self.category = ExpenseCategory.objects.create(name="Office Supplies")

    def _multi_branch(self, on):
        tf = TenantFeatures.for_tenant()
        tf.features = {**tf.features, "multi_branch": on, "accounting": True}
        tf.save()

    def _request(self, user, query=""):
        r = Request(APIRequestFactory().get(f"/{query}"))
        r.user = user.user
        return r

    def _api(self, method, path, data=None, query=""):
        refresh = RefreshToken.for_user(self.admin.user)
        refresh["schema"] = connection.schema_name
        headers = dict(HTTP_AUTHORIZATION=f"Bearer {refresh.access_token}", HTTP_X_TENANT=connection.schema_name,
                       HTTP_HOST="localhost", HTTP_X_FORWARDED_PROTO="https")
        url = f"/api/v1/expenses/expenses/{path}{query}"
        if method == "get":
            return Client().get(url, **headers)
        if method == "post":
            return Client().post(url, data=data, **headers)          # multipart, as the form sends
        return Client().patch(url, data=json.dumps(data), content_type="application/json", **headers)

    def _create(self, query="", **extra):
        data = {"category": self.category.id, "amount": "550", "incurred_on": "2026-12-02", **extra}
        res = self._api("post", "", data, query)
        self.assertEqual(res.status_code, 201, res.content)
        return Expense.objects.latest("id")

    def test_admin_without_branch_goes_to_main(self):
        self.assertEqual(self._create().branch.code, MAIN_BRANCH_CODE)

    def test_admin_follows_navbar_branch_then_own_branch_then_pick(self):
        self.assertEqual(self._create(query=f"?branch_id={self.rodi.id}").branch, self.rodi)
        self.admin.branch = self.kisumu
        self.admin.save()
        self.assertEqual(self._create(query=f"?branch_id={self.rodi.id}").branch, self.kisumu)
        self.assertEqual(self._create(branch=self.rodi.id).branch, self.rodi)

    def test_loan_officer_always_records_to_own_branch(self):
        officer = TenantUser.objects.create_loan_officer(
            first_name="Lo", last_name="Officer", phone_number="+254700000082",
            email="lo.officer@example.com", password="TestPass123!", branch=self.kisumu,
        )
        self.assertEqual(resolve_expense_branch(self._request(officer), picked=self.rodi), self.kisumu)

    def test_single_branch_plan_goes_to_main(self):
        self._multi_branch(False)
        self.assertEqual(resolve_expense_branch(self._request(self.admin), picked=self.rodi).code, MAIN_BRANCH_CODE)

    def test_edit_moves_branch_and_fills_a_missing_one(self):
        expense = Expense.objects.create(category=self.category, amount=D("1200"), incurred_on=date(2026, 12, 2))
        self.assertIsNone(expense.branch_id)
        res = self._api("patch", f"{expense.id}/", {"description": "Welfare"})
        self.assertEqual(res.status_code, 200, res.content)
        expense.refresh_from_db()
        self.assertEqual(expense.branch.code, MAIN_BRANCH_CODE)
        self._api("patch", f"{expense.id}/", {"branch": self.rodi.id})
        expense.refresh_from_db()
        self.assertEqual(expense.branch, self.rodi)

    def test_default_branch_endpoint(self):
        res = self._api("get", "default-branch/", query=f"?branch_id={self.kisumu.id}")
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual(res.json(), {"id": self.kisumu.id, "name": "Kisumu", "locked": False})
