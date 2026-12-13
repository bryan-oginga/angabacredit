"""
The interface every bank implements.

A provider says which settings it needs (`fields`, rendered as the setup form
on the Bank Integrations page), how to check that a notification really came
from the bank, how to turn the bank's payload into IncomingPayment rows, and
how to send money.

Collections reach us one of two ways, named in `capabilities`:
  collections       the bank pushes each credit to our webhook (Equity IPN)
  collections_poll  we fetch new credits from the bank's statement API on a
                    schedule (poll_incoming; banking.services.polling) — for
                    banks with no push notification, e.g. Absa Everything after that — matching to a loan, Suspense, the
ledger and the books — is shared (banking.services).
"""
from dataclasses import dataclass, field as dc_field
from datetime import datetime
from decimal import Decimal
from typing import Optional


class ProviderError(Exception):
    """A bank API call that failed in a way we can explain to staff."""

    def __init__(self, message, code="", sent=False):
        super().__init__(message)
        self.code = code
        # True when the request may have reached the bank (timeout after send,
        # 5xx): the money might have moved, so the payout must not be retried
        # blindly.
        self.sent = sent


@dataclass
class Field:
    key: str
    label: str
    type: str = "text"            # text | secret | pem (multi-line secret) | choice
    required: bool = True
    help: str = ""
    choices: list = dc_field(default_factory=list)   # [(value, label)]
    default: str = ""
    # Rarely changed — the setup form tucks it under "More settings".
    advanced: bool = False

    @property
    def secret(self):
        return self.type in ("secret", "pem")

    def as_dict(self):
        return {
            "key": self.key, "label": self.label, "type": self.type, "required": self.required,
            "help": self.help, "choices": [{"value": v, "label": l} for v, l in self.choices],
            "default": self.default, "advanced": self.advanced,
        }


@dataclass
class IncomingPayment:
    """One credit to the lender's account, in the same shape for every bank."""
    bank_reference: str
    amount: Decimal
    received_at: datetime
    account_reference: str = ""          # what the payer typed, e.g. MINT#30111222
    payer_name: str = ""
    payer_phone: str = ""
    currency: str = "KES"
    secondary_reference: str = ""
    payment_mode: str = ""
    successful: bool = True
    credited_account: str = ""           # the lender account the bank says it credited
    raw: dict = dc_field(default_factory=dict)


@dataclass
class PayoutResult:
    COMPLETED, PROCESSING, FAILED = "completed", "processing", "failed"

    status: str
    bank_transaction_id: str = ""
    code: str = ""
    message: str = ""
    raw: dict = dc_field(default_factory=dict)
    completed_at: Optional[datetime] = None


class BankProvider:
    key = ""
    name = ""
    short_name = ""
    description = ""
    # Shown on the setup form but not yet connectable (no API we've built against).
    available = True
    countries: list = []          # ISO codes where this integration works (bank picker sorts by it)
    # collections | collections_poll | payout_mobile | payout_bank
    capabilities = frozenset()
    fields: list = []
    setup_steps: list = []     # what the lender must get from the bank, in order

    def __init__(self, connection):
        self.connection = connection
        self.creds = connection.credentials

    # ── Setup ────────────────────────────────────────────────────────────────

    @classmethod
    def describe(cls) -> dict:
        return {
            "key": cls.key, "name": cls.name, "short_name": cls.short_name or cls.name,
            "description": cls.description, "available": cls.available,
            "capabilities": sorted(cls.capabilities), "fields": [f.as_dict() for f in cls.fields],
            "setup_steps": cls.setup_steps,
        }

    @classmethod
    def prepare_credentials(cls, creds: dict) -> dict:
        """Hook to fill in generated values (e.g. a signing key pair) when a connection is saved."""
        return creds

    @classmethod
    def public_details(cls, creds: dict) -> dict:
        """Non-secret values staff must copy into the bank's portal (e.g. a public key)."""
        return {}

    def test_connection(self) -> str:
        """Prove the credentials work; return a short message. Raises ProviderError."""
        raise ProviderError("This bank can't be tested yet.")

    # ── Collections ──────────────────────────────────────────────────────────

    def verify_webhook(self, request) -> bool:
        """True only if this notification is from the bank. Must be constant-time."""
        return False

    def parse_webhook(self, payload: dict) -> list:
        """list[IncomingPayment]. Raise ValueError for a payload that isn't a payment."""
        raise NotImplementedError

    def webhook_response(self, ok: bool = True) -> dict:
        return {"status": "received" if ok else "error"}

    # For collections_poll providers.
    poll_minutes_default = 10

    def poll_incoming(self, since) -> list:
        """list[IncomingPayment] credited since `since` (an aware datetime). Overlap is
        fine — record_incoming dedupes on the bank reference. Raises ProviderError."""
        raise NotImplementedError

    # ── Payouts ──────────────────────────────────────────────────────────────

    def send_money(self, payout, callback_url: str) -> PayoutResult:
        raise ProviderError("This bank can't send money yet.")

    def parse_payout_callback(self, payout, payload: dict) -> PayoutResult:
        raise NotImplementedError
