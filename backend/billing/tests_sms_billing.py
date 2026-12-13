"""SMS sent on LendPoint's account billed on the client's invoice (billing.sms_billing)."""
from decimal import Decimal
from unittest.mock import patch

from django_tenants.utils import schema_context

from billing import sms_billing
from subscriptions.tests_billing_reminders import _BillingCase

D = Decimal


class SMSBillingTests(_BillingCase):

    def setUp(self):
        super().setUp()
        from clients.models import PlatformSMSUsage
        PlatformSMSUsage.objects.filter(client=self.client_obj).delete()
        self.client_obj.trial_ends_at = None
        self.client_obj.sms_rate = None
        self.client_obj.sms_billing = "auto"
        self.client_obj.save()

    def _use(self, units, period="2026-11", free=0):
        from clients.models import PlatformSMSUsage
        PlatformSMSUsage.objects.update_or_create(
            client=self.client_obj, period=period, defaults={"units": units, "free_units": free})

    def _renewal(self):
        from billing.tasks import generate_upcoming_invoices
        from invoicing.models import Invoice
        generate_upcoming_invoices.apply()
        return Invoice.objects.get(client=self.client_obj)

    def test_renewal_invoice_carries_the_sms_once(self):
        from invoicing.utils.generate_invoice_pdf import render_invoice_pdf  # noqa: F401 (imports cleanly)
        self._subscribe(5)
        self._use(1240)
        inv = self._renewal()
        self.assertEqual(inv.amount_due, D("5868.00"))
        self.assertEqual([li["amount"] for li in inv.line_items], ["5000.00", "868.00"])
        self.assertEqual(inv.line_items[1]["detail"], "1,240 SMS × KES 0.70")
        self.assertEqual(self._renewal().amount_due, D("5868.00"))
        self.assertEqual(sms_billing.unbilled(self.client_obj), [])
        self._use(1250)
        self.assertEqual(sms_billing.unbilled(self.client_obj), [("2026-11", 10)])

    def test_past_and_trial_sms_are_free_and_rate_is_per_client(self):
        self.client_obj.sms_rate = D("1.00")
        self.client_obj.save()
        self._subscribe(5)
        self._use(50, period="trial")
        self._use(400, free=300)
        self.assertEqual(self._renewal().amount_due, D("5100.00"))

    def test_trial_and_usd_clients_are_not_billed(self):
        sub = self._subscribe(5)
        self._use(1000)
        with patch("billing.mpesa.billing_currency", return_value="USD"):
            self.assertFalse(sms_billing.is_billable(self.client_obj))
        sub.is_trial = True
        sub.save()
        from clients.models import Client
        self.assertFalse(sms_billing.is_billable(Client.objects.get(pk=self.client_obj.pk)))

    def test_paying_or_repricing_keeps_the_sms(self):
        from billing.checkout import renewal_invoice
        from billing.plan_change import cancel_scheduled_change, schedule_downgrade
        sub = self._subscribe(5)
        self._use(1000)
        inv = self._renewal()
        self.assertEqual(renewal_invoice(self.client_obj, 1).amount_due, D("5700.00"))
        self.assertEqual(renewal_invoice(self.client_obj, 1, inv.pk).pk, inv.pk)
        self.monthly.__class__.objects.filter(pk=self.yearly.pk).update(
            monthly_price=D("3000"), billing_cycle="monthly")
        self.yearly.refresh_from_db()
        schedule_downgrade(sub, self.yearly)
        inv.refresh_from_db()
        self.assertEqual(inv.amount_due, D("3700.00"))
        self.assertEqual(sum(D(li["amount"]) for li in inv.line_items), inv.amount_due)
        cancel_scheduled_change(sub)
        inv.refresh_from_db()
        self.assertEqual(inv.amount_due, D("5700.00"))

    def test_a_second_checkout_takes_the_sms_over(self):
        from billing.checkout import subscribe_invoice
        self._subscribe(-10)
        self._use(1000)
        first = subscribe_invoice(self.client_obj, self.monthly)
        second = subscribe_invoice(self.client_obj, self.monthly)
        first.refresh_from_db()
        self.assertEqual((first.amount_due, first.line_items), (D("5000.00"), []))
        self.assertEqual(second.amount_due, D("5700.00"))

    def test_deleted_invoice_makes_the_sms_unbilled_again(self):
        self._subscribe(5)
        self._use(1000)
        self._renewal().delete()
        self.assertEqual(sms_billing.unbilled(self.client_obj), [("2026-11", 1000)])

    def test_prepaid_client_gets_an_sms_only_invoice(self):
        from billing.mpesa import _invoice_for
        from billing.tasks import bill_sms_for_prepaid_clients
        from billing.services import apply_invoice_payment
        from invoicing.models import Invoice
        sub = self._subscribe(90)
        self._use(1000)
        bill_sms_for_prepaid_clients()
        bill_sms_for_prepaid_clients()
        inv = Invoice.objects.get(client=self.client_obj)
        self.assertEqual((inv.amount_due, inv.billing_period_months), (D("700.00"), 0))
        # A month's renewal by paybill isn't swallowed by the SMS bill.
        self.assertEqual(_invoice_for(self.client_obj, D("700")).pk, inv.pk)
        self.assertEqual(_invoice_for(self.client_obj, D("5000")).billing_period_months, 1)
        # Paying it moves no dates and doesn't unlock a suspended workspace.
        self.client_obj.status = self.client_obj.Status.SUSPENDED
        self.client_obj.is_active = False
        self.client_obj.save()
        due = sub.next_billing_date
        apply_invoice_payment(Invoice.objects.get(pk=inv.pk), method="M-Pesa", reference="X")
        sub.refresh_from_db()
        self.client_obj.refresh_from_db()
        self.assertEqual(sub.next_billing_date, due)
        self.assertEqual(self.client_obj.status, self.client_obj.Status.SUSPENDED)

    def test_usage_the_client_sees(self):
        from clients.models import Client
        from clients.services.platform_sms import allowance_for
        self._subscribe(5)
        self._use(1000, period="2026-01")
        inv = self._renewal()
        client = Client.objects.get(pk=self.client_obj.pk)
        period = allowance_for(client).period
        self._use(10, period=period)
        u = sms_billing.usage(client)
        self.assertEqual((u["used"], u["limit"], u["trial"]), (10, 500, False))
        self.assertEqual([(h["period"], h["sent"], h["cost"], h["unbilled_units"]) for h in u["history"]],
                         [(period, 10, "7.00", 10), ("2026-01", 1000, "700.00", 0)])
        self.assertEqual(u["history"][1]["invoices"], [{"id": inv.pk, "number": inv.invoice_number, "paid": False}])

    def test_login_code_survives_a_refused_sender_id(self):
        from types import SimpleNamespace
        from clients.models import Client
        from notifications.services.sms_service import SMSService
        self._subscribe(20)
        Client.objects.filter(pk=self.client_obj.pk).update(sms_billing="monthly", sms_sender_id="NOTOK")
        cfg = lambda *_: SimpleNamespace(provider_name="brilio", api_endpoint="https://p.test", api_key="P",  # noqa: E731
                                         username="", sender_id="SHARED")
        def gateway(*args):
            if args[5] == "NOTOK":
                raise RuntimeError("403 sender ID not approved")
            return {"transaction_id": "1"}
        with schema_context(self.client_obj.schema_name), patch.object(SMSService, "_get_system_config", cfg), \
                patch.object(SMSService, "_dispatch", side_effect=gateway):
            self.assertTrue(SMSService().send_raw("0712345678", "Code 1234", essential=True))
            with self.assertRaises(RuntimeError):
                SMSService().send_raw("0712345678", "Reminder")
        from clients.models import PlatformSMSUsage
        self.assertEqual(PlatformSMSUsage.objects.get(client=self.client_obj).units, 1)

    def test_long_messages_are_billed_per_part(self):
        """160 characters = 1 SMS, then 153 a part; 70 / 67 with any special character, as Intouch bills."""
        from types import SimpleNamespace
        from clients.models import PlatformSMSUsage
        from notifications.services.sms_service import SMSService
        self._subscribe(5)
        cfg = lambda *_: SimpleNamespace(provider_name="brilio", api_endpoint="https://p.test", api_key="P",  # noqa: E731
                                         username="", sender_id="SHARED")
        cases = [("a", 160, 1), ("a", 161, 2), ("a", 306, 2), ("a", 307, 3), ("a", 460, 4),
                 ("’", 70, 1), ("’", 71, 2), ("’", 134, 2), ("’", 135, 3), ("{", 81, 2)]
        total = 0
        with patch.object(SMSService, "_get_system_config", cfg), patch.object(SMSService, "_dispatch", return_value={}):
            for char, length, parts in cases:
                with schema_context(self.client_obj.schema_name):
                    SMSService().send_raw("0712345678", char * length)
                total += parts
                with self.subTest(char=char, length=length):
                    self.assertEqual(PlatformSMSUsage.objects.get(client=self.client_obj).units, total)
        self.assertEqual(self._renewal().amount_due, D("5000") + D("0.70") * total)

    def test_modes_choose_the_account_and_sender(self):
        from types import SimpleNamespace
        from integrations.models.sms_configs import SMSConfig
        from clients.models import Client
        from notifications.services.sms_service import SMSService

        platform = lambda *_: SimpleNamespace(provider_name="brilio", api_endpoint="https://p.test", api_key="P",  # noqa: E731
                                              username="", sender_id="SHARED")
        self._subscribe(20)

        def send(mode):
            Client.objects.filter(pk=self.client_obj.pk).update(sms_billing=mode, sms_sender_id="MYNAME")
            with schema_context(self.client_obj.schema_name), \
                    patch.object(SMSService, "_get_system_config", platform), \
                    patch.object(SMSService, "_dispatch", return_value={}) as gw:
                SMSService().send_raw("0712345678", "hi")
            return gw.call_args.args[4:6]

        self.assertEqual(send("auto"), ("P", "MYNAME"))
        from clients.services.platform_sms import PlatformSMSLimitReached
        with self.assertRaises(PlatformSMSLimitReached):
            send("wallet")
        with schema_context(self.client_obj.schema_name):
            SMSConfig.objects.create(tenant=self.client_obj, provider_name="brilio", api_endpoint="https://x.test",
                                     api_key="OWN", username="u", sender_id="OWNID")
        self.assertEqual(send("auto"), ("OWN", "OWNID"))
        self.assertEqual(send("wallet"), ("OWN", "OWNID"))
        self.assertEqual(send("monthly"), ("P", "MYNAME"))
