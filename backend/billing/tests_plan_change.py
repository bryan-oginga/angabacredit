# billing/tests_plan_change.py
"""
Self-service plan changes from the tenant's Billing page (billing.plan_change):
trial switches are free, upgrades charge the prorated difference and switch on
payment, downgrades wait for the paid period to end, and a tenant who changes
nothing is billed exactly as before.
"""
from datetime import timedelta

from dateutil.relativedelta import relativedelta
from decimal import Decimal

from django.db import connection
from django.utils import timezone
from django_tenants.utils import schema_context

from insights.tests import _MigratedTenantTestCase


class SelfServePlanChangeTests(_MigratedTenantTestCase):

    def setUp(self):
        super().setUp()
        from subscriptions.models.subscription_plans import SubscriptionPlan
        from subscriptions.models.client_subscription import ClientSubscription

        def plan(name, price):
            row, _ = SubscriptionPlan.objects.update_or_create(
                name=name,
                defaults={"monthly_price": Decimal(price), "yearly_price": Decimal(price) * 10,
                          "billing_cycle": "monthly", "is_active": True, "is_trial": False},
            )
            return row

        self.starter = plan("Starter", "5000")
        self.pro = plan("Professional", "8000")
        self.enterprise = plan("Enterprise", "20000")
        self.today = timezone.localdate()
        ClientSubscription.objects.filter(client=self.tenant).delete()
        self.sub = ClientSubscription.objects.create(
            client=self.tenant, plan=self.starter, start_date=self.today - timedelta(days=15),
            end_date=self.today + timedelta(days=15), next_billing_date=self.today + timedelta(days=15),
            is_trial=False,
        )
        self.tenant.plan_slug = "microfinance"
        self.tenant.save(update_fields=["plan_slug"])

    # ── helpers ──────────────────────────────────────────────────────────

    def _in_public(self, fn, *args, **kwargs):
        with schema_context("public"):
            result = fn(*args, **kwargs)
        connection.set_tenant(self.tenant)
        return result

    def _pay(self, invoice):
        from django.db import transaction
        from billing.services import apply_invoice_payment

        def pay():
            with transaction.atomic():
                return apply_invoice_payment(invoice, method="Paystack", reference="T-1")
        return self._in_public(pay)

    def _features(self):
        from settings.models.tenant_features import TenantFeatures
        return TenantFeatures.objects.get(pk=1).features

    def _quote(self, plan, months=1):
        from billing.plan_change import quote_plan_change
        return quote_plan_change(self.sub, plan, months=months, today=self.today)

    # ── quotes ───────────────────────────────────────────────────────────

    def test_upgrade_charges_the_prorated_difference(self):
        quote = self._quote(self.pro)
        self.assertEqual(quote["kind"], "upgrade")
        self.assertEqual(quote["days_left"], 15)
        self.assertEqual(quote["amount"], Decimal("1500"))   # (8000 - 5000) * 15/30
        self.assertTrue(quote["requires_payment"])

    def test_enterprise_and_current_plan_are_not_self_serve(self):
        from billing.plan_change import PlanChangeError
        with self.assertRaises(PlanChangeError):
            self._quote(self.enterprise)
        with self.assertRaises(PlanChangeError):
            self._quote(self.starter)

    def _trial(self, plan):
        from subscriptions.models.subscription_plans import SubscriptionPlan
        from billing.plan_change import switch_plan
        trial_plan, _ = SubscriptionPlan.objects.update_or_create(
            name="Trial", defaults={"monthly_price": 0, "yearly_price": 0, "billing_cycle": "monthly",
                                    "is_trial": True, "duration_days": 7, "is_active": True},
        )
        self._in_public(switch_plan, self.sub, plan)        # trial features
        self.sub.plan = trial_plan
        self.sub.is_trial = True
        self.sub.save()

    def test_trial_chooses_and_pays_without_losing_trial_days(self):
        from billing.plan_change import open_plan_change_invoice
        self._trial(self.pro)
        quote = self._quote(self.starter, months=3)
        self.assertEqual(quote["kind"], "trial")
        self.assertTrue(quote["requires_payment"])
        self.assertEqual(quote["amount"], Decimal("15000"))

        trial_end = self.sub.next_billing_date
        invoice = self._in_public(open_plan_change_invoice, self.sub, quote)
        self._pay(invoice)
        self.sub.refresh_from_db()
        self.assertEqual(self.sub.plan, self.starter)
        self.assertFalse(self.sub.is_trial)
        self.assertEqual(self.sub.next_billing_date, trial_end + relativedelta(months=3))
        self.assertFalse(self._features()["multi_branch"])

    def test_trial_on_a_paid_plan_can_pay_for_that_same_plan(self):
        from billing.plan_change import open_plan_change_invoice
        self.sub.plan = self.pro
        self.sub.is_trial = True
        self.sub.save()
        quote = self._quote(self.pro)                        # e.g. jomoaa
        self.assertEqual(quote["kind"], "trial")
        self._pay(self._in_public(open_plan_change_invoice, self.sub, quote))
        self.sub.refresh_from_db()
        self.assertEqual(self.sub.plan, self.pro)
        self.assertFalse(self.sub.is_trial)

    def test_lapsed_subscription_pays_a_fresh_period_of_the_new_plan(self):
        self.sub.next_billing_date = self.today - timedelta(days=1)
        self.sub.save()
        quote = self._quote(self.pro, months=3)
        self.assertEqual(quote["kind"], "renew")
        self.assertEqual(quote["amount"], Decimal("24000"))

    # ── paying ───────────────────────────────────────────────────────────

    def test_paid_upgrade_switches_plan_and_features_without_moving_billing_date(self):
        from billing.plan_change import open_plan_change_invoice
        invoice = self._in_public(open_plan_change_invoice, self.sub, self._quote(self.pro))
        self.assertEqual(invoice.billing_period_months, 0)
        self.assertEqual(invoice.target_plan, self.pro)

        # Not paid yet: nothing changes.
        self.sub.refresh_from_db()
        self.assertEqual(self.sub.plan, self.starter)

        due = self.sub.next_billing_date
        self._pay(invoice)
        self.sub.refresh_from_db()
        self.assertEqual(self.sub.plan, self.pro)
        self.assertEqual(self.sub.next_billing_date, due)
        self.assertTrue(self._features()["multi_branch"])
        self.tenant.refresh_from_db()
        self.assertEqual(self.tenant.plan_slug, "professional")

    def test_retrying_an_upgrade_reuses_the_open_invoice(self):
        from billing.plan_change import open_plan_change_invoice
        from invoicing.models import Invoice
        first = self._in_public(open_plan_change_invoice, self.sub, self._quote(self.pro))
        second = self._in_public(open_plan_change_invoice, self.sub, self._quote(self.pro))
        self.assertEqual(first.pk, second.pk)
        self.assertEqual(Invoice.objects.filter(subscription=self.sub, is_paid=False).count(), 1)

    def test_lapsed_renewal_to_a_new_plan_switches_on_payment(self):
        from billing.plan_change import open_plan_change_invoice
        self.sub.next_billing_date = self.today - timedelta(days=1)
        self.sub.save()
        invoice = self._in_public(open_plan_change_invoice, self.sub, self._quote(self.pro, months=2))
        self._pay(invoice)
        self.sub.refresh_from_db()
        self.assertEqual(self.sub.plan, self.pro)
        self.assertGreater(self.sub.next_billing_date, self.today)

    # ── downgrades ───────────────────────────────────────────────────────

    def _on_pro(self):
        from billing.plan_change import switch_plan
        self._in_public(switch_plan, self.sub, self.pro)
        self.sub.refresh_from_db()

    def test_downgrade_waits_for_the_paid_period_and_reprices_the_renewal(self):
        from billing.plan_change import apply_scheduled_plan_changes, schedule_downgrade
        from invoicing.models import Invoice
        self._on_pro()
        renewal = Invoice.objects.create(
            client=self.tenant, subscription=self.sub, amount_due=Decimal("8000"),
            due_date=self.sub.next_billing_date, billing_period_months=1,
        )
        self.assertEqual(self._quote(self.starter)["kind"], "downgrade")
        self._in_public(schedule_downgrade, self.sub, self.starter)

        self.sub.refresh_from_db()
        self.assertEqual(self.sub.plan, self.pro)                 # still Pro today
        self.assertEqual(self.sub.pending_plan, self.starter)
        self.assertEqual(self.sub.renewal_plan, self.starter)
        renewal.refresh_from_db()
        self.assertEqual(renewal.amount_due, Decimal("5000"))
        self.assertEqual(renewal.target_plan, self.starter)

        self.assertEqual(self._in_public(apply_scheduled_plan_changes, today=self.today), 0)
        self.assertEqual(self._in_public(apply_scheduled_plan_changes, today=self.sub.pending_plan_date), 1)
        self.sub.refresh_from_db()
        self.assertEqual(self.sub.plan, self.starter)
        self.assertIsNone(self.sub.pending_plan)
        self.assertFalse(self._features()["multi_branch"])

    def test_renewal_paid_early_after_downgrade_keeps_current_plan_until_period_ends(self):
        from billing.plan_change import schedule_downgrade
        from invoicing.models import Invoice
        self._on_pro()
        self._in_public(schedule_downgrade, self.sub, self.starter)
        boundary = self.sub.next_billing_date
        invoice = Invoice.objects.create(
            client=self.tenant, subscription=self.sub, amount_due=Decimal("5000"),
            billing_period_months=1, target_plan=self.starter,
        )
        self._pay(invoice)
        self.sub.refresh_from_db()
        self.assertEqual(self.sub.plan, self.pro)
        self.assertEqual(self.sub.pending_plan, self.starter)
        self.assertEqual(self.sub.pending_plan_date, boundary)
        self.assertGreater(self.sub.next_billing_date, boundary)

    def test_cancelling_a_downgrade_restores_the_renewal_price(self):
        from billing.plan_change import cancel_scheduled_change, schedule_downgrade
        from invoicing.models import Invoice
        self._on_pro()
        renewal = Invoice.objects.create(
            client=self.tenant, subscription=self.sub, amount_due=Decimal("8000"), billing_period_months=1,
        )
        self._in_public(schedule_downgrade, self.sub, self.starter)
        self.assertEqual(self._quote(self.pro)["kind"], "cancel_downgrade")
        self._in_public(cancel_scheduled_change, self.sub)
        self.sub.refresh_from_db()
        renewal.refresh_from_db()
        self.assertIsNone(self.sub.pending_plan)
        self.assertEqual(renewal.amount_due, Decimal("8000"))
        self.assertIsNone(renewal.target_plan)

    # ── tenants who change nothing ───────────────────────────────────────

    def test_ordinary_renewal_is_unchanged(self):
        from invoicing.models import Invoice
        invoice = Invoice.objects.create(
            client=self.tenant, subscription=self.sub, amount_due=Decimal("5000"), billing_period_months=1,
        )
        due = self.sub.next_billing_date
        self._pay(invoice)
        self.sub.refresh_from_db()
        self.assertEqual(self.sub.plan, self.starter)
        self.assertIsNone(self.sub.pending_plan)
        self.assertGreater(self.sub.next_billing_date, due)
        self.tenant.refresh_from_db()
        self.assertEqual(self.tenant.plan_slug, "microfinance")

    def test_stale_upgrade_invoices_are_dropped(self):
        from billing.plan_change import drop_stale_upgrade_invoices, open_plan_change_invoice
        from invoicing.models import Invoice
        invoice = self._in_public(open_plan_change_invoice, self.sub, self._quote(self.pro))
        self.assertEqual(self._in_public(drop_stale_upgrade_invoices, today=self.today), 0)
        Invoice.objects.filter(pk=invoice.pk).update(issue_date=self.today - timedelta(days=5))
        self.assertEqual(self._in_public(drop_stale_upgrade_invoices, today=self.today), 1)
