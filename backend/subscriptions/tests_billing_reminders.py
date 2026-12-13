# subscriptions/tests_billing_reminders.py
"""
Monthly billing messages — three friendly touches per cycle:
  1. billing_reminder        2 days before next_billing_date, invoice PDF
  2. payment_due_today       the day after it, as the 5-day grace starts
  3. payment_final_reminder  last day of grace, before the workspace pauses
Plus: the 7-day invoice opens silently, and yearly plans are priced and
credited as a year.
"""
from datetime import datetime, timedelta
from decimal import Decimal
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.db import connection
from django.template.loader import render_to_string
from django.utils import timezone

from insights.tests import _MigratedTenantTestCase

EAT = ZoneInfo("Africa/Nairobi")


class _BillingCase(_MigratedTenantTestCase):

    def setUp(self):
        from clients.models.client import Client
        from subscriptions.models.subscription_plans import SubscriptionPlan

        connection.set_schema_to_public()
        self.addCleanup(connection.set_tenant, self.tenant)

        self.client_obj = Client.objects.get(pk=self.tenant.pk)
        self.client_obj.status = Client.Status.ACTIVE
        self.client_obj.is_active = True
        self.client_obj.grace_period_ends_at = None
        self.client_obj.save()

        self.today = timezone.localdate()
        self.monthly = SubscriptionPlan.objects.create(
            name="Reminder Monthly", monthly_price=Decimal("5000"), yearly_price=Decimal("50000"),
            billing_cycle="monthly",
        )
        self.yearly = SubscriptionPlan.objects.create(
            name="Reminder Yearly", monthly_price=Decimal("5000"), yearly_price=Decimal("50000"),
            billing_cycle="yearly",
        )

    def _subscribe(self, due, plan=None):
        from subscriptions.models.client_subscription import ClientSubscription
        from invoicing.models import Invoice

        if isinstance(due, int):
            due = self.today + timedelta(days=due)
        Invoice.objects.filter(client=self.client_obj).delete()
        ClientSubscription.objects.filter(client=self.client_obj).delete()
        return ClientSubscription.objects.create(
            client=self.client_obj, plan=plan or self.monthly,
            start_date=due - timedelta(days=30), end_date=due, next_billing_date=due,
            subscription_status="active", is_trial=False, is_cancelled=False,
        )

    def _run_reminders(self):
        from subscriptions.tasks.send_billing_reminders import send_upcoming_billing_reminders
        with patch("billing.tasks.send_billing_reminder.delay") as delay:
            send_upcoming_billing_reminders.apply()
        return delay


class InvoiceReminderTests(_BillingCase):
    """Message 1 — invoice ready, 2 days before the due date."""

    def test_sent_two_days_before_due(self):
        from invoicing.models import Invoice

        sub = self._subscribe(2)
        delay = self._run_reminders()
        invoice = Invoice.objects.get(subscription=sub)
        delay.assert_called_once_with(self.client_obj.id, invoice.id)
        self.assertEqual(invoice.due_date, sub.next_billing_date)
        self.assertEqual(invoice.amount_due, Decimal("5000"))
        self.assertEqual(invoice.billing_period_months, 1)

    def test_not_sent_on_other_days(self):
        for days in (7, 3, 1, 0, -1):
            with self.subTest(days=days):
                self._subscribe(days)
                self._run_reminders().assert_not_called()

    def test_reuses_open_invoice_and_skips_paid(self):
        from invoicing.models import Invoice

        sub = self._subscribe(2)
        opened = Invoice.objects.create(
            client=self.client_obj, subscription=sub, amount_due=Decimal("5000"),
            due_date=sub.next_billing_date,
        )
        self._run_reminders().assert_called_once()
        self.assertEqual(Invoice.objects.filter(subscription=sub).count(), 1)

        opened.is_paid = True
        opened.save()
        self._run_reminders().assert_not_called()

    def test_yearly_plan_invoiced_for_a_year(self):
        from invoicing.models import Invoice

        sub = self._subscribe(2, plan=self.yearly)
        self._run_reminders().assert_called_once()
        invoice = Invoice.objects.get(subscription=sub)
        self.assertEqual(invoice.amount_due, Decimal("50000"))
        self.assertEqual(invoice.billing_period_months, 12)


class UpcomingInvoiceTests(_BillingCase):
    """The invoice opens (silently) 7 days out so it shows on the Billing page."""

    def test_opens_invoice_seven_days_out_with_correct_price(self):
        from billing.tasks import generate_upcoming_invoices
        from invoicing.models import Invoice

        for plan, amount, months in ((self.monthly, "5000", 1), (self.yearly, "50000", 12)):
            with self.subTest(plan=plan.name):
                sub = self._subscribe(7, plan=plan)
                generate_upcoming_invoices.apply()
                invoice = Invoice.objects.get(subscription=sub)
                self.assertEqual(invoice.amount_due, Decimal(amount))
                self.assertEqual(invoice.billing_period_months, months)
                self.assertEqual(invoice.due_date, sub.next_billing_date)
                self.assertEqual(invoice.status, "Pending")

    def test_nothing_opened_eight_days_out(self):
        from billing.tasks import generate_upcoming_invoices
        from invoicing.models import Invoice

        sub = self._subscribe(8)
        generate_upcoming_invoices.apply()
        self.assertFalse(Invoice.objects.filter(subscription=sub).exists())


class OverdueMessageTests(_BillingCase):
    """Messages 2 and 3."""

    def test_due_today_message_starts_grace_the_day_after_due(self):
        from clients.tasks.flag_overdue_subscriptions import flag_overdue_subscriptions
        from invoicing.models import Invoice

        # Beat runs this at 00:30 EAT — still the previous day in UTC.
        run_at = datetime(2026, 10, 7, 0, 30, tzinfo=EAT)
        sub = self._subscribe(datetime(2026, 10, 6).date())
        Invoice.objects.create(client=self.client_obj, subscription=sub,
                               amount_due=Decimal("5000"), due_date=sub.next_billing_date)

        with patch("django.utils.timezone.now", return_value=run_at), \
             patch("notifications.services.dispatcher.NotificationDispatcher.trigger") as trigger:
            flag_overdue_subscriptions.apply()

        self.client_obj.refresh_from_db()
        self.assertEqual(self.client_obj.grace_period_ends_at, run_at + timedelta(days=5))
        trigger.assert_called_once()
        kwargs = trigger.call_args.kwargs
        self.assertEqual(kwargs["event"], "payment_due_today")
        self.assertEqual(kwargs["context"]["amount_due"], "5,000.00")
        self.assertEqual(kwargs["context"]["pay_by"], "11 Oct 2026")
        self.assertEqual(kwargs["context"]["grace_days"], 5)

    def test_not_flagged_on_the_due_date_itself(self):
        from clients.tasks.flag_overdue_subscriptions import flag_overdue_subscriptions

        self._subscribe(datetime(2026, 10, 6).date())
        with patch("django.utils.timezone.now", return_value=datetime(2026, 10, 6, 0, 30, tzinfo=EAT)), \
             patch("notifications.services.dispatcher.NotificationDispatcher.trigger") as trigger:
            flag_overdue_subscriptions.apply()
        trigger.assert_not_called()

    def test_final_reminder_on_last_day_of_grace(self):
        from clients.tasks.overdue_final_notice import send_overdue_final_notice

        self._subscribe(datetime(2026, 10, 6).date())
        self.client_obj.grace_period_ends_at = datetime(2026, 10, 12, 0, 30, tzinfo=EAT)
        self.client_obj.save(update_fields=["grace_period_ends_at"])

        with patch("django.utils.timezone.now", return_value=datetime(2026, 10, 11, 1, 15, tzinfo=EAT)), \
             patch("notifications.services.dispatcher.NotificationDispatcher.trigger") as trigger:
            send_overdue_final_notice.apply()

        trigger.assert_called_once()
        kwargs = trigger.call_args.kwargs
        self.assertEqual(kwargs["event"], "payment_final_reminder")
        self.assertEqual(kwargs["context"]["pay_by"], "11 Oct 2026")


class TenantPaymentFlowTests(_BillingCase):
    """Pending invoice on the tenant's Billing page → pay 1 or N months →
    invoice marked paid and next due date moved forward by N months.
    Paystack is for lenders outside Kenya (Kenyan ones pay by M-Pesa —
    billing/tests_mpesa.py), so these run as a non-Kenyan lender, billed in
    USD at the plans' USD prices."""

    def setUp(self):
        super().setUp()
        outside_kenya = patch("billing.mpesa.pays_with_mpesa", return_value=False)
        outside_kenya.start()
        self.addCleanup(outside_kenya.stop)
        for plan in (self.monthly, self.yearly):
            plan.monthly_price_usd, plan.yearly_price_usd = Decimal("39"), Decimal("390")
            plan.save(update_fields=["monthly_price_usd", "yearly_price_usd"])
        from django_tenants.utils import schema_context
        from rest_framework_simplejwt.tokens import RefreshToken
        from tenant_accounts.models.tenant_user import TenantUser

        with schema_context(self.tenant.schema_name):
            admin = TenantUser.objects.create_business_admin(
                first_name="Pay", last_name="Admin", phone_number="+254700000095",
                email="pay.admin@example.com", password="TestPass123!",
            )
            refresh = RefreshToken.for_user(admin.user)
            refresh["schema"] = self.tenant.schema_name
            self.token = str(refresh.access_token)

    def _api(self, method, path, data=None):
        from django.test import Client as HttpClient
        headers = {"HTTP_AUTHORIZATION": f"Bearer {self.token}",
                   "HTTP_X_TENANT": self.tenant.schema_name, "HTTP_HOST": "localhost"}
        http = HttpClient()
        if method == "get":
            res = http.get(path, **headers)
        else:
            res = http.post(path, data=data, content_type="application/json", **headers)
        connection.set_schema_to_public()   # the request left the connection on the tenant
        return res

    def _invoices(self):
        res = self._api("get", "/api/v1/billing/invoices/")
        self.assertEqual(res.status_code, 200, res.content)
        return res.json()["data"]

    def _pay(self, months, invoice_id):
        from billing.services import PlatformPaystackService
        from billing.tasks import process_paystack_event

        with patch.object(PlatformPaystackService, "initialize_transaction",
                          side_effect=lambda **kw: {"status": True, "data": {
                              "reference": kw["reference"], "authorization_url": "https://paystack.test/checkout"}}):
            res = self._api("post", "/api/v1/billing/renew/paystack/", {
                "months": months, "email": "pay.admin@example.com",
                "callback_url": "https://tenant.test/billing", "invoice_id": invoice_id,
            })
        self.assertEqual(res.status_code, 201, res.content)
        reference = res.json()["data"]["reference"]
        # Paystack confirms (webhook or status poll) → reconcile.
        with patch("notifications.services.dispatcher.NotificationDispatcher.trigger"):
            process_paystack_event.apply(args=[reference, {"status": "success", "id": 99}])

    def _open_invoice_seven_days_out(self):
        from billing.tasks import generate_upcoming_invoices
        sub = self._subscribe(7)
        generate_upcoming_invoices.apply()
        [pending] = self._invoices()
        self.assertEqual(pending["status"], "Pending")
        self.assertEqual(pending["due_date"], str(sub.next_billing_date))
        self.assertEqual(pending["billing_period_months"], 1)
        return sub, pending

    def test_pay_one_month(self):
        from dateutil.relativedelta import relativedelta
        from invoicing.models import Invoice

        sub, pending = self._open_invoice_seven_days_out()
        old_due = sub.next_billing_date
        self._pay(1, pending["id"])

        sub.refresh_from_db()
        self.assertEqual(sub.next_billing_date, old_due + relativedelta(months=1))
        [paid] = self._invoices()
        self.assertEqual(paid["id"], pending["id"])
        self.assertEqual(paid["status"], "Paid")
        self.assertEqual(Decimal(paid["amount_due"]), Decimal("39"))
        self.assertEqual(paid["currency"], "USD")
        self.assertFalse(Invoice.objects.filter(client=self.client_obj, is_paid=False).exists())

    def test_pay_three_months_updates_same_invoice(self):
        from dateutil.relativedelta import relativedelta

        sub, pending = self._open_invoice_seven_days_out()
        old_due = sub.next_billing_date
        self._pay(3, pending["id"])

        sub.refresh_from_db()
        self.assertEqual(sub.next_billing_date, old_due + relativedelta(months=3))
        [paid] = self._invoices()
        self.assertEqual(paid["id"], pending["id"])            # same invoice, updated
        self.assertEqual(paid["status"], "Paid")
        self.assertEqual(Decimal(paid["amount_due"]), Decimal("117"))
        self.assertEqual(paid["billing_period_months"], 3)

    def test_yearly_plan_twelve_months_charged_yearly_price(self):
        from billing.tasks import generate_upcoming_invoices
        from invoicing.models import Invoice

        self._subscribe(7, plan=self.yearly)
        generate_upcoming_invoices.apply()
        [pending] = self._invoices()
        self.assertEqual(pending["billing_period_months"], 12)
        self._pay(12, pending["id"])
        self.assertEqual(Invoice.objects.get(pk=pending["id"]).amount_due, Decimal("390"))

    def _pay_with_due(self, days_from_today, months=1, trial=False):
        """Subscription due `days_from_today` (negative = overdue), pay now,
        return (old_due, new_due)."""
        from invoicing.models import Invoice

        sub = self._subscribe(days_from_today)
        if trial:
            sub.is_trial = True
            sub.save(update_fields=["is_trial"])
        invoice = Invoice.objects.create(client=self.client_obj, subscription=sub,
                                         amount_due=Decimal("5000"), due_date=sub.next_billing_date)
        old_due = sub.next_billing_date
        self._pay(months, invoice.pk)
        sub.refresh_from_db()
        return old_due, sub.next_billing_date

    def test_billing_date_kept_when_paying_early_or_in_grace(self):
        from dateutil.relativedelta import relativedelta

        for days in (5, 0, -1, -3, -5):     # early, due today, grace days 1..5
            with self.subTest(days=days):
                old_due, new_due = self._pay_with_due(days)
                self.assertEqual(new_due, old_due + relativedelta(months=1))

    def test_late_multi_month_payment_keeps_billing_date(self):
        from dateutil.relativedelta import relativedelta

        old_due, new_due = self._pay_with_due(-3, months=3)
        self.assertEqual(new_due, old_due + relativedelta(months=3))

    def test_fresh_cycle_after_lock_or_expired_trial(self):
        from dateutil.relativedelta import relativedelta

        for label, days, trial in (("locked after grace", -6, False), ("expired trial", -2, True)):
            with self.subTest(label):
                _, new_due = self._pay_with_due(days, trial=trial)
                self.assertEqual(new_due, self.today + relativedelta(months=1))

    def test_unpaid_invoice_shows_overdue_after_due_date(self):
        from invoicing.models import Invoice

        sub = self._subscribe(-1)
        Invoice.objects.create(client=self.client_obj, subscription=sub,
                               amount_due=Decimal("5000"), due_date=self.today + timedelta(days=3))
        Invoice.objects.filter(subscription=sub).update(due_date=sub.next_billing_date)  # stored as Pending
        [row] = self._invoices()
        self.assertEqual(row["status"], "Overdue")


class MessageWordingTests(_MigratedTenantTestCase):

    CONTEXT = {
        "client_name": "Jane Doe", "first_name": "Jane", "organization_name": "Sycamore",
        "amount_due": "5,000.00", "invoice_number": "INV-TEST", "due_date": "06 Oct 2026",
        "pay_by": "11 Oct 2026", "grace_days": 5, "account_number": "ACC1",
    }

    def test_three_messages_render_friendly_single_sms(self):
        from notifications.template_map import TEMPLATE_MAP

        expected = {
            "billing_reminder": "is ready",
            "payment_due_today": "due today",
            "payment_final_reminder": "last reminder",
        }
        for event, phrase in expected.items():
            with self.subTest(event=event):
                cfg = TEMPLATE_MAP[event]
                sms = render_to_string(cfg["sms_template"], self.CONTEXT).strip()
                email = render_to_string(cfg["email_template"], self.CONTEXT)
                self.assertIn(phrase, sms.lower())
                self.assertIn("Thank you", sms)
                self.assertLessEqual(len(sms), 160, sms)   # one SMS segment
                self.assertIn("5,000.00", email)
                self.assertNotIn("{{", sms + email)
