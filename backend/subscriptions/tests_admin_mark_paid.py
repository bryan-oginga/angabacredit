# subscriptions/tests_admin_mark_paid.py
"""
Platform admin reconciles a payment made outside Paystack (M-Pesa Send
Money, bank transfer): invoice marked paid — optionally at a different
amount — billing date advanced, workspace unlocked, client sent an email
receipt + SMS. Tenant users must not be able to reach this endpoint.
"""
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.db import connection
from django.template.loader import render_to_string

from subscriptions.tests_billing_reminders import _BillingCase


class AdminMarkPaidTests(_BillingCase):

    def setUp(self):
        super().setUp()
        from django.contrib.auth import get_user_model
        from invoicing.models import Invoice

        self.sub = self._subscribe(-2)   # 2 days overdue, inside grace
        self.invoice = Invoice.objects.create(
            client=self.client_obj, subscription=self.sub, invoice_type="Regular",
            amount_due=Decimal("5000.00"), due_date=self.sub.next_billing_date,
            invoice_description="Reminder Monthly — upcoming renewal",
        )
        self.platform_admin = get_user_model().objects.create_superuser(
            email="platform.admin@example.com", password="TestPass123!",
        )

    def _patch(self, user, data):
        from rest_framework.test import APIRequestFactory, force_authenticate
        from clients.api.views.subscription_views import ClientInvoiceMarkPaidView

        request = APIRequestFactory().patch(
            f"/api/v1/clients/{self.client_obj.pk}/invoices/{self.invoice.pk}/paid/", data, format="json",
        )
        force_authenticate(request, user=user)
        with patch("billing.tasks.send_payment_confirmation.delay") as delay, \
             self.captureOnCommitCallbacks(execute=True):
            res = ClientInvoiceMarkPaidView.as_view()(request, id=self.client_obj.pk, invoice_id=self.invoice.pk)
        connection.set_schema_to_public()
        return res, delay

    def test_amount_override_advances_billing_and_notifies(self):
        from dateutil.relativedelta import relativedelta

        due = self.sub.next_billing_date
        self.client_obj.grace_period_ends_at = self.client_obj.created_at + timedelta(days=99)
        self.client_obj.save(update_fields=["grace_period_ends_at"])

        res, delay = self._patch(self.platform_admin, {
            "payment_method": "M-Pesa", "payment_reference": "QJX123", "amount": "4000",
        })

        self.assertEqual(res.status_code, 200, res.data)
        self.invoice.refresh_from_db(); self.sub.refresh_from_db(); self.client_obj.refresh_from_db()
        self.assertTrue(self.invoice.is_paid)
        self.assertEqual(self.invoice.status, "Paid")
        self.assertEqual(self.invoice.amount_due, Decimal("4000.00"))
        self.assertEqual(self.invoice.payment_reference, "QJX123")
        # Paid within grace → billing date stays anchored to the original due date.
        self.assertEqual(self.sub.next_billing_date, due + relativedelta(months=1))
        self.assertIsNone(self.client_obj.grace_period_ends_at)
        delay.assert_called_once_with(self.invoice.pk)

    def test_notify_false_sends_nothing(self):
        res, delay = self._patch(self.platform_admin, {"payment_method": "Bank Transfer", "notify": False})
        self.assertEqual(res.status_code, 200, res.data)
        delay.assert_not_called()

    def test_rejects_bad_amount_and_double_payment(self):
        res, _ = self._patch(self.platform_admin, {"amount": "abc"})
        self.assertEqual(res.status_code, 400)
        self._patch(self.platform_admin, {"payment_method": "M-Pesa"})
        res, _ = self._patch(self.platform_admin, {"payment_method": "M-Pesa"})
        self.assertEqual(res.status_code, 400)

    def test_suspended_workspace_is_reactivated(self):
        from clients.models.client import Client
        Client.objects.filter(pk=self.client_obj.pk).update(status=Client.Status.SUSPENDED, is_active=False)

        res, _ = self._patch(self.platform_admin, {"payment_method": "M-Pesa"})

        self.assertEqual(res.status_code, 200, res.data)
        self.client_obj.refresh_from_db()
        self.assertEqual(self.client_obj.status, Client.Status.ACTIVE)
        self.assertTrue(self.client_obj.is_active)

    def test_tenant_user_cannot_mark_own_invoice_paid(self):
        from django_tenants.utils import schema_context
        from tenant_accounts.models.tenant_user import TenantUser

        with schema_context(self.tenant.schema_name):
            tenant_admin = TenantUser.objects.create_business_admin(
                first_name="Sneaky", last_name="Admin", phone_number="+254700000096",
                email="sneaky.admin@example.com", password="TestPass123!",
            )
        res, delay = self._patch(tenant_admin.user, {"payment_method": "M-Pesa"})

        self.assertEqual(res.status_code, 403)
        self.invoice.refresh_from_db()
        self.assertFalse(self.invoice.is_paid)
        delay.assert_not_called()

    def test_confirmation_sends_receipt_pdf_email_and_sms(self):
        from billing.services import apply_invoice_payment
        from billing.tasks import send_payment_confirmation

        apply_invoice_payment(self.invoice, method="M-Pesa", reference="QJX123", amount=Decimal("4000"))
        with patch("notifications.services.dispatcher.NotificationDispatcher.trigger") as trigger:
            send_payment_confirmation.apply(args=[self.invoice.pk])

        kwargs = trigger.call_args.kwargs
        self.assertEqual(kwargs["event"], "payment_received")
        ctx = kwargs["context"]
        self.assertEqual(ctx["amount"], "4,000.00")
        self.sub.refresh_from_db()
        self.assertEqual(ctx["paid_until"], self.sub.next_billing_date.strftime("%d %b %Y"))
        [(name, pdf, mime)] = kwargs["attachments"]
        self.assertEqual(mime, "application/pdf")
        self.assertTrue(pdf.startswith(b"%PDF"))

        sms = render_to_string("shared/sms/payment_received.txt", ctx).strip()
        self.assertIn("4,000.00", sms)
        self.assertIn(ctx["paid_until"], sms)
        self.assertLessEqual(len(sms), 160, sms)
        self.assertNotIn("{{", sms)


class InvoicePdfContentTests(_BillingCase):

    def test_paid_invoice_pdf_says_paid_and_is_branded(self):
        from django.conf import settings
        from invoicing.models import Invoice
        from invoicing.utils.generate_invoice_pdf import invoice_pdf_context

        sub = self._subscribe(10)
        inv = Invoice.objects.create(
            client=self.client_obj, subscription=sub, invoice_type="Regular",
            amount_due=Decimal("4000.00"), due_date=sub.next_billing_date,
            is_paid=True, payment_method="M-Pesa", payment_reference="QJX123",
        )
        ctx = invoice_pdf_context(inv)
        html = render_to_string("invoice/invoice.html", ctx)

        self.assertTrue(ctx["is_paid"])
        self.assertIn("Paid", html)
        self.assertNotIn("Not paid", html)
        from lendpoint.pdf.brand import PLATFORM_NAME
        self.assertIn(PLATFORM_NAME, html)
        self.assertIn("RECEIPT", html.upper())
        self.assertNotIn("FLEXICASH", html.upper())
        # Period is the invoice's own month, not the subscription's window.
        self.assertEqual(ctx["start_date"], sub.next_billing_date.strftime("%d %b %Y"))
