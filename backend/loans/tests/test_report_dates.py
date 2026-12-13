# loans/tests/test_report_dates.py
"""Report rows show the tenant's calendar day: a 00:30 EAT payment is 31 Oct, not UTC's 30 Oct."""
from datetime import datetime, timezone as dt_timezone

from insights.tests import _MigratedTenantTestCase


class ReportDateTests(_MigratedTenantTestCase):

    def test_early_morning_payment_keeps_the_local_day(self):
        from loans.api.views.loan_reports import _date_str
        from settings.utils import get_tenant_timezone_name
        if get_tenant_timezone_name() != "Africa/Nairobi":
            self.skipTest("tenant timezone is not Africa/Nairobi")
        paid = datetime(2026, 10, 30, 21, 30, tzinfo=dt_timezone.utc)   # 00:30 on 31 Oct in Nairobi
        self.assertEqual(_date_str(paid), "2026-10-31")
