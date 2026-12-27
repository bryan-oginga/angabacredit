# loans/tests/test_remove_day_data.py
"""remove_day_data: removes one day's test records and leaves the rest of the books whole."""
import datetime
from decimal import Decimal
from io import StringIO

from django.core.management import call_command
from django.db import connection

from finance.models.accounting import JournalEntry, LedgerSettings
from finance.models.general_ledger import GeneralLedger
from finance.services import accounting_service as acc
from loans.models.loan_application import LoanApplication
from loans.tests.test_accounting import _LoanFixture, _balance
from members.models import Member


class RemoveDayDataTests(_LoanFixture):

    def setUp(self):
        super().setUp()
        acc.seed_chart_of_accounts()
        LedgerSettings.objects.create(pk=1, enabled=True)
        from settings.utils import tenant_localdate
        self.today = tenant_localdate()

    def _run(self, *extra):
        out = StringIO()
        call_command("remove_day_data", "--date", self.today.isoformat(), "--schema", connection.schema_name,
                     *extra, stdout=out)
        return out.getvalue()

    def test_preview_lists_and_keeps_everything(self):
        loan = self._disbursed_loan("10000")
        out = self._run()
        self.assertIn(loan.application_ref, out)
        self.assertIn("Preview only", out)
        self.assertTrue(LoanApplication.objects.filter(pk=loan.pk).exists())

    def test_apply_removes_the_days_records_and_keeps_other_days(self):
        loan = self._disbursed_loan("10000")
        self._repay(loan, "3000")
        acc.post_manual_entry(date=self.today, memo="Opening cash", lines=[
            {"account": "1010", "debit": "2100000"}, {"account": "3090", "credit": "2100000"}])
        earlier = self.today - datetime.timedelta(days=20)
        kept = acc.post_capital(date=earlier, cash_code="1010", amount=Decimal("2100000"))

        self._run("--apply", "--confirm", self.today.isoformat())

        self.assertFalse(LoanApplication.objects.filter(pk=loan.pk).exists())
        self.assertFalse(Member.objects.filter(pk=self.member.pk).exists())   # registered today
        self.assertFalse(GeneralLedger.objects.exists())
        self.assertEqual(list(JournalEntry.objects.values_list("pk", flat=True)), [kept.pk])
        self.assertEqual(_balance("1010"), Decimal("2100000.00"))
        self.assertEqual(_balance("1210"), Decimal("0.00"))
        self._assert_balanced()

    def test_apply_needs_the_date_repeated(self):
        from django.core.management.base import CommandError
        with self.assertRaises(CommandError):
            self._run("--apply", "--confirm", "2000-01-01")
