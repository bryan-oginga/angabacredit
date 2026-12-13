"""
Regression coverage for PublicSignupView's direct-provisioning path: signup
creates the Client with status=PENDING, which the post_save signal
(clients/signals.py::handle_client_creation) picks up to queue
create_client_schema immediately — no email-verification gate.

NOTE: this intentionally reopens SECURITY_AUDIT.md finding #11 ("No email
verification on tenant signup") — see SECURITY_LEDGER.md #11 for the
verification-gated alternative this replaced. Reverted at the user's
explicit request after weighing the tradeoff.
"""
from unittest.mock import patch

from django.test import TestCase, Client as HttpClient, override_settings

from clients.models import Client

def form_token():
    """What the signup page does when it opens."""
    return HttpClient().get(
        "/api/v1/onboarding/signup/", HTTP_HOST="localhost", HTTP_X_TENANT="public",
    ).json()["form_token"]


BROWSER_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"


@override_settings(SIGNUP_CHECK_MX=False, FORM_MIN_SECONDS=0)
class PublicSignupDirectProvisioningTests(TestCase):
    """Runs in the public schema — clients.Client is a SHARED_APPS model."""

    def _signup(self, **overrides):
        payload = {
            "org_name": "Test Sacco", "first_name": "Jane", "last_name": "Doe",
            "email": "jane@testsacco.co.ke", "phone": "+254700000060",
            "form_token": form_token(),
        }
        payload.update(overrides)
        client = HttpClient()
        return client.post(
            "/api/v1/onboarding/signup/", data=payload, content_type="application/json",
            HTTP_HOST="localhost", HTTP_X_TENANT="public", HTTP_USER_AGENT=BROWSER_UA,
        )

    def test_signup_creates_active_pending_client_with_no_verification_token(self):
        response = self._signup()
        self.assertEqual(response.status_code, 201)

        client = Client.objects.get(organization_email="jane@testsacco.co.ke")
        self.assertTrue(client.email_verified)
        self.assertTrue(client.is_active)
        self.assertEqual(client.status, Client.Status.PENDING)
        self.assertFalse(client.email_verification_token)

    def test_signup_queues_provisioning_immediately(self):
        # transaction.on_commit callbacks don't fire until the surrounding
        # transaction actually commits — captureOnCommitCallbacks runs them
        # inline so the signal's create_client_schema.delay() is observable.
        with patch("onboarding.tasks.create_client_schema.create_client_schema.delay") as mock_provision:
            with self.captureOnCommitCallbacks(execute=True):
                response = self._signup(email="provisions.now@testsacco.co.ke")

        self.assertEqual(response.status_code, 201)
        client = Client.objects.get(organization_email="provisions.now@testsacco.co.ke")
        mock_provision.assert_called_once_with(client.id)

    def test_honeypot_filled_pretends_success_and_creates_nothing(self):
        with patch("onboarding.tasks.create_client_schema.create_client_schema.delay") as mock_provision:
            response = self._signup(email="bot@testsacco.co.ke", hp_website="http://spam.example")

        # Same 201 shape a real signup gets — the bot must not learn it was
        # caught, or it'll adapt its payload and retry.
        self.assertEqual(response.status_code, 201)
        self.assertFalse(Client.objects.filter(organization_email="bot@testsacco.co.ke").exists())
        mock_provision.assert_not_called()


@override_settings(SIGNUP_CHECK_MX=False, FORM_MIN_SECONDS=0)
class DisposableEmailSignupTests(TestCase):
    """2026-11-19: both attacker trials used throwaway inboxes, which receive
    the temporary password. Rejected before anything is created."""

    def _signup(self, email):
        return HttpClient().post(
            "/api/v1/onboarding/signup/",
            data={"org_name": "Rift Valley Capital Ltd", "first_name": "Brian", "last_name": "Kiptoo",
                  "email": email, "phone": "+254712000111", "form_token": form_token()},
            content_type="application/json", HTTP_HOST="localhost", HTTP_X_TENANT="public",
            HTTP_USER_AGENT=BROWSER_UA,
        )

    def test_attacker_domains_rejected(self):
        for email in ("llqfkirw@guerrillamailblock.com", "lp57051@euploading.com",
                      "x@MAILINATOR.com", "x@inbox.mailinator.com",
                      # 2026-12-03: reserved/test domains and crowdmail.io got through.
                      "probe1796328674-b@example.com", "a@mail.example.org", "lpiso1@crowdmail.io",
                      "x@foo.test"):
            with self.subTest(email=email):
                response = self._signup(email)
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.json()["field"], "email")
        self.assertFalse(Client.objects.filter(organization_name="Rift Valley Capital Ltd").exists())

    def test_real_providers_and_company_domains_allowed(self):
        from lendpoint.common.disposable_email import is_disposable_email
        for email in ("a@gmail.com", "a@yahoo.com", "a@outlook.com", "a@briliotechnologies.com", "a@sacco.co.ke"):
            self.assertFalse(is_disposable_email(email), email)

    def test_env_var_adds_domains_without_deploy(self):
        from lendpoint.common.disposable_email import is_disposable_email
        with patch.dict("os.environ", {"DISPOSABLE_EMAIL_EXTRA_DOMAINS": "newtrash.io, other.net"}):
            self.assertTrue(is_disposable_email("a@newtrash.io"))
        self.assertFalse(is_disposable_email("a@newtrash.io"))


@override_settings(SIGNUP_CHECK_MX=False, FORM_MIN_SECONDS=0)
class SignupAbuseGuardTests(TestCase):
    """2026-12-03: a curl script on rotating IPs in one /24 cycled throwaway
    inboxes until 7 trials opened. lendpoint.common.abuse_guard."""

    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        alert = patch("lendpoint.common.security_alerts.SecurityAlertService.alert")
        self.alert = alert.start()
        self.addCleanup(alert.stop)

    def _signup(self, ua=BROWSER_UA, ip="102.129.182.12", **overrides):
        payload = {"org_name": "Probe Org", "first_name": "Iso", "last_name": "Probe",
                   "email": "owner@testsacco.co.ke", "phone": "+254796329309"}
        payload.setdefault("form_token", form_token())
        payload.update(overrides)
        return HttpClient().post(
            "/api/v1/onboarding/signup/", data=payload, content_type="application/json",
            HTTP_HOST="localhost", HTTP_X_TENANT="public", HTTP_USER_AGENT=ua, HTTP_X_REAL_IP=ip,
        )

    def test_scripted_clients_refused(self):
        for i, ua in enumerate(("curl/7.88.1", "", "python-requests/2.31.0", "Go-http-client/2.0")):
            with self.subTest(ua=ua):
                self.assertEqual(self._signup(ua=ua, ip=f"45.33.10.{30 + i}").status_code, 400)
        self.assertFalse(Client.objects.filter(organization_name="Probe Org").exists())

    def test_three_refusals_ban_the_ip(self):
        from publicaudit.models import BannedIP
        for email in ("a@yopmail.com", "b@maildrop.cc", "c@guerrillamail.com"):
            self._signup(email=email, ip="45.33.10.20")
        ban = BannedIP.objects.get(ip_address="45.33.10.20")
        self.assertEqual(ban.reason, "signup_abuse")

    def test_subnet_quota_counts_created_trials_across_addresses(self):
        with patch("onboarding.tasks.create_client_schema.create_client_schema.delay"),                 patch("lendpoint.common.security_alerts.SecurityAlertService.alert"):
            r1 = self._signup(ip="102.129.182.12", org_name="One Ltd", email="one@testsacco.co.ke", phone="+254711000001")
            r2 = self._signup(ip="102.129.182.226", org_name="Two Ltd", email="two@testsacco.co.ke", phone="+254711000002")
            r3 = self._signup(ip="102.129.182.99", org_name="Three Ltd", email="three@testsacco.co.ke", phone="+254711000003")
            other = self._signup(ip="41.90.1.5", org_name="Four Ltd", email="four@testsacco.co.ke", phone="+254711000004")
        self.assertEqual((r1.status_code, r2.status_code, r3.status_code, other.status_code), (201, 201, 429, 201))

    def test_failed_attempts_do_not_use_up_the_quota(self):
        with patch("onboarding.tasks.create_client_schema.create_client_schema.delay"):
            for _ in range(2):
                self.assertEqual(self._signup(ip="41.90.2.5", phone="12").status_code, 400)
            self.assertEqual(self._signup(ip="41.90.2.5").status_code, 201)

    def test_email_problem_reasons(self):
        from lendpoint.common.abuse_guard import email_problem
        self.assertEqual(email_problem("x@example.com"), "reserved")
        self.assertEqual(email_problem("x@yopmail.com"), "disposable")
        self.assertIsNone(email_problem("felix@gmail.com"))


@override_settings(SIGNUP_CHECK_MX=False, FORM_MIN_SECONDS=0)
class SignupFormTokenTests(TestCase):
    """The page must be opened (GET hands out a single-use token) before a
    signup is accepted — the 2026-12-03 script POSTed straight to the API."""

    def setUp(self):
        from django.core.cache import cache
        cache.clear()

    def _post(self, **overrides):
        payload = {"org_name": "Token Ltd", "first_name": "Ann", "last_name": "Wairimu",
                   "email": "ann@testsacco.co.ke", "phone": "+254722000123"}
        payload.update(overrides)
        return HttpClient().post(
            "/api/v1/onboarding/signup/", data=payload, content_type="application/json",
            HTTP_HOST="localhost", HTTP_X_TENANT="public", HTTP_USER_AGENT=BROWSER_UA,
        )

    def test_no_token_refused(self):
        self.assertEqual(self._post().status_code, 400)
        self.assertEqual(self._post(form_token="forged").status_code, 400)
        self.assertFalse(Client.objects.filter(organization_name="Token Ltd").exists())

    def test_token_works_once_but_survives_a_failed_attempt(self):
        token = form_token()
        with patch("onboarding.tasks.create_client_schema.create_client_schema.delay"):
            self.assertEqual(self._post(form_token=token, phone="12").status_code, 400)  # typo
            self.assertEqual(self._post(form_token=token).status_code, 201)              # fixed
            again = self._post(form_token=token, org_name="Second Ltd", email="b@testsacco.co.ke",
                               phone="+254722000124")
        self.assertEqual(again.status_code, 400)

    @override_settings(FORM_MIN_SECONDS=60)
    def test_instant_submission_refused(self):
        self.assertEqual(self._post(form_token=form_token()).status_code, 400)


@override_settings(SIGNUP_CHECK_MX=False, FORM_MIN_SECONDS=0)
class SignupAlertTests(TestCase):
    """2026-12-04: the operator wants an SMS — and a phone call for serious
    ones — when fake signups are blocked or a fake-looking one gets through."""

    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        alert = patch("lendpoint.common.security_alerts.SecurityAlertService.alert")
        self.alert = alert.start()
        self.addCleanup(alert.stop)

    def _signup(self, ip="45.33.20.5", **overrides):
        payload = {"org_name": "Kilimo Credit Ltd", "first_name": "Grace", "last_name": "Achieng",
                   "email": "grace@testsacco.co.ke", "phone": "+254722556431",
                   "form_token": form_token()}
        payload.update(overrides)
        return HttpClient().post(
            "/api/v1/onboarding/signup/", data=payload, content_type="application/json",
            HTTP_HOST="localhost", HTTP_X_TENANT="public", HTTP_USER_AGENT=BROWSER_UA, HTTP_X_REAL_IP=ip,
        )

    def _events(self):
        return [c.args[0] for c in self.alert.call_args_list]

    def test_blocked_fake_signup_alerts(self):
        self._signup(email="x@yopmail.com")
        self.assertIn("Fake signup blocked", self._events())

    def test_fake_looking_signup_that_gets_through_alerts(self):
        with patch("onboarding.tasks.create_client_schema.create_client_schema.delay"):
            res = self._signup(org_name="Jasiri Savings", first_name="Peter", last_name="Kariuki",
                               email="peter.k@testsacco.co.ke", phone="+254712345678")
        self.assertEqual(res.status_code, 201)
        self.assertIn("Suspicious signup", self._events())

    def test_genuine_signup_raises_no_alert(self):
        with patch("onboarding.tasks.create_client_schema.create_client_schema.delay"):
            self.assertEqual(self._signup().status_code, 201)
        self.assertEqual(self._events(), [])

    def test_detector_on_real_attack_data(self):
        from lendpoint.common.abuse_guard import signup_suspicion as s
        self.assertTrue(s("LP En 1796329309", "Iso", "Probe", "chaimc.layton060@gmail.com", "+254796329309"))
        self.assertTrue(s("Recon Test Ltd", "John", "Kamau", "recontest2026.africa@gmail.com", "+254799123456"))
        self.assertTrue(s("Probe Unique", "Probe", "Three", "p@x.com", "+254700000003"))
        self.assertFalse(s("Basiima Micro Credit Services", "Ssempijja", "Joseph Kato",
                           "basiimamicrocreditservices@gmail.com", "+256770646521"))
        self.assertFalse(s("Rich dad personal finance", "Emmanuel", "Mukayi", "emmsmukayi@gmail.com",
                           "+264853233333"))


class SecurityCallTests(TestCase):
    """Serious alerts also phone the operator (Africa's Talking Voice)."""

    def setUp(self):
        from django.core.cache import cache
        cache.clear()

    @patch.dict("os.environ", {"AT_USERNAME": "lp", "AT_API_KEY": "k", "AT_VOICE_NUMBER": "+254711000000",
                               "SECURITY_CALL_CALLBACK_SECRET": "s3cret"})
    def test_call_placed_once_per_cooldown_and_callback_speaks(self):
        from unittest.mock import MagicMock
        from lendpoint.common.security_call import place_call
        ok = MagicMock(ok=True, content=b"x")
        ok.json.return_value = {"entries": [{"status": "Queued"}]}
        with patch("lendpoint.common.security_call.requests.post", return_value=ok) as post:
            self.assertTrue(place_call("LendPoint security alert. Test."))
            self.assertFalse(place_call("second one inside the cooldown"))
        self.assertEqual(post.call_count, 1)
        self.assertEqual(post.call_args.kwargs["data"]["to"], "+254799043853")

        res = HttpClient().post("/integrations/security-call/s3cret/", {"isActive": "1"}, HTTP_HOST="localhost")
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"<Say>LendPoint security alert. Test.</Say>", res.content)
        self.assertEqual(HttpClient().post("/integrations/security-call/wrong/", HTTP_HOST="localhost").status_code, 404)

    def test_no_call_without_settings(self):
        from lendpoint.common.security_call import place_call
        with patch("lendpoint.common.security_call.requests.post") as post:
            self.assertFalse(place_call("x"))
        post.assert_not_called()

    def test_serious_events_ring_others_only_sms(self):
        from lendpoint.common.security_alerts import SecurityAlertService
        with patch("notifications.services.sms_service.SMSService.send_raw"),                 patch("lendpoint.common.security_alerts._call_in_background") as ring:
            SecurityAlertService.alert("Fake signup blocked", "ip=1.2.3.4", key="1.2.3.4")
            ring.assert_not_called()
            SecurityAlertService.alert("auto_ban", "ip=1.2.3.4 reason=signup_abuse", key="1.2.3.4")
            ring.assert_called_once_with("auto_ban")


@override_settings(SIGNUP_CHECK_MX=False, FORM_MIN_SECONDS=0)
class SignupEmailTypoTests(TestCase):
    """2026-12-05 (Thusano): signed up with a mistyped email, never got the login details."""

    def _post(self, **overrides):
        payload = {"org_name": "Typo Ltd", "first_name": "Thabo", "last_name": "Mokoena",
                   "email": "thabo@gmial.com", "phone": "+27678000111", "form_token": form_token()}
        payload.update(overrides)
        return HttpClient().post(
            "/api/v1/onboarding/signup/", data=payload, content_type="application/json",
            HTTP_HOST="localhost", HTTP_X_TENANT="public", HTTP_USER_AGENT=BROWSER_UA,
        )

    def test_common_domain_slip_gets_a_suggestion(self):
        res = self._post()
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.json()["suggestion"], "thabo@gmail.com")
        self.assertFalse(Client.objects.filter(organization_name="Typo Ltd").exists())

    def test_confirm_email_must_match(self):
        res = self._post(email="thabo@testsacco.co.ke", email_confirm="thab0@testsacco.co.ke")
        self.assertEqual(res.status_code, 400)
        self.assertIn("don't match", res.json()["error"])

    def test_matching_confirm_signs_up(self):
        with patch("onboarding.tasks.create_client_schema.create_client_schema.delay"):
            res = self._post(email="thabo@testsacco.co.ke", email_confirm="Thabo@TestSacco.co.ke")
        self.assertEqual(res.status_code, 201, res.content)
