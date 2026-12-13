# loans/tests/test_operations_reports.py
"""
Report pack: Loan Arrears (instalment-based), Collection Rate, M-Pesa
Repayments and Inactive Customers — asked for by a weekly-instalment lender —
plus the letterhead and single TOTAL row on Excel exports.
"""
import io
from datetime import timedelta
from decimal import Decimal

import openpyxl
from django.utils import timezone

from finance.models.general_ledger import GeneralLedger
from finance.services import reconciliation_service as recon
from loans.models.loan_application import LoanApplication
from loans.tests.test_lender_requests import _ApiMixin
from loans.tests.test_reconciliation import _ReconFixture
from settings.utils import tenant_localdate

D = Decimal


class OperationsReportTests(_ApiMixin, _ReconFixture):

    def _report(self, key, **params):
        from loans.api.views.portfolio_reports import PortfolioReportView
        return self._call(PortfolioReportView, "get", "/x/", params, report=key)

    def _first_row(self, loan):
        return loan.repayment_schedule.order_by("due_date").first()

    def _set_due(self, row, days_from_today):
        type(row).objects.filter(pk=row.pk).update(due_date=tenant_localdate() + timedelta(days=days_from_today))

    # ── Loan Arrears ────────────────────────────────────────────────────────

    def test_arrears_counts_from_the_missed_instalment(self):
        current = self._disbursed_loan("10000")
        late = self._other_loan("20000")
        first = self._first_row(late)
        self._set_due(first, -10)          # a missed week; the loan itself runs for weeks more

        res = self._report("arrears")
        self.assertEqual(res.status_code, 200, getattr(res, "data", None))
        refs = [r["application_ref"] for r in res.data["rows"]]
        self.assertEqual(refs, [late.application_ref])
        self.assertNotIn(current.application_ref, refs)

        row = res.data["rows"][0]
        self.assertEqual(row["days_overdue"], 10)
        self.assertEqual(row["arrears"], first.balance_remaining)
        self.assertEqual(row["installments"], 4)
        self.assertEqual(row["elapsed"], 1)
        self.assertEqual(row["id_number"], "12345678")
        self.assertIsNotNone(row["next_due"])
        self.assertEqual(row["par_bucket"], "1-30")
        self.assertEqual(res.data["summary"]["cards"][0]["value"], 1)

        # A part payment cuts the arrears, it doesn't clear the loan from the list.
        self._repay(late, "1000")
        row = self._report("arrears").data["rows"][0]
        self.assertEqual(row["arrears"], first.balance_remaining - D("1000"))
        self.assertEqual(row["total_paid"], D("1000.00"))

    # ── Collection Rate ─────────────────────────────────────────────────────

    def test_collection_rate_is_paid_over_due(self):
        a = self._disbursed_loan("10000")
        b = self._other_loan("10000")
        self._set_due(self._first_row(a), 0)
        self._set_due(self._first_row(b), 0)
        self._repay(a, str(self._first_row(a).amount_due))

        today = tenant_localdate().isoformat()
        res = self._report("collection-rate", start_date=today, end_date=today)
        self.assertEqual(res.status_code, 200, getattr(res, "data", None))
        t = res.data["totals"]
        self.assertEqual(t["loans"], 2)
        self.assertEqual(t["due"], self._first_row(a).total_due + self._first_row(b).total_due)
        self.assertEqual(t["paid"], self._first_row(a).amount_paid)
        self.assertEqual(t["rate"], D("50.00"))

    # ── M-Pesa Repayments ───────────────────────────────────────────────────

    def test_mpesa_repayments_show_where_each_payment_went(self):
        loan = self._disbursed_loan("10000")
        posted = self._c2b("900", bill_ref="ACC")
        GeneralLedger.objects.create(
            member=self.member, entry_type="CREDIT", transaction_type="REPAYMENT", amount=D("900"),
            balance_before=0, balance_after=900, loan_application=loan, c2b_transaction=posted, description="paid",
        )
        recon.record_unmatched_c2b(self._c2b("300", bill_ref="NOBODY"))
        self._c2b("200", bill_ref="LATER")

        res = self._report("mpesa-repayments")
        self.assertEqual(res.status_code, 200, getattr(res, "data", None))
        by_ref = {r["account"]: r for r in res.data["rows"]}
        self.assertEqual(by_ref["ACC"]["posted_to"], loan.application_ref)
        self.assertEqual(by_ref["ACC"]["applied"], D("900.00"))
        self.assertEqual(by_ref["NOBODY"]["posted_to"], "In suspense")
        self.assertEqual(by_ref["LATER"]["posted_to"], "Not posted")
        self.assertEqual(res.data["totals"]["amount"], D("1400.00"))
        self.assertEqual(res.data["summary"]["cards"][3]["value"], D("500.00"))

    # ── Inactive Customers ──────────────────────────────────────────────────

    def test_inactive_customers_are_idle_borrowers_with_no_open_loan(self):
        old = self._disbursed_loan("10000")
        LoanApplication.objects.filter(pk=old.pk).update(
            loan_status=LoanApplication.LoanStatus.CLOSED, disbursement_date=timezone.now() - timedelta(days=60),
        )
        self._other_loan("5000")           # still borrowing — not inactive

        res = self._report("inactive-customers")
        self.assertEqual(res.status_code, 200, getattr(res, "data", None))
        self.assertEqual([r["member_name"] for r in res.data["rows"]], [self.member.full_name])
        self.assertEqual(res.data["rows"][0]["inactive_days"], 60)
        self.assertEqual(res.data["filters"][0]["value"], 30)

        self.assertEqual(self._report("inactive-customers", min_days="90").data["rows"], [])

    # ── Exports ─────────────────────────────────────────────────────────────

    def test_excel_has_letterhead_and_one_total_row(self):
        late = self._disbursed_loan("10000")
        self._set_due(self._first_row(late), -3)
        for key in ("arrears", "collection-rate", "mpesa-repayments", "inactive-customers"):
            self.assertEqual(self._report(key, format="pdf").status_code, 200, key)

        res = self._report("arrears", format="excel")
        self.assertEqual(res.status_code, 200)
        ws = openpyxl.load_workbook(io.BytesIO(b"".join(res.streaming_content))).active
        cells = [row[0] for row in ws.iter_rows(values_only=True)]
        # Organisation name centred on top, contacts centred under it, a spacer,
        # then the report name and its period left-aligned, then the table.
        self.assertTrue(cells[0])
        self.assertEqual(ws["A1"].alignment.horizontal, "center")
        self.assertEqual(ws["A2"].alignment.horizontal, "center")
        self.assertIsNone(cells[2])
        self.assertEqual(cells[3], "LOAN ARREARS")
        self.assertEqual(ws["A4"].alignment.horizontal, "left")
        self.assertTrue(cells[4].startswith("As at"))
        self.assertEqual(cells[6], "Customer Name")
        header = cells.index("Customer Name")
        self.assertEqual(cells[header + 1:].count("TOTAL"), 1)  # not a second summed total


# ── Batch 2: grouped reports ──────────────────────────────────────────────────

class GroupedRowsTests(_ApiMixin, _ReconFixture):

    def test_bands_subtotals_and_ratio_columns(self):
        from loans.api.views.portfolio_reports import C, _grouped
        cols = [C("branch", "Branch"), C("officer", "Officer"), C("n", "Loans", "int"),
                C("arrears", "Arrears", "money"), C("outstanding", "Outstanding", "money"),
                C("par", "PAR", "pct", ("arrears", "outstanding"))]
        rows = [
            {"branch": "LIKONI", "officer": "Ann", "n": 1, "arrears": D("10"), "outstanding": D("100"), "par": D("10")},
            {"branch": "LIKONI", "officer": "Ann", "n": 2, "arrears": D("30"), "outstanding": D("100"), "par": D("30")},
            {"branch": "LIKONI", "officer": "Ben", "n": 1, "arrears": D("0"), "outstanding": D("50"), "par": D("0")},
            {"branch": "UKUNDA", "officer": "Cy", "n": 4, "arrears": D("5"), "outstanding": D("50"), "par": D("10")},
        ]
        items = _grouped(rows, cols, ["branch", "officer"])
        flat = [(k, r.get("branch"), r.get("officer"), r.get("n")) for k, r in items]
        self.assertEqual(flat, [
            ("row", "LIKONI", "Ann", 1), ("row", "", "", 2), ("sub", None, "Total Ann", 3),
            ("row", "", "Ben", 1), ("sub", None, "Total Ben", 1),
            ("sub", "Total LIKONI", None, 4),
            ("row", "UKUNDA", "Cy", 4), ("sub", None, "Total Cy", 4), ("sub", "Total UKUNDA", None, 4),
        ])
        likoni = items[5][1]
        self.assertEqual(likoni["arrears"], D("40"))
        self.assertEqual(likoni["par"], D("16.00"))          # 40 / 250, not the sum of the PARs
        self.assertEqual(rows[1]["officer"], "Ann")           # caller's rows untouched


class BatchTwoReportTests(_ApiMixin, _ReconFixture):

    def _report(self, key, **params):
        from loans.api.views.portfolio_reports import PortfolioReportView
        return self._call(PortfolioReportView, "get", "/x/", params, report=key)

    def _xlsx_first_col(self, res):
        ws = openpyxl.load_workbook(io.BytesIO(b"".join(res.streaming_content))).active
        return [row[0] for row in ws.iter_rows(values_only=True)], ws

    def test_officer_performance(self):
        a = self._disbursed_loan("10000")
        b = self._other_loan("20000")
        LoanApplication.objects.filter(pk__in=[a.pk, b.pk]).update(assigned_officer=self.admin)
        a_first = a.repayment_schedule.order_by("due_date").first()
        b_first = b.repayment_schedule.order_by("due_date").first()
        type(a_first).objects.filter(pk=a_first.pk).update(due_date=tenant_localdate())
        type(b_first).objects.filter(pk=b_first.pk).update(due_date=tenant_localdate() - timedelta(days=5))

        res = self._report("loan-officers")
        self.assertEqual(res.status_code, 200, getattr(res, "data", None))
        self.assertEqual(res.data["group_by"], ["branch"])
        row = next(r for r in res.data["rows"] if r["id"] == self.admin.id)
        self.assertEqual(row["due_today_n"], 1)
        self.assertEqual(row["due_today"], a_first.balance_remaining)
        self.assertEqual(row["arrears_n"], 1)
        self.assertEqual(row["arrears"], b_first.balance_remaining)
        self.assertEqual(row["active"], 2)
        self.assertEqual(row["new_loans"], 2)                 # both borrowers' first loans
        self.assertEqual(row["disbursed_count"], 2)
        self.assertEqual(row["par_pct"], (b_first.balance_remaining / row["outstanding"] * 100).quantize(D("0.01")))
        for fmt in ("excel", "pdf"):
            self.assertEqual(self._report("loan-officers", format=fmt).status_code, 200, fmt)

    def test_disbursed_summary_per_month(self):
        self._disbursed_loan("10000")
        self._other_loan("20000")
        res = self._report("disbursed-summary")
        self.assertEqual(res.status_code, 200, getattr(res, "data", None))
        self.assertEqual(res.data["totals"]["loans"], 2)
        self.assertEqual(res.data["totals"]["principal"], D("30000.00"))
        self.assertEqual({r["month"] for r in res.data["rows"]}, {tenant_localdate().strftime("%B %Y")})

    def test_outstanding_balance_split_and_grouped_export(self):
        loan = self._disbursed_loan("10000")
        self._other_loan("20000")
        first = loan.repayment_schedule.order_by("due_date").first()
        # Books off: no split stored, so the instalment divides in the loan's own mix.
        self.assertIsNone(first.interest_due)
        interest = (first.amount_due * loan.loan_yield / loan.total_repayment).quantize(D("0.01"))
        self._repay(loan, str(interest + D("100")))              # interest first, then 100 of principal

        res = self._report("outstanding-balance")
        self.assertEqual(res.status_code, 200, getattr(res, "data", None))
        row = next(r for r in res.data["rows"] if r["application_ref"] == loan.application_ref)
        self.assertEqual(row["interest_paid"], interest)
        self.assertEqual(row["principal_paid"], D("100.00"))
        self.assertEqual(row["installments"], 4)
        self.assertEqual(row["inst_amount"], first.amount_due)
        self.assertEqual(row["inst_interest"], interest)
        self.assertEqual(row["inst_principal"] + row["inst_interest"], first.amount_due)
        self.assertEqual(res.data["group_by"], ["branch", "officer"])

        cells, _ = self._xlsx_first_col(self._report("outstanding-balance", format="excel"))
        subtotals = [c for c in cells if isinstance(c, str) and c.startswith("Total ")]
        self.assertEqual(len(subtotals), 1)                   # one branch band ("Total No branch"/Main)
        self.assertEqual(cells.count("TOTAL"), 1)
        flat, _ = self._xlsx_first_col(self._report("outstanding-balance", format="excel", grouped="0"))
        self.assertFalse([c for c in flat if isinstance(c, str) and c.startswith("Total ")])
        self.assertEqual(self._report("outstanding-balance", format="pdf").status_code, 200)

    def test_income_reports_need_the_books(self):
        self.assertEqual(self._report("income-statement").status_code, 409)
        self.assertEqual(self._report("income-per-officer").status_code, 409)

    def test_income_reports_from_the_books(self):
        from finance.models.accounting import LedgerSettings
        from finance.services import accounting_service as acc
        acc.seed_chart_of_accounts()
        LedgerSettings.objects.create(pk=1, enabled=True)
        loan = self._disbursed_loan("10000")
        LoanApplication.objects.filter(pk=loan.pk).update(assigned_officer=self.admin)
        first = loan.repayment_schedule.order_by("due_date").first()
        self._repay(loan, str(first.amount_due))

        stmt = self._report("income-statement")
        self.assertEqual(stmt.status_code, 200, getattr(stmt, "data", None))
        interest = [r for r in stmt.data["rows"] if r["code"] == "4010"]
        self.assertTrue(interest)
        self.assertIn(loan.loan_product.name, interest[0]["group"])
        revenue = sum((r["period"] for r in stmt.data["rows"] if r["section"] == "Revenue"), D("0"))
        self.assertEqual(stmt.data["totals"]["period"], revenue)
        self.assertEqual(stmt.data["totals"]["ytd"], revenue)
        cells, _ = self._xlsx_first_col(self._report("income-statement", format="excel"))
        self.assertIn("Net Income", cells)
        self.assertIn("Total Revenue", cells)

        per = self._report("income-per-officer")
        self.assertEqual(per.status_code, 200, getattr(per, "data", None))
        mine = next(r for r in per.data["rows"] if r["officer"] == f"{self.admin.first_name} {self.admin.last_name}".strip())
        self.assertEqual(mine["total"], revenue)
        self.assertEqual(self._report("income-per-officer", format="pdf").status_code, 200)


class ExpectedIncomeTests(_ApiMixin, _ReconFixture):

    def test_expected_vs_collected_interest(self):
        from loans.api.views.portfolio_reports import PortfolioReportView
        a = self._disbursed_loan("10000")
        b = self._other_loan("10000")
        firsts = []
        for loan in (a, b):
            row = loan.repayment_schedule.order_by("due_date").first()
            type(row).objects.filter(pk=row.pk).update(due_date=tenant_localdate())
            firsts.append(row)
        # No split stored (books off): each instalment divides in the loan's mix.
        interest = [(r.amount_due * l.loan_yield / l.total_repayment).quantize(D("0.01"))
                    for r, l in zip(firsts, (a, b))]
        self._repay(a, str(interest[0] + D("200")))      # a's interest in full, then 200 principal

        today = tenant_localdate().isoformat()
        res = self._call(PortfolioReportView, "get", "/x/", {"start_date": today, "end_date": today},
                         report="expected-income")
        self.assertEqual(res.status_code, 200, getattr(res, "data", None))
        t = res.data["totals"]
        self.assertEqual(t["instalments"], 2)
        self.assertEqual(t["interest_expected"], sum(interest))
        self.assertEqual(t["interest_collected"], interest[0])
        self.assertEqual(t["income_lost"], interest[1])
        self.assertEqual(t["principal_collected"], D("200.00"))
        self.assertEqual(t["income_pct"], (interest[0] / sum(interest) * 100).quantize(D("0.01")))
        for fmt in ("excel", "pdf"):
            self.assertEqual(self._call(PortfolioReportView, "get", "/x/",
                                        {"format": fmt, "start_date": today, "end_date": today},
                                        report="expected-income").status_code, 200)


class NamedChargesTests(_ApiMixin, _ReconFixture):
    """Expected vs Actual Income: each charge and penalty under its own name, not just 'Fees'."""

    def test_fee_names_and_shares(self):
        from loans.api.views.portfolio_reports import _fee_names
        loan = self._disbursed_loan("10000")
        loan.extra_fees = [{"name": "Risk sharing fee", "amount": "900", "deduct": False},
                           {"name": "Insurance", "amount": "300", "deduct": True}]   # off the payout → not in instalments
        loan.processing_fee, loan.legal_fee = D("300"), D("0")
        loan.loan_product.disbursement_type = "full"
        names = dict(_fee_names(loan))
        self.assertEqual(set(names), {"Processing fee", "Risk sharing fee"})
        self.assertEqual(names["Risk sharing fee"], D("0.75"))
        loan.extra_fees, loan.processing_fee, loan.imported_from = [], D("0"), "loanspur"
        self.assertEqual(_fee_names(loan), [("Fees (imported)", D("1"))])

    def test_penalty_by_rule_name(self):
        from loans.api.views.portfolio_reports import PortfolioReportView
        from loans.models import PenaltyRule
        from loans.models.repayment_schedule import LoanRepaymentSchedule
        loan = self._disbursed_loan("10000")
        rule = PenaltyRule.objects.create(product=loan.loan_product, name="Daily 1%", basis="installment_pi",
                                          rate=D("1"), frequency="daily")
        LoanRepaymentSchedule.objects.create(
            loan=loan, installment_number=99, due_date=tenant_localdate(), amount_due=D("0"),
            penalty_amount=D("50"), principal_due=D("0"), interest_due=D("0"), fee_due=D("0"),
            row_type=LoanRepaymentSchedule.RowType.PENALTY, description="Daily 1%: 1% of 5,000.00",
            penalty_rule=rule, penalty_key="t1",
        )
        today = tenant_localdate().isoformat()
        res = self._call(PortfolioReportView, "get", "/x/", {"start_date": today, "end_date": today},
                         report="expected-income")
        self.assertEqual(res.status_code, 200, getattr(res, "data", None))
        self.assertEqual(res.data["totals"]["pen__daily_1_expected"], D("50.00"))
        self.assertIn("Daily 1% Expected", [c["label"] for c in res.data["columns"]])
        self.assertEqual(self._call(PortfolioReportView, "get", "/x/", {"format": "excel", "start_date": today,
                                    "end_date": today}, report="expected-income").status_code, 200)


class ExecutiveAnalyticsTests(_ApiMixin, _ReconFixture):

    def test_snapshot_kpis_par_and_pdf(self):
        from loans.api.views.executive_analytics import ExecutiveAnalyticsView
        current = self._disbursed_loan("10000")
        late = self._other_loan("20000")
        first = late.repayment_schedule.order_by("due_date").first()
        type(first).objects.filter(pk=first.pk).update(due_date=tenant_localdate() - timedelta(days=40))

        res = self._call(ExecutiveAnalyticsView, "get", "/x/")
        self.assertEqual(res.status_code, 200, getattr(res, "data", None))
        k, t = res.data["kpis"], res.data["total"]
        self.assertEqual(k["loans"], 2)
        self.assertEqual(k["recorded"], D("30000.00"))
        self.assertEqual(k["overdue_loans"], 1)
        self.assertEqual(k["overdue"], first.balance_remaining)
        # The late loan is 40 days overdue: in PAR 1 and PAR 30, not PAR 60.
        self.assertEqual((t["par1_loans"], t["par30_loans"], t["par60_loans"]), (1, 1, 0))
        late_out = next(r for r in res.data["records"] if r["application_ref"] == late.application_ref)
        self.assertEqual(t["par30_principal"], late_out["out_principal"])
        self.assertEqual({s["name"]: s["loans"] for s in res.data["status"]}, {"Current": 1, "Overdue": 1})
        self.assertEqual((t["due_instalments"], t["completed"]), (1, 0))
        # Outstanding components add up to the outstanding total.
        self.assertEqual(sum((t[f"out_{p}"] for p in ("principal", "interest", "fees", "penalties")), D("0")),
                         t["outstanding"])
        self.assertEqual([c["name"] for c in res.data["cycles"]], ["Cycle 1"])
        self.assertTrue(res.data["officers"] and res.data["products"] and res.data["branches"])

        # Paid + outstanding = scheduled, component by component.
        comp = {c["basis"]: c for c in res.data["composition"]}
        for p in ("principal", "interest", "fees", "penalties"):
            self.assertEqual(comp["Paid"][p] + comp["Outstanding"][p], comp["Scheduled"][p], p)
            self.assertEqual(t[f"par1_{p}"], late_out[f"out_{p}"], p)
        self.assertEqual(t["covered"], 2)
        self.assertIn("All officers", res.data["filters"]["officer"])
        self.assertIsNone(res.data["reconciliation"])

        pdf = self._call(ExecutiveAnalyticsView, "get", "/x/", {"format": "pdf"})
        self.assertEqual(pdf.status_code, 200)
        self.assertTrue(b"".join(pdf.streaming_content).startswith(b"%PDF"))

        # A loan whose own balance has gone below zero shows as Overpaid, and the
        # gap between its balance and the schedule is called out.
        LoanApplication.objects.filter(pk=current.pk).update(outstanding_balance=D("-50.00"))
        res = self._call(ExecutiveAnalyticsView, "get", "/x/")
        self.assertIn("Overpaid", {s["name"] for s in res.data["status"]})
        self.assertIsNotNone(res.data["reconciliation"])


class ReportPlanTests(_ApiMixin, _ReconFixture):

    def test_new_reports_are_professional_arrears_stays_on_every_plan(self):
        from loans.api.views.executive_analytics import ExecutiveAnalyticsView
        from loans.api.views.portfolio_reports import PortfolioReportView
        from settings.models.tenant_features import TenantFeatures
        tf = TenantFeatures.for_tenant()
        tf.features = {**tf.features, "reports_advanced": False}
        tf.save()
        for key in ("mpesa-repayments", "outstanding-balance", "disbursed-summary", "collection-rate",
                    "inactive-customers", "expected-income", "income-statement", "income-per-officer"):
            self.assertEqual(self._call(PortfolioReportView, "get", "/x/", report=key).status_code, 403, key)
        self.assertEqual(self._call(ExecutiveAnalyticsView, "get", "/x/").status_code, 403)
        self.assertEqual(self._call(PortfolioReportView, "get", "/x/", report="arrears").status_code, 200)


class ExecutiveAnalyticsEmptyTests(_ApiMixin, _ReconFixture):

    def test_pdf_with_no_open_loans(self):
        from loans.api.views.executive_analytics import ExecutiveAnalyticsView
        res = self._call(ExecutiveAnalyticsView, "get", "/x/")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["kpis"]["loans"], 0)
        pdf = self._call(ExecutiveAnalyticsView, "get", "/x/", {"format": "pdf"})
        self.assertEqual(pdf.status_code, 200)
        self.assertTrue(b"".join(pdf.streaming_content).startswith(b"%PDF"))
