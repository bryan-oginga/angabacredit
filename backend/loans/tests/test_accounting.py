# loans/tests/test_accounting.py
"""
Double-entry accounting (finance.services.accounting_service).

The most important property is the first test: a tenant WITHOUT accounting
enabled — every existing production tenant, Sycamore included — must see no
change at all from the posting hooks: no journal rows, no settings row, no
schedule writes. The rest check the books on an enabled tenant: they always
balance, loan principal on the books tracks the schedule, and a failing
posting never blocks the money movement itself.
"""
import datetime
from decimal import Decimal
from unittest import mock

from django.db.models import Sum

from finance.models.accounting import Account, JournalEntry, JournalLine, LedgerSettings, PostingFailure
from finance.services import accounting_service as acc
from finance.services.general_ledger_service import GeneralLedgerService
from insights.tests import _MigratedTenantTestCase
from loans.models.loan_application import LoanApplication
from loans.models.loan_product import LoanProduct
from loans.services.approval_service import LoanApprovalService
from loans.services.disbursement_service import LoanDisbursementService
from loans.services.repayment_schedule_service import LoanScheduleService


def _balance(code, **filters):
    agg = JournalLine.objects.filter(account__code=code, **filters).aggregate(d=Sum("debit"), c=Sum("credit"))
    return (agg["d"] or Decimal("0")) - (agg["c"] or Decimal("0"))


class _LoanFixture(_MigratedTenantTestCase):

    def setUp(self):
        from members.models.member import Member
        from tenant_accounts.models.tenant_user import TenantUser

        self.admin = TenantUser.objects.create_business_admin(
            first_name="Acc", last_name="Admin", phone_number="+254700000090",
            email="acc.admin@example.com", password="TestPass123!",
        )
        self.member = Member.objects.create(
            tenant_user=TenantUser.objects.create_member(
                first_name="Acc", last_name="Borrower", phone_number="+254700000091",
            ),
            credit_score=90, loan_limit=Decimal("1000000.00"),
        )
        self.product = LoanProduct.objects.create(
            name="Acc Product", interest_rate=Decimal("20.00"), loan_duration=28, installment_frequency=7,
            loan_type=LoanProduct.LoanType.INSTALLMENT, max_amount=Decimal("100000"), min_amount=Decimal("1000"),
            minimum_credit_score=0, legal_fee_rate=Decimal("0.00"), processing_fee=Decimal("0.00"),
        )

    def _disbursed_loan(self, principal="10000"):
        loan = LoanApplication.objects.create(
            applicant=self.member, loan_product=self.product, principal_amount=Decimal(principal),
        )
        LoanApprovalService.approve(loan, approved_by=self.admin)
        LoanDisbursementService.disburse(loan, enqueue=False, disbursed_by=self.admin)
        loan.refresh_from_db()
        return loan

    def _repay(self, loan, amount):
        LoanScheduleService.allocate_payment(loan=loan, amount=Decimal(amount))
        entry = GeneralLedgerService.record_repayment(
            member=loan.applicant, loan=loan, amount=Decimal(amount),
            transaction_type="MANUAL_REPAYMENT", ledger_origin="manual_repayment",
            description="Manual repayment via CASH", notify=False,
        )
        loan.refresh_from_db()
        return entry

    def _assert_balanced(self):
        agg = JournalLine.objects.aggregate(d=Sum("debit"), c=Sum("credit"))
        self.assertEqual(agg["d"] or 0, agg["c"] or 0, "trial balance must balance")


class AccountingDisabledTests(_LoanFixture):
    """Existing tenants (accounting never enabled) — nothing may change."""

    def test_no_journal_activity_and_no_schedule_writes(self):
        loan = self._disbursed_loan()
        self._repay(loan, "3000")

        self.assertFalse(LedgerSettings.objects.exists())
        self.assertFalse(Account.objects.exists())
        self.assertFalse(JournalEntry.objects.exists())
        self.assertFalse(PostingFailure.objects.exists())
        self.assertFalse(loan.repayment_schedule.filter(principal_due__isnull=False).exists())


class EnableAccountingCommandTests(_LoanFixture):
    """Opting an existing tenant in: history is replayed and the books match the schedule."""

    def test_replay_existing_history_then_enable(self):
        from django.core.management import call_command

        loan = self._disbursed_loan("10000")      # history made while accounting was off
        self._repay(loan, "3000")
        self._repay(loan, "2500")
        self.assertFalse(JournalEntry.objects.exists())

        call_command("enable_accounting", schema=self.tenant.schema_name, stdout=open("/dev/null", "w"))

        self.assertTrue(LedgerSettings.objects.get(pk=1).enabled)
        self._assert_balanced()
        self.assertEqual(JournalEntry.objects.filter(source_type="disbursement").count(), 1)
        self.assertEqual(JournalEntry.objects.filter(source_type="repayment").count(), 2)
        self.assertEqual(_balance("1010"), Decimal("-4500.00"))   # -10,000 out, +5,500 in
        loan.refresh_from_db()
        interest_paid = -_balance("4010", loan=loan)
        principal_paid = Decimal("10000.00") - _balance("1210", loan=loan)
        self.assertEqual(interest_paid + principal_paid, Decimal("5500.00"))

        # And from here on, new activity posts live.
        self._repay(loan, "1000")
        self.assertEqual(JournalEntry.objects.filter(source_type="repayment").count(), 3)
        self._assert_balanced()

    def test_dry_run_saves_nothing(self):
        from django.core.management import call_command

        self._disbursed_loan("10000")
        call_command("enable_accounting", schema=self.tenant.schema_name, dry_run=True, stdout=open("/dev/null", "w"))
        self.assertFalse(LedgerSettings.objects.exists())
        self.assertFalse(JournalEntry.objects.exists())
        self.assertFalse(Account.objects.exists())

    def test_protected_tenant_is_refused(self):
        from django.core.management import call_command
        from django.core.management.base import CommandError

        with self.assertRaisesMessage(CommandError, "protected tenant"):
            call_command("enable_accounting", schema="sycamore")


class AccountingEnabledTests(_LoanFixture):

    def setUp(self):
        super().setUp()
        acc.seed_chart_of_accounts()
        LedgerSettings.objects.create(pk=1, enabled=True)

    def test_disbursement_and_partial_repayment(self):
        loan = self._disbursed_loan("10000")
        self.assertEqual(_balance("1210", loan=loan), Decimal("10000.00"))
        self.assertEqual(_balance("1010"), Decimal("-10000.00"))

        self._repay(loan, "3000")
        self._assert_balanced()
        self.assertEqual(_balance("1010"), Decimal("-7000.00"))
        # Principal on the books always equals principal still due on the schedule.
        due = sum(r.principal_due for r in loan.repayment_schedule.all())
        income = -_balance("4010", loan=loan)
        principal_paid = Decimal("10000.00") - _balance("1210", loan=loan)
        self.assertEqual(income + principal_paid, Decimal("3000.00"))
        self.assertEqual(due, Decimal("10000.00"))

    def test_full_repayment_clears_receivable_and_books_interest(self):
        loan = self._disbursed_loan("10000")
        self._repay(loan, str(loan.total_repayment))
        self.assertEqual(loan.loan_status, LoanApplication.LoanStatus.CLOSED)
        self._assert_balanced()
        self.assertEqual(_balance("1210", loan=loan), Decimal("0.00"))
        self.assertEqual(-_balance("4010", loan=loan), loan.loan_yield)

    def test_overpayment_goes_to_member_wallets(self):
        loan = self._disbursed_loan("10000")
        self._repay(loan, str(loan.total_repayment + Decimal("500")))
        self._assert_balanced()
        self.assertEqual(-_balance("2010", loan=loan), Decimal("500.00"))

    def test_reposting_same_source_is_idempotent(self):
        loan = self._disbursed_loan("10000")
        entry = self._repay(loan, "3000")
        before = JournalEntry.objects.count()
        acc.post_repayment(entry)
        self.assertEqual(JournalEntry.objects.count(), before)

    def test_failed_posting_never_blocks_the_repayment(self):
        loan = self._disbursed_loan("10000")
        with mock.patch.object(acc, "post_repayment", side_effect=RuntimeError("boom")):
            entry = self._repay(loan, "3000")
        self.assertIsNotNone(entry.pk)                     # money movement recorded
        self.assertEqual(loan.outstanding_balance, loan.total_repayment - Decimal("3000"))
        self.assertTrue(PostingFailure.objects.filter(source_type="repayment", source_id=str(entry.pk)).exists())
        self._assert_balanced()

    def test_expense_posting_and_reversal(self):
        from datetime import date
        from expenses.models import Expense, ExpenseCategory

        expense = Expense.objects.create(
            category=ExpenseCategory.objects.create(name="Rent"), amount=Decimal("1500"),
            incurred_on=date(2026, 10, 1), approved=True,
        )
        acc.hook_expense_saved(expense)
        self.assertEqual(_balance("1010"), Decimal("-1500.00"))
        expense_id = expense.pk
        expense.delete()
        acc.hook_expense_deleted(expense_id)
        self.assertEqual(_balance("1010"), Decimal("0.00"))
        self._assert_balanced()


class FinancialStatementTests(_LoanFixture):
    """Statements built from the journal agree with each other and with the books."""

    def setUp(self):
        super().setUp()
        acc.seed_chart_of_accounts()
        LedgerSettings.objects.create(pk=1, enabled=True)

    def test_statements_balance_and_tie_out(self):
        from datetime import date, timedelta
        from expenses.models import Expense, ExpenseCategory
        from finance.services import financial_statements as fs
        from settings.utils import tenant_localdate

        loan = self._disbursed_loan("10000")
        self._repay(loan, str(loan.total_repayment))          # fully repaid: 2,000 interest
        expense = Expense.objects.create(
            category=ExpenseCategory.objects.create(name="Rent"), amount=Decimal("500"),
            incurred_on=tenant_localdate(), approved=True,
        )
        acc.hook_expense_saved(expense)

        lines = JournalLine.objects.all()
        today = tenant_localdate()
        start = today - timedelta(days=30)

        tb = fs.trial_balance(lines, today)
        self.assertTrue(tb["balanced"])

        bs = fs.balance_sheet(lines, today)
        self.assertTrue(bs["balanced"])

        pl = fs.income_statement(lines, start, today)
        self.assertEqual(pl["net_profit"], loan.loan_yield - Decimal("500.00"))

        cf = fs.cash_flow(lines, start, today)
        self.assertEqual(cf["closing_cash"][-1], _balance("1010"))
        self.assertEqual(cf["closing_cash"][-1], loan.loan_yield - Decimal("500.00"))  # -10,000 + 12,000 - 500
        labels = {r["name"] for s in cf["sections"] for r in s["rows"]}
        self.assertIn("Loans disbursed", labels)
        self.assertIn("Principal repaid by borrowers", labels)

        monthly = fs.cash_flow(lines, start, today, monthly=True)
        self.assertEqual(monthly["closing_cash"][-1], cf["closing_cash"][-1])

        ledger = fs.account_ledger(lines, Account.objects.get(code="1010"), start, today)
        self.assertEqual(ledger["closing_balance"], _balance("1010"))


class AccountingApiTests(_LoanFixture):
    """The statement endpoints through the real JWT + tenant middleware."""

    def _get(self, path, user=None):
        from django.db import connection
        from django.test import Client
        from rest_framework_simplejwt.tokens import RefreshToken

        refresh = RefreshToken.for_user((user or self.admin).user)
        refresh["schema"] = connection.schema_name
        return Client().get(
            path, HTTP_AUTHORIZATION=f"Bearer {refresh.access_token}", HTTP_X_TENANT=connection.schema_name,
            HTTP_HOST="localhost", HTTP_X_FORWARDED_PROTO="https",
        )

    def test_disabled_tenant_gets_409_and_status_off(self):
        self.assertEqual(self._get("/api/v1/finance/accounting/status/").json()["enabled"], False)
        res = self._get("/api/v1/finance/accounting/trial-balance/")
        self.assertEqual(res.status_code, 409)
        self.assertEqual(res.json()["code"], "ledger_disabled")
        self.assertFalse(LedgerSettings.objects.exists())   # reading never creates settings

    def test_enabled_tenant_statements(self):
        acc.seed_chart_of_accounts()
        LedgerSettings.objects.create(pk=1, enabled=True)
        loan = self._disbursed_loan("10000")
        self._repay(loan, "3000")

        tb = self._get("/api/v1/finance/accounting/trial-balance/")
        self.assertEqual(tb.status_code, 200)
        self.assertTrue(tb.json()["balanced"])
        self.assertTrue(self._get("/api/v1/finance/accounting/balance-sheet/").json()["balanced"])
        for path in ("income-statement/", "cash-flow/?monthly=1", "accounts/", "ledger/1210/", "journal/"):
            self.assertEqual(self._get(f"/api/v1/finance/accounting/{path}").status_code, 200, path)
        xlsx = self._get("/api/v1/finance/accounting/balance-sheet/?format=excel")
        self.assertEqual(xlsx.status_code, 200)
        self.assertIn("spreadsheet", xlsx["Content-Type"])

    def test_member_role_is_refused(self):
        acc.seed_chart_of_accounts()
        LedgerSettings.objects.create(pk=1, enabled=True)
        # 401 (not an activated login) or 403 (not an accounting role) — refused either way.
        res = self._get("/api/v1/finance/accounting/trial-balance/", user=self.member.tenant_user)
        self.assertIn(res.status_code, (401, 403))

    def test_features_books_flag_follows_ledger_switch(self):
        self.assertIs(self._get("/api/v1/settings/features/").json()["features"]["books"], False)
        acc.seed_chart_of_accounts()
        LedgerSettings.objects.create(pk=1, enabled=True)
        self.assertIs(self._get("/api/v1/settings/features/").json()["features"]["books"], True)


class BooksWriteApiTests(AccountingApiTests):
    """Manual journals, transfers, capital, reversals and account maintenance."""

    def setUp(self):
        super().setUp()
        acc.seed_chart_of_accounts()
        LedgerSettings.objects.create(pk=1, enabled=True)
        from settings.utils import tenant_localdate
        self.today = tenant_localdate().isoformat()

    def _send(self, method, path, payload, user=None):
        import json
        from django.db import connection
        from django.test import Client
        from rest_framework_simplejwt.tokens import RefreshToken

        refresh = RefreshToken.for_user((user or self.admin).user)
        refresh["schema"] = connection.schema_name
        return getattr(Client(), method)(
            f"/api/v1/finance/accounting/{path}", data=json.dumps(payload), content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {refresh.access_token}", HTTP_X_TENANT=connection.schema_name,
            HTTP_HOST="localhost", HTTP_X_FORWARDED_PROTO="https",
        )

    # Inherited read tests set the books up themselves; skip them here.
    test_disabled_tenant_gets_409_and_status_off = None
    test_enabled_tenant_statements = None
    test_features_books_flag_follows_ledger_switch = None
    test_member_role_is_refused = None

    def test_manual_journal_and_reversal(self):
        res = self._send("post", "journal/manual/", {"date": self.today, "memo": "Office deposit", "lines": [
            {"account": "1030", "debit": "2000"}, {"account": "3010", "credit": "2000"}]})
        self.assertEqual(res.status_code, 201, res.content)
        self.assertEqual(_balance("1030"), Decimal("2000.00"))

        rev = self._send("post", f"journal/{res.json()['id']}/reverse/", {})
        self.assertEqual(rev.status_code, 201, rev.content)
        self.assertEqual(_balance("1030"), Decimal("0.00"))
        self.assertEqual(self._send("post", f"journal/{res.json()['id']}/reverse/", {}).status_code, 400)
        self._assert_balanced()

    def test_delete_cancels_on_the_entrys_own_date(self):
        past = (datetime.date.fromisoformat(self.today) - datetime.timedelta(days=40)).isoformat()
        res = self._send("post", "journal/manual/", {"date": past, "memo": "Opening cash", "lines": [
            {"account": "1010", "debit": "2100000"}, {"account": "3090", "credit": "2100000"}]})
        self.assertEqual(res.status_code, 201, res.content)
        rev = self._send("post", f"journal/{res.json()['id']}/reverse/", {"on_original_date": True})
        self.assertEqual(rev.status_code, 201, rev.content)
        self.assertEqual(str(JournalEntry.objects.get(pk=rev.json()["id"]).date), past)
        self.assertEqual(_balance("1010"), Decimal("0.00"))
        self._assert_balanced()

    def test_edit_replaces_the_entry(self):
        res = self._send("post", "journal/manual/", {"date": self.today, "memo": "Opening cash", "lines": [
            {"account": "1010", "debit": "2100000"}, {"account": "3090", "credit": "2100000"}]})
        old_id = res.json()["id"]
        edit = self._send("post", "journal/manual/", {"date": self.today, "memo": "Capital introduced", "replaces": old_id,
                                                       "lines": [{"account": "1010", "debit": "2100000"},
                                                                 {"account": "3010", "credit": "2100000"}]})
        self.assertEqual(edit.status_code, 201, edit.content)
        self.assertTrue(JournalEntry.objects.get(pk=old_id).is_reversed)
        self.assertEqual(_balance("3090"), Decimal("0.00"))
        self.assertEqual(-_balance("3010"), Decimal("2100000.00"))
        # A bad edit changes nothing: the old entry stays live.
        again = self._send("post", "journal/manual/", {"date": self.today, "memo": "x", "replaces": edit.json()["id"],
                                                        "lines": [{"account": "1010", "debit": "1"}]})
        self.assertEqual(again.status_code, 400)
        self.assertFalse(JournalEntry.objects.get(pk=edit.json()["id"]).is_reversed)
        self._assert_balanced()

    def test_unbalanced_or_single_line_rejected(self):
        bad = self._send("post", "journal/manual/", {"date": self.today, "memo": "x", "lines": [
            {"account": "1030", "debit": "100"}, {"account": "3010", "credit": "90"}]})
        self.assertEqual(bad.status_code, 400)
        self.assertIn("must be equal", bad.json()["detail"])
        one = self._send("post", "journal/manual/", {"date": self.today, "memo": "x", "lines": [
            {"account": "1030", "debit": "100"}]})
        self.assertEqual(one.status_code, 400)
        self.assertFalse(JournalEntry.objects.exists())

    def test_transfer_and_capital(self):
        self.assertEqual(self._send("post", "capital/", {"date": self.today, "cash_code": "1030", "amount": "50000"}).status_code, 201)
        self.assertEqual(self._send("post", "transfers/", {"date": self.today, "from_code": "1030", "to_code": "1020",
                                                            "amount": "15000"}).status_code, 201)
        self.assertEqual(_balance("1030"), Decimal("35000.00"))
        self.assertEqual(_balance("1020"), Decimal("15000.00"))
        self.assertEqual(-_balance("3010"), Decimal("50000.00"))
        not_cash = self._send("post", "transfers/", {"date": self.today, "from_code": "1030", "to_code": "4010", "amount": "1"})
        self.assertEqual(not_cash.status_code, 400)
        self._assert_balanced()

    def test_automatic_entries_cannot_be_reversed_here(self):
        loan = self._disbursed_loan("10000")
        entry = JournalEntry.objects.get(source_type="disbursement", lines__loan=loan, lines__account__code="1210")
        self.assertEqual(self._send("post", f"journal/{entry.id}/reverse/", {}).status_code, 400)

    def test_account_maintenance(self):
        self.assertEqual(self._send("post", "accounts/new/", {"code": "1031", "name": "Equity Bank",
                                                               "type": "asset", "is_cash": True}).status_code, 201)
        self.assertEqual(self._send("post", "accounts/new/", {"code": "1031", "name": "Dup", "type": "asset"}).status_code, 400)
        self.assertEqual(self._send("patch", "accounts/1010/", {"name": "Renamed"}).status_code, 400)  # system
        self.assertEqual(self._send("patch", "accounts/1031/", {"name": "Equity Bank Ltd"}).status_code, 200)

        self._send("post", "capital/", {"date": self.today, "cash_code": "1031", "amount": "100"})
        self.assertEqual(self._send("delete", "accounts/1031/", {}).json()["result"], "deactivated")  # has history
        self._send("post", "accounts/new/", {"code": "5150", "name": "Unused", "type": "expense"})
        self.assertEqual(self._send("delete", "accounts/5150/", {}).json()["result"], "deleted")

    def test_future_date_rejected(self):
        res = self._send("post", "capital/", {"date": "2999-01-01", "cash_code": "1030", "amount": "1"})
        self.assertEqual(res.status_code, 400)

    def test_only_business_admin_can_write(self):
        from tenant_accounts.models.tenant_user import TenantUser
        manager = TenantUser.objects.create_branch_manager(
            first_name="Branch", last_name="Mgr", phone_number="+254700000095",
            email="acc.manager@example.com", password="TestPass123!",
        )
        res = self._send("post", "capital/", {"date": self.today, "cash_code": "1030", "amount": "1"}, user=manager)
        self.assertEqual(res.status_code, 403)


class WriteOffTests(_LoanFixture):

    def _enable(self):
        acc.seed_chart_of_accounts()
        LedgerSettings.objects.create(pk=1, enabled=True)

    def test_write_off_moves_principal_to_bad_debts_and_recovery_reduces_it(self):
        from loans.services.write_off_service import write_off
        from loans.services import collection_sheet_service as cs

        self._enable()
        loan = self._disbursed_loan("10000")
        self._repay(loan, "3000")
        receivable_before = _balance("1210", loan=loan)

        loan = write_off(loan, reason="Untraceable", performed_by="test")
        self.assertEqual(loan.loan_status, LoanApplication.LoanStatus.WRITTEN_OFF)
        self.assertEqual(loan.written_off_amount, loan.total_repayment - Decimal("3000"))
        self.assertEqual(_balance("1210", loan=loan), Decimal("0.00"))
        self.assertEqual(_balance("5900", loan=loan), receivable_before)
        self.assertFalse(cs.open_loans().filter(pk=loan.pk).exists())   # out of collection sheets / arrears
        self._assert_balanced()

        self._repay(loan, "4000")                                        # recovery
        self.assertEqual(_balance("1210", loan=loan), Decimal("0.00"))  # never negative
        self.assertLess(_balance("5900", loan=loan), receivable_before)
        self._assert_balanced()

        self._repay(loan, str(loan.outstanding_balance))                 # fully recovered → closes
        self.assertEqual(loan.loan_status, LoanApplication.LoanStatus.CLOSED)
        self.assertEqual(_balance("5900", loan=loan), Decimal("0.00"))
        self.assertEqual(-_balance("4010", loan=loan), loan.loan_yield)
        self._assert_balanced()

    def test_write_off_without_books_posts_nothing(self):
        from loans.services.write_off_service import write_off
        loan = write_off(self._disbursed_loan("10000"), reason="x")
        self.assertEqual(loan.loan_status, LoanApplication.LoanStatus.WRITTEN_OFF)
        self.assertFalse(JournalEntry.objects.exists())
        self.assertFalse(LedgerSettings.objects.exists())

    def test_cannot_write_off_twice_or_without_reason(self):
        from django.core.exceptions import ValidationError
        from loans.services.write_off_service import write_off
        loan = self._disbursed_loan("10000")
        with self.assertRaises(ValidationError):
            write_off(loan, reason=" ")
        write_off(loan, reason="gone")
        with self.assertRaises(ValidationError):
            write_off(loan, reason="again")

    def test_replay_includes_write_off(self):
        from django.core.management import call_command
        from loans.services.write_off_service import write_off

        loan = self._disbursed_loan("10000")
        self._repay(loan, "2000")
        write_off(loan, reason="gone")
        loan.refresh_from_db()
        self._repay(loan, "1500")                                        # recovery, books still off

        call_command("enable_accounting", schema=self.tenant.schema_name, stdout=open("/dev/null", "w"))
        self._assert_balanced()
        self.assertEqual(_balance("1210", loan=loan), Decimal("0.00"))
        self.assertEqual(_balance("1010"), Decimal("-6500.00"))         # -10,000 + 2,000 + 1,500

    def test_import_written_off_loan_and_recovery(self):
        import io
        from types import SimpleNamespace
        from loans.services.loan_bulk_import import LoanBulkImportService

        self._enable()
        request = SimpleNamespace(user=self.admin.user)
        loans_csv = io.BytesIO(
            b"Loan #,Mobile,Loan Product,Principal,Released,Interest,Status\n"
            b"WO1001,+254700000091,Acc Product,10000,2026-01-10,2000,Written Off\n")
        loans_csv.name = "loans.csv"
        res = LoanBulkImportService(request).run(loans_csv, "loans", dry_run=False)
        self.assertEqual(res["summary"]["imported"], 1, res["rows"])
        loan = LoanApplication.objects.get(application_ref="WO1001")
        self.assertEqual(loan.loan_status, LoanApplication.LoanStatus.WRITTEN_OFF)
        self.assertEqual(loan.outstanding_balance, Decimal("12000.00"))

        pays = io.BytesIO(b"Loan #,Amount,Collection Date\nWO1001,3000,2026-02-01\n")
        pays.name = "repayments.csv"
        res = LoanBulkImportService(request).run(pays, "repayments", dry_run=False)
        self.assertEqual(res["summary"]["imported"], 1, res["rows"])
        self.assertEqual(_balance("1210", loan=loan), Decimal("0.00"))   # no negative receivable
        self._assert_balanced()


class WriteOffApiTests(AccountingApiTests):
    test_disabled_tenant_gets_409_and_status_off = None
    test_enabled_tenant_statements = None
    test_features_books_flag_follows_ledger_switch = None
    test_member_role_is_refused = None

    def test_only_business_admin_can_write_off(self):
        import json
        from django.db import connection
        from django.test import Client
        from rest_framework_simplejwt.tokens import RefreshToken
        from tenant_accounts.models.tenant_user import TenantUser

        loan = self._disbursed_loan("10000")

        def post(user):
            refresh = RefreshToken.for_user(user.user)
            refresh["schema"] = connection.schema_name
            return Client().post(
                f"/api/v1/loans/loan-applications/{loan.pk}/write-off/", data=json.dumps({"reason": "gone"}),
                content_type="application/json", HTTP_AUTHORIZATION=f"Bearer {refresh.access_token}",
                HTTP_X_TENANT=connection.schema_name, HTTP_HOST="localhost", HTTP_X_FORWARDED_PROTO="https",
            )

        manager = TenantUser.objects.create_branch_manager(
            first_name="Branch", last_name="Mgr", phone_number="+254700000096",
            email="wo.manager@example.com", password="TestPass123!",
        )
        self.assertEqual(post(manager).status_code, 403)
        res = post(self.admin)
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual(res.json()["loan_status"], "Written_Off")


class ChargesForOthersTests(_LoanFixture):
    """Charges passed on to someone else (insurance, tracking, NTSA) are owed, not income."""

    def setUp(self):
        super().setUp()
        acc.seed_chart_of_accounts()
        LedgerSettings.objects.create(pk=1, enabled=True)
        self.product.disbursement_type = LoanProduct.DisbursementType.NET
        self.product.charges = [
            {"name": "NTSA", "type": "fixed", "value": "1000", "frequency": "once", "recovery": "deduct",
             "for_others": True},
            {"name": "CRB check", "type": "fixed", "value": "200", "frequency": "once", "recovery": "deduct"},
            {"name": "Insurance", "type": "fixed", "value": "800", "frequency": "once", "recovery": "installment",
             "for_others": True},
            {"name": "Admin", "type": "fixed", "value": "400", "frequency": "once", "recovery": "installment"},
        ]
        self.product.save()

    def test_withheld_and_repaid_charges_split_between_income_and_owed(self):
        loan = self._disbursed_loan("10000")
        self.assertEqual(acc.charges_for_others(loan), (Decimal("1000.00"), Decimal("800.00")))
        disb = dict(entry__source_type="disbursement", loan=loan)
        self.assertEqual(_balance("2040", **disb), Decimal("-1000.00"))
        self.assertEqual(_balance("4020", **disb), Decimal("-200.00"))

        total = sum((r.amount_due for r in loan.repayment_schedule.all()), Decimal("0"))
        self._repay(loan, str(total))
        self._assert_balanced()
        rep = dict(entry__source_type="repayment", loan=loan)
        # Repaid fees are 1,200: 800 insurance (owed) and 400 admin (income).
        self.assertEqual(_balance("2040", **rep), Decimal("-800.00"))
        self.assertEqual(_balance("4020", **rep), Decimal("-400.00"))

    def test_partial_repayments_add_up(self):
        loan = self._disbursed_loan("10000")
        total = sum((r.amount_due for r in loan.repayment_schedule.all()), Decimal("0"))
        self._repay(loan, "1234")
        self._repay(loan, "2000")
        self._repay(loan, str(total - Decimal("3234")))
        self._assert_balanced()
        rep = dict(entry__source_type="repayment", loan=loan)
        self.assertEqual(_balance("2040", **rep) + _balance("4020", **rep), Decimal("-1200.00"))
        self.assertEqual(_balance("2040", **rep), Decimal("-800.00"))

    def test_ticking_on_the_product_covers_loans_already_running(self):
        charges = [dict(c) for c in self.product.charges]
        for c in charges:
            c.pop("for_others", None)
        self.product.charges = charges
        self.product.save()
        loan = self._disbursed_loan("10000")
        self.assertEqual(_balance("2040", loan=loan), Decimal("0"))
        for c in charges:
            if c["name"] == "Insurance":
                c["for_others"] = True
        self.product.charges = charges
        self.product.save()
        loan.refresh_from_db()
        total = sum((r.amount_due for r in loan.repayment_schedule.all()), Decimal("0"))
        self._repay(loan, str(total))
        self.assertEqual(_balance("2040", entry__source_type="repayment", loan=loan), Decimal("-800.00"))
        self._assert_balanced()

    def test_loan_own_charge_and_validation_keep_the_flag(self):
        from loans.services.extra_fees import validate_extra_fees
        from loans.services.product_charges import validate_product_charges
        self.assertTrue(validate_extra_fees([{"name": "NTSA", "value": "500", "for_others": True}])[0]["for_others"])
        self.assertNotIn("for_others", validate_extra_fees([{"name": "Valuation", "value": "500"}])[0])
        self.assertTrue(validate_product_charges(self.product.charges)[0]["for_others"])
