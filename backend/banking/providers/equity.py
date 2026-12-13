"""
Equity Bank — Jenga API v3 (Finserve).

Collections: JengaHQ → Settings → IPN posts every credit to our URL with
HTTP Basic Auth (the username/password generated on the connection). The
payer's account text arrives in transaction.billNumber ("MINT#30111222").

Payouts (signed with the connection's RSA key; staff upload the public key in
JengaHQ):
  to M-Pesa        /remittance/sendmobile            result → callbackUrl
  to Equity        /remittance/internalBankTransfer  result in the response
  to another bank  /remittance/pesalinkacc           result in the response

Signature = Base64(RSA-SHA256(fields concatenated in the order Jenga lists
for that endpoint)).
"""
import base64
import hmac
import logging
from datetime import datetime
from decimal import Decimal, InvalidOperation

import requests
from django.core.cache import cache
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from banking.providers.base import BankProvider, Field, IncomingPayment, PayoutResult, ProviderError

logger = logging.getLogger("banking.equity")

BASE_URLS = {
    "sandbox": "https://uat.finserve.africa",
    "live": "https://api.finserve.africa",
}
TOKEN_PATH = "/authentication/api/v3/authenticate/merchant"
REMITTANCE = "/v3-apis/transaction-api/v3.0/remittance"
EQUITY_BANK_CODE = "68"
TIMEOUT = (10, 45)   # connect, read


def _local_phone(phone: str) -> str:
    """Jenga's examples use the local format: 0722000000."""
    digits = "".join(c for c in (phone or "") if c.isdigit())
    if digits.startswith("254") and len(digits) == 12:
        return "0" + digits[3:]
    if len(digits) == 9:
        return "0" + digits
    return digits


def _amount(value) -> Decimal:
    try:
        return Decimal(str(value)).quantize(Decimal("0.01"))
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError(f"Bad amount: {value!r}")


def _parse_when(value):
    if not value:
        return timezone.now()
    text = str(value).strip()
    dt = parse_datetime(text.replace(" ", "T", 1) if "T" not in text else text)
    if dt is None:
        for fmt in ("%d/%m/%Y %H:%M:%S", "%Y-%m-%d", "%d-%m-%Y %H:%M:%S", "%Y%m%d%H%M%S"):
            try:
                dt = datetime.strptime(text, fmt)
                break
            except ValueError:
                continue
    if dt is None:
        logger.warning("[Equity] Unparseable transaction date %r — using now", value)
        return timezone.now()
    if timezone.is_naive(dt):
        from zoneinfo import ZoneInfo
        from settings.utils import get_tenant_timezone_name
        dt = timezone.make_aware(dt, ZoneInfo(get_tenant_timezone_name()))
    return dt


class EquityJengaProvider(BankProvider):
    countries = ["KE"]
    key = "equity"
    name = "Equity Bank (Jenga)"
    short_name = "Equity Bank"
    description = "Paybill 247247 repayments posted to loans; payouts to M-Pesa or any bank."
    capabilities = frozenset({"collections", "payout_mobile", "payout_bank"})
    fields = [
        Field("merchant_code", "Merchant code", help="JengaHQ → Settings → API Keys"),
        Field("api_key", "API key", type="secret", help="JengaHQ → Settings → API Keys"),
        Field("consumer_secret", "Consumer secret", type="secret", help="JengaHQ → Settings → API Keys"),
        Field("environment", "Environment", type="choice", choices=[("sandbox", "Sandbox (testing)"), ("live", "Live")],
              default="sandbox"),
    ]
    setup_steps = [
        "Open a JengaHQ business account (v3.jengahq.io) linked to your Equity account, and ask Equity to activate live API access.",
        "Copy the Merchant code, API key and Consumer secret from JengaHQ → Settings → API Keys into this form.",
        "Enter your Equity account number and the business short code clients type before '#', e.g. MINT in MINT#<ID number>.",
        "In JengaHQ → Settings → IPN, add the notification URL, username and password shown here.",
        "To send loans from this account: upload the public key shown here in JengaHQ, and ask Equity to enable Send Money.",
    ]

    # ── Setup ────────────────────────────────────────────────────────────────

    @classmethod
    def prepare_credentials(cls, creds):
        if not creds.get("private_key_pem"):
            from cryptography.hazmat.primitives import serialization
            from cryptography.hazmat.primitives.asymmetric import rsa

            key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
            creds["private_key_pem"] = key.private_bytes(
                serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
            ).decode()
        return creds

    @classmethod
    def public_details(cls, creds):
        pem = creds.get("private_key_pem")
        if not pem:
            return {}
        from cryptography.hazmat.primitives import serialization
        key = serialization.load_pem_private_key(pem.encode(), password=None)
        public = key.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo,
        ).decode()
        return {"public_key": public}

    @property
    def base_url(self):
        return BASE_URLS.get(self.creds.get("environment") or "sandbox", BASE_URLS["sandbox"])

    def sign(self, message: str) -> str:
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import padding

        key = serialization.load_pem_private_key(self.creds["private_key_pem"].encode(), password=None)
        return base64.b64encode(key.sign(message.encode(), padding.PKCS1v15(), hashes.SHA256())).decode()

    def _token(self, force=False) -> str:
        cache_key = f"jenga_token:{self.connection.pk}:{self.creds.get('merchant_code')}:{self.base_url}"
        if not force:
            token = cache.get(cache_key)
            if token:
                return token
        try:
            resp = requests.post(
                self.base_url + TOKEN_PATH,
                headers={"Api-Key": self.creds.get("api_key", ""), "Content-Type": "application/json"},
                json={"merchantCode": self.creds.get("merchant_code", ""),
                      "consumerSecret": self.creds.get("consumer_secret", "")},
                timeout=TIMEOUT,
            )
        except requests.RequestException as e:
            raise ProviderError(f"Couldn't reach Equity: {e}", code="NETWORK")
        if resp.status_code >= 400:
            raise ProviderError(
                f"Equity refused the credentials (HTTP {resp.status_code}). Check the merchant code, API key and secret.",
                code=f"HTTP_{resp.status_code}",
            )
        data = resp.json()
        token = data.get("accessToken") or data.get("access_token")
        if not token:
            raise ProviderError("Equity didn't return an access token.", code="NO_TOKEN")
        try:
            ttl = int(data.get("expiresIn") or 3600)
        except (TypeError, ValueError):
            ttl = 3600
        cache.set(cache_key, token, max(60, min(ttl, 3600) - 120))
        return token

    def test_connection(self):
        self._token(force=True)
        return "Connected to Equity — credentials accepted."

    # ── Collections ──────────────────────────────────────────────────────────

    def verify_webhook(self, request):
        header = request.META.get("HTTP_AUTHORIZATION", "")
        if not header.lower().startswith("basic "):
            return False
        try:
            user, _, password = base64.b64decode(header[6:].strip()).decode().partition(":")
        except Exception:
            return False
        ok_user = hmac.compare_digest(user.encode(), self.connection.webhook_username.encode())
        ok_pass = hmac.compare_digest(password.encode(), (self.connection.webhook_password or "").encode())
        return ok_user and ok_pass

    def parse_webhook(self, payload):
        txn = payload.get("transaction")
        if not isinstance(txn, dict):
            raise ValueError("Not a Jenga IPN: no transaction block")
        reference = str(txn.get("reference") or "").strip()
        if not reference:
            raise ValueError("Jenga IPN without transaction.reference")
        customer = payload.get("customer") or {}
        bank = payload.get("bank") or {}
        bill = payload.get("bill") or {}
        return [IncomingPayment(
            bank_reference=reference,
            secondary_reference=str(bank.get("reference") or "").strip(),
            amount=_amount(txn.get("amount")),
            currency=str(txn.get("currency") or "KES").upper(),
            received_at=_parse_when(txn.get("date")),
            account_reference=str(txn.get("billNumber") or customer.get("reference") or "").strip(),
            payer_name=str(customer.get("name") or "").strip(),
            payer_phone=str(customer.get("mobileNumber") or "").strip(),
            payment_mode=str(txn.get("paymentMode") or "").strip(),
            successful=str(txn.get("status") or "").upper() == "SUCCESS",
            # The docs' table and example disagree on bank vs bill; accept either.
            credited_account=str(bank.get("account") or bill.get("account") or "").strip(),
            raw=payload,
        )]

    # ── Payouts ──────────────────────────────────────────────────────────────

    def _post(self, path, body, signature):
        token = self._token()
        try:
            resp = requests.post(
                self.base_url + REMITTANCE + path, json=body, timeout=TIMEOUT,
                headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json",
                         "signature": signature},
            )
        except requests.ConnectionError as e:
            # Includes connect timeouts: the request never reached Equity.
            raise ProviderError(f"Couldn't reach Equity: {e}", code="NETWORK", sent=False)
        except requests.Timeout:
            raise ProviderError("Equity didn't answer in time — the payment may still go through.",
                                code="TIMEOUT", sent=True)
        try:
            data = resp.json()
        except ValueError:
            data = {"raw": resp.text[:2000]}
        if resp.status_code >= 500:
            raise ProviderError(f"Equity error (HTTP {resp.status_code}) — the payment may still go through.",
                                code=f"HTTP_{resp.status_code}", sent=True)
        return resp.status_code, data

    def send_money(self, payout, callback_url):
        c = self.connection
        amount = f"{payout.amount:.2f}"
        today = timezone.localdate().isoformat()
        source = {"countryCode": "KE", "name": c.account_name or c.display_name, "accountNumber": c.account_number}
        transfer = {"amount": amount, "currencyCode": "KES", "reference": payout.reference, "date": today,
                    "description": f"Loan {payout.loan.application_ref}"[:30]}

        if payout.channel == payout.Channel.MOBILE:
            body = {
                "source": source,
                "destination": {"type": "mobile", "countryCode": "KE", "name": payout.destination_name,
                                "mobileNumber": _local_phone(payout.destination_phone), "walletName": "Mpesa"},
                "transfer": {**transfer, "type": "MobileWallet", "callbackUrl": callback_url},
            }
            sig = self.sign(amount + "KES" + payout.reference + c.account_number)
            status, data = self._post("/sendmobile", body, sig)
            return self._result(status, data, settles_now=False)

        if payout.destination_bank_code == EQUITY_BANK_CODE:
            body = {
                "source": source,
                "destination": {"type": "bank", "countryCode": "KE", "name": payout.destination_name,
                                "accountNumber": payout.destination_account},
                "transfer": {**transfer, "type": "InternalFundsTransfer"},
            }
            sig = self.sign(c.account_number + amount + "KES" + payout.reference)
            status, data = self._post("/internalBankTransfer", body, sig)
            return self._result(status, data, settles_now=True)

        body = {
            "source": source,
            "destination": {"type": "bank", "countryCode": "KE", "name": payout.destination_name,
                            "bankCode": payout.destination_bank_code, "accountNumber": payout.destination_account},
            "transfer": {**transfer, "type": "PesaLink"},
        }
        sig = self.sign(amount + "KES" + payout.reference + payout.destination_name + c.account_number)
        status, data = self._post("/pesalinkacc", body, sig)
        return self._result(status, data, settles_now=True)

    @staticmethod
    def _result(http_status, data, *, settles_now):
        inner = data.get("data") if isinstance(data.get("data"), dict) else {}
        ok = http_status < 400 and data.get("status") in (True, "true", "SUCCESS", "success")
        txn_id = str(inner.get("transactionId") or data.get("transactionId") or data.get("reference") or "")
        code = str(data.get("code") or http_status)
        message = str(data.get("message") or "")
        if not ok:
            return PayoutResult(PayoutResult.FAILED, txn_id, code, message or "Equity rejected the payment.", data)
        if settles_now:
            return PayoutResult(PayoutResult.COMPLETED, txn_id, code, message, data, timezone.now())
        return PayoutResult(PayoutResult.PROCESSING, txn_id, code, message, data)

    def parse_payout_callback(self, payout, payload):
        inner = payload.get("data") if isinstance(payload.get("data"), dict) else {}
        response_code = inner.get("ResponseCode")
        ok = payload.get("status") in (True, "true", "SUCCESS", "success") and (
            response_code in (None, "", 0, "0", "00")
        )
        txn_id = str(inner.get("ThirdPartyTranID") or payload.get("transactionReference")
                     or inner.get("Reference") or "")
        code = str(response_code if response_code not in (None, "") else payload.get("code") or "")
        message = str(inner.get("ResponseDescription") or payload.get("message") or "")
        if ok:
            return PayoutResult(PayoutResult.COMPLETED, txn_id, code, message, payload, timezone.now())
        return PayoutResult(PayoutResult.FAILED, txn_id, code, message or "Equity reported the payment failed.",
                            payload)
