"""
Absa Bank Kenya — Absa Access API Gateway (developer.absa.africa).

Collections (collections_poll): Absa has no push notification for credits.
We poll the Statements API's intra-day statement — the only statement
available in "Absa Rest of Africa" markets, Kenya included (end-of-day
statements are South Africa only):

    GET {base}/statements/1.0/accounts/{accountId}/intraday-statement
        ?fromStatementDateTime=YYYY-MM-DD%20HH:MM:SS&pg=1&pgSize=30

Each Data.Transaction[] entry has TransactionId (unique, immutable),
CreditDebitIndicator (Credit|Debit), Status (Booked|Pending), BookingDateTime,
Amount{Amount,Currency} and TransactionInformation (free-text narrative).
Only booked credits are recorded. The payer's reference (loan number, ID,
phone) is found in the narrative. Every request is charged by Absa, so the
poll interval is a setting (default 10 minutes).

Auth: OAuth 2.0 *password* grant at OnePass over mTLS — client_id, the API
User's username (a GUID) and password, and the scope, all from Absa Access →
API Portal → API Access. The same client certificate goes on the token call
and every API call. A token lasts 10 minutes and requesting a new one
invalidates the old one, so one token per connection is cached and shared.

accountId = currency + branch code + six zeroes + account number, e.g.
KES00000770000000775001739. Test fills it in from GET /balances.

Payouts: not built. Absa's Domestic Payments API (EFT/RTGS, request signing)
doesn't state Kenya coverage and its account scheme needs a branch code, and
none of Absa's payment APIs pays M-Pesa in Kenya. To be confirmed with Absa
before we send money through it.
"""
import logging
import os
import re
import tempfile
import uuid
from contextlib import contextmanager
from datetime import datetime, time, timedelta
from decimal import Decimal, InvalidOperation
from urllib.parse import quote

import requests
from django.core.cache import cache
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from banking.providers.base import BankProvider, Field, IncomingPayment, ProviderError

logger = logging.getLogger("banking.absa")

ENVIRONMENTS = {
    # (API gateway, OnePass mTLS token endpoint)
    "ppe": ("https://api-ppe.absa.africa", "https://mtls.auth.ppe.absaaccess.co.za/connect/token"),
    "live": ("https://api.absa.africa", "https://mtls.auth.absaaccess.africa/connect/token"),
}
STATEMENTS = "/statements/1.0"
PAGE_SIZE = 30            # Absa's documented default; a short page means the last one
MAX_PAGES = 40
OVERLAP = timedelta(hours=3)   # re-read a window each poll; covers Pending→Booked and UTC/EAT ambiguity
TIMEOUT = (10, 100)            # Absa's documented request timeout is 100 s
TOKEN_TTL = 8 * 60             # tokens last 10 minutes
SYSTEM_USER = "LendPoint"


def _amount(value) -> Decimal:
    try:
        return Decimal(str(value)).quantize(Decimal("0.01"))
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError(f"Bad amount: {value!r}")


def _tenant_tz():
    from zoneinfo import ZoneInfo
    from settings.utils import get_tenant_timezone_name
    return ZoneInfo(get_tenant_timezone_name())


def _parse_when(value):
    dt = parse_datetime(str(value or "").strip())
    if dt is None:
        return timezone.now()
    if timezone.is_naive(dt):
        dt = timezone.make_aware(dt, _tenant_tz())
    return dt


def _digits(text):
    return "".join(c for c in (text or "") if c.isdigit())


def reference_from_narrative(narrative: str) -> str:
    """
    The part of Absa's free-text narrative that names the client.

    "...MINT#30111222..." → "30111222" (the paybill-style '#' convention);
    otherwise the first word that points at an open loan (loan number,
    national ID, membership number or phone); otherwise the whole narrative,
    so staff see it in Reconciliation.
    """
    text = (narrative or "").strip()
    if "#" in text:
        after = text.split("#", 1)[1].split()
        if after:
            return after[0]
    from banking.services.references import loan_for_reference

    for word in re.findall(r"[A-Za-z0-9+]{5,}", text):
        if loan_for_reference(word.upper()) is not None:
            return word
    return text


class AbsaProvider(BankProvider):
    countries = ["KE"]
    key = "absa"
    name = "Absa Bank Kenya (Absa Access)"
    short_name = "Absa Bank"
    description = "Account deposits posted to loans automatically. Payouts not available yet."
    capabilities = frozenset({"collections_poll"})
    fields = [
        Field("environment", "Environment", type="choice",
              choices=[("ppe", "Pre-production (testing)"), ("live", "Live")], default="ppe"),
        Field("client_id", "Client ID", help="Absa Access → API Portal → API Access"),
        Field("api_username", "API user", help="The API User's username — a code like 1111aaaa-11aa-…, not its label"),
        Field("api_password", "API user password", type="secret", help="Shown once when the API User is created"),
        Field("scope", "Scope", help="Exactly as shown against your OAuth client in API Access"),
        Field("client_secret", "Client secret", type="secret", required=False,
              help="Only if your OAuth client has one", advanced=True),
        Field("certificate_pem", "Client certificate (PEM)", type="pem",
              help="From API Access → certificates. For a .pfx file: openssl pkcs12 -in absa.pfx -clcerts -nokeys"),
        Field("private_key_pem", "Certificate private key (PEM)", type="pem",
              help="Unencrypted. From a .pfx file: openssl pkcs12 -in absa.pfx -nocerts -nodes"),
        Field("statement_account_id", "Absa account ID", required=False,
              help="Filled in when you click Test, e.g. KES00000770000000775001739", advanced=True),
        Field("poll_minutes", "Check for payments every", type="choice",
              choices=[("5", "5 minutes"), ("10", "10 minutes"), ("15", "15 minutes"), ("30", "30 minutes")],
              default="10", help="Absa charges for each statement request", advanced=True),
    ]
    setup_steps = [
        "Ask your Absa Transactional Banking Advisor to enable the Statements API (intra-day statements and "
        "balances) for your account on Absa Access, and to sign the API agreements.",
        "In Absa Access → API Portal → API Access: create an OAuth client and an API User, and generate a client "
        "certificate. Copy the Client ID, scope, API User code and password into this form.",
        "Paste the certificate and its private key (PEM). Start with Pre-production; switch to Live when Absa "
        "approves go-live.",
        "Click Test — it checks the credentials and links your account. Payments are then read automatically.",
        "Tell clients to put their loan number or ID number in the payment reference/narration "
        "(e.g. MINT#30111222) so payments post to the right loan. Unmatched deposits wait in Reconciliation.",
    ]

    # ── Plumbing ─────────────────────────────────────────────────────────────

    @property
    def environment(self):
        env = self.creds.get("environment") or "ppe"
        return env if env in ENVIRONMENTS else "ppe"

    @property
    def gateway(self):
        return ENVIRONMENTS[self.environment][0]

    @property
    def token_url(self):
        return ENVIRONMENTS[self.environment][1]

    @property
    def poll_minutes(self):
        try:
            return max(5, int(self.creds.get("poll_minutes") or self.poll_minutes_default))
        except (TypeError, ValueError):
            return self.poll_minutes_default

    @contextmanager
    def _client_cert(self):
        """requests needs the mTLS certificate and key as files; keep them only for the call."""
        cert, key = self.creds.get("certificate_pem", ""), self.creds.get("private_key_pem", "")
        if "BEGIN" not in cert or "BEGIN" not in key:
            raise ProviderError("Add the Absa client certificate and its private key (PEM).", code="NO_CERT")
        paths = []
        try:
            for body in (cert, key):
                fd, path = tempfile.mkstemp(suffix=".pem")
                paths.append(path)
                with os.fdopen(fd, "w") as fh:
                    fh.write(body.strip() + "\n")
            yield tuple(paths)
        finally:
            for path in paths:
                try:
                    os.remove(path)
                except OSError:
                    pass

    def _token_key(self):
        return f"absa_token:{self.connection.pk}:{self.environment}:{self.creds.get('api_username')}"

    def _token(self, force=False) -> str:
        key = self._token_key()
        if not force:
            token = cache.get(key)
            if token:
                return token
        data = {
            "grant_type": "password",
            "client_id": self.creds.get("client_id", ""),
            "username": self.creds.get("api_username", ""),
            "password": self.creds.get("api_password", ""),
            "scope": self.creds.get("scope", ""),
        }
        if self.creds.get("client_secret"):
            data["client_secret"] = self.creds["client_secret"]
        try:
            with self._client_cert() as cert:
                resp = requests.post(self.token_url, data=data, cert=cert, timeout=TIMEOUT)
        except requests.exceptions.SSLError as e:
            raise ProviderError(f"Absa didn't accept the client certificate: {e}", code="CERT")
        except requests.RequestException as e:
            raise ProviderError(f"Couldn't reach Absa: {e}", code="NETWORK")
        try:
            body = resp.json()
        except ValueError:
            body = {}
        if resp.status_code >= 400:
            reason = body.get("error") or f"HTTP {resp.status_code}"
            hint = {
                "unauthorized_client": "check the API user and its password",
                "invalid_client": "check the Client ID (and secret, if any)",
                "invalid_scope": "check the scope matches API Access exactly",
                "invalid_grant": "check the API user and its password",
            }.get(reason, "check the credentials in Absa Access → API Access")
            raise ProviderError(f"Absa refused the login ({reason}) — {hint}.", code=str(reason)[:30])
        token = body.get("access_token")
        if not token:
            raise ProviderError("Absa didn't return an access token.", code="NO_TOKEN")
        try:
            ttl = int(body.get("expires_in") or 600)
        except (TypeError, ValueError):
            ttl = 600
        cache.set(key, token, max(60, min(ttl - 120, TOKEN_TTL)))
        return token

    def _get(self, path, query=""):
        """GET a Statements API path. Retries once with a fresh token on 401."""
        url = self.gateway + STATEMENTS + path + (f"?{query}" if query else "")
        for attempt in (1, 2):
            token = self._token(force=attempt == 2)
            request_id = str(uuid.uuid4())
            headers = {
                "Authorization": f"Bearer {token}",
                "Accept": "application/json",
                "X-Absa-ClientInteractionId": request_id,
                "X-Correlation-ID": request_id,
                "X-Absa-Initiating-UserId": SYSTEM_USER,
                "X-Absa-Nonce": uuid.uuid4().hex,
            }
            try:
                with self._client_cert() as cert:
                    resp = requests.get(url, headers=headers, cert=cert, timeout=TIMEOUT)
            except requests.RequestException as e:
                raise ProviderError(f"Couldn't reach Absa: {e}", code="NETWORK")
            if resp.status_code == 401 and attempt == 1:
                cache.delete(self._token_key())
                continue
            break
        try:
            body = resp.json()
        except ValueError:
            body = {}
        if resp.status_code == 403:
            raise ProviderError("Absa says this API user isn't entitled to the Statements API for this account — "
                                "ask your Absa advisor to add the entitlement.", code="HTTP_403")
        if resp.status_code == 404:
            return 404, body
        if resp.status_code == 429:
            raise ProviderError("Absa is limiting requests — will try again on the next check.", code="HTTP_429")
        if resp.status_code >= 400:
            detail = ""
            errors = body.get("Errors") if isinstance(body, dict) else None
            if isinstance(errors, list) and errors and isinstance(errors[0], dict):
                detail = errors[0].get("Message") or errors[0].get("ErrorCode") or ""
            detail = detail or (body.get("Message") if isinstance(body, dict) else "") or ""
            raise ProviderError(f"Absa error (HTTP {resp.status_code}) {detail}".strip(),
                                code=f"HTTP_{resp.status_code}")
        return resp.status_code, body

    # ── Setup ────────────────────────────────────────────────────────────────

    def _find_account_id(self):
        """The accountId of this connection's account, from GET /balances."""
        _, body = self._get("/balances")
        balances = ((body or {}).get("Data") or {}).get("Balance") or []
        want = _digits(self.connection.account_number)
        for bal in balances:
            account_id = str(bal.get("AccountId") or "")
            if want and _digits(account_id).endswith(want):
                return account_id, bal
        seen = ", ".join(sorted({str(b.get("AccountId")) for b in balances if b.get("AccountId")})) or "none"
        raise ProviderError(f"Absa didn't list account {self.connection.account_number} for this API user "
                            f"(accounts found: {seen}).", code="NO_ACCOUNT")

    def _remember_account_id(self, account_id):
        creds = dict(self.connection.credentials)
        if creds.get("statement_account_id") != account_id:
            creds["statement_account_id"] = account_id
            self.connection.credentials = creds
            self.connection.save(update_fields=["credentials_json", "updated_at"])
            self.creds = creds

    def account_id(self):
        account_id = (self.creds.get("statement_account_id") or "").strip()
        if account_id:
            return account_id
        account_id, _ = self._find_account_id()
        self._remember_account_id(account_id)
        return account_id

    def test_connection(self):
        self._token(force=True)
        account_id, bal = self._find_account_id()
        self._remember_account_id(account_id)
        amount = (bal.get("Amount") or {}) if isinstance(bal.get("Amount"), dict) else {}
        money = f" Balance {amount.get('Currency', '')} {amount.get('Amount')}." if amount.get("Amount") else ""
        return f"Connected to Absa — account {account_id} linked.{money}"

    # ── Collections ──────────────────────────────────────────────────────────

    def _fetch(self, account_id, since_local):
        stamp = quote(since_local.strftime("%Y-%m-%d %H:%M:%S"), safe=":-")
        rows = []
        for page in range(1, MAX_PAGES + 1):
            status, body = self._get(f"/accounts/{quote(account_id)}/intraday-statement",
                                     f"fromStatementDateTime={stamp}&pg={page}&pgSize={PAGE_SIZE}")
            if status == 404:        # no statement yet today
                break
            batch = ((body or {}).get("Data") or {}).get("Transaction") or []
            rows.extend(batch)
            if len(batch) < PAGE_SIZE:
                break
        else:
            logger.warning("[Absa] Stopped at %s pages for connection %s", MAX_PAGES, self.connection.pk)
        return rows

    def poll_incoming(self, since):
        account_id = self.account_id()
        tz = _tenant_tz()
        since_local = (since - OVERLAP).astimezone(tz).replace(tzinfo=None, microsecond=0)
        try:
            rows = self._fetch(account_id, since_local)
        except ProviderError as e:
            # The intra-day statement is today's only; if Absa won't take a time
            # from yesterday, ask from today's midnight.
            if e.code != "HTTP_400":
                raise
            midnight = datetime.combine(timezone.now().astimezone(tz).date(), time.min)
            rows = self._fetch(account_id, midnight)
        return [p for p in (self.parse_transaction(r) for r in rows) if p is not None]

    def parse_transaction(self, row):
        """One intra-day statement entry → IncomingPayment, or None for anything but a booked credit."""
        if not isinstance(row, dict):
            return None
        if str(row.get("CreditDebitIndicator") or "").lower() != "credit":
            return None
        if str(row.get("Status") or "").lower() != "booked":
            return None
        amount = row.get("Amount") or {}
        reference = str(row.get("TransactionId") or row.get("TransactionReference") or "").strip()
        if not reference:
            logger.warning("[Absa] Credit without TransactionId skipped: %s", row)
            return None
        narrative = str(row.get("TransactionInformation") or "").strip()
        return IncomingPayment(
            bank_reference=reference,
            secondary_reference=str(row.get("TransactionReference") or "").strip(),
            amount=_amount(amount.get("Amount")),
            currency=str(amount.get("Currency") or "KES").upper(),
            received_at=_parse_when(row.get("BookingDateTime") or row.get("ValueDate")),
            account_reference=reference_from_narrative(narrative),
            payment_mode="Absa deposit",
            credited_account=str(row.get("AccountId") or ""),
            raw=row,
        )
