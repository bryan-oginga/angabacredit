"""SMS cap for tenants sending on LendPoint's own SMS account."""
from datetime import timedelta
from unittest import mock

from django.db import connection
from django.utils import timezone

from clients.models import Client, PlatformSMSUsage
from clients.services import platform_sms
from clients.services.platform_sms import PlatformSMSLimitReached
from loans.tests.test_lender_requests import _ApiMixin
from loans.tests.test_reconciliation import _ReconFixture
from notifications.api.views import bulk_sms_views as v
from notifications.models import BulkSMSCampaign
from notifications.services.sms_service import SMSService

GATEWAY = "notifications.services.sms_service.SMSService._dispatch"
NOTIFY = "clients.tasks.platform_sms_limit.notify_platform_sms_limit.delay"


class PlatformSMSCapTests(_ApiMixin, _ReconFixture):

    def setUp(self):
        super().setUp()
        self.client_row = Client.objects.get(schema_name=connection.schema_name)
        Client.objects.filter(pk=self.client_row.pk).update(
            trial_ends_at=timezone.now() + timedelta(days=7), platform_sms_limit=3)

    def _send(self, text="hello", **kw):
        return SMSService().send_raw("0712345678", text, **kw)

    def _used(self):
        return PlatformSMSUsage.objects.filter(client=self.client_row).values_list("units", flat=True).first() or 0

    def test_cap_stops_sends_and_notifies_once(self):
        Client.objects.filter(pk=self.client_row.pk).update(platform_sms_limit=5)
        with mock.patch(GATEWAY, return_value={"ok": 1}) as gw, mock.patch(NOTIFY) as notify, \
                self.captureOnCommitCallbacks(execute=True):
            for _ in range(5):
                self._send()                                    # warning at 4 (80%), notice at 5
            with self.assertRaises(PlatformSMSLimitReached):
                self._send()
            with self.assertRaises(PlatformSMSLimitReached):
                self._send()
        self.assertEqual(gw.call_count, 5)
        self.assertEqual(self._used(), 5)
        kinds = [c.args[2]["kind"] for c in notify.call_args_list]
        self.assertEqual(kinds, ["warning", "limit_reached"])     # each once
        self.assertTrue(notify.call_args_list[-1].args[2]["trial"])

    def test_counts_sms_parts_and_refunds_rejected_sends(self):
        with mock.patch(GATEWAY, return_value={"ok": 1}), mock.patch(NOTIFY):
            self._send("x" * 200)                               # 2 parts
        self.assertEqual(self._used(), 2)
        with mock.patch(GATEWAY, side_effect=RuntimeError("402 balance")), mock.patch(NOTIFY):
            with self.assertRaises(RuntimeError):
                self._send()
        self.assertEqual(self._used(), 2)                      # gateway refused → not counted

    def test_essential_sms_goes_out_past_the_cap(self):
        with mock.patch(GATEWAY, return_value={"ok": 1}) as gw, mock.patch(NOTIFY):
            for _ in range(5):
                self._send("Your login code is 1234", essential=True)
        self.assertEqual(gw.call_count, 5)
        self.assertEqual(self._used(), 5)

    def test_own_gateway_is_never_capped(self):
        from integrations.models.sms_configs import SMSConfig
        SMSConfig.objects.create(tenant=self.client_row, provider_name="mobitech", api_endpoint="https://x.test",
                                 api_key="k", username="u", sender_id="MYSACCO")
        with mock.patch(GATEWAY, return_value={"ok": 1}) as gw, mock.patch(NOTIFY):
            for _ in range(5):
                self._send()
        self.assertEqual(gw.call_count, 5)
        self.assertEqual(self._used(), 0)
        self.assertIsNone(platform_sms.current_allowance())

    def test_paying_client_gets_a_monthly_allowance(self):
        Client.objects.filter(pk=self.client_row.pk).update(trial_ends_at=None, platform_sms_limit=None)
        a = platform_sms.allowance_for(Client.objects.get(pk=self.client_row.pk))
        self.assertFalse(a.trial)
        self.assertEqual(a.period, timezone.now().strftime("%Y-%m"))
        self.assertEqual(a.limit, 500)

    def test_paying_client_with_a_sender_id_has_no_cap(self):
        row = Client.objects.filter(pk=self.client_row.pk)
        row.update(trial_ends_at=None, platform_sms_limit=None, sms_sender_id="ELEFEX", sms_billing="monthly")
        period = timezone.localdate().strftime("%Y-%m")
        PlatformSMSUsage.objects.create(client=self.client_row, period=period, units=5000)
        with mock.patch(GATEWAY, return_value={"ok": 1}) as gw, mock.patch(NOTIFY) as notify, \
                self.captureOnCommitCallbacks(execute=True):
            self._send()
        gw.assert_called_once()
        notify.assert_not_called()
        self.assertEqual(self._used(), 5001)                   # still counted: it's what they're billed for
        res = self._call(v.BulkSMSPreviewView, "post", "/x/", {"audience": "all", "message": "hi"}, fmt="json")
        self.assertFalse(res.data["over_allowance"])
        self.assertIsNone(res.data["allowance"]["remaining"])
        # A limit set by hand still holds, and a trial is capped with or without a sender ID.
        row.update(platform_sms_limit=10)
        self.assertEqual(platform_sms.allowance_for(row.get()).limit, 10)
        row.update(platform_sms_limit=None, trial_ends_at=timezone.now() + timedelta(days=7))
        self.assertEqual(platform_sms.allowance_for(row.get()).limit, 50)

    def test_dispatcher_treats_the_limit_as_a_skip(self):
        from notifications.services.dispatcher import NotificationDispatcher
        PlatformSMSUsage.objects.create(client=self.client_row, period="trial", units=3)
        with mock.patch(GATEWAY, return_value={"ok": 1}) as gw, mock.patch(NOTIFY):
            res = NotificationDispatcher().trigger(
                event="loan_overdue", recipient={"phone_number": "0712345678", "name": "A"},
                context={"member_name": "A", "loan_ref": "LN1", "due_date": "x", "outstanding_balance": "1"})
        gw.assert_not_called()
        self.assertFalse(res["sms"])

    def test_bulk_send_refuses_more_than_is_left(self):
        res = self._call(v.BulkSMSPreviewView, "post", "/x/", {"audience": "all", "message": "x" * 200}, fmt="json")
        self.assertTrue(res.data["over_allowance"])            # 2 clients × 2 parts > 3
        self.assertEqual(res.data["allowance"]["remaining"], 3)
        res = self._call(v.BulkSMSCampaignListView, "post", "/x/", {"audience": "all", "message": "x" * 200},
                         fmt="json")
        self.assertEqual(res.status_code, 400)
        self.assertIn("only 3 are left", res.data["detail"])

    def test_bulk_send_stops_when_allowance_runs_out(self):
        from notifications.tasks import send_bulk_sms_chunk_task
        with mock.patch("notifications.tasks.send_bulk_sms_campaign_task.delay"), \
                self.captureOnCommitCallbacks(execute=True):
            res = self._call(v.BulkSMSCampaignListView, "post", "/x/", {"audience": "all", "message": "hi"},
                             fmt="json")
        campaign = BulkSMSCampaign.objects.get(pk=res.data["id"])
        PlatformSMSUsage.objects.create(client=self.client_row, period="trial", units=2)   # 1 left
        ids = list(campaign.recipients.values_list("id", flat=True))
        with mock.patch(GATEWAY, return_value={"ok": 1}), mock.patch(NOTIFY):
            send_bulk_sms_chunk_task(connection.schema_name, campaign.id, ids)
        campaign.refresh_from_db()
        self.assertEqual((campaign.sent_count, campaign.failed_count), (1, 1))
        self.assertIn("limit", campaign.recipients.get(status="failed").error)

    def test_admin_sets_a_custom_limit(self):
        from clients.api.views.sms_allowance_views import ClientSMSAllowanceView
        from rest_framework.test import APIRequestFactory, force_authenticate
        PlatformSMSUsage.objects.create(client=self.client_row, period="trial", units=3,
                                        limit_reached_at=timezone.now())
        staff = type(self.admin.user).objects.filter(pk=self.admin.user.pk)
        staff.update(is_staff=True)
        request = APIRequestFactory().patch("/x/", {"limit": 100}, format="json")
        force_authenticate(request, user=staff.get())
        res = ClientSMSAllowanceView.as_view()(request, id=self.client_row.pk)
        self.assertEqual(res.status_code, 200, getattr(res, "data", None))
        self.assertEqual((res.data["limit"], res.data["used"], res.data["remaining"]), (100, 3, 97))
        # Raised above usage → they can be told again next time.
        self.assertIsNone(PlatformSMSUsage.objects.get(client=self.client_row).limit_reached_at)


class TenantGatewayFallbackTests(_ApiMixin, _ReconFixture):
    """The organisation's own SMS gateway failing (empty wallet…) must not lose a sign-in code."""

    def setUp(self):
        super().setUp()
        from integrations.models.sms_configs import SMSConfig
        client = Client.objects.get(schema_name=connection.schema_name)
        Client.objects.filter(pk=client.pk).update(trial_ends_at=timezone.now() + timedelta(days=7))
        SMSConfig.objects.create(tenant=client, provider_name="Brilio Technologies", sender_id="OWNSENDER",
                                 api_endpoint="https://sms.example/send/", api_key="k", username="u")
        # LendPoint's own platform sender (settings-based; dev may not have one configured).
        from types import SimpleNamespace
        platform = SimpleNamespace(provider_name="intouchvas", api_endpoint="https://platform.example/",
                                   api_key="p", sender_id="PLATFORM", username="")
        patcher = mock.patch("notifications.services.sms_service.SMSService._get_system_config",
                             return_value=platform)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_essential_sms_falls_back_to_platform_sender(self):
        with mock.patch(GATEWAY, side_effect=[RuntimeError("402 Insufficient balance"), {"ok": 1}]) as gw:
            self.assertEqual(SMSService().send_raw("0712345678", "Your code is 123456", essential=True), {"ok": 1})
        self.assertEqual(gw.call_count, 2)
        self.assertEqual(gw.call_args_list[0].args[5], "OWNSENDER")          # tried their sender first
        self.assertEqual(gw.call_args_list[1].args[5], "PLATFORM")           # then the platform's

    def test_ordinary_sms_does_not_fall_back(self):
        with mock.patch(GATEWAY, side_effect=RuntimeError("402 Insufficient balance")) as gw:
            with self.assertRaises(RuntimeError):
                SMSService().send_raw("0712345678", "Reminder", essential=False)
        self.assertEqual(gw.call_count, 1)

    def test_sms_switched_off_blocks_everything_but_sign_in_codes(self):
        from notifications.services.sms_service import SMSDisabled
        from settings.models.notification_prefferences import NotificationPreferences
        prefs = NotificationPreferences.for_tenant()
        prefs.sms_enabled = False
        prefs.save()
        with mock.patch(GATEWAY, return_value={"ok": 1}) as gw:
            with self.assertRaises(SMSDisabled):            # bulk SMS / collection-sheet reminders
                SMSService().send_raw("0712345678", "Your loan is due", essential=False)
            self.assertEqual(SMSService().send_raw("0712345678", "Code 123456", essential=True), {"ok": 1})
        self.assertEqual(gw.call_count, 1)
