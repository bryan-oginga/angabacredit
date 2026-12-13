# loans/tests/test_expected_collections.py
"""
Expected vs actual collections (asked for by a lender): the Collections report
lists what fell due in the period even on a day with no payments, and the
Portfolio Overview measures its collection rate against what was due.
"""
from decimal import Decimal

from loans.tests.test_lender_requests import _ApiMixin
from loans.tests.test_reconciliation import _ReconFixture
from settings.utils import tenant_localdate

D = Decimal


class ExpectedCollectionsTests(_ApiMixin, _ReconFixture):

    def _first_row(self, loan):
        return loan.repayment_schedule.order_by("due_date").first()

    def _due_today(self, loan):
        row = self._first_row(loan)
        type(row).objects.filter(pk=row.pk).update(due_date=tenant_localdate())
        return self._first_row(loan)

    def _get(self, view_cls, **params):
        return self._call(view_cls, "get", "/x/", params)

    def test_expected_lists_what_falls_due_with_no_payments(self):
        from loans.api.views.loan_reports import CollectionsReportView
        loan = self._disbursed_loan("10000")
        row = self._due_today(loan)
        today = tenant_localdate().isoformat()

        received = self._get(CollectionsReportView, start_date=today, end_date=today)
        self.assertEqual([r for r in received.data if not r.get("is_totals_row")], [])

        res = self._get(CollectionsReportView, start_date=today, end_date=today, view="expected")
        self.assertEqual(res.status_code, 200, getattr(res, "data", None))
        self.assertEqual(len(res.data), 1)
        self.assertEqual(res.data[0]["application_ref"], loan.application_ref)
        self.assertEqual(res.data[0]["amount_due"], row.amount_due + row.penalty_amount)
        self.assertEqual(res.data[0]["status"], "Due")

        for fmt in ("excel", "pdf"):
            with self.subTest(fmt=fmt):
                out = self._get(CollectionsReportView, start_date=today, end_date=today, view="expected", format=fmt)
                self.assertEqual(out.status_code, 200)

    def test_summary_rate_is_collected_over_expected(self):
        from loans.api.views.loan_reports import LoanSummaryReportView
        a = self._disbursed_loan("10000")
        b = self._other_loan("10000")
        ra, rb = self._due_today(a), self._due_today(b)
        self._repay(a, str(ra.amount_due))
        today = tenant_localdate().isoformat()

        res = self._get(LoanSummaryReportView, start_date=today, end_date=today)
        self.assertEqual(res.status_code, 200, getattr(res, "data", None))
        self.assertEqual(res.data["expected"], ra.total_due + rb.total_due)
        self.assertEqual(res.data["expected_paid"], self._first_row(a).amount_paid)
        self.assertEqual(res.data["expected_loans"], 2)
        self.assertEqual(res.data["collection_rate"], D("50.00"))

        for fmt in ("excel", "pdf"):
            with self.subTest(fmt=fmt):
                out = self._get(LoanSummaryReportView, start_date=today, end_date=today, format=fmt)
                self.assertEqual(out.status_code, 200)

    def test_officer_filter_narrows_expected(self):
        from loans.api.views.loan_reports import CollectionsReportView
        loan = self._disbursed_loan("10000")
        self._due_today(loan)
        today = tenant_localdate().isoformat()
        res = self._get(CollectionsReportView, start_date=today, end_date=today, view="expected",
                        officer_id="999999")
        self.assertEqual(res.data, [])

    def test_branch_performance_shows_expected_and_new_loans(self):
        from loans.api.views.portfolio_reports import PortfolioReportView
        from settings.models.tenant_features import TenantFeatures
        tf = TenantFeatures.for_tenant()
        tf.features = {**tf.features, "multi_branch": True}
        tf.save()
        a = self._disbursed_loan("10000")
        b = self._other_loan("10000")
        ra, rb = self._due_today(a), self._due_today(b)
        self._repay(a, str(ra.amount_due))
        today = tenant_localdate().isoformat()

        res = self._call(PortfolioReportView, "get", "/x/", {"start_date": today, "end_date": today},
                         report="branches")
        self.assertEqual(res.status_code, 200, getattr(res, "data", None))
        t = res.data["totals"]
        self.assertEqual(t["expected"], ra.total_due + rb.total_due)
        self.assertEqual(t["collection_rate"], D("50.00"))
        self.assertEqual(t["loans_released"], 2)
        self.assertEqual(t["new_loans"], 2)
        self.assertEqual(t["topups"], 0)
        self.assertEqual(len(res.data["summary"]["cards"]), 6)

    def test_topups_report_lists_topups_only(self):
        from loans.api.views.portfolio_reports import PortfolioReportView
        from loans.models.loan_application import LoanApplication
        first = self._disbursed_loan("10000")
        second = self._other_loan("5000")
        LoanApplication.objects.filter(pk=second.pk).update(topup_of=first, topup_payoff=D("1200"))
        today = tenant_localdate().isoformat()
        res = self._call(PortfolioReportView, "get", "/x/", {"start_date": today, "end_date": today},
                         report="topups")
        self.assertEqual(res.status_code, 200, getattr(res, "data", None))
        rows = res.data["rows"]
        self.assertEqual([r["application_ref"] for r in rows], [second.application_ref])
        self.assertEqual(rows[0]["old_ref"], first.application_ref)
        self.assertEqual(D(str(rows[0]["cleared"])), D("1200"))

    def test_disbursed_summary_splits_new_topup_and_repeat(self):
        from loans.api.views.portfolio_reports import PortfolioReportView
        from loans.models.loan_application import LoanApplication
        first = self._disbursed_loan("10000")
        second = self._other_loan("5000")
        # The second member had an earlier loan, rolled over into this one: a top-up.
        LoanApplication.objects.filter(pk=second.pk).update(rolled_over_from=first)
        today = tenant_localdate().isoformat()
        res = self._call(PortfolioReportView, "get", "/x/", {"start_date": today, "end_date": today},
                         report="disbursed-summary")
        self.assertEqual(res.status_code, 200, getattr(res, "data", None))
        t = res.data["totals"]
        self.assertEqual(t["loans"], t["new_loans"] + t["topups"] + t["repeat_loans"])
        self.assertEqual(t["principal"], t["new_amount"] + t["topup_amount"] + t["repeat_amount"])
        self.assertEqual(t["topups"], 1)
