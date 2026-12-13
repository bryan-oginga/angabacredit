"""
Payroll: the statutory maths (worked examples checked by hand), then a month
end to end — employees, allowances, deductions, a staff loan deducted from
salary, approve, pay — with the books balancing and the loan repaid.
"""
from datetime import date
from decimal import Decimal
from unittest import mock

from django.db.models import Sum
from django.test import SimpleTestCase
from rest_framework.test import APIRequestFactory, force_authenticate

from payroll.services import statutory as st

D = Decimal
FEB_2026 = st.rates_for(date(2026, 3, 1))
JAN_2026 = st.rates_for(date(2026, 1, 1))


def run(basic, earnings=(), deductions=(), rates=FEB_2026, **flags):
    return st.compute(D(basic), list(earnings), list(deductions), st.Flags(**flags), rates)


class StatutoryMathTests(SimpleTestCase):

    def test_rate_table_by_month(self):
        self.assertEqual(JAN_2026.nssf_upper_limit, D("72000"))
        self.assertEqual(FEB_2026.nssf_upper_limit, D("108000"))
        self.assertEqual(st.rates_for(date(2024, 6, 1)).effective, date(2025, 2, 1))  # oldest row

    def test_50k_salary(self):
        r = run("50000")
        self.assertEqual(r.nssf_employee, D("3000.00"))     # 540 + 41,000 × 6%
        self.assertEqual(r.shif, D("1375.00"))
        self.assertEqual(r.housing_levy, D("750.00"))
        self.assertEqual(r.taxable_pay, D("44875.00"))
        self.assertEqual(r.tax_charged, D("8245.85"))       # 2,400 + 2,083.25 + 12,542 × 30%
        self.assertEqual(r.paye, D("5845.85"))
        self.assertEqual(r.net_pay, D("39029.15"))
        self.assertEqual(r.employer_cost, D("53750.00"))

    def test_low_salary_relief_never_makes_paye_negative(self):
        r = run("20000")
        self.assertEqual(r.nssf_employee, D("1200.00"))
        self.assertEqual(r.tax_charged, D("1795.00"))
        self.assertEqual((r.personal_relief, r.paye), (D("1795.00"), D("0.00")))
        self.assertEqual(r.net_pay, D("17950.00"))

    def test_shif_minimum_and_nssf_caps(self):
        self.assertEqual(run("8000").shif, D("300"))
        self.assertEqual(run("200000").nssf_employee, D("6480.00"))
        self.assertEqual(run("100000", rates=JAN_2026).nssf_employee, D("4320.00"))
        self.assertEqual(run("100000").nssf_employee, D("6000.00"))

    def test_allowances_and_reimbursements(self):
        r = run("40000", [st.Earning("House allowance", D("10000")), st.Earning("Mileage", D("3000"), taxable=False)])
        self.assertEqual(r.gross_taxable, D("50000.00"))
        self.assertEqual(r.gross_pay, D("53000.00"))
        self.assertEqual(r.paye, run("50000").paye)               # mileage isn't taxed …
        self.assertEqual(r.net_pay, run("50000").net_pay + 3000)  # … but is paid

    def test_pension_is_deductible_up_to_cap(self):
        r = run("300000", deductions=[st.Deduction("Pension", D("30000"), "pension")])
        self.assertEqual(r.pension_relief, D("30000"))
        r2 = run("300000", deductions=[st.Deduction("SACCO", D("30000"), "sacco")])
        self.assertEqual(r2.pension_relief, D("6480.00"))
        self.assertLess(r.paye, r2.paye)
        self.assertEqual(r.other_deductions, r2.other_deductions)

    def test_consultant_withholding_only(self):
        r = run("100000", paye=False, nssf=False, shif=False, housing_levy=False, withholding=True)
        self.assertEqual((r.paye, r.nssf_employee, r.shif, r.housing_levy), (0, 0, 0, 0))
        self.assertEqual(r.withholding_tax, D("5000.00"))
        self.assertEqual(r.net_pay, D("95000.00"))

    def test_secondary_employment_top_rate_no_relief(self):
        r = run("50000", secondary_employment=True)
        self.assertEqual(r.tax_charged, D("15706.25"))
        self.assertEqual(r.personal_relief, 0)

    def test_disability_exemption(self):
        self.assertEqual(run("160000", disability_exempt=True).paye, 0)  # taxable pay is under 150,000
        r = run("200000", disability_exempt=True)
        self.assertEqual(r.taxable_pay, D("185020.00"))                  # 200,000 − 6,480 − 5,500 − 3,000
        self.assertEqual(r.tax_charged, D("5289.35"))                    # bands on 35,020
        self.assertEqual(r.paye, D("2889.35"))

    def test_switched_off_deduction(self):
        r = run("50000", housing_levy=False)
        self.assertEqual((r.housing_levy, r.housing_levy_employer), (0, 0))


def _rule(id, name, method="percent", **kw):
    kw.setdefault("employee_rate", D("0"))
    kw.setdefault("employer_rate", D("0"))
    for k in ("employee_rate", "employer_rate"):
        kw[k] = D(str(kw[k])) / 100
    if "bands" in kw:
        kw["bands"] = tuple((D(u) if u else None, D(r) / 100) for u, r in kw["bands"])
    return st.Rule(id=id, name=name, method=method, **kw)


UG = [
    _rule(1, "NSSF", employee_rate=5, employer_rate=10),
    _rule(2, "PAYE", "bands", bands=[("235000", "0"), ("335000", "10"), ("410000", "20"),
                                     ("10000000", "30"), (None, "40")]),
]
TZ = [
    _rule(1, "NSSF", employee_rate=10, employer_rate=10, reduces_taxable_pay=True),
    _rule(2, "PAYE", "bands", bands=[("270000", "0"), ("520000", "8"), ("760000", "20"),
                                     ("1000000", "25"), (None, "30")]),
    _rule(3, "SDL", employer_rate=D("3.5")),
]


class CustomStatutoryMathTests(SimpleTestCase):
    """Outside Kenya: the organisation's own deductions (worked by hand)."""

    def test_uganda_one_million(self):
        r = st.compute_custom(D("1000000"), [], [], UG)
        lines = {ln["name"]: ln for ln in r.statutory_lines}
        self.assertEqual(lines["NSSF"]["employee"], "50000.00")
        self.assertEqual(lines["NSSF"]["employer"], "100000.00")
        self.assertEqual(r.taxable_pay, D("1000000.00"))                 # NSSF isn't deductible in Uganda
        self.assertEqual(lines["PAYE"]["employee"], "202000.00")         # 25,000 + 30% × 590,000
        self.assertEqual(r.net_pay, D("748000.00"))
        self.assertEqual(r.custom_statutory_employer, D("100000.00"))
        self.assertEqual(r.employer_cost, D("1100000.00"))
        self.assertEqual((r.paye, r.nssf_employee, r.shif), (0, 0, 0))   # Kenyan fields stay empty

    def test_tanzania_nssf_comes_off_before_tax(self):
        r = st.compute_custom(D("1000000"), [], [], TZ)
        lines = {ln["name"]: ln for ln in r.statutory_lines}
        self.assertEqual(r.taxable_pay, D("900000.00"))
        self.assertEqual(lines["PAYE"]["employee"], "103000.00")         # 68,000 + 25% × 140,000
        self.assertEqual(lines["SDL"]["employee"], "0.00")
        self.assertEqual(lines["SDL"]["employer"], "35000.00")
        self.assertEqual(r.net_pay, D("797000.00"))

    def test_below_the_tax_free_band(self):
        r = st.compute_custom(D("200000"), [], [], UG)
        self.assertEqual([ln["name"] for ln in r.statutory_lines], ["NSSF"])  # zero PAYE line dropped
        self.assertEqual(r.net_pay, D("190000.00"))

    def test_ceiling_minimum_maximum_fixed_and_relief(self):
        capped = _rule(1, "Pension", employee_rate=10, pay_ceiling=D("50000"))
        self.assertEqual(st.compute_custom(D("80000"), [], [], [capped]).custom_statutory, D("5000.00"))
        floor = _rule(1, "Health", employee_rate=1, minimum=D("500"), maximum=D("2000"))
        self.assertEqual(st.compute_custom(D("10000"), [], [], [floor]).custom_statutory, D("500.00"))
        self.assertEqual(st.compute_custom(D("900000"), [], [], [floor]).custom_statutory, D("2000.00"))
        flat = _rule(1, "Levy", "fixed", fixed_employee=D("300"), fixed_employer=D("200"))
        r = st.compute_custom(D("10000"), [], [], [flat])
        self.assertEqual((r.custom_statutory, r.custom_statutory_employer), (D("300.00"), D("200.00")))
        tax = _rule(1, "Tax", "bands", bands=[("1000", "0"), (None, "10")], relief=D("50"))
        self.assertEqual(st.compute_custom(D("2000"), [], [], [tax]).custom_statutory, D("50.00"))  # 100 − 50
        self.assertEqual(st.compute_custom(D("1200"), [], [], [tax]).custom_statutory, 0)          # never below 0

    def test_pension_and_reimbursements(self):
        r = st.compute_custom(D("1000000"), [st.Earning("Mileage", D("50000"), taxable=False)],
                              [st.Deduction("Pension", D("100000"), "pension")], UG)
        self.assertEqual(r.gross_pay, D("1050000.00"))
        self.assertEqual(r.taxable_pay, D("900000.00"))
        self.assertEqual(r.net_pay, r.gross_pay - r.custom_statutory - r.other_deductions)


from loans.tests.test_accounting import _LoanFixture  # noqa: E402  (needs the DB)


class _PayrollFixture(_LoanFixture):

    def setUp(self):
        super().setUp()
        from settings.models.tenant_features import TenantFeatures
        from payroll.models import Employee
        tf = TenantFeatures.for_tenant()
        tf.features = {**tf.features, "payroll": True}
        tf.save()
        self.emp = Employee.objects.create(
            employee_no="EMP-0001", first_name="Pat", last_name="Payee", kra_pin="A001234567Z",
            email="pat@example.com", date_joined=date(2025, 1, 1), basic_salary=D("50000"), member=self.member,
        )
        self.period = date(2026, 3, 1)


class PayrollRunTests(_PayrollFixture):

    def _item(self, **kw):
        from payroll.models import PayItem
        return PayItem.objects.create(employee=self.emp, start_period=self.period, **kw)

    def test_month_end_to_end_with_books_and_loan_checkoff(self):
        from finance.models.accounting import JournalLine, LedgerSettings
        from finance.services import accounting_service as acc
        from payroll.models import PayrollRun
        from payroll.services.payroll_service import PayrollService

        acc.seed_chart_of_accounts()
        LedgerSettings.objects.create(pk=1, enabled=True)
        loan = self._disbursed_loan("10000")
        before = loan.outstanding_balance

        self._item(kind="earning", category="allowance", name="House allowance", amount=D("10000"))
        self._item(kind="deduction", category="sacco", name="SACCO", amount=D("2000"))
        self._item(kind="deduction", category="loan", name="Staff loan", amount=D("3000"), loan=loan)
        self._item(kind="earning", category="bonus", name="Old bonus", amount=D("999"),
                   end_period=date(2026, 2, 1))  # ended last month: left out

        r = PayrollService.create(self.period, self.admin.user)
        slip = r.payslips.get()
        self.assertEqual(slip.gross_pay, D("60000.00"))
        self.assertEqual(slip.other_deductions, D("5000.00"))
        self.assertEqual(slip.loan_deductions, D("3000.00"))
        self.assertEqual(slip.net_pay, slip.gross_pay - slip.total_deductions)

        PayrollService.approve(r, self.admin.user)
        with mock.patch("payroll.services.payroll_service._queue_emails") as q, \
                self.captureOnCommitCallbacks(execute=True):
            r, problems = PayrollService.mark_paid(r, self.admin.user, pay_date=date(2026, 3, 28), paid_from="bank")
        self.assertEqual(problems, [])
        self.assertEqual(r.status, PayrollRun.Status.PAID)
        q.assert_called_once()

        loan.refresh_from_db()
        self.assertEqual(loan.outstanding_balance, before - D("3000"))

        # Every entry balances; clearing nets to zero once the loan repayment posted; bank paid net pay.
        lines = JournalLine.objects.all()
        totals = lines.aggregate(d=Sum("debit"), c=Sum("credit"))
        self.assertEqual(totals["d"], totals["c"])

        def bal(code):
            a = lines.filter(account__code=code).aggregate(d=Sum("debit"), c=Sum("credit"))
            return (a["d"] or 0) - (a["c"] or 0)
        self.assertEqual(bal("2300"), 0)
        self.assertEqual(bal("5050"), D("60000.00"))
        self.assertEqual(bal("2310"), -slip.paye)
        self.assertEqual(bal("2350"), D("-2000.00"))
        self.assertEqual(bal("1030"), -slip.net_pay)

        # Paying twice is refused; P9 picks the month up.
        from payroll.services.payroll_service import PayrollError
        with self.assertRaises(PayrollError):
            PayrollService.mark_paid(r, self.admin.user)
        from payroll.services.documents import p9_rows
        rows, totals = p9_rows(self.emp, 2026)
        self.assertEqual([x["month"] for x in rows], ["March"])
        self.assertEqual(totals["paye"], slip.paye)

    def test_proration_warnings_and_blocking(self):
        from payroll.models import Employee
        from payroll.services.payroll_service import PayrollError, PayrollService
        Employee.objects.create(employee_no="EMP-0002", first_name="New", last_name="Joiner",
                                date_joined=date(2026, 3, 17), basic_salary=D("31000"))
        Employee.objects.create(employee_no="EMP-0003", first_name="Long", last_name="Gone",
                                date_joined=date(2020, 1, 1), date_left=date(2026, 1, 31), basic_salary=D("1"),
                                status="exited")
        self._item(kind="deduction", category="advance", name="Advance", amount=D("60000"))

        r = PayrollService.create(self.period, self.admin.user)
        names = set(r.payslips.values_list("employee_name", flat=True))
        self.assertEqual(names, {"Pat Payee", "New Joiner"})
        joiner = r.payslips.get(employee_no="EMP-0002")
        self.assertEqual((joiner.days_worked, joiner.basic_pay), (15, D("15000.00")))
        self.assertIn("15 of 31 days", joiner.warnings[0])

        with self.assertRaises(PayrollError):  # Pat's net pay is negative
            PayrollService.approve(r, self.admin.user)
        with self.assertRaises(PayrollError):  # one live payroll a month
            PayrollService.create(self.period, self.admin.user)
        PayrollService.cancel(r, self.admin.user)
        PayrollService.create(self.period, self.admin.user)

    def test_exports(self):
        from payroll.services.exports import EXPORTS
        from payroll.services.payroll_service import PayrollService
        self._item(kind="earning", category="allowance", name="House allowance", amount=D("5000"))
        r = PayrollService.create(self.period, self.admin.user)
        for key, fn in EXPORTS.items():
            if key == "statutory":  # outside Kenya only (CustomStatutoryRunTests)
                continue
            filename, header, rows = fn(r)
            self.assertTrue(filename.endswith("2026-03.csv"), key)
            self.assertEqual(len(rows), 1, key)
            self.assertEqual(len(rows[0]), len(header), key)
        _, header, rows = EXPORTS["p10"](r)
        self.assertEqual(rows[0][header.index("Housing allowance")], D("5000"))


class PayrollApiTests(_PayrollFixture):
    factory = APIRequestFactory()

    def _call(self, view, user, method="get", data=None, **kwargs):
        request = getattr(self.factory, method)("/x/", data or {}, format="json")
        force_authenticate(request, user=user)
        return view.as_view()(request, **kwargs)

    def test_feature_gate_and_permissions(self):
        from payroll.api.views import EmployeeListView
        from settings.models.tenant_features import TenantFeatures
        from tenant_accounts.models.tenant_user import TenantUser

        self.assertEqual(self._call(EmployeeListView, self.admin.user).status_code, 200)
        officer = TenantUser.objects.create_loan_officer(
            first_name="Olu", last_name="Officer", phone_number="+254700000097", email="olu@example.com",
            password="TestPass123!")
        self.assertEqual(self._call(EmployeeListView, officer.user).status_code, 403)

        tf = TenantFeatures.for_tenant()
        tf.features = {k: v for k, v in tf.features.items() if k != "payroll"}  # missing = off for payroll
        tf.save()
        self.assertEqual(self._call(EmployeeListView, self.admin.user).status_code, 403)

    def test_switching_off_a_statutory_deduction_needs_a_reason(self):
        from payroll.api.views import EmployeeListView
        base = {"first_name": "Cas", "last_name": "Ual", "date_joined": "2026-03-01", "basic_salary": "15000",
                "employment_type": "casual"}
        res = self._call(EmployeeListView, self.admin.user, "post", {**base, "apply_housing_levy": False})
        self.assertEqual(res.status_code, 400)
        self.assertIn("exemption_note", res.data)
        res = self._call(EmployeeListView, self.admin.user, "post",
                         {**base, "apply_housing_levy": False, "exemption_note": "Casual under 3 days"})
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(res.data["statutory_off"], ["Housing levy"])
        self.assertTrue(res.data["employee_no"].startswith("EMP-"))

        consultant = self._call(EmployeeListView, self.admin.user, "post",
                                {**base, "first_name": "Con", "employment_type": "consultant"})
        self.assertEqual(consultant.status_code, 201, consultant.data)
        self.assertEqual((consultant.data["apply_paye"], consultant.data["apply_withholding"]), (False, True))

    def test_staff_see_only_their_own_paid_payslips(self):
        from payroll.api.views import MyPayslipPdfView, MyPayslipsView
        from payroll.services.payroll_service import PayrollService
        from tenant_accounts.models.tenant_user import TenantUser

        officer = TenantUser.objects.create_loan_officer(
            first_name="Pat", last_name="Payee", phone_number="+254700000098", email="pat2@example.com",
            password="TestPass123!")
        self.emp.staff = officer
        self.emp.save()
        r = PayrollService.create(self.period, self.admin.user)
        self.assertEqual(self._call(MyPayslipsView, officer.user).data["payslips"], [])  # draft: not yet

        PayrollService.approve(r, self.admin.user)
        with mock.patch("payroll.services.payroll_service._queue_emails"):
            PayrollService.mark_paid(r, self.admin.user, pay_date=date(2026, 3, 28))
        mine = self._call(MyPayslipsView, officer.user)
        self.assertEqual(len(mine.data["payslips"]), 1)
        pdf = self._call(MyPayslipPdfView, officer.user, pk=mine.data["payslips"][0]["id"])
        self.assertEqual(pdf.status_code, 200)
        self.assertTrue(pdf.content.startswith(b"%PDF"))
        self.assertFalse(self._call(MyPayslipsView, self.admin.user).data["on_payroll"])

    def test_payslip_email_task(self):
        from payroll.services.payroll_service import PayrollService
        from payroll.tasks import email_payslips
        from django.db import connection
        r = PayrollService.create(self.period, self.admin.user)
        PayrollService.approve(r, self.admin.user)
        with mock.patch("payroll.services.payroll_service._queue_emails"):
            PayrollService.mark_paid(r, self.admin.user, pay_date=date(2026, 3, 28))
        with mock.patch("notifications.services.email_service.EmailService.send_raw") as send, \
                mock.patch("notifications.services.email_service.EmailService.__init__", return_value=None):
            email_payslips(connection.schema_name, r.pk)
            email_payslips(connection.schema_name, r.pk)  # second run sends nothing new
        self.assertEqual(send.call_count, 1)
        _, _, to = send.call_args.args
        self.assertEqual(to, "pat@example.com")
        self.assertTrue(send.call_args.kwargs["attachments"][0][1].startswith(b"%PDF"))


class CustomStatutoryRunTests(_PayrollFixture):
    """An organisation in Uganda: its own deductions, books, exemptions, and no Kenyan documents."""
    factory = APIRequestFactory()

    def setUp(self):
        super().setUp()
        from settings.utils import ensure_localization_settings
        loc = ensure_localization_settings()
        loc.country_code, loc.currency_code = "UG", "UGX"
        loc.save()
        self.emp.basic_salary = D("1000000")
        self.emp.save()

    def _call(self, view, method="get", data=None, **kwargs):
        request = getattr(self.factory, method)("/x/", data or {}, format="json")
        force_authenticate(request, user=self.admin.user)
        return view.as_view()(request, **kwargs)

    def test_month_with_country_defaults_books_and_exemptions(self):
        from finance.models.accounting import Account, JournalLine, LedgerSettings
        from finance.services import accounting_service as acc
        from payroll.api.views import (
            EmployeeP9View, OptionsView, RunExportView, StatutoryDefaultsView, StatutoryListView,
        )
        from payroll.models import Employee, StatutoryDeduction
        from payroll.services.payroll_service import PayrollService

        opts = self._call(OptionsView).data
        self.assertEqual((opts["country"], opts["kenya_rules"], opts["has_defaults"]), ("UG", False, True))
        self.assertIsNone(opts["rates"])

        res = self._call(StatutoryDefaultsView, "post")
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual([r["name"] for r in res.data], ["NSSF", "PAYE"])
        self.assertEqual(self._call(StatutoryDefaultsView, "post").status_code, 400)  # loaded once
        bad = self._call(StatutoryListView, "post", {"name": "Tax", "method": "bands",
                                                     "bands": [{"up_to": None, "rate": "5"}, {"up_to": "9", "rate": "1"}]})
        self.assertEqual(bad.status_code, 400)

        nssf = StatutoryDeduction.objects.get(name="NSSF")
        Employee.objects.create(employee_no="EMP-0002", first_name="Ex", last_name="Empt", date_joined=date(2025, 1, 1),
                                basic_salary=D("1000000"), statutory_exempt=[nssf.pk], exemption_note="Over 55")
        Employee.objects.create(employee_no="EMP-0003", first_name="Con", last_name="Sultant", date_joined=date(2025, 1, 1),
                                basic_salary=D("500000"), employment_type="consultant")

        acc.seed_chart_of_accounts()
        LedgerSettings.objects.create(pk=1, enabled=True)
        r = PayrollService.create(self.period, self.admin.user)
        pat, ex, con = (r.payslips.get(employee_no=n) for n in ("EMP-0001", "EMP-0002", "EMP-0003"))
        self.assertEqual(pat.custom_statutory, D("252000.00"))       # NSSF 50,000 + PAYE 202,000
        self.assertEqual(pat.net_pay, D("748000.00"))
        self.assertNotIn("No KRA PIN", " ".join(pat.warnings))
        self.assertEqual([ln["name"] for ln in ex.statutory_lines], ["PAYE"])
        self.assertEqual(con.statutory_lines, [])
        self.assertEqual(r.total_custom_employer, D("100000.00"))
        self.assertEqual(r.total_employer_cost, r.total_gross + D("100000.00"))

        PayrollService.approve(r, self.admin.user)
        with mock.patch("payroll.services.payroll_service._queue_emails"):
            PayrollService.mark_paid(r, self.admin.user, pay_date=date(2026, 3, 28), paid_from="bank")

        lines = JournalLine.objects.all()
        totals = lines.aggregate(d=Sum("debit"), c=Sum("credit"))
        self.assertEqual(totals["d"], totals["c"])

        def bal(code):
            a = lines.filter(account__code=code).aggregate(d=Sum("debit"), c=Sum("credit"))
            return (a["d"] or 0) - (a["c"] or 0)
        self.assertEqual(bal("2360"), -(r.total_custom_statutory + r.total_custom_employer))
        self.assertEqual(bal("5060"), D("100000.00"))
        self.assertEqual(bal("1030"), -r.total_net)
        self.assertFalse(Account.objects.filter(code__in=["2310", "2320", "2330", "2340"]).exists())

        self.assertEqual(self._call(EmployeeP9View, pk=self.emp.pk).status_code, 404)
        self.assertEqual(self._call(RunExportView, pk=r.pk, key="p10").status_code, 404)
        csv = self._call(RunExportView, pk=r.pk, key="statutory")
        self.assertEqual(csv.status_code, 200)
        self.assertEqual(csv.content.decode().count("\n"), 4)        # header + Pat NSSF, Pat PAYE, Ex PAYE
        summary = self._call(RunExportView, pk=r.pk, key="summary").content.decode().splitlines()[0]
        self.assertIn("PAYE", summary)
        self.assertNotIn("SHIF", summary)

        from payroll.services.documents import payslip_pdf
        self.assertTrue(payslip_pdf(pat).startswith(b"%PDF"))

    def test_exemption_needs_a_reason(self):
        from payroll.api.views import EmployeeListView, StatutoryDefaultsView
        rows = self._call(StatutoryDefaultsView, "post").data
        base = {"first_name": "Ann", "last_name": "Other", "date_joined": "2026-03-01", "basic_salary": "500000",
                "statutory_exempt": [rows[0]["id"]]}
        self.assertIn("exemption_note", self._call(EmployeeListView, "post", base).data)
        res = self._call(EmployeeListView, "post", {**base, "exemption_note": "Pensioner"})
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(res.data["statutory_off"], ["NSSF"])
