"""
Absa Bank Kenya: collections read from the Statements API intra-day statement
(Absa has no push notification). Shapes follow Absa's published
statements_V1.0 OpenAPI (developer.absa.africa/assets/swagger/statements_V1.0.yml).

Only booked credits are recorded; the payer's reference is found in the
narrative; re-reading an overlapping window posts each payment once; a bank
error is recorded on the connection and doesn't stop other banks.
"""
from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal
from unittest import mock

from django.core.cache import cache
from django.utils import timezone

from banking.models import BankConnection, BankTransaction
from banking.providers.absa import AbsaProvider, reference_from_narrative
from banking.providers.base import ProviderError
from banking.services import polling
from banking.tests.test_banking import _BankFixture

D = Decimal
ABSA_ACCOUNT = "0775001739"
ACCOUNT_ID = "KES00000770000000775001739"
PEM_CERT = "-----BEGIN CERTIFICATE-----\nMIIB\n-----END CERTIFICATE-----"
PEM_KEY = "-----BEGIN PRIVATE KEY-----\nMIIE\n-----END PRIVATE KEY-----"


def _row(n, amount="2500.00", narrative="MINT#30111222", indicator="Credit", status="Booked"):
    return {
        "AccountId": ACCOUNT_ID, "TransactionId": f"ABS{n:08d}", "TransactionReference": f"FT{n}",
        "CreditDebitIndicator": indicator, "Status": status,
        "BookingDateTime": "2026-11-23T09:15:00+03:00", "ValueDate": "2026-11-23",
        "TransactionInformation": narrative,
        "Amount": {"Amount": amount, "Currency": "KES"},
    }


class _Resp:
    def __init__(self, status, body):
        self.status_code, self._body = status, body

    def json(self):
        return self._body


class AbsaTests(_BankFixture):

    def setUp(self):
        super().setUp()
        cache.clear()
        self.absa = BankConnection(provider="absa", label="Absa", account_number=ABSA_ACCOUNT,
                                   account_name="Mint Mine Finance")
        self.absa.credentials = {
            "environment": "ppe", "client_id": "cid", "api_username": "1111-2222", "api_password": "pw",
            "scope": "statements", "certificate_pem": PEM_CERT, "private_key_pem": PEM_KEY,
            "statement_account_id": ACCOUNT_ID, "poll_minutes": "10",
        }
        self.absa.save()

    def _statement(self, *rows):
        """Patch the provider's GET: one page of intra-day rows."""
        return mock.patch.object(AbsaProvider, "_get", return_value=(200, {"Data": {"Transaction": list(rows)}}))

    # ── parsing ──────────────────────────────────────────────────────────────

    def test_only_booked_credits_are_payments(self):
        p = self.absa.client()
        self.assertIsNotNone(p.parse_transaction(_row(1)))
        self.assertIsNone(p.parse_transaction(_row(2, indicator="Debit")))
        self.assertIsNone(p.parse_transaction(_row(3, status="Pending")))

    def test_parsed_fields(self):
        pay = self.absa.client().parse_transaction(_row(7, amount="1500.5"))
        self.assertEqual((pay.bank_reference, pay.amount, pay.currency), ("ABS00000007", D("1500.50"), "KES"))
        self.assertEqual(pay.account_reference, "30111222")
        self.assertEqual(pay.received_at, datetime(2026, 11, 23, 6, 15, tzinfo=dt_timezone.utc))

    def test_reference_found_in_free_narrative(self):
        loan = self._disbursed_loan("10000")
        self.assertEqual(reference_from_narrative("MINT#30111222 JOHN"), "30111222")
        self.assertEqual(reference_from_narrative(f"DEPOSIT {loan.application_ref} BRANCH 077"),
                         loan.application_ref)
        self.assertEqual(reference_from_narrative("CASH DEPOSIT 30111222 THANKS"), "30111222")
        self.assertEqual(reference_from_narrative("SALARY NOV"), "SALARY NOV")   # nothing matches → kept

    # ── polling ──────────────────────────────────────────────────────────────

    def test_poll_posts_to_the_loan_and_records_sync(self):
        loan = self._disbursed_loan("10000")
        with self._statement(_row(1, "3000", f"CASH DEP {loan.application_ref}"), _row(2, indicator="Debit")):
            new = polling.poll_connection(self.absa)
        self.assertEqual(new, 1)
        txn = BankTransaction.objects.get(connection=self.absa)
        self.assertEqual((txn.status, txn.loan, txn.amount), ("posted", loan, D("3000.00")))
        self.assertEqual(self._paid(loan), D("3000"))
        self.absa.refresh_from_db()
        self.assertIsNotNone(self.absa.last_synced_at)
        self.assertEqual(self.absa.sync_error, "")

    def test_overlapping_polls_post_once(self):
        loan = self._disbursed_loan("10000")
        rows = [_row(1, "3000"), _row(2, "1000")]
        with self._statement(*rows):
            self.assertEqual(polling.poll_connection(self.absa), 2)
            self.assertEqual(polling.poll_connection(self.absa), 0)
        self.assertEqual(BankTransaction.objects.filter(connection=self.absa).count(), 2)
        self.assertEqual(self._paid(loan), D("4000"))

    def test_unmatched_deposit_goes_to_suspense(self):
        with self._statement(_row(1, "800", "TRANSFER FROM OWNER")):
            polling.poll_connection(self.absa)
        self.assertEqual(BankTransaction.objects.get(connection=self.absa).status, "suspense")

    def test_bank_error_is_recorded_and_poll_due_carries_on(self):
        with mock.patch.object(AbsaProvider, "_get", side_effect=ProviderError("Absa error (HTTP 500)", code="HTTP_500")):
            checked, new = polling.poll_due()
        self.assertEqual((checked, new), (1, 0))
        self.absa.refresh_from_db()
        self.assertIn("HTTP 500", self.absa.sync_error)
        self.assertIsNone(self.absa.last_synced_at)

    def test_poll_due_respects_the_interval(self):
        self.absa.last_synced_at = timezone.now() - timedelta(minutes=3)
        self.absa.save(update_fields=["last_synced_at"])
        self.assertFalse(polling.is_due(self.absa))
        self.absa.last_synced_at = timezone.now() - timedelta(minutes=10)
        self.assertTrue(polling.is_due(self.absa))

    def test_equity_is_not_polled(self):
        self.assertFalse(polling.polls(self.conn))
        self.assertTrue(polling.polls(self.absa))

    def test_window_overlaps_and_is_sent_as_local_time(self):
        since = datetime(2026, 11, 23, 9, 0, tzinfo=dt_timezone.utc)     # 12:00 EAT
        with mock.patch.object(AbsaProvider, "_get", return_value=(200, {"Data": {"Transaction": []}})) as get:
            self.absa.client().poll_incoming(since)
        query = get.call_args[0][1]
        self.assertIn("fromStatementDateTime=2026-11-23%2009:00:00", query)   # 12:00 EAT − 3 h overlap

    # ── auth and setup ───────────────────────────────────────────────────────

    def test_token_uses_password_grant_with_client_certificate(self):
        with mock.patch("banking.providers.absa.requests.post",
                        return_value=_Resp(200, {"access_token": "tok", "expires_in": 600})) as post:
            self.assertEqual(self.absa.client()._token(force=True), "tok")
        kwargs = post.call_args.kwargs
        self.assertEqual(post.call_args.args[0], "https://mtls.auth.ppe.absaaccess.co.za/connect/token")
        self.assertEqual(kwargs["data"]["grant_type"], "password")
        self.assertEqual((kwargs["data"]["username"], kwargs["data"]["scope"]), ("1111-2222", "statements"))
        self.assertEqual(len(kwargs["cert"]), 2)        # (certificate file, key file), deleted afterwards

    def test_refused_login_explains_itself(self):
        with mock.patch("banking.providers.absa.requests.post",
                        return_value=_Resp(400, {"error": "invalid_scope"})):
            with self.assertRaisesMessage(ProviderError, "scope"):
                self.absa.client()._token(force=True)

    def test_missing_certificate_is_refused_before_calling_absa(self):
        creds = dict(self.absa.credentials, certificate_pem="")
        self.absa.credentials = creds
        with mock.patch("banking.providers.absa.requests.post") as post:
            with self.assertRaisesMessage(ProviderError, "certificate"):
                self.absa.client()._token(force=True)
        post.assert_not_called()

    def test_test_links_the_account_id_from_balances(self):
        self.absa.credentials = dict(self.absa.credentials, statement_account_id="")
        self.absa.save()
        balances = {"Data": {"Balance": [
            {"AccountId": "KES00000770000000111111111", "Amount": {"Amount": "1", "Currency": "KES"}},
            {"AccountId": ACCOUNT_ID, "Amount": {"Amount": "52000.00", "Currency": "KES"}},
        ]}}
        with mock.patch.object(AbsaProvider, "_token", return_value="tok"), \
                mock.patch.object(AbsaProvider, "_get", return_value=(200, balances)):
            message = self.absa.client().test_connection()
        self.assertIn(ACCOUNT_ID, message)
        self.absa.refresh_from_db()
        self.assertEqual(self.absa.credentials["statement_account_id"], ACCOUNT_ID)

    def test_absa_has_no_payouts(self):
        from banking.api.serializers import BankConnectionSerializer
        ser = BankConnectionSerializer(self.absa, data={"payouts_enabled": True}, partial=True)
        self.assertFalse(ser.is_valid())
        self.assertIn("payouts_enabled", ser.errors)
