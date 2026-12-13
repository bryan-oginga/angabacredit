"""
Signed-off opening balances (Mint Mine, 23 Nov 2026): Julius and Mary check every running loan's
opening balance; only initialled loans are loaded, at the agreed figure. More than Loandisk = the
difference is penalty (Loandisk never recorded penalty charges); less = it comes off penalty →
fees → interest → principal. A loan Loandisk shows as Fully Paid that is still owed (a restructure
Loandisk never recorded) comes across when added to the sheet with a status and balance.

Fixture loans: 1000001 Current; 1000002, 1000006, 1000007 Missed Repayment; 1000003, 1000005
Fully Paid; 1000004 Write-Off.
"""
import io

from openpyxl import Workbook

from legacy_import.loandisk.loan_plan import read_sign_off
from legacy_import.loandisk.migrate import LoandiskMigration
from legacy_import.tests.test_loandisk_migration import D, EXPORT_DAY, _Fixture
from loans.models import LoanApplication

HEAD = ["Loan #", "Client", "LendPoint status", "Principal owed", "Interest owed", "Fees owed", "Penalty owed",
        "Opening balance (Loandisk schedule)", "AGREED BALANCE (Julius / Mary)", "Signed off by", "Notes"]


def workbook(rows):
    wb = Workbook()
    ws = wb.active
    ws.title = "Opening balances"
    ws.append(HEAD)
    for r in rows:
        ws.append(r)
    ws.append([])
    ws.append(["TOTAL", "3 loans", None, "=SUM(D2:D4)"])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


class SignOffTests(_Fixture):

    def balance(self, number):
        return LoanApplication.objects.get(application_ref=number).outstanding_balance

    def run_with(self, rows):
        return LoandiskMigration(self.export, performed_by="test", dry_run=False, default_product=self.product,
                                 today=EXPORT_DAY, opening_balances=True,
                                 sign_off=read_sign_off(workbook(rows))).run()

    def loandisk_balance(self, number):
        s = self.export.schedules[number]
        due = sum((r.principal + r.interest + r.fees + r.penalty for r in s.rows), D("0"))
        return due - sum((r.amount for r in s.repayments), D("0"))

    def test_reader(self):
        got = read_sign_off(workbook([["1000001", "x", "Active", 1, 2, 3, 4, 10, "260,000.00", "JK", ""],
                                      ["1000002", "y", "", None, None, None, None, 5, None, "", ""]]))
        self.assertEqual(got["1000001"]["agreed"], D("260000.00"))
        self.assertEqual(got["1000001"]["signed_off"], "JK")
        self.assertEqual(got["1000001"]["split"]["fees"], D("3.00"))
        self.assertIsNone(got["1000002"]["agreed"])
        self.assertNotIn("TOTAL", got)

    def test_only_signed_off_loans_come_across(self):
        result = self.run_with([["1000001", "", "", None, None, None, None, None, None, "JK", ""],
                                ["1000002", "", "", None, None, None, None, None, None, "", ""]])
        refs = set(LoanApplication.objects.values_list("application_ref", flat=True))
        self.assertIn("1000001", refs)
        self.assertNotIn("1000002", refs)           # not initialled
        self.assertNotIn("1000006", refs)           # not on the sheet at all
        self.assertEqual(self.balance("1000001"), self.loandisk_balance("1000001"))   # no agreed: Loandisk's
        self.assertEqual(result["summary"]["errors"], 0, result["issues"])

    def test_more_is_penalty_less_comes_off_penalty_first(self):
        more = self.loandisk_balance("1000001") + D("5000")
        less = self.loandisk_balance("1000002") - D("50")
        result = self.run_with([["1000001", "", "", None, None, None, None, None, more, "JK", ""],
                                ["1000002", "", "", None, None, None, None, None, less, "MK", ""]])
        a = LoanApplication.objects.get(application_ref="1000001")
        self.assertEqual(a.outstanding_balance, more)
        self.assertEqual(sum(r.penalty_amount for r in a.repayment_schedule.all()), D("5000.00"))
        self.assertEqual(self.balance("1000002"), less)
        self.assertEqual(a.import_discrepancies["agreed_balance"]["signed_off_by"], "JK")
        self.assertEqual(result["reconciliation"]["mismatches"], [])   # signed-off figure is what's checked

    def test_paid_in_loandisk_but_still_owed_comes_across(self):
        result = self.run_with([["1000003", "", "Defaulted", 400000, 75000, None, None, None, 475000, "JK", ""],
                                ["1000005", "", "Overdue", None, None, None, None, None, 307500, "JK", ""]])
        a = LoanApplication.objects.get(application_ref="1000003")
        self.assertEqual((a.loan_status, a.outstanding_balance), ("Written_Off", D("475000.00")))
        rows = list(a.repayment_schedule.all())
        self.assertEqual((sum(r.principal_due for r in rows), sum(r.interest_due for r in rows)),
                         (D("400000.00"), D("75000.00")))
        b = LoanApplication.objects.get(application_ref="1000005")
        self.assertEqual((b.loan_status, b.outstanding_balance), ("Active", D("307500.00")))
        self.assertEqual(sum(r.principal_due for r in b.repayment_schedule.all()), D("307500.00"))
        self.assertEqual(result["summary"]["errors"], 0, result["issues"])


class MaturityTests(_Fixture):

    def test_corrected_maturity_moves_the_last_instalment(self):
        from datetime import date
        wb = Workbook()
        ws = wb.active
        ws.append(["Loan #", "Maturity", "LendPoint status", "AGREED BALANCE", "Signed off by"])
        ws.append(["1000001", "11/12/2026", "Active", None, "MK"])
        buf = io.BytesIO()
        wb.save(buf)
        sign_off = read_sign_off(buf.getvalue())
        self.assertEqual(sign_off["1000001"]["maturity"], date(2026, 12, 11))
        result = LoandiskMigration(self.export, performed_by="test", dry_run=False, default_product=self.product,
                                   today=EXPORT_DAY, opening_balances=True, sign_off=sign_off).run()
        loan = LoanApplication.objects.get(application_ref="1000001")
        self.assertEqual(loan.due_date, date(2026, 12, 11))
        rows = list(loan.repayment_schedule.order_by("due_date"))
        self.assertEqual(rows[-1].due_date, date(2026, 12, 11))
        self.assertTrue(all(r.due_date <= date(2026, 12, 11) for r in rows))
        self.assertTrue(any("maturity changed" in i["message"] for i in result["issues"]))


class ChangeProductTests(_Fixture):
    """A migrated opening-balance loan can move to another product (a label: no money changes);
    normal loans can't."""

    def setUp(self):
        super().setUp()
        from loans.models import LoanProduct
        LoandiskMigration(self.export, performed_by="test", dry_run=False, default_product=self.product,
                          today=EXPORT_DAY, opening_balances=True).run()
        self.laptop = LoanProduct.objects.create(
            name="Laptop Loan", interest_rate=D("30.00"), loan_duration=30, installment_frequency=30,
            loan_type=LoanProduct.LoanType.INSTALLMENT, max_amount=D("1000000"), min_amount=D("1000"),
            minimum_credit_score=0, legal_fee_rate=D("0.00"), processing_fee=D("0.00"))
        self.loan = LoanApplication.objects.get(application_ref="1000001")

    def test_moves_product_and_keeps_balance(self):
        from loans.services.change_product import change_product
        before = self.loan.outstanding_balance
        rows = list(self.loan.repayment_schedule.values_list("amount_due", "penalty_amount"))
        change_product(self.loan, self.laptop.pk, performed_by="admin", note="Julius: laptop pledged")
        self.loan.refresh_from_db()
        self.assertEqual(self.loan.loan_product, self.laptop)
        self.assertEqual(self.loan.outstanding_balance, before)
        self.assertEqual(list(self.loan.repayment_schedule.values_list("amount_due", "penalty_amount")), rows)
        log = self.loan.audit_logs.filter(metadata__product_changed=True).first()
        self.assertIn("Laptop Loan", log.description)
        self.assertIn("Julius: laptop pledged", log.description)

    def test_refused_on_normal_loans(self):
        from django.core.exceptions import ValidationError
        from loans.services.change_product import change_product
        LoanApplication.objects.filter(pk=self.loan.pk).update(imported_from="")
        self.loan.refresh_from_db()
        with self.assertRaises(ValidationError):
            change_product(self.loan, self.laptop.pk)

    def test_api_admin_only_and_flag(self):
        import json
        from django.db import connection
        from django.test import Client
        from rest_framework_simplejwt.tokens import RefreshToken
        from tenant_accounts.models.tenant_user import TenantUser
        admin = TenantUser.objects.create_business_admin(
            first_name="A", last_name="Dmin", phone_number="+254700000090", email="a@example.com", password="TestPass123!")
        officer = TenantUser.objects.create_loan_officer(
            first_name="L", last_name="O", phone_number="+254700000095", email="o@example.com", password="TestPass123!")

        def call(user, method, path, data=None):
            refresh = RefreshToken.for_user(user.user)
            refresh["schema"] = connection.schema_name
            body = {} if method == "get" else {"data": json.dumps(data or {}), "content_type": "application/json"}
            return getattr(Client(), method)(f"/api/v1/{path}", **body,
                                             HTTP_AUTHORIZATION=f"Bearer {refresh.access_token}",
                                             HTTP_X_TENANT=connection.schema_name, HTTP_HOST="localhost",
                                             HTTP_X_FORWARDED_PROTO="https")
        r = call(admin, "get", f"loans/loan-applications/{self.loan.pk}/")
        self.assertTrue(r.json()["product_changeable"])
        path = f"loans/loan-applications/{self.loan.pk}/product/"
        self.assertEqual(call(officer, "post", path, {"loan_product": self.laptop.pk}).status_code, 403)
        r = call(admin, "post", path, {"loan_product": self.laptop.pk})
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()["loan_product"]["name"], "Laptop Loan")
