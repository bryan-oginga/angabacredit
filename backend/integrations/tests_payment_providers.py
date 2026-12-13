"""A lender's own payment provider (MTN MoMo, Airtel Money…) is quoted in client reminders."""
from insights.tests import _MigratedTenantTestCase

from integrations.models.payment_provider import PaymentProvider
from notifications.services.template_loader import load_notification_templates

CTX = {"member_name": "Jane", "loan_ref": "LN1", "amount_due": "5,000.0", "due_date": "Dec 1",
       "is_till": False, "paybill_number": "", "account_number": "12345678"}


class PaymentProviderTests(_MigratedTenantTestCase):
    def sms(self, event="loan_repayment_reminder_2days", **extra):
        return load_notification_templates(event, {**CTX, **extra})[1]

    def test_no_provider_and_no_mpesa_says_pay_on_time(self):
        text = self.sms()
        self.assertIn("Please pay on time.", text)
        self.assertNotIn("Paybill ,", text)

    def test_primary_provider_is_quoted(self):
        PaymentProvider.objects.create(provider="mtn_momo", account_number="123456", account_name="Jomoaa Ltd")
        self.assertIn("Please pay via MTN MoMo merchant code 123456 (Jomoaa Ltd).", self.sms())

    def test_one_primary_and_paybill_adds_account(self):
        first = PaymentProvider.objects.create(provider="mtn_momo", account_number="123456")
        self.assertTrue(first.is_primary)
        PaymentProvider.objects.create(provider="airtel_money", account_type="paybill", account_number="777", is_primary=True)
        first.refresh_from_db()
        self.assertFalse(first.is_primary)
        self.assertIn("Airtel Money paybill 777, Account: 12345678.",
                      self.sms("loan_missed_payment", missed_count=2, arrears_amount="900"))
