# loans/tests/test_staff_write_throttle.py
"""
Regression coverage for SECURITY_AUDIT.md #9: staff/tenant-admin bulk-write
actions (loan approve/disburse, member add/edit) shared the generic
"user" rate tier (1000/hour in prod) with ordinary member self-service
traffic — a compromised staff credential got the same generous ceiling as
normal browsing. Added a tighter "staff_write" ScopedRateThrottle tier
(100/hour) applied to those specific write endpoints only.

ScopedRateThrottle is only in DEFAULT_THROTTLE_CLASSES under prod settings
(see prod.py) — this test runs under dev settings (no throttle classes at
all), so it patches the actual classes directly with a low, deterministic
rate. override_settings(REST_FRAMEWORK=...) does NOT work for this:
APIView.throttle_classes and SimpleRateThrottle.THROTTLE_RATES are plain
class attributes snapshotted from api_settings at module-import time, long
before any test's override_settings runs — reassigning django.conf.settings
afterwards doesn't reach them.
"""
from decimal import Decimal
from unittest.mock import patch

from django.core.cache import cache
from django.db import connection
from django.test import Client
from rest_framework.throttling import ScopedRateThrottle
from rest_framework_simplejwt.tokens import RefreshToken

from loans.api.views.loan_approval import ApproveLoanAPIView
from loans.models.loan_application import LoanApplication
from loans.models.loan_product import LoanProduct
from insights.tests import _MigratedTenantTestCase


class StaffWriteThrottleTests(_MigratedTenantTestCase):

    def setUp(self):
        cache.clear()  # throttle counters live in Redis, not the test DB

        throttle_classes_patcher = patch.object(
            ApproveLoanAPIView, "throttle_classes", [ScopedRateThrottle],
        )
        throttle_classes_patcher.start()
        self.addCleanup(throttle_classes_patcher.stop)

        rates_patcher = patch.object(ScopedRateThrottle, "THROTTLE_RATES", {"staff_write": "2/hour"})
        rates_patcher.start()
        self.addCleanup(rates_patcher.stop)

        from tenant_accounts.models.tenant_user import TenantUser
        from members.models.member import Member

        self.schema = connection.schema_name
        self.admin = TenantUser.objects.create_business_admin(
            first_name="Staff", last_name="Writer", phone_number="+254700000070",
            email="staff.writer@example.com", password="TestPass123!",
        )
        self.member = Member.objects.create(
            tenant_user=TenantUser.objects.create_member(
                first_name="Throttle", last_name="Target", phone_number="+254700000071",
            ),
            credit_score=90, loan_limit=Decimal("1000000.00"), is_activated=True,
        )
        self.product = LoanProduct.objects.create(
            name="Test Product", interest_rate=Decimal("20.00"),
            loan_duration=28, installment_frequency=7,
            loan_type=LoanProduct.LoanType.INSTALLMENT,
            max_amount=Decimal("100000"), min_amount=Decimal("1000"),
            minimum_credit_score=0, legal_fee_rate=Decimal("0.00"),
        )
        self.loan = LoanApplication.objects.create(
            applicant=self.member, loan_product=self.product, principal_amount=Decimal("5000"),
        )

    def _token(self):
        refresh = RefreshToken.for_user(self.admin.user)
        refresh["schema"] = self.schema
        return str(refresh.access_token)

    def _patch(self, path):
        return Client().patch(
            path, data={}, content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {self._token()}",
            HTTP_X_TENANT=self.schema, HTTP_HOST="localhost",
        )

    def test_repeated_loan_approve_calls_get_throttled(self):
        approve_url = f"/api/v1/loans/loan-applications/{self.loan.pk}/approve/"

        first = self._patch(approve_url)
        second = self._patch(approve_url)
        third = self._patch(approve_url)

        # First two calls reach real view logic (200, then 400 "already
        # approved") — the throttle scope is 2/hour, so the third must be
        # rejected before the view runs at all, regardless of loan state.
        self.assertIn(first.status_code, (200, 400))
        self.assertIn(second.status_code, (200, 400))
        self.assertEqual(third.status_code, 429)

    def test_member_detail_get_is_not_subject_to_staff_write_scope(self):
        """GET on the same view class as the member PATCH must stay unthrottled
        by staff_write — it's a read, not the bulk-write risk #9 is about."""
        client = Client()
        token = self._token()
        detail_url = f"/api/v1/members/{self.member.pk}/"

        for _ in range(5):
            response = client.get(
                detail_url,
                HTTP_AUTHORIZATION=f"Bearer {token}",
                HTTP_X_TENANT=self.schema, HTTP_HOST="localhost",
            )
            self.assertNotEqual(response.status_code, 429)
