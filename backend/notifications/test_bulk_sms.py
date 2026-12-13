"""Bulk SMS: audiences, placeholders, skipping, sending, cancel/retry and permissions."""
from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.utils import timezone

from loans.models.loan_application import LoanApplication
from loans.tests.test_lender_requests import _ApiMixin
from loans.tests.test_reconciliation import _ReconFixture
from notifications.api.views import bulk_sms_views as v
from notifications.models import BulkSMSCampaign, BulkSMSRecipient
from notifications.services.bulk_sms import sms_parts
from settings.utils import tenant_localdate

D = Decimal


class BulkSMSTests(_ApiMixin, _ReconFixture):

    def _preview(self, audience, message="Hi {first_name}", **extra):
        return self._call(v.BulkSMSPreviewView, "post", "/x/",
                          {"audience": audience, "message": message, **extra}, fmt="json")

    def _send(self, audience, message="Hi {first_name}", **extra):
        with mock.patch("notifications.tasks.send_bulk_sms_campaign_task.delay"), \
                self.captureOnCommitCallbacks(execute=True):
            return self._call(v.BulkSMSCampaignListView, "post", "/x/",
                              {"audience": audience, "message": message, **extra}, fmt="json")

    def _names(self, res):
        self.assertEqual(res.status_code, 200, getattr(res, "data", None))
        return res.data["count"]

    # ── Audiences ───────────────────────────────────────────────────────────

    def test_overdue_audience_and_loan_placeholders(self):
        late = self._disbursed_loan("10000")
        self._other_loan("5000")                       # current, not overdue
        first = late.repayment_schedule.order_by("due_date").first()
        type(first).objects.filter(pk=first.pk).update(due_date=tenant_localdate() - timedelta(days=5))

        res = self._preview("overdue", "Hi {first_name}, pay KSh {amount_due} ({days_overdue} days late) "
                                       "on {loan_ref}", filters={"min_days": 1})
        self.assertEqual(self._names(res), 1)
        text = res.data["samples"][0]["text"]
        self.assertIn("Hi Acc,", text)
        self.assertIn(f"KSh {first.balance_remaining:,.0f}", text)
        self.assertIn("(5 days late)", text)
        self.assertIn(late.application_ref, text)

        # Not late enough for a 10-day threshold.
        self.assertEqual(self._names(self._preview("overdue", filters={"min_days": 10})), 0)

    def test_due_never_applied_inactive_and_selected(self):
        loan = self._disbursed_loan("10000")
        first = loan.repayment_schedule.order_by("due_date").first()
        type(first).objects.filter(pk=first.pk).update(due_date=tenant_localdate() + timedelta(days=2))

        self.assertEqual(self._names(self._preview("due", filters={"days": 3})), 1)
        self.assertEqual(self._names(self._preview("due", filters={"days": 1})), 0)
        # self.other has never borrowed.
        res = self._preview("never_applied")
        self.assertEqual(self._names(res), 1)
        self.assertIn("Grace", res.data["samples"][0]["text"])

        LoanApplication.objects.filter(pk=loan.pk).update(
            loan_status=LoanApplication.LoanStatus.CLOSED, disbursement_date=timezone.now() - timedelta(days=60))
        self.assertEqual(self._names(self._preview("inactive", filters={"min_days": 30})), 1)

        res = self._preview("selected", filters={"member_ids": [self.other.id]})
        self.assertEqual(self._names(res), 1)
        self.assertEqual(self._preview("selected").status_code, 400)

    def test_skips_duplicates_missing_phones_and_promotional_opt_outs(self):
        # Same number in another format (e.g. a shared family phone).
        tu = self.other.tenant_user
        type(tu).objects.filter(pk=tu.pk).update(phone_number="0700000091")
        res = self._preview("all")
        self.assertEqual(self._names(res), 1)
        self.assertEqual(res.data["skipped"]["duplicate"], 1)

        type(self.member).objects.filter(pk=self.member.pk).update(sms_promotions_opt_out=True)
        res = self._preview("all", kind="promotional")
        self.assertEqual(res.data["skipped"]["opted_out"], 1)
        # Reminders still reach them.
        self.assertEqual(self._preview("all", kind="service").data["skipped"]["opted_out"], 0)

    def test_unknown_placeholder_is_rejected(self):
        res = self._preview("all", "Hi {firstname}")
        self.assertEqual(res.status_code, 400)
        self.assertIn("{firstname}", res.data["detail"])

    # ── Sending ─────────────────────────────────────────────────────────────

    def test_send_freezes_recipients_and_task_delivers_them(self):
        res = self._send("all", "Hello {first_name}")
        self.assertEqual(res.status_code, 202, getattr(res, "data", None))
        campaign = BulkSMSCampaign.objects.get(pk=res.data["id"])
        self.assertEqual(campaign.total_recipients, 2)
        self.assertEqual(sorted(campaign.recipients.values_list("text", flat=True)),
                         ["Hello Acc", "Hello Grace"])

        from django.db import connection
        from notifications.tasks import send_bulk_sms_chunk_task
        ids = list(campaign.recipients.values_list("id", flat=True))
        with mock.patch("notifications.services.sms_service.SMSService.send_raw",
                        side_effect=[{"ok": 1}, RuntimeError("402 insufficient balance")]):
            send_bulk_sms_chunk_task(connection.schema_name, campaign.id, ids)
        campaign.refresh_from_db()
        self.assertEqual((campaign.sent_count, campaign.failed_count, campaign.status), (1, 1, "completed"))
        self.assertIn("insufficient", campaign.recipients.get(status="failed").error)

        # Running the same chunk again never re-texts anyone.
        with mock.patch("notifications.services.sms_service.SMSService.send_raw") as send:
            send_bulk_sms_chunk_task(connection.schema_name, campaign.id, ids)
        send.assert_not_called()

        # Retry puts only the failed one back in the queue.
        with mock.patch("notifications.tasks.send_bulk_sms_campaign_task.delay"):
            res = self._call(v.BulkSMSRetryFailedView, "post", "/x/", pk=campaign.id)
        self.assertEqual(res.data["queued"], 1)
        self.assertEqual(campaign.recipients.filter(status="pending").count(), 1)

    def test_cancel_stops_pending(self):
        campaign = BulkSMSCampaign.objects.get(pk=self._send("all").data["id"])
        res = self._call(v.BulkSMSCancelView, "post", "/x/", pk=campaign.id)
        self.assertEqual(res.status_code, 200, getattr(res, "data", None))
        self.assertEqual(campaign.recipients.filter(status=BulkSMSRecipient.Status.CANCELLED).count(), 2)

    def test_loan_officer_needs_messaging_permission(self):
        from tenant_accounts.models.tenant_user import TenantUser
        officer = TenantUser.objects.create_loan_officer(
            first_name="Lo", last_name="Officer", phone_number="+254700000093", email="lo@example.com",
            password="TestPass123!",
        )
        self.admin, admin = officer, self.admin
        try:
            self.assertEqual(self._preview("all").status_code, 403)
        finally:
            self.admin = admin

    def test_sms_parts(self):
        self.assertEqual(sms_parts("a" * 160), 1)
        self.assertEqual(sms_parts("a" * 161), 2)
        self.assertEqual(sms_parts("é" * 160), 1)          # é is in GSM-7
        self.assertEqual(sms_parts("ś" * 71), 2)           # not GSM-7 → 70 per SMS
