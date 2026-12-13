"""
Metropol provider, run against the local simulator (crb.simulators.metropol).

Every request goes through our real signing and body building into the
simulator, which checks it the way Metropol's guide describes and answers in
Metropol's shape. All data is made up; nothing here is copied from Metropol's
documentation, which is shared only with subscribed lenders.
"""
import hashlib
import json
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest import mock

from django.test import SimpleTestCase, override_settings

from crb.providers.base import ProviderError, Subject
from crb.providers.metropol import MetropolProvider
from crb.simulators import metropol as sim

REQUEST = "crb.providers.metropol.requests.request"


def _provider(env="sandbox", public=sim.SIM_PUBLIC_KEY, private=sim.SIM_PRIVATE_KEY):
    return MetropolProvider(SimpleNamespace(
        credentials={"public_key": public, "private_key": private, "environment": env}))


def _via_simulator(**sim_kwargs):
    """A requests.request stand-in that hands the call to the simulator."""
    def call(method, url, data=None, headers=None, timeout=None):
        status, payload = sim.respond(method, url.split("://", 1)[-1].split("/", 1)[-1], headers, data or "",
                                      **sim_kwargs)
        resp = mock.Mock(status_code=status)
        resp.json.return_value = json.loads(json.dumps(payload))
        return resp
    return mock.patch(REQUEST, side_effect=call)


def _check(id_number, amount=Decimal("20000"), provider=None):
    with _via_simulator() as req:
        report = (provider or _provider()).fetch_report(Subject(identity_number=id_number, loan_amount=amount))
    return report, req


class MetropolReportTests(SimpleTestCase):

    def setUp(self):
        sim.reset()

    def test_clean_report(self):
        r, req = _check("880000088")
        self.assertTrue(r.found)
        self.assertEqual(r.score, 642)
        self.assertEqual(r.listing, "positive")
        self.assertEqual(r.open_accounts, 2)                     # Fully Settled isn't open
        self.assertEqual(r.non_performing_accounts, 0)
        self.assertEqual(r.total_outstanding, Decimal("51450.00"))
        self.assertEqual(r.total_arrears, Decimal("0.00"))
        self.assertTrue(r.reference)
        self.assertTrue(req.call_args.args[1].endswith("/report/credit_info"))

    def test_negative_listing(self):
        r, _ = _check("770000077")
        self.assertEqual(r.listing, "negative")
        self.assertEqual(r.score, 288)
        self.assertEqual(r.non_performing_accounts, 2)
        self.assertEqual(r.open_accounts, 2)
        self.assertEqual(r.total_arrears, Decimal("22740.00"))
        self.assertIn("adverse listing", r.summary("Metropol"))

    def test_past_npa_only_is_positive(self):
        r, _ = _check("660000066")
        self.assertEqual((r.listing, r.non_performing_accounts), ("positive", 0))

    def test_no_accounts_and_not_found(self):
        for id_number in ("550000055", "990000099"):
            r, _ = _check(id_number)
            self.assertFalse(r.found, id_number)
            self.assertIn("no credit record", r.summary("Metropol"))

    def test_no_loan_sends_zero(self):
        _, req = _check("880000088", amount=None)
        self.assertEqual(json.loads(req.call_args.kwargs["data"])["loan_amount"], 0)

    def test_request_body(self):
        _, req = _check("880000088")
        body = req.call_args.kwargs["data"]
        self.assertNotIn(" ", body)
        self.assertEqual(json.loads(body), {"report_type": 8, "identity_number": "880000088", "identity_type": "001",
                                            "loan_amount": 20000, "report_reason": 1})

    def test_identity_codes(self):
        p = _provider()
        codes = {t: p.build_payload(Subject(identity_number="1", identity_type=t))["identity_type"]
                 for t in ("national_id", "passport", "alien_id", "company_reg")}
        self.assertEqual(codes, {"national_id": "001", "passport": "002", "alien_id": "004", "company_reg": "005"})

    def test_status_letters_and_totals_shape(self):
        # Some report types send status letters (K = Fully Settled) or totals instead of accounts.
        r = MetropolProvider.parse({"has_error": False, "delinquency_code": "003", "credit_score": 600,
                                    "account_info": [{"account_status": "C", "current_balance": "100"},
                                                     {"account_status": "K", "current_balance": "0"}]})
        self.assertEqual((r.open_accounts, r.total_outstanding), (1, Decimal("100.00")))
        r = MetropolProvider.parse({"has_error": False, "delinquency_code": "004",
                                    "monthly_score": [{"credit_score": 300, "month": "2026-01-01"},
                                                      {"credit_score": 320, "month": "2026-02-01"}],
                                    "total_outstanding_amount": 1000.5, "total_overdue_amount": 250})
        self.assertEqual((r.score, r.listing, r.total_arrears), (320, "negative", Decimal("250.00")))


class MetropolErrorTests(SimpleTestCase):

    def setUp(self):
        sim.reset()

    def _error(self, provider=None, id_number="880000088", **sim_kwargs):
        with _via_simulator(**sim_kwargs):
            with self.assertRaises(ProviderError) as ctx:
                (provider or _provider()).fetch_report(Subject(identity_number=id_number))
        return ctx.exception

    def test_wrong_public_key(self):
        e = self._error(_provider(public="SOMEONE-ELSE"))
        self.assertEqual(e.code, "auth")
        self.assertIn("E003", str(e))

    def test_wrong_private_key(self):
        e = self._error(_provider(private="WRONG"))
        self.assertEqual(e.code, "auth")
        self.assertIn("signature", str(e))

    def test_clock_drift(self):
        e = self._error(now=sim.datetime.now(sim.timezone.utc) + timedelta(seconds=90))
        self.assertEqual(e.code, "clock")

    def test_not_a_test_id(self):
        e = self._error(id_number="30111222")
        self.assertEqual(e.code, "E018")
        self.assertIn("880000088", str(e))

    def test_duplicate_within_a_minute(self):
        _check("880000088", amount=None)
        e = self._error()                                        # same body again
        self.assertEqual(e.code, "E409")

    def test_unknown_code_keeps_description(self):
        with mock.patch(REQUEST) as req:
            req.return_value = mock.Mock(status_code=200)
            req.return_value.json.return_value = {"has_error": True, "api_code": "E099",
                                                  "api_code_description": "Something new"}
            with self.assertRaises(ProviderError) as ctx:
                _provider().fetch_report(Subject(identity_number="880000088"))
        self.assertIn("Something new", str(ctx.exception))

    def test_unreadable_answer(self):
        with mock.patch(REQUEST) as req:
            req.return_value = mock.Mock(status_code=502)
            req.return_value.json.side_effect = ValueError
            with self.assertRaises(ProviderError):
                _provider().fetch_report(Subject(identity_number="880000088"))

    def test_missing_keys(self):
        with self.assertRaises(ProviderError):
            _provider(public="", private="").fetch_report(Subject(identity_number="880000088"))


class MetropolConnectionTests(SimpleTestCase):

    def setUp(self):
        sim.reset()

    def test_signature(self):
        h = _provider(public="PUB", private="PRIV")._headers('{"a":1}')
        ts = h["X-METROPOL-REST-API-TIMESTAMP"]
        self.assertEqual((len(ts), ts.isdigit()), (20, True))
        self.assertEqual(h["X-METROPOL-REST-API-HASH"], hashlib.sha256(f'PRIV{{"a":1}}PUB{ts}'.encode()).hexdigest())

    def test_sandbox_connection_test(self):
        with _via_simulator() as req:
            msg = _provider().test_connection()
        self.assertIn("accepted", msg)
        self.assertEqual(req.call_args_list[0].args[0], "GET")
        self.assertEqual(json.loads(req.call_args_list[1].kwargs["data"])["identity_number"], "880000088")

    def test_live_probe_uses_empty_id(self):
        with _via_simulator() as req:
            _provider("live").test_connection()                 # simulator answers E012, keys fine
        self.assertEqual(json.loads(req.call_args_list[1].kwargs["data"])["identity_number"], "")

    def test_connection_test_bad_keys(self):
        with _via_simulator():
            with self.assertRaises(ProviderError):
                _provider(private="WRONG").test_connection()

    @override_settings(METROPOL_SANDBOX_URL="http://localhost:8765/v2_1/")
    def test_base_url_override(self):
        _, req = _check("880000088")
        self.assertEqual(req.call_args.args[1], "http://localhost:8765/v2_1/report/credit_info")
