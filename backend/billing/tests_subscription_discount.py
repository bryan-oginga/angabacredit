# billing/tests_subscription_discount.py
"""
Agreed per-client discounts (ClientSubscription.discount_*), set from the
admin portal: while on, every bill / reminder / payment / billing screen uses
the agreed monthly price; off, past its end date, or after a plan change,
everything is back to the plan price. Turning it on or off re-prices the
client's open renewal invoices.
"""
from datetime import timedelta
from decimal import Decimal

from django.db import connection
from django.utils import timezone
from django_tenants.utils import schema_context

from insights.tests import _MigratedTenantTestCase


class SubscriptionDiscountTests(_MigratedTenantTestCase):

    def setUp(self):
        super().setUp()
        from subscriptions.models.subscription_plans import SubscriptionPlan
        from subscriptions.models.client_subscription import ClientSubscription

        self.pro, _ = SubscriptionPlan.objects.update_or_create(
            name="Professional",
            defaults={"monthly_price": Decimal("5000"), "yearly_price": Decimal("50000"),
                      "billing_cycle": "monthly", "is_active": True, "is_trial": False},
        )
        self.enterprise, _ = SubscriptionPlan.objects.update_or_create(
            name="Enterprise",
            defaults={"monthly_price": Decimal("20000"), "yearly_price": Decimal("200000"),
                      "billing_cycle": "monthly", "is_active": True, "is_trial": False},
        )
        self.today = timezone.localdate()
        ClientSubscription.objects.filter(client=self.tenant).delete()
        self.sub = ClientSubscription.objects.create(
            client=self.tenant, plan=self.pro, start_date=self.today - timedelta(days=20),
            end_date=self.today + timedelta(days=10), next_billing_date=self.today + timedelta(days=10),
        )

    def _discount(self, monthly="4000", ends_on=None):
        self.sub.discount_enabled = True
        self.sub.discount_monthly_price = Decimal(monthly)
        self.sub.discount_plan = self.pro
        self.sub.discount_ends_on = ends_on
        self.sub.save()

    def _put(self, payload):
        from django.contrib.auth import get_user_model
        from rest_framework.test import APIRequestFactory, force_authenticate
        from clients.api.views.subscription_views import ClientSubscriptionDiscountView

        root = get_user_model().objects.filter(email="root-discount@example.com").first() or \
            get_user_model().objects.create_superuser(email="root-discount@example.com", password="TestPass123!")
        connection.set_schema_to_public()
        request = APIRequestFactory().put(f"/api/v1/clients/{self.tenant.pk}/subscription/discount/", payload, format="json")
        force_authenticate(request, user=root)
        response = ClientSubscriptionDiscountView.as_view()(request, id=self.tenant.pk)
        connection.set_tenant(self.tenant)
        return response

    # ── pricing rules ────────────────────────────────────────────────────

    def test_plan_price_without_discount(self):
        self.assertEqual(self.sub.monthly_price_for(), Decimal("5000"))
        self.assertFalse(self.sub.discount_active)

    def test_discount_price_while_on(self):
        self._discount()
        self.assertEqual(self.sub.monthly_price_for(), Decimal("4000"))
        self.assertEqual(self.sub.cycle_amount(), Decimal("4000"))
        self.assertTrue(self.sub.discount_active)

    def test_discount_ends_after_its_end_date(self):
        self._discount(ends_on=self.today - timedelta(days=1))
        self.assertEqual(self.sub.monthly_price_for(), Decimal("5000"))
        self.assertFalse(self.sub.discount_active)

    def test_discount_does_not_follow_a_plan_change(self):
        self._discount()
        self.assertEqual(self.sub.monthly_price_for(self.enterprise), Decimal("20000"))

    def test_renewal_amount_and_billing_message_use_discount(self):
        from billing.plan_change import renewal_amount
        from billing.services import overdue_payment_context
        self._discount()
        self.assertEqual(renewal_amount(self.pro, 3, self.sub), Decimal("12000"))
        with schema_context("public"):
            ctx = overdue_payment_context(self.tenant)
        connection.set_tenant(self.tenant)
        self.assertEqual(ctx["amount_due"], "4,000.00")

    def test_upcoming_invoice_is_opened_at_the_discounted_price(self):
        from django.core.cache import cache
        from billing.tasks import generate_upcoming_invoices
        from invoicing.models import Invoice
        self._discount()
        type(self.sub).objects.filter(pk=self.sub.pk).update(next_billing_date=self.today + timedelta(days=5))  # inside the 7-day window
        type(self.tenant).objects.filter(pk=self.tenant.pk).update(status="active", is_active=True)  # task bills active clients only
        with schema_context("public"):
            cache.delete("task_lock:generate_upcoming_invoices")
            generate_upcoming_invoices.apply()
            amount = Invoice.objects.filter(subscription=self.sub, is_paid=False).values_list("amount_due", flat=True).first()
        connection.set_tenant(self.tenant)
        self.assertEqual(amount, Decimal("4000.00"))

    # ── admin endpoint ───────────────────────────────────────────────────

    def test_turning_discount_on_and_off_reprices_open_invoice(self):
        from invoicing.models import Invoice
        with schema_context("public"):
            invoice = Invoice.objects.create(client=self.tenant, subscription=self.sub, amount_due=Decimal("5000"),
                                             invoice_type="Regular", due_date=self.sub.next_billing_date,
                                             billing_period_months=1)
        connection.set_tenant(self.tenant)

        on = self._put({"enabled": True, "monthly_price": "4000", "note": "Agreed at signup"})
        self.assertEqual(on.status_code, 200, on.data)
        invoice.refresh_from_db()
        self.assertEqual(invoice.amount_due, Decimal("4000.00"))
        self.assertEqual(on.data["data"]["plan_monthly_price"], "4000.00")

        off = self._put({"enabled": False})
        self.assertEqual(off.status_code, 200, off.data)
        invoice.refresh_from_db()
        self.assertEqual(invoice.amount_due, Decimal("5000.00"))

    def test_rejects_price_not_below_plan_price(self):
        self.assertEqual(self._put({"enabled": True, "monthly_price": "5000"}).status_code, 400)
        self.assertEqual(self._put({"enabled": True}).status_code, 400)
