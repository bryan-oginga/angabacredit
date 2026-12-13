"""
Collateral after default: repossess, sell (proceeds to the loan, surplus,
shortfall written off) and the client buying it back (balance to date less
an approved waiver; released when the loan is paid).
"""
from decimal import Decimal
from unittest import mock

from django.core.exceptions import ValidationError

from loans.models import CollateralBuyBack, LoanCollateral
from loans.models.loan_application import LoanApplication
from loans.services import collateral_buyback, collateral_sale
from loans.tests.test_accounting import _LoanFixture
from settings.utils import tenant_localdate

D = Decimal
_quiet = [
    mock.patch("loans.tasks.repayment_notification.send_repayment_confirmation_task.delay"),
    mock.patch("loans.tasks.loan_completion_notification.send_loan_completion_notification_task.delay"),
]


class _Fixture(_LoanFixture):
    def setUp(self):
        super().setUp()
        for p in _quiet:
            p.start()
            self.addCleanup(p.stop)
        self.product.collateral_type = "electronics"
        self.product.save(update_fields=["collateral_type"])
        self.loan = self._disbursed_loan("10000")
        # A low market value so the existing sale prices pass the price check.
        self.item = LoanCollateral.objects.create(loan=self.loan, type="electronics", name="Samsung TV 55in",
                                                  valuation=D("30000"), market_value=D("1000"))
        self.today = tenant_localdate()
        self._default()

    def _default(self, days=10):
        """The first installment fell due `days` ago and is unpaid: the client is in default."""
        from datetime import timedelta
        first = self.loan.repayment_schedule.order_by("due_date").first()
        first.due_date = self.today - timedelta(days=days)
        first.save(update_fields=["due_date"])

    def _balance(self):
        self.loan.refresh_from_db()
        self.loan.recalculate_outstanding_balance()
        return D(self.loan.outstanding_balance)


class SaleTests(_Fixture):

    def test_sale_below_balance_applies_all_and_keeps_shortfall(self):
        before = self._balance()
        collateral_sale.repossess(self.item, on=self.today)
        item = collateral_sale.sell(self.item, sold_on=self.today, sale_price="6000", sale_costs="500",
                                    buyer_name="Jane Buyer")
        self.assertEqual(item.custody, LoanCollateral.Custody.SOLD)
        self.assertEqual((item.sale_applied, item.sale_surplus), (D("5500.00"), D("0.00")))
        self.assertEqual(self._balance(), before - D("5500"))
        self.assertEqual(self.loan.loan_status, LoanApplication.LoanStatus.ACTIVE)

    def test_sale_above_balance_closes_loan_and_records_surplus(self):
        before = self._balance()
        item = collateral_sale.sell(self.item, sold_on=self.today, sale_price=str(before + D("4000")))
        self.assertEqual(item.sale_applied, before)
        self.assertEqual(item.sale_surplus, D("4000.00"))
        self.loan.refresh_from_db()
        self.assertEqual(self.loan.loan_status, LoanApplication.LoanStatus.CLOSED)

    def test_shortfall_written_off_when_asked(self):
        before = self._balance()
        item = collateral_sale.sell(self.item, sold_on=self.today, sale_price="3000", write_off_shortfall=True)
        self.loan.refresh_from_db()
        self.assertEqual(self.loan.loan_status, LoanApplication.LoanStatus.WRITTEN_OFF)
        self.assertEqual(item.sale_shortfall_written_off, before - D("3000"))

    def test_cannot_sell_twice_or_with_bad_figures(self):
        collateral_sale.sell(self.item, sold_on=self.today, sale_price="1000")
        with self.assertRaises(ValidationError):
            collateral_sale.sell(self.item, sold_on=self.today, sale_price="1000")
        other = LoanCollateral.objects.create(loan=self.loan, type="other", name="Phone", market_value=D("100"))
        with self.assertRaises(ValidationError):
            collateral_sale.sell(other, sold_on=self.today, sale_price="100", sale_costs="200")

    def test_patch_cannot_mark_sold(self):
        from loans.api.views.loan_records import LoanCollateralSerializer
        s = LoanCollateralSerializer(self.item, data={"custody": "sold"}, partial=True)
        self.assertFalse(s.is_valid())


class DefaultRuleTests(_Fixture):

    def test_not_in_default_refused(self):
        from datetime import timedelta
        first = self.loan.repayment_schedule.order_by("due_date").first()
        first.due_date = self.today + timedelta(days=5)
        first.save(update_fields=["due_date"])
        with self.assertRaisesMessage(ValidationError, "isn't in default"):
            collateral_sale.repossess(self.item, on=self.today)
        with self.assertRaisesMessage(ValidationError, "isn't in default"):
            collateral_sale.sell(self.item, sold_on=self.today, sale_price="1000")

    def test_product_without_collateral_refused(self):
        self.product.collateral_type, self.product.collateral_required = "", False
        self.product.save(update_fields=["collateral_type", "collateral_required"])
        with self.assertRaisesMessage(ValidationError, "isn't secured on collateral"):
            collateral_sale.repossess(self.item, on=self.today)

    def test_repossessed_item_can_still_be_sold_after_catching_up(self):
        collateral_sale.repossess(self.item, on=self.today)
        self.loan.repayment_schedule.filter(due_date__lt=self.today).update(is_paid=True)
        item = collateral_sale.sell(self.item, sold_on=self.today, sale_price="1000")
        self.assertEqual(item.custody, LoanCollateral.Custody.SOLD)


class PriceCheckTests(_Fixture):

    def setUp(self):
        super().setUp()
        self.item.market_value = None
        self.item.save(update_fields=["market_value"])

    def test_repossession_needs_a_market_value(self):
        with self.assertRaisesMessage(ValidationError, "market value"):
            collateral_sale.repossess(self.item, on=self.today)
        item = collateral_sale.repossess(self.item, on=self.today, market_value="20000", market_value_source="Dealer quote")
        self.assertEqual((item.market_value, item.market_value_source), (D("20000.00"), "Dealer quote"))

    def test_sale_far_below_market_needs_reason_and_admin(self):
        collateral_sale.repossess(self.item, on=self.today, market_value="20000")
        with self.assertRaisesMessage(ValidationError, "below 85%"):
            collateral_sale.sell(self.item, sold_on=self.today, sale_price="10000")
        with self.assertRaisesMessage(ValidationError, "admin"):
            collateral_sale.sell(self.item, sold_on=self.today, sale_price="10000", below_market_reason="Screen cracked")
        item = collateral_sale.sell(self.item, sold_on=self.today, sale_price="10000",
                                    below_market_reason="Screen cracked", is_admin=True)
        self.assertEqual(item.sale_below_market_reason, "Screen cracked")

    def test_fair_sale_needs_nothing_extra(self):
        collateral_sale.repossess(self.item, on=self.today, market_value="20000")
        item = collateral_sale.sell(self.item, sold_on=self.today, sale_price="17000")
        self.assertEqual(item.sale_below_market_reason, "")

    def test_buyback_waiver_below_market_goes_to_admin_even_from_admin(self):
        collateral_sale.repossess(self.item, on=self.today, market_value="999999")
        self.item.refresh_from_db()
        bb = collateral_buyback.request(self.item, on=self.today, waiver_type="amount", waiver_value="1",
                                        reason="x", requested_by="admin", is_admin=True)
        self.assertEqual(bb.status, CollateralBuyBack.Status.PENDING)


class BuyBackTests(_Fixture):

    def setUp(self):
        super().setUp()
        collateral_sale.repossess(self.item, on=self.today)
        self.item.refresh_from_db()

    def test_no_waiver_is_approved_at_once_and_release_on_payment(self):
        q = collateral_buyback.quote(self.item, self.today)
        bb = collateral_buyback.request(self.item, on=self.today, requested_by="officer")
        self.assertEqual(bb.status, CollateralBuyBack.Status.APPROVED)
        self.assertEqual(bb.amount_to_pay, D(q["total"]))
        self.assertEqual(self._balance(), D(q["total"]))
        self._repay(self.loan, str(bb.amount_to_pay))
        bb.refresh_from_db(); self.item.refresh_from_db(); self.loan.refresh_from_db()
        self.assertEqual(self.loan.loan_status, LoanApplication.LoanStatus.CLOSED)
        self.assertEqual(bb.status, CollateralBuyBack.Status.PAID)
        self.assertEqual(self.item.custody, LoanCollateral.Custody.RELEASED)

    def test_waiver_by_officer_waits_for_admin_then_lowers_balance(self):
        q = collateral_buyback.quote(self.item, self.today)
        waivable = D(q["waivable"])
        self.assertGreater(waivable, 0)
        waiver = (waivable / 2).quantize(D("0.01"))
        bb = collateral_buyback.request(self.item, on=self.today, waiver_type="amount", waiver_value=str(waiver),
                                        reason="Long-standing client", requested_by="officer")
        self.assertEqual(bb.status, CollateralBuyBack.Status.PENDING)
        collateral_buyback.approve(bb, decided_by="admin")
        bb.refresh_from_db()
        self.assertEqual(bb.status, CollateralBuyBack.Status.APPROVED)
        self.assertEqual(self._balance(), D(q["total"]) - waiver)

    def test_waiver_cannot_touch_principal(self):
        q = collateral_buyback.quote(self.item, self.today)
        with self.assertRaises(ValidationError):
            collateral_buyback.request(self.item, on=self.today, waiver_type="amount",
                                       waiver_value=str(D(q["waivable"]) + 1), reason="too much")
        with self.assertRaises(ValidationError):   # a waiver needs a reason
            collateral_buyback.request(self.item, on=self.today, waiver_type="percent", waiver_value="1")

    def test_cancel_restores_the_schedule(self):
        before = self._balance()
        q = collateral_buyback.quote(self.item, self.today)
        bb = collateral_buyback.request(self.item, on=self.today, waiver_type="amount",
                                        waiver_value=str((D(q["waivable"]) / 2).quantize(D("0.01"))),
                                        reason="x", requested_by="admin", is_admin=True)
        self.assertEqual(bb.status, CollateralBuyBack.Status.APPROVED)
        collateral_buyback.cancel(bb, performed_by="admin")
        self.assertEqual(self._balance(), before)
        bb.refresh_from_db()
        self.assertEqual(bb.status, CollateralBuyBack.Status.CANCELLED)

    def test_sold_item_cannot_be_bought_back_and_open_buyback_blocks_sale(self):
        collateral_buyback.request(self.item, on=self.today, waiver_type="amount", waiver_value="1",
                                   reason="x", requested_by="officer")
        with self.assertRaises(ValidationError):
            collateral_sale.sell(self.item, sold_on=self.today, sale_price="1000")
        other = LoanCollateral.objects.create(loan=self.loan, type="other", name="Laptop", market_value=D("100"))
        collateral_sale.sell(other, sold_on=self.today, sale_price="100", apply_to_loan=False)
        other.refresh_from_db()
        with self.assertRaises(ValidationError):
            collateral_buyback.request(other, on=self.today)
