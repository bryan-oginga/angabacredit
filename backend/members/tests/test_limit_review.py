"""
Decision rules for the in-system loan-limit review (members/services/
limit_review_service.py). Limits step up after on-time repayment, hold
steady on a mixed record, halve on poor repayment, and freeze on write-offs
or serious arrears.
"""
from django.test import SimpleTestCase

from members.services.limit_review_service import TrackRecord, decide


def _record(**kw):
    base = dict(loans_repaid=2, installments_due=10, installments_on_time=10, largest_repaid=20000)
    base.update(kw)
    return TrackRecord(**base)


class LimitReviewDecisionTests(SimpleTestCase):

    def test_good_record_steps_up_to_1_5x_largest_repaid(self):
        r = decide(_record(), current_limit=20000, product_cap=None)
        self.assertEqual(r["action"], "increase")
        self.assertEqual(r["suggested_limit"], 30000)

    def test_step_up_respects_product_cap(self):
        r = decide(_record(), current_limit=20000, product_cap=25000)
        self.assertEqual(r["suggested_limit"], 25000)

    def test_limit_already_above_target_is_kept(self):
        r = decide(_record(), current_limit=50000, product_cap=None)
        self.assertEqual(r["action"], "keep")
        self.assertEqual(r["suggested_limit"], 50000)

    def test_rolled_over_loans_do_not_earn_an_increase(self):
        r = decide(_record(loans_rolled_over=1), current_limit=20000, product_cap=None)
        self.assertEqual(r["action"], "keep")

    def test_mixed_record_keeps_limit(self):
        r = decide(_record(installments_on_time=8, max_days_late=12), current_limit=20000, product_cap=None)
        self.assertEqual(r["action"], "keep")
        self.assertEqual(r["suggested_limit"], 20000)

    def test_poor_record_halves_limit(self):
        r = decide(_record(installments_on_time=5, max_days_late=45), current_limit=20000, product_cap=None)
        self.assertEqual(r["action"], "reduce")
        self.assertEqual(r["suggested_limit"], 10000)

    def test_write_off_or_serious_arrears_holds(self):
        self.assertEqual(decide(_record(loans_written_off=1), 20000, None)["action"], "hold")
        held = decide(_record(days_overdue_now=40), 20000, None)
        self.assertEqual(held["action"], "hold")
        self.assertEqual(held["suggested_limit"], 0.0)

    def test_new_member_has_no_history(self):
        r = decide(TrackRecord(), current_limit=15000, product_cap=None)
        self.assertEqual(r["action"], "no_history")
        self.assertEqual(r["suggested_limit"], 15000)

    def test_currently_overdue_blocks_increase(self):
        r = decide(_record(installments_due=11, days_overdue_now=5, max_days_late=5),
                   current_limit=20000, product_cap=None)
        self.assertNotEqual(r["action"], "increase")
