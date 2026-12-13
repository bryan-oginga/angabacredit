# loans/tests/test_follow_ups.py
"""Staff app endpoints: the overdue follow-up list and the collections summary."""
import json
from datetime import timedelta
from decimal import Decimal

from django.db import connection
from django.test import Client
from rest_framework_simplejwt.tokens import RefreshToken

from loans.models import LoanNote
from loans.services.manual_repayment_service import record_manual_repayment
from loans.tests.test_accounting import _LoanFixture
from settings.utils import tenant_localdate


class StaffAppEndpointTests(_LoanFixture):

    def setUp(self):
        super().setUp()
        self.loan = self._disbursed_loan("10000")
        first = self.loan.repayment_schedule.order_by("due_date").first()
        first.due_date = tenant_localdate() - timedelta(days=5)
        first.save(update_fields=["due_date"])

    def _get(self, path):
        refresh = RefreshToken.for_user(self.admin.user)
        refresh["schema"] = connection.schema_name
        return Client().get(f"/api/v1/loans/{path}", HTTP_AUTHORIZATION=f"Bearer {refresh.access_token}",
                            HTTP_X_TENANT=connection.schema_name, HTTP_HOST="localhost", HTTP_X_FORWARDED_PROTO="https")

    def test_follow_up_list_and_promise_state(self):
        r = self._get("follow-ups/")
        self.assertEqual(r.status_code, 200, r.content)
        row = r.json()["results"][0]
        self.assertEqual((row["loan_id"], row["days_overdue"], row["amount_overdue"]), (self.loan.pk, 5, "3000.00"))
        self.assertIsNone(row["last_contact"])

        LoanNote.objects.create(loan=self.loan, member=self.member, text="Will pay today", contact_method="call",
                                contacted_on=tenant_localdate() - timedelta(days=1), promise_date=tenant_localdate(),
                                promise_amount=Decimal("3000"))
        row = self._get("follow-ups/").json()["results"][0]
        self.assertEqual(row["promise_state"], "due_today")
        self.assertEqual(row["last_contact"]["promise_amount"], "3000.00")
        self.assertEqual(len(self._get("follow-ups/?filter=promises_today").json()["results"]), 1)
        self.assertEqual(len(self._get("follow-ups/?filter=no_contact").json()["results"]), 0)

    def test_collections_summary(self):
        record_manual_repayment(loan=self.loan, amount=Decimal("1500"), payment_date=tenant_localdate(),
                                payment_method="cash", performed_by="t")
        r = self._get("collections-summary/")
        self.assertEqual(r.status_code, 200, r.content)
        body = r.json()
        self.assertEqual((body["collected"], body["payments"]), ("1500.00", 1))
        self.assertEqual(body["overdue_loans"], 1)
        self.assertEqual(body["by_officer"][0]["collected"], "1500.00")
        self.assertEqual(body["by_officer"][0]["name"], "Not assigned")
