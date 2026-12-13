"""
M-Pesa billing for Kenyan lenders (billing/mpesa.py): an STK prompt's result
and a paybill payment forwarded by Brilio both settle through
settle_mpesa_payment — once per M-Pesa receipt, whichever lands first.
"""
import hashlib
import hmac
import json
from decimal import Decimal
from unittest.mock import patch

from django.db import connection
from django.test import RequestFactory, override_settings

from subscriptions.tests_billing_reminders import _BillingCase

SECRET = "test-forward-secret"


class MpesaBillingTests(_BillingCase):

    def setUp(self):
        super().setUp()
        self.enterContext(override_settings(PLATFORM_C2B_FORWARD_SECRET=SECRET))
        from invoicing.models import Invoice

        self.sub = self._subscribe(3)
        self.invoice = Invoice.objects.create(
            client=self.client_obj, subscription=self.sub, invoice_type="Regular",
            amount_due=Decimal("5000.00"), due_date=self.sub.next_billing_date, billing_period_months=1,
        )
        self.account = self.client_obj.account_number
        notify = patch("notifications.services.dispatcher.NotificationDispatcher.trigger")
        confirm = patch("billing.tasks.send_payment_confirmation.delay")
        self.trigger, self.confirm = notify.start(), confirm.start()
        self.addCleanup(notify.stop)
        self.addCleanup(confirm.stop)

    # ── helpers ──────────────────────────────────────────────────────────────
    def _stk_txn(self, checkout="ws_CO_1"):
        from billing.models import BillingSTKTransaction
        return BillingSTKTransaction.objects.create(
            client=self.client_obj, invoice=self.invoice, phone_number="254712345678",
            amount=self.invoice.amount_due, checkout_request_id=checkout, status=BillingSTKTransaction.PROCESSING,
        )

    def _stk_callback(self, checkout="ws_CO_1", receipt="TKA1B2C3D4", amount=5000, code=0):
        from billing.api.views.mpesa_views import BillingSTKCallbackView
        items = [{"Name": "Amount", "Value": amount}, {"Name": "MpesaReceiptNumber", "Value": receipt},
                 {"Name": "PhoneNumber", "Value": 254712345678}]
        body = {"Body": {"stkCallback": {"CheckoutRequestID": checkout, "ResultCode": code, "ResultDesc": "ok",
                                         "CallbackMetadata": {"Item": items}}}}
        req = RequestFactory().post("/integrations/billing-mpesa/stk-callback/", json.dumps(body),
                                    content_type="application/json")
        with self.captureOnCommitCallbacks(execute=True):
            res = BillingSTKCallbackView.as_view()(req)
        connection.set_schema_to_public()
        return res

    def _c2b(self, receipt="TKA1B2C3D4", amount="5000.00", ref=None, secret=SECRET):
        from billing.api.views.mpesa_views import BillingC2BForwardView
        raw = json.dumps({"TransID": receipt, "TransAmount": amount, "BillRefNumber": ref or self.account,
                          "MSISDN": "2547***678", "FirstName": "JANE"}).encode()
        sig = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
        req = RequestFactory().post("/integrations/billing-mpesa/c2b/", raw, content_type="application/json",
                                    HTTP_X_FORWARD_SIGNATURE=sig)
        with self.captureOnCommitCallbacks(execute=True):
            res = BillingC2BForwardView.as_view()(req)
        connection.set_schema_to_public()
        return res

    def _refresh(self):
        self.invoice.refresh_from_db()
        self.sub.refresh_from_db()

    # ── tests ────────────────────────────────────────────────────────────────
    def test_stk_then_paybill_confirmation_applies_once(self):
        from dateutil.relativedelta import relativedelta
        due = self.sub.next_billing_date
        self._stk_txn()

        self._stk_callback()
        self._refresh()
        self.assertTrue(self.invoice.is_paid)
        self.assertEqual(self.invoice.payment_method, "M-Pesa")
        self.assertEqual(self.invoice.payment_reference, "TKA1B2C3D4")
        self.assertEqual(self.sub.next_billing_date, due + relativedelta(months=1))

        res = self._c2b()
        self.assertEqual(json.loads(res.content)["status"], "DUPLICATE")
        self._refresh()
        self.assertEqual(self.sub.next_billing_date, due + relativedelta(months=1))  # not advanced twice
        self.confirm.assert_called_once()

    def test_paybill_confirmation_before_stk_callback_applies_once(self):
        from billing.models import BillingSTKTransaction
        txn = self._stk_txn()

        self.assertEqual(json.loads(self._c2b().content)["status"], "APPLIED")
        self._refresh()
        self.assertTrue(self.invoice.is_paid)

        self._stk_callback()
        txn.refresh_from_db()
        self.assertEqual(txn.status, BillingSTKTransaction.COMPLETED)
        self.confirm.assert_called_once()

    def test_failed_prompt_marks_failed_and_leaves_invoice_unpaid(self):
        from billing.models import BillingSTKTransaction
        txn = self._stk_txn()
        self._stk_callback(code=1032)
        txn.refresh_from_db()
        self._refresh()
        self.assertEqual(txn.status, BillingSTKTransaction.FAILED)
        self.assertFalse(self.invoice.is_paid)

    def test_forward_with_bad_signature_is_rejected(self):
        res = self._c2b(secret="wrong")
        self.assertEqual(res.status_code, 403)
        self._refresh()
        self.assertFalse(self.invoice.is_paid)

    def test_typed_account_number_is_normalised(self):
        ref = f"{self.account[:3].lower()} {self.account[3:6]}{self.account[6:].lower()}"
        self.assertEqual(json.loads(self._c2b(ref=ref).content)["status"], "APPLIED")

    def test_unknown_account_is_recorded_unmatched_and_alerts_admin(self):
        from billing.models import MpesaBillingPayment
        res = self._c2b(ref="ACC000Z" if self.account != "ACC000Z" else "ACC001Z")
        self.assertEqual(json.loads(res.content)["status"], MpesaBillingPayment.UNMATCHED)
        self._refresh()
        self.assertFalse(self.invoice.is_paid)
        self.trigger.assert_called()

    def test_part_payments_add_up_and_pay_the_invoice(self):
        from billing.models import MpesaBillingPayment
        due = self.sub.next_billing_date
        with patch("billing.tasks.send_part_payment_confirmation.delay") as part:
            res = self._c2b(receipt="TKPART0001", amount="3000")
        self.assertEqual(json.loads(res.content)["status"], MpesaBillingPayment.PART_PAID)
        self._refresh()
        self.assertFalse(self.invoice.is_paid)
        self.assertEqual(self.invoice.amount_paid, Decimal("3000"))
        self.assertEqual(self.invoice.balance_due, Decimal("2000"))
        self.assertTrue(self.invoice.is_part_paid)
        self.assertEqual(self.sub.next_billing_date, due)          # not extended until paid in full
        part.assert_called_once()
        self.assertEqual(part.call_args.kwargs["amount"], "3000.00")
        self.confirm.assert_not_called()

        res = self._c2b(receipt="TKPART0002", amount="2000")
        self.assertEqual(json.loads(res.content)["status"], MpesaBillingPayment.APPLIED)
        self._refresh()
        self.assertTrue(self.invoice.is_paid)
        self.assertEqual(self.invoice.amount_paid, Decimal("5000"))
        self.assertEqual(self.invoice.balance_due, Decimal("0"))
        self.assertGreater(self.sub.next_billing_date, due)
        self.confirm.assert_called_once()
        self.assertEqual(self.confirm.call_args.kwargs["amount"], "2000.00")

    def test_part_payment_by_prompt_for_a_chosen_amount(self):
        from billing.models import MpesaBillingPayment
        txn = self._stk_txn()
        txn.amount = Decimal("1500")
        txn.save(update_fields=["amount"])
        with patch("billing.tasks.send_part_payment_confirmation.delay"):
            self._stk_callback(amount=1500)
        self._refresh()
        self.assertEqual(MpesaBillingPayment.objects.get(receipt="TKA1B2C3D4").status, MpesaBillingPayment.PART_PAID)
        self.assertEqual(self.invoice.balance_due, Decimal("3500"))
        self.assertFalse(self.invoice.is_paid)

    def test_prompt_is_always_for_the_full_balance(self):
        """Subscriptions are paid in full: a smaller amount asked for is ignored."""
        from rest_framework.test import APIRequestFactory
        from billing.api.views.mpesa_views import BillingInvoiceMpesaView
        from billing.mpesa import PlatformMpesaService
        req = APIRequestFactory().post(f"/billing/invoices/{self.invoice.pk}/mpesa/",
                                       {"phone_number": "0712345678", "amount": "1000"}, format="json")
        req.tenant = self.client_obj
        ok = {"ResponseCode": "0", "CheckoutRequestID": "ws_CO_full"}
        with patch.object(BillingInvoiceMpesaView, "permission_classes", []), \
             patch.object(PlatformMpesaService, "is_configured", return_value=True), \
             patch.object(PlatformMpesaService, "stk_push", return_value=("254712345678", ok)) as push:
            res = BillingInvoiceMpesaView.as_view()(req, pk=self.invoice.pk)
        connection.set_schema_to_public()
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(push.call_args.kwargs["amount"], Decimal("5000"))

    def test_itemised_or_part_paid_invoice_is_not_repriced_at_checkout(self):
        from billing.checkout import renewal_invoice
        self.invoice.line_items = [{"description": "Plan", "amount": "3000"}, {"description": "Onboarding", "amount": "2000"}]
        self.invoice.save(update_fields=["line_items"])
        self.assertEqual(renewal_invoice(self.client_obj, months=3, invoice_id=self.invoice.pk).amount_due,
                         Decimal("5000"))
        self.invoice.line_items = []
        self.invoice.amount_paid = Decimal("1000")
        self.invoice.save(update_fields=["line_items", "amount_paid"])
        self.assertEqual(renewal_invoice(self.client_obj, months=3, invoice_id=self.invoice.pk).amount_due,
                         Decimal("5000"))

    def test_paybill_with_no_open_invoice_pays_whole_months_ahead(self):
        from dateutil.relativedelta import relativedelta
        from invoicing.models import Invoice
        self.invoice.delete()
        due = self.sub.next_billing_date

        res = self._c2b(amount="10000")
        self.assertEqual(json.loads(res.content)["status"], "APPLIED")
        paid = Invoice.objects.get(client=self.client_obj, is_paid=True)
        self.assertEqual(paid.billing_period_months, 2)
        self.sub.refresh_from_db()
        self.assertEqual(self.sub.next_billing_date, due + relativedelta(months=2))


    # Need this class's subscription (self.sub) and C2B helper.
    def test_paying_plan_invoice_keeps_a_separate_one_off_charge(self):
        """A fee billed on its own (months 0, no plan) isn't deleted as 'superseded', and paying it moves no dates."""
        from invoicing.models import Invoice
        fee = Invoice.objects.create(client=self.client_obj, subscription=self.sub, invoice_type="Regular",
                                     amount_due=Decimal("8000"), billing_period_months=0,
                                     invoice_description="Migration & onboarding")
        self._c2b(receipt="TKPLAN0001", amount="5000")      # pays the plan invoice
        self.assertTrue(Invoice.objects.filter(pk=fee.pk, is_paid=False).exists())
        self.sub.refresh_from_db()
        due = self.sub.next_billing_date
        from billing.services import apply_invoice_payment
        apply_invoice_payment(fee, method="M-Pesa", reference="TKFEE00001")
        self.sub.refresh_from_db()
        self.assertEqual(self.sub.next_billing_date, due)

    def test_one_off_invoice_reminded_on_due_date_and_3_days_after_only(self):
        from datetime import timedelta
        from django.utils import timezone
        from invoicing.models import Invoice
        from billing.tasks import send_one_off_invoice_reminders
        today = timezone.localdate()
        fee = Invoice.objects.create(client=self.client_obj, subscription=self.sub, invoice_type="Regular",
                                     amount_due=Decimal("8000"), billing_period_months=0, due_date=today)
        with patch("billing.tasks.send_billing_reminder.delay") as remind:
            send_one_off_invoice_reminders()
            remind.assert_called_once_with(self.client_obj.id, fee.pk)
            fee.due_date = today + timedelta(days=5)          # not due yet: nothing sent
            fee.save(update_fields=["due_date"])
            remind.reset_mock(); send_one_off_invoice_reminders(); remind.assert_not_called()
            fee.due_date = today - timedelta(days=3)           # 3 days overdue: reminded again
            fee.save(update_fields=["due_date"])
            send_one_off_invoice_reminders(); remind.assert_called_once()
            fee.is_paid = True                                  # paid: never
            fee.save()
            remind.reset_mock(); send_one_off_invoice_reminders(); remind.assert_not_called()


class AccountRefTests(_BillingCase):
    def test_normalize(self):
        from billing.mpesa import normalize_account_ref
        self.assertEqual(normalize_account_ref("acc 281q"), "ACC281Q")
        self.assertEqual(normalize_account_ref("ACC-281Q"), "ACC281Q")
        self.assertIsNone(normalize_account_ref("BRL0029"))
        self.assertIsNone(normalize_account_ref(""))


class RenewalPricingTests(_BillingCase):
    """A trial's invoice for the plan it chose keeps that plan's price when the months change."""

    def test_trial_invoice_keeps_chosen_plan_price(self):
        from billing.checkout import CheckoutError, renewal_invoice
        from invoicing.models import Invoice
        from subscriptions.models.subscription_plans import SubscriptionPlan

        trial = SubscriptionPlan.objects.create(name="Reminder Trial", monthly_price=0, yearly_price=0,
                                                billing_cycle="monthly")
        sub = self._subscribe(5, plan=trial)
        sub.is_trial = True
        sub.save(update_fields=["is_trial"])
        chosen = Invoice.objects.create(client=self.client_obj, subscription=sub, invoice_type="Regular",
                                        amount_due=Decimal("5000"), billing_period_months=1, target_plan=self.monthly)

        invoice = renewal_invoice(self.client_obj, months=3, invoice_id=chosen.pk)
        self.assertEqual(invoice.amount_due, Decimal("15000"))
        self.assertEqual(invoice.target_plan, self.monthly)

        chosen.delete()
        with self.assertRaises(CheckoutError):
            renewal_invoice(self.client_obj, months=1)  # nothing to pay for on a free trial plan
