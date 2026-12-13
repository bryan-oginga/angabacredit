"""
Repayment / disbursement / application reports load (they used to 500 on
every request: the repayment summary grouped by a field C2B transactions
don't have, and `search` filtered on Python properties).
"""
from decimal import Decimal

from django.db import connection
from django.test import Client
from rest_framework_simplejwt.tokens import RefreshToken

from finance.models.general_ledger import GeneralLedger
from insights.tests import _MigratedTenantTestCase


class ReportEndpointsTests(_MigratedTenantTestCase):

    def setUp(self):
        from members.models.member import Member
        from tenant_accounts.models.tenant_user import TenantUser

        self.admin = TenantUser.objects.create_business_admin(
            first_name="Report", last_name="Admin", phone_number="+254700000080",
            email="report.admin@example.com", password="TestPass123!",
        )
        self.member = Member.objects.create(
            tenant_user=TenantUser.objects.create_member(
                first_name="Wanjiru", last_name="Client", phone_number="+254700000081",
            ),
            credit_score=90, loan_limit=Decimal("1000000.00"),
        )
        for tx_type, amount in ((GeneralLedger.TransactionType.REPAYMENT, "300.00"),
                                (GeneralLedger.TransactionType.MANUAL_REPAYMENT, "200.00")):
            GeneralLedger.objects.create(
                member=self.member, entry_type=GeneralLedger.EntryType.CREDIT, transaction_type=tx_type,
                amount=Decimal(amount), balance_before=Decimal("0"), balance_after=Decimal("0"),
                description="test repayment",
            )

    def _get(self, path):
        refresh = RefreshToken.for_user(self.admin.user)
        refresh["schema"] = connection.schema_name
        return Client().get(
            f"/api/v1/reports/{path}",
            HTTP_AUTHORIZATION=f"Bearer {refresh.access_token}", HTTP_X_TENANT=connection.schema_name,
            HTTP_HOST="localhost", HTTP_X_FORWARDED_PROTO="https",
        )

    def test_repayment_report_splits_mpesa_and_manual(self):
        response = self._get("loan-repayments/")
        self.assertEqual(response.status_code, 200, response.content)
        summary = response.json()["results"]["summary"]
        self.assertEqual(Decimal(str(summary["total_amount_repaid"])), Decimal("500.00"))
        channels = {row["channel"]: Decimal(str(row["amount"])) for row in summary["by_channel"]}
        self.assertEqual(channels, {"M-Pesa": Decimal("300.00"), "Manual": Decimal("200.00")})

    def test_report_search_by_client_name(self):
        for path in ("loan-repayments/", "loan-disbursements/", "loan-applications/"):
            response = self._get(f"{path}?search=Wanjiru")
            self.assertEqual(response.status_code, 200, f"{path}: {response.content[:300]}")
        found = self._get("loan-repayments/?search=Wanjiru").json()["results"]["summary"]
        self.assertEqual(found["total_repayments"], 2)
