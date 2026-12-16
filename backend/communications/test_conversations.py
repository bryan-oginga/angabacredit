import json
from unittest.mock import MagicMock, patch

from django.conf import settings
from django.test import Client as HttpClient, TestCase

from accounts.models import GlobalUser
from communications.models import EmailMessage
from communications.services import conversation_service as conv
from leads.models import Lead


class ConversationTests(TestCase):
    """2026-12-07: email leads/clients from the admin portal — no copy-paste —
    with delivered/opened tracking and replies captured in the thread."""

    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        self.admin = GlobalUser.objects.create_super_admin(email="brian.admin@example.com", password="Pw123456!x")
        self.lead = Lead.objects.create(organization_name="Thusano Cash Loan", contact_name="Thabo Mokoena",
                                        email="thabo@testsacco.co.ke", phone="+27678387544")

    def _brevo_ok(self, message_id="<202612071000.abc@smtp-relay.mailin.fr>"):
        svc = MagicMock()
        svc.return_value.client.send_transac_email.return_value = MagicMock(message_id=message_id)
        return patch("notifications.services.email_service.EmailService", svc), svc

    @patch.dict("os.environ", {"BREVO_API_KEY": "k", "CONVERSATION_INBOUND_DOMAIN": "reply.lendpoint.africa"})
    def test_send_sets_reply_to_token_and_signature(self):
        p, svc = self._brevo_ok()
        with p:
            msg = conv.send_email(lead=self.lead, subject="Getting in", body="Hi Thabo,\n\nTry this.", sent_by=self.admin)
        self.assertEqual(msg.status, "sent")
        sent = svc.return_value.client.send_transac_email.call_args.args[0]
        self.assertEqual(sent.sender["email"], settings.DEFAULT_FROM_EMAIL)
        self.assertEqual(sent.reply_to["email"], f"reply+{msg.reply_token}@reply.lendpoint.africa")
        self.assertIn("WhatsApp 0799 043 853", sent.text_content)
        self.assertEqual(sent.to[0]["email"], "thabo@testsacco.co.ke")
        self.assertTrue(self.lead.events.filter(body__startswith="Email sent").exists())

    @patch.dict("os.environ", {"BREVO_API_KEY": "k"})
    def test_events_move_status_forward_only_and_count_opens(self):
        p, _ = self._brevo_ok("<m1@smtp-relay.mailin.fr>")
        with p:
            msg = conv.send_email(lead=self.lead, subject="S", body="B")
        for ev in ("delivered", "opened", "opened", "delivered"):
            conv.apply_brevo_event({"event": ev, "message-id": "<m1@smtp-relay.mailin.fr>"})
        msg.refresh_from_db()
        self.assertEqual(msg.status, "opened")
        self.assertEqual(msg.open_count, 2)
        self.assertIsNotNone(msg.delivered_at)

    @patch.dict("os.environ", {"BREVO_API_KEY": "k", "BREVO_WEBHOOK_SECRET": "whs"})
    def test_webhooks_need_the_secret_and_file_replies_in_the_thread(self):
        p, _ = self._brevo_ok("<m2@smtp-relay.mailin.fr>")
        with p:
            msg = conv.send_email(lead=self.lead, subject="Your workspace", body="B")
        c = HttpClient()
        bad = c.post("/integrations/brevo/events/nope/", data=json.dumps({"event": "delivered"}),
                     content_type="application/json", HTTP_HOST="localhost")
        self.assertEqual(bad.status_code, 404)
        c.post("/integrations/brevo/events/whs/",
               data=json.dumps({"event": "hard_bounce", "message-id": "<m2@smtp-relay.mailin.fr>", "reason": "no such user"}),
               content_type="application/json", HTTP_HOST="localhost")
        msg.refresh_from_db()
        self.assertEqual(msg.status, "bounced")

        inbound = {"items": [{
            "MessageId": "<reply-1@mail.gmail.com>",
            "From": {"Name": "Thabo Mokoena", "Address": "Thabo@TestSacco.co.ke"},
            "To": [{"Address": f"reply+{msg.reply_token}@reply.lendpoint.africa"}],
            "Subject": "Re: Your workspace",
            "ExtractedMarkdownMessage": "My real email is thabo.real@gmail.com",
            "Attachments": [],
        }]}
        with patch("notifications.services.sms_service.SMSService.send_raw") as sms:
            for _ in range(2):  # Brevo retry → stored once
                r = c.post("/integrations/brevo/inbound/whs/", data=json.dumps(inbound),
                           content_type="application/json", HTTP_HOST="localhost")
                self.assertEqual(r.status_code, 200)
        reply = EmailMessage.objects.get(direction="in")
        self.assertEqual(reply.lead, self.lead)
        self.assertEqual(reply.in_reply_to, msg)
        self.assertIn("thabo.real@gmail.com", reply.body_text)
        sms.assert_called_once()
        self.assertIn("Thabo Mokoena", sms.call_args.kwargs["message"])

    def test_admin_api_send_thread_inbox_and_templates(self):
        from rest_framework_simplejwt.tokens import RefreshToken
        token = RefreshToken.for_user(self.admin)
        token["schema"] = "public"
        c = HttpClient()
        h = {"HTTP_HOST": "localhost", "HTTP_X_TENANT": "public", "HTTP_X_FORWARDED_PROTO": "https",
             "HTTP_AUTHORIZATION": f"Bearer {token.access_token}"}
        with patch.dict("os.environ", {"BREVO_API_KEY": ""}):
            r = c.post("/api/v1/communications/conversation/send/",
                       data={"lead": self.lead.id, "subject": "Hello", "body": "Hi Thabo"},
                       content_type="application/json", **h)
        self.assertEqual(r.status_code, 201, r.content)
        EmailMessage.objects.create(lead=self.lead, direction="in", status="received",
                                    from_email="thabo@testsacco.co.ke", to_email="x", subject="Re: Hello")
        inbox = c.get("/api/v1/communications/inbox/", **h).json()["data"]
        self.assertEqual(inbox["unread"], 1)
        thread = c.get(f"/api/v1/communications/conversation/?lead={self.lead.id}", **h).json()["data"]
        self.assertEqual([m["direction"] for m in thread["messages"]], ["out", "in"])
        self.assertEqual(c.get("/api/v1/communications/inbox/", **h).json()["data"]["unread"], 0)  # read now
        tpls = c.get(f"/api/v1/communications/conversation/templates/?lead={self.lead.id}", **h).json()["data"]
        self.assertTrue(any("Thabo" in t["body"] for t in tpls))
