"""
MTN Mobile Money — MoMo Open API (momodeveloper.mtn.com).

Two MTN products, each with its own subscription key, API user and API key:

  Collection    Request to Pay: the client gets a prompt on their phone and
                approves it with their PIN.
                  POST /collection/v1_0/requesttopay           202, outcome later
                  GET  /collection/v1_0/requesttopay/{ref}     PENDING | SUCCESSFUL | FAILED
  Disbursement  Transfer: a loan sent to the borrower's MoMo wallet.
                  POST /disbursement/v1_0/transfer             202, outcome later
                  GET  /disbursement/v1_0/transfer/{ref}

Auth: POST /{product}/token/ with Basic(api user : api key) and the product's
Ocp-Apim-Subscription-Key; the bearer token lasts an hour. Every call also
carries X-Target-Environment ("sandbox", or "mtnuganda" etc. in production).

Outcomes: MTN's callbacks are not signed, so their body is never trusted.
A callback (or the poll in banking.services.polling, which also covers
sandbox, where MTN sends no callbacks) makes us GET the request or transfer
from MTN with our own credentials, and only that answer moves money.

The reference (X-Reference-Id) is our CollectionRequest id for collections,
and for payouts a UUID derived from the payout, so asking MTN about a payout
whose send timed out is always possible: 404 after a while means it never
arrived and no money moved.

Sandbox: create an API user and key with `manage.py momo_sandbox_user`; the
sandbox only takes EUR. Production keys come from the MoMo partner portal
once MTN Uganda has signed the lender up; the callback host is registered
with MTN there.
"""
import base64
import hashlib
import logging
import uuid
from datetime import timedelta
from decimal import Decimal, InvalidOperation

import requests
from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

from banking.providers.base import BankProvider, Field, PayoutResult, ProviderError, RequestResult

logger = logging.getLogger("banking.mtn_momo")

BASE_URLS = {
    "sandbox": "https://sandbox.momodeveloper.mtn.com",
    "live": "https://proxy.momoapi.mtn.com",
}
TARGET_ENVIRONMENTS = [
    ("mtnuganda", "Uganda"),
    ("mtnghana", "Ghana"),
    ("mtnrwanda", "Rwanda"),
    ("mtnzambia", "Zambia"),
    ("mtncameroon", "Cameroon"),
    ("mtnivorycoast", "Côte d'Ivoire"),
    ("mtnbenin", "Benin"),
    ("mtncongo", "Congo-Brazzaville"),
    ("mtnguineaconakry", "Guinea"),
    ("mtnswaziland", "Eswatini"),
    ("mtnliberia", "Liberia"),
]
TIMEOUT = (10, 45)
# Currencies MoMo takes as whole numbers.
WHOLE_CURRENCIES = {"UGX", "RWF", "XAF", "XOF", "GNF", "LRD"}
# A payout reference MTN still doesn't know after this never reached it.
UNKNOWN_AFTER = timedelta(minutes=10)


def msisdn(phone: str) -> str:
    """MoMo wants the number with its country code and no '+': 256772123456."""
    from members.utils.normalize_phone import normalize_phone
    normalized = normalize_phone(phone or "")
    if not normalized.startswith("+"):
        raise ProviderError(f"'{phone}' isn't a valid phone number.", code="BAD_PHONE")
    return normalized[1:]


def payout_reference_id(payout) -> str:
    """The X-Reference-Id for a payout: a v4-format UUID fixed by the payout, so it can be asked about later."""
    digest = hashlib.sha256(f"momo-payout:{payout.callback_secret}".encode()).digest()
    return str(uuid.UUID(bytes=digest[:16], version=4))


def _reason(data) -> tuple:
    reason = data.get("reason")
    if isinstance(reason, dict):
        return str(reason.get("code") or ""), str(reason.get("message") or reason.get("code") or "")
    return str(reason or ""), str(reason or "")


def _decimal(value):
    try:
        return Decimal(str(value)).quantize(Decimal("0.01"))
    except (InvalidOperation, TypeError, ValueError):
        return None


# MTN's failure reasons, in words a loan officer can pass on.
REASONS = {
    "APPROVAL_REJECTED": "The client declined the prompt.",
    "PAYER_NOT_FOUND": "That number isn't registered for MTN MoMo.",
    "PAYEE_NOT_FOUND": "That number isn't registered for MTN MoMo.",
    "NOT_ENOUGH_FUNDS": "Not enough money on the MoMo account.",
    "PAYER_LIMIT_REACHED": "The client's MoMo limit was reached.",
    "PAYEE_NOT_ALLOWED_TO_RECEIVE": "That MoMo account can't receive money.",
    "EXPIRED": "The client didn't answer the prompt in time.",
    "TRANSACTION_CANCELED": "The transaction was cancelled.",
    "NOT_ALLOWED": "MTN didn't allow this transaction.",
    "NOT_ALLOWED_TARGET_ENVIRONMENT": "These keys aren't for this MTN country — check the target environment.",
    "INVALID_CALLBACK_URL_HOST": "The callback host isn't the one registered with MTN.",
    "INVALID_CURRENCY": "MTN doesn't take this currency here (the sandbox only takes EUR).",
    "INTERNAL_PROCESSING_ERROR": "MTN had an internal error.",
    "SERVICE_UNAVAILABLE": "MTN MoMo is unavailable right now.",
    "COULD_NOT_PERFORM_TRANSACTION": "MTN couldn't complete the transaction.",
}


def _explain(code, message):
    return REASONS.get(code) or message or code or "MTN MoMo didn't complete it."


class MtnMomoProvider(BankProvider):
    key = "mtn_momo"
    name = "MTN MoMo (MoMo API)"
    short_name = "MTN MoMo"
    kind = "mobile_money"
    wallet_name = "MTN MoMo"
    ledger_account = "1020"           # MTN Mobile Money in the chart of accounts
    countries = ["UG", "GH", "RW", "ZM", "CM", "CI", "BJ", "CG", "GN", "SZ", "LR"]
    description = "Payment prompts to clients' phones posted to loans; loans sent to MoMo wallets."
    capabilities = frozenset({"collections_request", "payout_mobile"})
    fields = [
        Field("environment", "Environment", type="choice",
              choices=[("sandbox", "Sandbox (testing)"), ("live", "Live")], default="sandbox"),
        Field("collection_subscription_key", "Collections subscription key", type="secret",
              help="MoMo portal → Profile → Collection product → Primary key"),
        Field("collection_api_user", "Collections API user", help="The API user (a UUID) for Collections"),
        Field("collection_api_key", "Collections API key", type="secret"),
        Field("disbursement_subscription_key", "Disbursements subscription key", type="secret", required=False,
              help="Only to send loans to MoMo — Disbursement product → Primary key"),
        Field("disbursement_api_user", "Disbursements API user", required=False),
        Field("disbursement_api_key", "Disbursements API key", type="secret", required=False),
        Field("target_environment", "MTN country", type="choice", choices=TARGET_ENVIRONMENTS,
              default="mtnuganda", advanced=True, help="X-Target-Environment for live keys"),
        Field("callbacks", "Callbacks", type="choice",
              choices=[("on", "On — MTN calls us back"), ("off", "Off — we check every few minutes")],
              default="on", advanced=True, help="Live only; the host must be the one registered with MTN"),
    ]
    setup_steps = [
        "Ask MTN MoMo Uganda (momo business / partner team) to sign you up for the MoMo API: Collections to "
        "receive repayments, Disbursements to send loans.",
        "To test first, subscribe to Collections and Disbursements on momodeveloper.mtn.com and make sandbox "
        "API users with `python manage.py momo_sandbox_user <subscription key>`.",
        "For live, copy each product's subscription key, API user and API key from the MoMo partner portal.",
        "Register the callback host shown here with MTN (live only). Results are also checked every few "
        "minutes, so a missed callback never loses a payment.",
        "Click Test. Then switch on 'Send loans from this account' to add MTN MoMo to Auto Disburse.",
    ]

    # ── Setup ────────────────────────────────────────────────────────────────

    @classmethod
    def callback_host(cls):
        return getattr(settings, "MPESA_CALLBACK_DOMAIN", f"api.{settings.BASE_DOMAIN}")

    @classmethod
    def public_details(cls, creds):
        return {"callback_host": cls.callback_host()}

    @classmethod
    def check_settings(cls, creds, payouts_enabled):
        if not payouts_enabled:
            return {}
        missing = [f for f in ("disbursement_subscription_key", "disbursement_api_user", "disbursement_api_key")
                   if not creds.get(f)]
        return {f: "Needed to send loans to MoMo." for f in missing}

    @property
    def sandbox(self):
        return (self.creds.get("environment") or "sandbox") != "live"

    @property
    def base_url(self):
        return BASE_URLS["sandbox" if self.sandbox else "live"]

    @property
    def target_environment(self):
        return "sandbox" if self.sandbox else (self.creds.get("target_environment") or "mtnuganda")

    @property
    def currency(self):
        if self.sandbox:
            return "EUR"
        from settings.utils import tenant_currency_code
        return tenant_currency_code("UGX")

    def _amount(self, amount) -> str:
        amount = Decimal(str(amount))
        if self.currency in WHOLE_CURRENCIES or amount == amount.to_integral_value():
            return str(int(amount.to_integral_value()))
        return f"{amount:.2f}"

    def _keys(self, product):
        sub = self.creds.get(f"{product}_subscription_key", "")
        user = self.creds.get(f"{product}_api_user", "")
        key = self.creds.get(f"{product}_api_key", "")
        if not (sub and user and key):
            what = "Collections" if product == "collection" else "Disbursements"
            raise ProviderError(f"MTN MoMo {what} isn't set up — add its subscription key, API user and API key.",
                                code="NOT_CONFIGURED")
        return sub, user, key

    def _token(self, product, force=False):
        sub, user, key = self._keys(product)
        cache_key = f"momo_token:{self.connection.pk}:{product}:{user}:{self.base_url}"
        if not force:
            token = cache.get(cache_key)
            if token:
                return token
        basic = base64.b64encode(f"{user}:{key}".encode()).decode()
        try:
            resp = requests.post(f"{self.base_url}/{product}/token/", timeout=TIMEOUT,
                                 headers={"Authorization": f"Basic {basic}", "Ocp-Apim-Subscription-Key": sub})
        except requests.RequestException as e:
            raise ProviderError(f"Couldn't reach MTN MoMo: {e}", code="NETWORK")
        if resp.status_code >= 400:
            what = "Collections" if product == "collection" else "Disbursements"
            raise ProviderError(
                f"MTN refused the {what} credentials (HTTP {resp.status_code}). Check the subscription key, "
                f"API user and API key, and that they're {'sandbox' if self.sandbox else 'live'} keys.",
                code=f"HTTP_{resp.status_code}",
            )
        data = resp.json()
        token = data.get("access_token")
        if not token:
            raise ProviderError("MTN didn't return an access token.", code="NO_TOKEN")
        try:
            ttl = int(data.get("expires_in") or 3600)
        except (TypeError, ValueError):
            ttl = 3600
        cache.set(cache_key, token, max(60, ttl - 120))
        return token

    def _headers(self, product, reference_id=None, callback_url=None):
        sub, _, _ = self._keys(product)
        headers = {
            "Authorization": f"Bearer {self._token(product)}",
            "Ocp-Apim-Subscription-Key": sub,
            "X-Target-Environment": self.target_environment,
            "Content-Type": "application/json",
        }
        if reference_id:
            headers["X-Reference-Id"] = reference_id
        # The sandbox never calls back and rejects a callback it can't reach; live
        # takes only the host registered with MTN.
        if callback_url and not self.sandbox and (self.creds.get("callbacks") or "on") == "on":
            headers["X-Callback-Url"] = callback_url
        return headers

    def _get(self, product, path):
        try:
            resp = requests.get(f"{self.base_url}/{product}{path}", headers=self._headers(product), timeout=TIMEOUT)
        except requests.RequestException as e:
            raise ProviderError(f"Couldn't reach MTN MoMo: {e}", code="NETWORK")
        if resp.status_code == 404:
            return 404, {}
        if resp.status_code >= 400:
            raise ProviderError(f"MTN MoMo error (HTTP {resp.status_code}).", code=f"HTTP_{resp.status_code}")
        try:
            return resp.status_code, resp.json()
        except ValueError:
            return resp.status_code, {}

    def _post(self, product, path, body, reference_id, callback_url=None):
        """(status, data). Raises ProviderError; `sent` is True when MTN may have accepted it."""
        try:
            resp = requests.post(f"{self.base_url}/{product}{path}", json=body, timeout=TIMEOUT,
                                 headers=self._headers(product, reference_id, callback_url))
        except requests.ConnectionError as e:
            raise ProviderError(f"Couldn't reach MTN MoMo: {e}", code="NETWORK", sent=False)
        except requests.Timeout:
            raise ProviderError("MTN MoMo didn't answer in time — it may still go through.", code="TIMEOUT", sent=True)
        if resp.status_code >= 500:
            raise ProviderError(f"MTN MoMo error (HTTP {resp.status_code}) — it may still go through.",
                                code=f"HTTP_{resp.status_code}", sent=True)
        try:
            data = resp.json() if resp.content else {}
        except ValueError:
            data = {"raw": resp.text[:2000]}
        return resp.status_code, data

    def test_connection(self):
        parts = []
        for product, label in (("collection", "Collections"), ("disbursement", "Disbursements")):
            if product == "disbursement" and not self.creds.get("disbursement_api_user"):
                continue
            self._token(product, force=True)
            _, data = self._get(product, "/v1_0/account/balance")
            balance = data.get("availableBalance")
            parts.append(f"{label} OK" + (f" (balance {data.get('currency', '')} {balance})" if balance else ""))
        env = "sandbox" if self.sandbox else self.target_environment
        return f"Connected to MTN MoMo {env} — " + ", ".join(parts) + "."

    # ── Collections: Request to Pay ─────────────────────────────────────────

    def request_payment(self, request, callback_url):
        body = {
            "amount": self._amount(request.amount),
            "currency": self.currency,
            "externalId": request.account_reference[:50],
            "payer": {"partyIdType": "MSISDN", "partyId": msisdn(request.phone)},
            "payerMessage": f"Loan repayment {request.account_reference}"[:160],
            "payeeNote": f"{request.account_reference}"[:160],
        }
        try:
            status, data = self._post("collection", "/v1_0/requesttopay", body, str(request.id), callback_url)
        except ProviderError as e:
            if e.sent:
                # MTN may have it: keep waiting and ask it later.
                return RequestResult(RequestResult.PENDING, code=e.code, message=str(e))
            raise
        if status in (200, 201, 202, 409):    # 409: this reference is already with MTN
            return RequestResult(RequestResult.PENDING, raw=data)
        code = str(data.get("code") or f"HTTP_{status}")
        return RequestResult(RequestResult.FAILED, code=code,
                             message=_explain(code, data.get("message")), raw=data)

    def check_request(self, request):
        status, data = self._get("collection", f"/v1_0/requesttopay/{request.id}")
        if status == 404:
            return RequestResult(RequestResult.FAILED, code="NOT_FOUND",
                                 message="MTN has no record of this request.")
        state = str(data.get("status") or "").upper()
        if state == "SUCCESSFUL":
            return RequestResult(RequestResult.COMPLETED, str(data.get("financialTransactionId") or ""),
                                 _decimal(data.get("amount")), str(data.get("currency") or ""), raw=data)
        if state in ("FAILED", "REJECTED", "TIMEOUT", "EXPIRED", "CANCELLED"):
            code, message = _reason(data)
            code = code or state
            return RequestResult(RequestResult.FAILED, code=code, message=_explain(code, message), raw=data)
        return RequestResult(RequestResult.PENDING, raw=data)

    # ── Payouts: Transfer ───────────────────────────────────────────────────

    def _payee_active(self, number):
        """False only when MTN says the number has no MoMo account; None when it can't say."""
        try:
            status, data = self._get("disbursement", f"/v1_0/accountholder/msisdn/{number}/active")
        except ProviderError:
            return None
        if status == 404:
            return None
        return data.get("result") if isinstance(data.get("result"), bool) else None

    def send_money(self, payout, callback_url):
        if payout.channel != payout.Channel.MOBILE:
            raise ProviderError("MTN MoMo only sends to MoMo numbers.", code="CHANNEL")
        number = msisdn(payout.destination_phone)
        if self._payee_active(number) is False:
            return PayoutResult(PayoutResult.FAILED, code="PAYEE_NOT_FOUND", message=REASONS["PAYEE_NOT_FOUND"])
        body = {
            "amount": self._amount(payout.amount),
            "currency": self.currency,
            "externalId": payout.reference,
            "payee": {"partyIdType": "MSISDN", "partyId": number},
            "payerMessage": f"Loan {payout.loan.application_ref}"[:160],
            "payeeNote": f"Loan {payout.loan.application_ref}"[:160],
        }
        status, data = self._post("disbursement", "/v1_0/transfer", body, payout_reference_id(payout), callback_url)
        if status in (200, 201, 202, 409):
            return PayoutResult(PayoutResult.PROCESSING, raw=data)
        code = str(data.get("code") or f"HTTP_{status}")
        return PayoutResult(PayoutResult.FAILED, code=code, message=_explain(code, data.get("message")), raw=data)

    def check_payout(self, payout):
        status, data = self._get("disbursement", f"/v1_0/transfer/{payout_reference_id(payout)}")
        if status == 404:
            sent = payout.sent_at or payout.created_at
            if sent and timezone.now() - sent > UNKNOWN_AFTER:
                return PayoutResult(PayoutResult.FAILED, code="NOT_FOUND",
                                    message="MTN never received this payout — no money was sent.")
            return PayoutResult(PayoutResult.PROCESSING)
        state = str(data.get("status") or "").upper()
        txn_id = str(data.get("financialTransactionId") or "")
        if state == "SUCCESSFUL":
            return PayoutResult(PayoutResult.COMPLETED, txn_id, "SUCCESSFUL", "", data, timezone.now())
        if state in ("FAILED", "REJECTED", "TIMEOUT", "EXPIRED", "CANCELLED"):
            code, message = _reason(data)
            code = code or state
            return PayoutResult(PayoutResult.FAILED, txn_id, code, _explain(code, message), data)
        return PayoutResult(PayoutResult.PROCESSING, raw=data)

    def parse_payout_callback(self, payout, payload):
        # The callback only tells us to look; MTN's API has the real answer.
        return self.check_payout(payout)
