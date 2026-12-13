"""
finance/models/mpesa_stk_transaction.py

Stores M-Pesa STK Push (Lipa Na M-Pesa Online / Customer-Initiated) transactions.

Lifecycle:
    INITIATED  → STK push sent to member's phone, awaiting PIN entry
    PROCESSING → M-Pesa has received the request; waiting for callback
    COMPLETED  → Callback received with ResultCode=0 (success)
    FAILED     → Callback received with non-zero ResultCode
    TIMEOUT    → QueueTimeout URL hit; member did not respond in time
    CANCELLED  → Member dismissed the STK prompt

After COMPLETED, the Celery task process_stk_repayment_task calls:
    LoanScheduleService.allocate_payment()
    GeneralLedgerService.record_repayment()
to post the ledger entry (idempotent via mpesa_receipt uniqueness).
"""

import uuid
from decimal import Decimal, InvalidOperation

from django.db import models
from django.utils import timezone

from finance.models.payment_provider import provider_field


class MpesaSTKTransaction(models.Model):
    """
    One row per STK Push request.  Created by the USSD handler (via Celery task)
    immediately after PIN verification, with status=INITIATED.
    """

    class TransactionStatus(models.TextChoices):
        INITIATED  = "INITIATED",  "Initiated"
        PROCESSING = "PROCESSING", "Processing"
        COMPLETED  = "COMPLETED",  "Completed"
        FAILED     = "FAILED",     "Failed"
        TIMEOUT    = "TIMEOUT",    "Timeout"
        CANCELLED  = "CANCELLED",  "Cancelled"

    # ── Primary key ────────────────────────────────────────────────────────────
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    # ── Tenant & domain objects ────────────────────────────────────────────────
    # Use string FK to avoid import cycles; tenant populated in task.
    loan_application = models.ForeignKey(
        "loans.LoanApplication",
        on_delete=models.CASCADE,
        related_name="stk_transactions",
    )
    member = models.ForeignKey(
        "members.Member",
        on_delete=models.CASCADE,
        related_name="stk_transactions",
    )

    # ── Payment details ────────────────────────────────────────────────────────
    phone_number = models.CharField(
        max_length=20,
        help_text="Phone number the STK push was sent to (formatted, e.g. 254712345678)",
    )
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    repayment_type = models.CharField(
        max_length=10,
        choices=[("full", "Full"), ("partial", "Partial")],
        default="partial",
    )

    # ── M-Pesa request identifiers ─────────────────────────────────────────────
    merchant_request_id = models.CharField(
        max_length=100,
        blank=True,
        null=True,
        db_index=True,
        help_text="MerchantRequestID returned by M-Pesa on STK initiation",
    )
    checkout_request_id = models.CharField(
        max_length=100,
        blank=True,
        null=True,
        unique=True,           # M-Pesa guarantees uniqueness; enforce at DB level
        db_index=True,
        help_text="CheckoutRequestID returned by M-Pesa — used to match callbacks",
    )

    # ── Lifecycle ──────────────────────────────────────────────────────────────
    status = models.CharField(
        max_length=15,
        choices=TransactionStatus.choices,
        default=TransactionStatus.INITIATED,
        db_index=True,
    )

    # ── STK initiation response (raw) ─────────────────────────────────────────
    response_code        = models.CharField(max_length=10,  blank=True, null=True)
    response_description = models.TextField(blank=True, null=True)
    customer_message     = models.TextField(blank=True, null=True)

    # ── STK callback fields ────────────────────────────────────────────────────
    result_code        = models.IntegerField(blank=True, null=True)
    result_description = models.TextField(blank=True, null=True)

    # Populated only on success (ResultCode == 0)
    mpesa_receipt            = models.CharField(
        max_length=50, blank=True, null=True, unique=True, db_index=True,
        help_text="MpesaReceiptNumber from successful callback — used for ledger idempotency",
    )
    transaction_date         = models.DateTimeField(blank=True, null=True)
    phone_number_confirmed   = models.CharField(
        max_length=20, blank=True, null=True,
        help_text="PhoneNumber as confirmed by M-Pesa in callback",
    )

    # ── Error tracking ─────────────────────────────────────────────────────────
    error_message = models.TextField(blank=True, null=True)

    # Daraja or Kopo Kopo. For Kopo Kopo, checkout_request_id holds its
    # incoming-payment id (finance.models.payment_provider).
    provider = provider_field()

    # ── Audit ──────────────────────────────────────────────────────────────────
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "finance_mpesa_stk_transaction"
        ordering = ["-created_at"]
        verbose_name = "STK Push Transaction"
        verbose_name_plural = "STK Push Transactions"
        indexes = [
            models.Index(fields=["status", "created_at"]),
            models.Index(fields=["loan_application", "status"]),
            models.Index(fields=["member", "status"]),
            models.Index(fields=["checkout_request_id"]),
            models.Index(fields=["mpesa_receipt"]),
        ]

    def __str__(self):
        return (
            f"STK {self.status}: KES {self.amount} | "
            f"loan={self.loan_application_id} | member={self.member_id}"
        )

    # ── Lifecycle helpers (called by the callback view) ────────────────────────

    def mark_processing(self, merchant_request_id: str, checkout_request_id: str,
                        response_code: str, response_description: str,
                        customer_message: str = "") -> None:
        """Called right after M-Pesa responds 200 to the STK initiation."""
        self.status                = self.TransactionStatus.PROCESSING
        self.merchant_request_id   = merchant_request_id
        self.checkout_request_id   = checkout_request_id
        self.response_code         = response_code
        self.response_description  = response_description
        self.customer_message      = customer_message
        self.save(update_fields=[
            "status", "merchant_request_id", "checkout_request_id",
            "response_code", "response_description", "customer_message", "updated_at",
        ])

    def mark_completed(self, callback_metadata: dict) -> None:
        """
        Parse and persist callback data when ResultCode == 0.

        callback_metadata keys (from M-Pesa STK callback Body.stkCallback):
            MpesaReceiptNumber, Amount, PhoneNumber, TransactionDate
        """
        self.status       = self.TransactionStatus.COMPLETED
        self.result_code  = 0
        self.result_description = callback_metadata.get("ResultDesc", "")

        items = callback_metadata.get("CallbackMetadata", {}).get("Item", [])
        for item in items:
            name  = item.get("Name")
            value = item.get("Value")
            if name == "MpesaReceiptNumber":
                self.mpesa_receipt = value
            elif name == "PhoneNumber":
                self.phone_number_confirmed = str(value)
            elif name == "TransactionDate":
                # Format: 20250525123456 — M-Pesa always reports this in East
                # Africa Time (Safaricom only operates in Kenya), regardless of
                # this tenant's configured display timezone. strptime() gives a
                # naive datetime; saving that directly to a tz-aware DateTimeField
                # makes Django silently reinterpret it as UTC (via a swallowed
                # RuntimeWarning), which is 3 hours off from the real instant —
                # the same class of bug tenant_localdate() exists to prevent.
                try:
                    from datetime import datetime
                    from zoneinfo import ZoneInfo
                    from django.utils import timezone as dj_timezone
                    naive_dt = datetime.strptime(str(value), "%Y%m%d%H%M%S")
                    self.transaction_date = dj_timezone.make_aware(
                        naive_dt, timezone=ZoneInfo("Africa/Nairobi")
                    )
                except (ValueError, TypeError):
                    pass

        self.save(update_fields=[
            "status", "result_code", "result_description",
            "mpesa_receipt", "phone_number_confirmed", "transaction_date", "updated_at",
        ])

    def mark_failed(self, result_code: int, result_description: str) -> None:
        """Called when callback arrives with ResultCode != 0."""
        self.status            = self.TransactionStatus.FAILED
        self.result_code       = result_code
        self.result_description = result_description
        self.error_message     = f"STK failed [{result_code}]: {result_description}"
        self.save(update_fields=[
            "status", "result_code", "result_description", "error_message", "updated_at",
        ])

    def mark_timeout(self) -> None:
        """Called when the QueueTimeout URL is hit."""
        self.status        = self.TransactionStatus.TIMEOUT
        self.error_message = "STK Push timed out — client did not respond."
        self.save(update_fields=["status", "error_message", "updated_at"])

    @property
    def is_successful(self) -> bool:
        return self.status == self.TransactionStatus.COMPLETED

    @property
    def is_terminal(self) -> bool:
        return self.status in (
            self.TransactionStatus.COMPLETED,
            self.TransactionStatus.FAILED,
            self.TransactionStatus.TIMEOUT,
            self.TransactionStatus.CANCELLED,
        )