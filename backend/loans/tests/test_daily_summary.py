"""
Daily summary email (reports.services.daily_summary): yesterday's figures,
the Excel attachment, and sending once a day at the chosen hour.
"""
import io
from datetime import datetime, timedelta
from decimal import Decimal
from unittest import mock
from zoneinfo import ZoneInfo

from django.utils import timezone

from reports.services import daily_summary
from settings.models.daily_summary_settings import DailySummarySettings
from settings.utils import tenant_localdate
from loans.tests.test_accounting import _LoanFixture

D = Decimal
NAIROBI = ZoneInfo("Africa/Nairobi")


class DailySummaryTests(_LoanFixture):

    def setUp(self):
        super().setUp()
        p = mock.patch("loans.tasks.repayment_notification.send_repayment_confirmation_task.delay")
        p.start()
        self.addCleanup(p.stop)

    def test_figures_for_the_day(self):
        loan = self._disbursed_loan("10000")
        self._repay(loan, "2500")
        today = tenant_localdate()
        s = daily_summary.build(today)
        self.assertEqual(s["collected"], D("2500.00"))
        self.assertEqual(s["payments"], 1)
        self.assertEqual((s["loans_disbursed"], s["disbursed"]), (1, D("10000.00")))
        self.assertEqual(s["open_loans"], 1)
        loan.refresh_from_db()
        self.assertEqual(s["portfolio"], D(loan.outstanding_balance).quantize(D("0.01")))
        # Nothing is late yet; a day after the first installment it is.
        self.assertEqual(s["overdue_loans"], 0)
        first_due = loan.repayment_schedule.order_by("due_date").first().due_date
        later = daily_summary.build(first_due + timedelta(days=1))
        self.assertEqual(later["overdue_loans"], 1)
        self.assertGreater(later["arrears"], 0)
        self.assertEqual(daily_summary.build(today - timedelta(days=3))["collected"], D("0.00"))

    def test_workbook_has_the_sheets(self):
        from openpyxl import load_workbook
        loan = self._disbursed_loan("10000")
        self._repay(loan, "1000")
        wb = load_workbook(io.BytesIO(daily_summary.workbook(daily_summary.build(tenant_localdate()))))
        self.assertEqual(wb.sheetnames, ["Summary", "Collections", "Disbursements", "In arrears"])
        self.assertEqual(wb["Collections"].max_row, 2)
        self.assertEqual(wb["Collections"].cell(row=2, column=4).value, 1000.0)

    def test_sends_once_after_the_chosen_hour(self):
        cfg = DailySummarySettings.get()
        cfg.enabled, cfg.recipients, cfg.send_hour = True, "julius@example.com, ops@example.com", 7
        cfg.save()
        day = tenant_localdate()
        early = datetime.combine(day, datetime.min.time(), tzinfo=NAIROBI).replace(hour=6, minute=5)
        on_time = early.replace(hour=7)
        with mock.patch("notifications.services.email_service.EmailService.send_raw") as send_raw, \
                mock.patch("notifications.services.email_service.EmailService.__init__", return_value=None):
            self.assertIsNone(daily_summary.send_due(early))
            self.assertEqual(daily_summary.send_due(on_time), {"daily": ["julius@example.com", "ops@example.com"]})
            self.assertIsNone(daily_summary.send_due(on_time.replace(hour=9)))     # already sent today
        self.assertEqual(send_raw.call_count, 2)
        subject, body, to = send_raw.call_args.args[:3]
        self.assertIn("daily report", subject)
        self.assertIn("Collected", body)
        [(name, content, _mime)] = send_raw.call_args.kwargs["attachments"]
        self.assertTrue(name.endswith(".xlsx") and content[:2] == b"PK")

    def test_disabled_or_no_recipients_sends_nothing(self):
        cfg = DailySummarySettings.get()
        cfg.enabled, cfg.recipients = False, "julius@example.com"
        cfg.save()
        self.assertIsNone(daily_summary.send_due(timezone.now()))
        cfg.enabled, cfg.recipients = True, ""
        cfg.save()
        self.assertIsNone(daily_summary.send_due(timezone.now()))

    def test_weekly_on_monday_and_monthly_on_the_first(self):
        from datetime import date
        self.assertEqual(daily_summary.period_range("weekly", date(2026, 11, 16)), (date(2026, 11, 9), date(2026, 11, 15)))
        self.assertEqual(daily_summary.period_range("monthly", date(2026, 12, 1)), (date(2026, 11, 1), date(2026, 11, 30)))
        cfg = DailySummarySettings.get()
        cfg.enabled, cfg.weekly_enabled, cfg.monthly_enabled = False, True, True
        cfg.recipients, cfg.send_hour = "julius@example.com", 7
        cfg.save()
        monday = datetime(2026, 11, 16, 8, 0, tzinfo=NAIROBI)
        tuesday = datetime(2026, 11, 17, 8, 0, tzinfo=NAIROBI)
        first = datetime(2026, 12, 1, 8, 0, tzinfo=NAIROBI)
        with mock.patch("reports.services.daily_summary.send", return_value=["julius@example.com"]) as send:
            self.assertEqual(set(daily_summary.send_due(monday)), {"weekly"})
            self.assertIsNone(daily_summary.send_due(tuesday))
            self.assertEqual(set(daily_summary.send_due(first)), {"monthly"})
        self.assertEqual([c.args[0] for c in send.call_args_list], ["weekly", "monthly"])

    def test_recipient_list_dedupes_and_splits(self):
        cfg = DailySummarySettings(recipients="A@x.com\nb@x.com, a@x.com; c@x.com")
        self.assertEqual(cfg.recipient_list, ["a@x.com", "b@x.com", "c@x.com"])
