"""Several collateral items on one application; principal-only and backdated-grace penalties."""
from datetime import date, timedelta
from decimal import Decimal as D

from django.test import SimpleTestCase

from loans.api.views.loan_applications import _flatten_errors
from loans.models import PenaltyRule
from loans.services.penalty_rules import apply_to_loan

from legacy_import.tests.test_loandisk_migration import _Fixture as _MigratedBook

from .test_product_categories import PHONE, ItemTypeTests as _ItemTypes

TV = {"name": "Hisense 55", "valuation": "40000", "make_model": "Hisense 55", "serial_number": "TV-222",
      "custom_fields": {"tv_screen_size": 55}}


class MultipleCollateralTests(_ItemTypes):

    def _apply(self, items):
        return self.apply(self.members[0], self.electronics, product_category=self.types["Phone"].pk,
                          collateral=items)

    def test_each_item_saved_with_its_own_type(self):
        s, ok = self._apply([PHONE, {**TV, "category": self.types["TV"].pk}])
        self.assertTrue(ok, s.errors)
        items = list(s.save().collateral.order_by("id"))
        self.assertEqual([(c.name, c.category.name) for c in items], [("Samsung A15", "Phone"), ("Hisense 55", "TV")])
        self.assertEqual(items[1].custom_fields, {"tv_screen_size": 55})

    def test_errors_follow_the_items(self):
        s, ok = self._apply([PHONE, {**TV, "category": self.types["TV"].pk, "custom_fields": {}}])
        self.assertFalse(ok)
        self.assertEqual([list(e) for e in s.errors["collateral"]], [[], ["custom_fields.tv_screen_size"]])

    def test_same_serial_twice_refused(self):
        s, ok = self._apply([PHONE, {**PHONE, "name": "Another", "serial_number": "imei-111"}])
        self.assertFalse(ok)
        self.assertIn("already on item 1", str(s.errors["collateral"][1]["serial_number"]))

    def test_bad_shape_refused(self):
        self.assertFalse(self._apply(["phone"])[1])

    def test_api_returns_ids_and_edits_an_item(self):
        import json
        s, ok = self._apply([PHONE, {**TV, "category": self.types["TV"].pk}])
        self.assertTrue(ok, s.errors)
        loan = s.save()
        tv = loan.collateral.get(name="Hisense 55")
        c = self._client()
        r = c.patch(f"/api/v1/loans/loan-applications/{loan.pk}/collateral/{tv.pk}/",
                    json.dumps({"custom_fields": {"tv_screen_size": 50}}), content_type="application/json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual((r.json()["category_name"], r.json()["custom_fields"]), ("TV", {"tv_screen_size": 50}))


class FlattenErrorsTests(SimpleTestCase):

    def test_nested(self):
        self.assertEqual(_flatten_errors({"collateral": [{}, {"name": "Name is required."}]}),
                         "Collateral #2 - Name: Name is required.")


class PenaltyTests(_MigratedBook):
    """Loan 1000007: matures 08/12/2026 with 21,600 of principal + interest unpaid."""

    def setUp(self):
        super().setUp()
        self.migrate()
        from loans.models import LoanApplication
        self.loan = LoanApplication.objects.get(application_ref="1000007")
        self.last = self.loan.repayment_schedule.filter(row_type="installment").order_by("due_date").last()
        self.maturity = self.last.due_date

    def rule(self, **kw):
        return PenaltyRule.objects.create(**{**dict(
            product=self.loan.loan_product, name="P", kind="after_maturity", basis="overdue_pi", rate=D("1"),
            grace_days=7, frequency="daily", backdate_grace=True), **kw})

    def run_on(self, rule, days):
        return apply_to_loan(self.loan, [rule], self.maturity + timedelta(days=days))

    def test_backdates_once_grace_is_missed(self):
        r = self.rule()
        self.assertEqual(self.run_on(r, 7), [])                    # last day of grace
        rows = self.run_on(r, 8)
        self.assertEqual([x.due_date for x in rows], [self.maturity + timedelta(days=n) for n in range(1, 9)])
        self.assertEqual(len(self.run_on(r, 9)), 1)                # then one a day
        self.assertEqual(self.run_on(r, 9), [])

    def test_without_backdating_grace_days_stay_free(self):
        self.assertEqual(len(self.run_on(self.rule(backdate_grace=False), 8)), 1)

    def test_paid_within_grace_is_never_charged(self):
        r = self.rule(kind="late")
        self.loan.repayment_schedule.filter(row_type="installment").update(
            is_paid=True, paid_on=self.maturity + timedelta(days=5))
        self.loan.repayment_schedule.exclude(pk=self.last.pk).filter(row_type="installment").update(
            paid_on=date(2026, 1, 1))
        self.assertEqual(self.run_on(r, 30), [])

    def test_principal_only(self):
        from loans.services.penalty_rules import _unpaid
        principal = sum((_unpaid(x)["principal"] for x in self.loan.repayment_schedule.filter(
            row_type="installment", is_paid=False)), D("0"))
        self.assertTrue(0 < principal < D("21600"))
        row = self.run_on(self.rule(basis="overdue_p", frequency="once"), 8)[0]
        self.assertEqual(row.penalty_amount, (principal / 100).quantize(D("0.01")))

    def test_late_installment_principal_only(self):
        rows = self.run_on(self.rule(kind="late", basis="installment_p", frequency="once"), 8)
        row = next(x for x in rows if f":i{self.last.pk}:" in x.penalty_key)
        self.assertEqual(row.penalty_amount, (self.last.principal_due / 100).quantize(D("0.01")))
