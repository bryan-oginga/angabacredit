# billing/tests_fx.py
"""
Lenders outside Kenya: charged in USD, shown their own currency (billing.fx),
and an unpaid KES invoice left over from before they changed country is
re-priced in USD so it can be paid.
"""
from datetime import timedelta
from decimal import Decimal

from django.utils import timezone

from insights.tests import _MigratedTenantTestCase


class BillingCurrencyTests(_MigratedTenantTestCase):

    def setUp(self):
        super().setUp()
        from subscriptions.models.subscription_plans import SubscriptionPlan
        from subscriptions.models.client_subscription import ClientSubscription
        from settings.models.localization_settings import LocalizationSettings

        self.pro, _ = SubscriptionPlan.objects.update_or_create(
            name="Professional",
            defaults={"monthly_price": Decimal("8000"), "yearly_price": Decimal("80000"),
                      "monthly_price_usd": Decimal("62"), "billing_cycle": "monthly",
                      "is_active": True, "is_trial": False},
        )
        today = timezone.localdate()
        ClientSubscription.objects.filter(client=self.tenant).delete()
        self.sub = ClientSubscription.objects.create(
            client=self.tenant, plan=self.pro, start_date=today, end_date=today + timedelta(days=30),
            next_billing_date=today + timedelta(days=30), is_trial=False,
        )
        self.loc = LocalizationSettings.objects.first() or LocalizationSettings.objects.create()

    def _set_currency(self, code):
        self.loc.currency_code = code
        self.loc.save()

    def test_kenya_sees_kes_with_no_conversion(self):
        from billing.mpesa import payment_options
        self._set_currency("KES")
        opts = payment_options(self.tenant)
        self.assertEqual(opts["currency"], "KES")
        self.assertIsNone(opts["display_currency"])

    def test_nigeria_is_charged_usd_and_shown_naira(self):
        from billing.mpesa import payment_options
        self._set_currency("NGN")
        opts = payment_options(self.tenant)
        self.assertEqual(opts["currency"], "USD")
        self.assertEqual(opts["display_currency"], "NGN")
        self.assertTrue(Decimal(opts["display_rate"]) > 0)

    def test_old_kes_renewal_is_repriced_in_usd(self):
        from billing.checkout import align_invoice_currency
        from invoicing.models import Invoice
        self._set_currency("KES")
        invoice = Invoice.objects.create(client=self.tenant, subscription=self.sub, amount_due=Decimal("96000"),
                                         invoice_type="Regular", billing_period_months=12)
        self.assertEqual(invoice.currency, "KES")

        self._set_currency("NGN")
        align_invoice_currency(invoice)
        invoice.refresh_from_db()
        self.assertEqual(invoice.currency, "USD")
        self.assertEqual(invoice.amount_due, Decimal("744"))   # 12 × USD 62

    def test_part_paid_invoice_keeps_its_currency(self):
        from billing.checkout import align_invoice_currency
        from invoicing.models import Invoice
        self._set_currency("KES")
        invoice = Invoice.objects.create(client=self.tenant, subscription=self.sub, amount_due=Decimal("8000"),
                                         amount_paid=Decimal("1000"), invoice_type="Regular")
        self._set_currency("NGN")
        align_invoice_currency(invoice)
        invoice.refresh_from_db()
        self.assertEqual((invoice.currency, invoice.amount_due), ("KES", Decimal("8000")))
