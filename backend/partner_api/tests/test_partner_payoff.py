"""GET /api/v1/partner/loans/{id}/payoff/: what clears a loan on a date (daily-interest salary advances)."""
from datetime import timedelta

from loans.api.serializers.loan_product_serializer import AddLoanProductSerializer
from loans.tests.test_daily_interest import SALARY
from partner_api.tests.test_partner_api import _PartnerFixture


class PartnerPayoffTests(_PartnerFixture):

    def setUp(self):
        super().setUp()
        s = AddLoanProductSerializer(data=SALARY)
        self.assertTrue(s.is_valid(), s.errors)
        self.product = s.save()

    def test_payoff_for_the_days_kept(self):
        loan = self.disbursed_loan()
        from settings.utils import tenant_localdate
        on = tenant_localdate(loan.disbursement_date) + timedelta(days=20)
        r = self.call("get", f"/loans/{loan.pk}/payoff/?date={on.isoformat()}")
        self.assertEqual(r.status_code, 200, r.content)
        body = r.json()
        self.assertEqual((body["total"], body["interest"], body["interest_days"]), ("11133.33", "1133.33", 20))
        self.assertEqual(body["outstanding_on_schedule"], "11700.00")

    def test_products_say_they_charge_by_the_day(self):
        r = self.call("get", "/products/")
        row = next(p for p in r.json()["results"] if p["id"] == self.product.pk) if isinstance(r.json(), dict) \
            else next(p for p in r.json() if p["id"] == self.product.pk)
        self.assertEqual((row["daily_interest"], row["min_interest_days"], row["interest_rate_period"]),
                         (True, 15, "month"))

    def test_bad_date_is_400(self):
        loan = self.disbursed_loan()
        self.assertEqual(self.call("get", f"/loans/{loan.pk}/payoff/?date=20-12-2026").status_code, 400)

    def test_needs_loans_read(self):
        from partner_api.models import ApiKey
        loan = self.disbursed_loan()
        _, raw = ApiKey.generate(name="members only", scopes=["members:read"], created_by=self.admin)
        self.assertEqual(self.call("get", f"/loans/{loan.pk}/payoff/", raw_key=raw).status_code, 403)
