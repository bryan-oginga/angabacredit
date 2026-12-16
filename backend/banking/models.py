"""
Bank integrations — one shape for every bank.

BankConnection   a lender's account at one bank: which provider (Equity, KCB…),
                 the account, and that provider's credentials. What the
                 credentials are differs per bank, so they're kept as an
                 encrypted JSON blob checked against the provider's field list
                 (banking.providers) — adding a bank needs no migration.
BankTransaction  money that came in: every provider's notification turned into
                 the same row, matched to a loan or left in Suspense.
BankPayout       money sent out (a loan disbursement) through a bank's API.
CollectionRequest
                 a request-to-pay we sent to a payer's wallet (MTN MoMo):
                 once the provider confirms it, it becomes a BankTransaction
                 and posts like any other incoming payment.
"""
import json
import secrets
import uuid

from django.db import models
from encrypted_model_fields.fields import EncryptedCharField, EncryptedTextField


def _webhook_username():
    return f"lp_{secrets.token_hex(6)}"


def _webhook_password():
    return secrets.token_urlsafe(24)


class BankConnection(models.Model):
    provider = models.CharField(max_length=30, help_text="Key in banking.providers.registry, e.g. 'equity'")
    label = models.CharField(max_length=100, blank=True, help_text="Shown to staff, e.g. 'Equity — collections'")
    account_number = models.CharField(max_length=40, help_text="The lender's account at this bank")
    account_name = models.CharField(max_length=150, blank=True)
    short_code = models.CharField(
        max_length=30, blank=True,
        help_text="Business number/alias clients type before '#', e.g. MINT in MINT#30111222",
    )
    collections_enabled = models.BooleanField(default=True, help_text="Post incoming payments to loans")
    payouts_enabled = models.BooleanField(default=False, help_text="Allow loan disbursements from this account")
    is_active = models.BooleanField(default=True)

    # Provider-specific settings (API keys, merchant codes, signing keys…) as JSON.
    credentials_json = EncryptedTextField(default="{}")

    # The bank authenticates its notifications to us with these (Basic Auth for
    # Equity). The token in the URL is per connection and unguessable.
    callback_token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    webhook_username = models.CharField(max_length=40, default=_webhook_username)
    webhook_password = EncryptedCharField(max_length=100, default=_webhook_password)

    # Banks we poll for credits (collections_poll): when we last fetched the
    # statement successfully, and the last error, shown on the setup page.
    last_synced_at = models.DateTimeField(null=True, blank=True)
    sync_error = models.TextField(blank=True)

    # Chart of accounts cash account for this bank account (e.g. 1031), assigned
    # the first time the books need it.
    ledger_account_code = models.CharField(max_length=10, blank=True)

    created_by = models.ForeignKey(
        "tenant_accounts.TenantUser", on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["provider", "-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["provider", "account_number"], name="uniq_bank_connection_account"),
        ]

    def __str__(self):
        return f"{self.display_name} {self.account_number}"

    @property
    def provider_class(self):
        from banking.providers.registry import get_provider_class
        return get_provider_class(self.provider)

    def client(self):
        """The provider instance that talks to this bank for this connection."""
        return self.provider_class(self)

    @property
    def display_name(self):
        cls = self.provider_class
        return self.label or (cls.name if cls else self.provider)

    @property
    def credentials(self) -> dict:
        try:
            return json.loads(self.credentials_json or "{}")
        except (TypeError, ValueError):
            return {}

    @credentials.setter
    def credentials(self, value: dict):
        self.credentials_json = json.dumps(value or {})

    @property
    def ledger_origin(self) -> str:
        """GeneralLedger.ledger_origin for money through this connection (accounting_service reads it)."""
        return f"bank:{self.pk}"


class BankTransaction(models.Model):
    class Status(models.TextChoices):
        RECEIVED = "received", "Received"
        POSTED = "posted", "Posted to a loan"
        SUSPENSE = "suspense", "Unmatched — in Suspense"
        ALLOCATED = "allocated", "Assigned from Suspense"
        REFUNDED = "refunded", "Refunded from Suspense"
        IGNORED = "ignored", "Ignored"

    connection = models.ForeignKey(BankConnection, on_delete=models.PROTECT, related_name="transactions")
    bank_reference = models.CharField(max_length=64, help_text="The bank's transaction reference (idempotency key)")
    secondary_reference = models.CharField(max_length=64, blank=True, help_text="e.g. Equity's bank.reference")
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    currency = models.CharField(max_length=3, default="KES")
    received_at = models.DateTimeField()
    account_reference = models.CharField(max_length=100, blank=True, help_text="What the payer typed, as received")
    parsed_reference = models.CharField(max_length=64, blank=True, help_text="The part used to find the loan")
    payer_name = models.CharField(max_length=150, blank=True)
    payer_phone = models.CharField(max_length=30, blank=True)
    payment_mode = models.CharField(max_length=30, blank=True)

    status = models.CharField(max_length=20, choices=Status.choices, default=Status.RECEIVED, db_index=True)
    loan = models.ForeignKey(
        "loans.LoanApplication", on_delete=models.SET_NULL, null=True, blank=True, related_name="bank_transactions",
    )
    note = models.TextField(blank=True)
    raw_payload = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-received_at", "-id"]
        constraints = [
            models.UniqueConstraint(fields=["connection", "bank_reference"], name="uniq_bank_txn_reference"),
        ]

    def __str__(self):
        return f"{self.bank_reference} {self.currency} {self.amount} ({self.status})"

    @property
    def ledger_receipt(self) -> str:
        """GeneralLedger.mpesa_receipt for this payment — the field the ledger dedupes on."""
        return self.bank_reference[:50]


class BankPayout(models.Model):
    class Channel(models.TextChoices):
        MOBILE = "mobile", "Mobile money"
        BANK = "bank", "Bank account"

    class Status(models.TextChoices):
        PENDING = "pending", "Queued"
        PROCESSING = "processing", "Sent — waiting for the bank"
        UNCONFIRMED = "unconfirmed", "Unconfirmed — check the bank statement"
        COMPLETED = "completed", "Paid"
        FAILED = "failed", "Failed"

    OPEN_STATUSES = (Status.PENDING, Status.PROCESSING, Status.UNCONFIRMED)

    connection = models.ForeignKey(BankConnection, on_delete=models.PROTECT, related_name="payouts")
    loan = models.ForeignKey("loans.LoanApplication", on_delete=models.PROTECT, related_name="bank_payouts")
    reference = models.CharField(max_length=20, unique=True, help_text="Our reference, sent to the bank")
    callback_secret = models.CharField(max_length=64, unique=True, default=secrets.token_urlsafe, editable=False)
    channel = models.CharField(max_length=10, choices=Channel.choices)
    amount = models.DecimalField(max_digits=14, decimal_places=2)

    destination_name = models.CharField(max_length=150)
    destination_phone = models.CharField(max_length=20, blank=True)
    destination_bank_code = models.CharField(max_length=10, blank=True)
    destination_account = models.CharField(max_length=40, blank=True)

    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING, db_index=True)
    bank_transaction_id = models.CharField(max_length=64, blank=True)
    result_code = models.CharField(max_length=30, blank=True)
    result_message = models.TextField(blank=True)
    raw_response = models.JSONField(default=dict, blank=True)
    raw_callback = models.JSONField(default=dict, blank=True)

    requested_by = models.ForeignKey(
        "tenant_accounts.TenantUser", on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
    )
    resolved_by = models.ForeignKey(
        "tenant_accounts.TenantUser", on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return f"{self.reference} {self.loan_id} {self.amount} ({self.status})"

    @property
    def destination_label(self) -> str:
        if self.channel == self.Channel.MOBILE:
            cls = self.connection.provider_class
            return f"{cls.wallet_name if cls else 'Mobile money'} {self.destination_phone}"
        from banking.bank_codes import bank_name
        return f"{bank_name(self.destination_bank_code)} {self.destination_account}"


class CollectionRequest(models.Model):
    """
    A request-to-pay (collections_request): the payer gets a prompt on their
    phone and approves it with their PIN. The id is sent to the provider as
    its reference (MTN's X-Reference-Id), so it must be a random UUID.

    Nothing is posted from the request itself: when the provider's own API
    says it succeeded, banking.services.collection_requests records a
    BankTransaction, which posts to the loan like any other payment.
    """

    class Status(models.TextChoices):
        PENDING = "pending", "Waiting for the payer"
        COMPLETED = "completed", "Paid"
        FAILED = "failed", "Not paid"
        EXPIRED = "expired", "No answer"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    connection = models.ForeignKey(BankConnection, on_delete=models.PROTECT, related_name="collection_requests")
    loan = models.ForeignKey("loans.LoanApplication", on_delete=models.SET_NULL, null=True, blank=True,
                             related_name="collection_requests")
    phone = models.CharField(max_length=20)
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    currency = models.CharField(max_length=3)
    account_reference = models.CharField(max_length=64, help_text="What the payment posts against, e.g. the loan number")

    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING, db_index=True)
    provider_transaction_id = models.CharField(max_length=64, blank=True)
    result_code = models.CharField(max_length=40, blank=True)
    result_message = models.TextField(blank=True)
    transaction = models.ForeignKey(BankTransaction, on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name="+")
    raw = models.JSONField(default=dict, blank=True)

    requested_by = models.ForeignKey(
        "tenant_accounts.TenantUser", on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    checked_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.id} {self.phone} {self.currency} {self.amount} ({self.status})"
