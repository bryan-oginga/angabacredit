"""
Kopo Kopo API v2 client (https://api-docs.kopokopo.com).

  token            POST /oauth/token (client credentials; 1 hour; one valid at a time)
  webhooks         POST /api/v2/webhook_subscriptions
  STK push         POST /api/v2/incoming_payments      GET /api/v2/incoming_payments/<id>
  send money       POST /api/v2/send_money             GET /api/v2/send_money/<id>
  polling          POST /api/v2/polling                (results posted to a callback)

Creates answer 201 with the new resource's URL in the Location header; the
last path segment is its id. Every callback and webhook is signed:
X-KopoKopo-Signature = hex HMAC-SHA256(raw body, api_key).
"""
import hashlib
import hmac
import logging
from decimal import Decimal

import requests
from django.core.cache import cache

logger = logging.getLogger("integrations.kopokopo")

TIMEOUT = (10, 45)   # connect, read
USER_AGENT = "LendPoint/1.0 (loan management)"


class KopoKopoError(Exception):
    """
    A Kopo Kopo call that failed. `sent` is True when the request may have
    reached Kopo Kopo (read timeout, 5xx): for Send Money the money might
    have moved, so it must not be retried blindly.
    """

    def __init__(self, message, status=None, sent=False):
        super().__init__(message)
        self.status = status
        self.sent = sent


def verify_signature(api_key: str, body: bytes, signature: str) -> bool:
    if not api_key or not signature:
        return False
    expected = hmac.new(api_key.encode(), body or b"", hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature.strip().lower())


def sign(api_key: str, body: bytes) -> str:
    """What Kopo Kopo would put in X-KopoKopo-Signature (used by tests)."""
    return hmac.new(api_key.encode(), body, hashlib.sha256).hexdigest()


def k2_phone(phone: str) -> str:
    """+2547XXXXXXXX — the form Kopo Kopo's examples use."""
    digits = "".join(c for c in (phone or "") if c.isdigit())
    if len(digits) < 9:
        return ""
    return f"+254{digits[-9:]}"


def k2_amount(amount):
    """Kopo Kopo amounts are numbers; Send Money takes whole shillings only."""
    amount = Decimal(str(amount))
    return int(amount) if amount == amount.to_integral_value() else float(amount)


def _id_from_location(response) -> str:
    location = response.headers.get("Location") or response.headers.get("location") or ""
    return location.rstrip("/").rsplit("/", 1)[-1] if location else ""


def _error_text(response) -> str:
    try:
        data = response.json()
    except ValueError:
        return (response.text or "")[:300] or f"HTTP {response.status_code}"
    msg = data.get("error_message") or data.get("message") or data.get("error") or data
    if isinstance(msg, list):
        msg = "; ".join(str(m) for m in msg)
    return str(msg)[:300]


class KopoKopoClient:

    def __init__(self, config):
        self.config = config
        self.base = config.base_url

    # ── Auth ─────────────────────────────────────────────────────────────────

    def _token_key(self):
        return f"k2:token:{self.config.tenant_id}:{self.config.pk}:{self.config.environment}"

    def token(self, refresh=False) -> str:
        key = self._token_key()
        if not refresh:
            cached = cache.get(key)
            if cached:
                return cached
        try:
            r = requests.post(
                f"{self.base}/oauth/token",
                data={"client_id": self.config.client_id, "client_secret": self.config.client_secret,
                      "grant_type": "client_credentials"},
                headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
                timeout=TIMEOUT,
            )
        except requests.RequestException as e:
            raise KopoKopoError(f"Couldn't reach Kopo Kopo: {e}")
        if r.status_code != 200:
            raise KopoKopoError(f"Kopo Kopo refused the credentials ({_error_text(r)}).", status=r.status_code)
        data = r.json()
        token = data.get("access_token")
        if not token:
            raise KopoKopoError("Kopo Kopo didn't return an access token.")
        # Only one token is valid at a time — refresh a little before it lapses.
        cache.set(key, token, timeout=max(60, int(data.get("expires_in") or 3600) - 120))
        return token

    def _headers(self, token):
        return {"Authorization": f"Bearer {token}", "Accept": "application/json",
                "Content-Type": "application/json", "User-Agent": USER_AGENT}

    def _call(self, method, path, payload=None, *, money_moves=False):
        """One API call, with one token refresh on 401. Returns the response."""
        for attempt in (0, 1):
            token = self.token(refresh=attempt == 1)
            try:
                r = requests.request(method, f"{self.base}{path}", json=payload,
                                     headers=self._headers(token), timeout=TIMEOUT)
            except requests.ConnectTimeout as e:
                raise KopoKopoError(f"Couldn't reach Kopo Kopo: {e}")
            except requests.RequestException as e:
                # The request may have arrived — for Send Money we can't know.
                raise KopoKopoError(f"No answer from Kopo Kopo: {e}", sent=money_moves)
            if r.status_code == 401 and attempt == 0:
                continue
            if r.status_code >= 500:
                raise KopoKopoError(f"Kopo Kopo error {r.status_code}: {_error_text(r)}", status=r.status_code,
                                    sent=money_moves)
            if r.status_code >= 400:
                raise KopoKopoError(_error_text(r), status=r.status_code)
            return r
        raise KopoKopoError("Kopo Kopo rejected our access token.", status=401)

    # ── Calls ────────────────────────────────────────────────────────────────

    def test(self) -> str:
        self.token(refresh=True)
        return f"Connected to Kopo Kopo ({self.config.get_environment_display()})."

    def subscribe(self, event_type: str, url: str, till: str) -> str:
        r = self._call("POST", "/api/v2/webhook_subscriptions", {
            "event_type": event_type, "url": url, "scope": "till", "scope_reference": till,
            "enable_daraja_payload": False,
        })
        return r.headers.get("Location", "")

    def stk_push(self, *, phone, amount, first_name="", last_name="", metadata=None, callback_url) -> str:
        r = self._call("POST", "/api/v2/incoming_payments", {
            "payment_channel": "M-PESA STK Push",
            "till_number": self.config.stk_till,
            "subscriber": {"first_name": first_name or "", "last_name": last_name or "",
                           "phone_number": k2_phone(phone)},
            "amount": {"currency": "KES", "value": k2_amount(amount)},
            "metadata": metadata or {},
            "_links": {"callback_url": callback_url},
        })
        payment_id = _id_from_location(r)
        if not payment_id:
            raise KopoKopoError("Kopo Kopo accepted the prompt but didn't say its id.")
        return payment_id

    def incoming_payment(self, payment_id: str) -> dict:
        return self._call("GET", f"/api/v2/incoming_payments/{payment_id}").json()

    def send_money(self, *, destination: dict, metadata=None, callback_url) -> str:
        r = self._call("POST", "/api/v2/send_money", {
            "destinations": [destination],
            "currency": "KES",
            "source_identifier": None,
            "metadata": metadata or {},
            "_links": {"callback_url": callback_url},
        }, money_moves=True)
        send_id = _id_from_location(r)
        if not send_id:
            raise KopoKopoError("Kopo Kopo accepted the payment but didn't say its id.", sent=True)
        return send_id

    def send_money_status(self, send_id: str) -> dict:
        return self._call("GET", f"/api/v2/send_money/{send_id}").json()

    def poll(self, *, from_time, to_time, callback_url) -> str:
        r = self._call("POST", "/api/v2/polling", {
            "scope": "till", "scope_reference": self.config.till_number,
            "from_time": from_time.isoformat(), "to_time": to_time.isoformat(),
            "_links": {"callback_url": callback_url},
        })
        return _id_from_location(r)
