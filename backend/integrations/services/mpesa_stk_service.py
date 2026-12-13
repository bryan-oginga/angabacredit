"""
integrations/services/mpesa_stk_service.py

STK Push (Lipa Na M-Pesa Online) service.

Responsibilities:
  - Initiate an STK Push request to M-Pesa
  - Persist the MpesaSTKTransaction row (INITIATED → PROCESSING / FAILED)
  - Return the transaction object to the caller (Celery task)

Does NOT write to GeneralLedger — that happens in process_stk_repayment_task
after the callback arrives (see ussd/tasks/process_stk_repayment.py).

Usage (from Celery task):
    from integrations.services.mpesa_stk_service import MpesaSTKService

    stk_tx = MpesaSTKService.initiate_stk_push(
        member_id=member.id,
        loan_id=loan.id,
        amount=Decimal("5000.00"),
        phone_number="254712345678",
        repayment_type="partial",
        schema_name=connection.schema_name,
    )
"""

from __future__ import annotations

import logging
from decimal import Decimal

from django.db import connection
from django.utils import timezone
from django_tenants.utils import schema_context

logger = logging.getLogger("integrations.mpesa_stk_service")


class MpesaSTKService:
    """
    Thin wrapper around MpesaClient.stk_push_request() that also manages
    the MpesaSTKTransaction lifecycle.
    """

    @staticmethod
    def initiate_stk_push(
        *,
        member_id: int,
        loan_id: int,
        amount: Decimal,
        phone_number: str,
        repayment_type: str,
        schema_name: str,
    ):
        """
        Create a pending MpesaSTKTransaction row, call M-Pesa, then update
        the row to PROCESSING (on success) or FAILED (on error).

        Args:
            member_id:      Member PK (tenant-specific)
            loan_id:        LoanApplication PK
            amount:         Repayment amount (Decimal)
            phone_number:   Member's phone number (will be formatted by MpesaClient)
            repayment_type: "full" | "partial"
            schema_name:    Tenant schema (e.g. "sacco_alpha")

        Returns:
            MpesaSTKTransaction — in whatever final state was reached

        Raises:
            ValueError  if the M-Pesa config is missing for the tenant
            Exception   propagates unexpected errors so the Celery task can retry
        """
        with schema_context(schema_name):
            from members.models.member import Member
            from loans.models.loan_application import LoanApplication
            from finance.models.mpesa_stk_transaction import MpesaSTKTransaction
            from integrations.models.mpesa_config import TenantMpesaConfig
            from integrations.services.mpesa_service import MpesaClient

            member = Member.objects.get(pk=member_id)
            loan   = LoanApplication.objects.get(pk=loan_id)

            # ── Fetch tenant M-Pesa config ─────────────────────────────────────
            # A tenant may have several paybills; prompts go out through the
            # primary one.
            # Kopo Kopo, when the lender sends prompts through it
            # (Integrations → Kopo Kopo → "Use for STK push"); else Daraja.
            from integrations.models.kopokopo_config import TenantKopoKopoConfig
            k2_config = TenantKopoKopoConfig.objects.filter(is_active=True, use_for_stk=True).first()
            config = None if k2_config else TenantMpesaConfig.primary()
            if config is None and k2_config is None:
                raise ValueError(
                    f"No M-Pesa config found for schema '{schema_name}'. "
                    "Cannot initiate STK push."
                )

            # ── Guard against a duplicate push while one is already in flight ──
            # A USSD gateway retry, or a member repeating "repay" before the
            # first prompt reaches their phone, would otherwise fire a second
            # STK push. If the member approved both, GeneralLedgerService's
            # idempotency check (keyed on mpesa_receipt, which differs per
            # payment) would NOT catch it — the second payment would be
            # silently posted as an overpayment/savings credit instead of
            # being flagged. Only reuse a recent transaction; an old
            # INITIATED/PROCESSING row is almost certainly abandoned (the
            # M-Pesa prompt itself expires client-side after ~60-120s), so
            # blocking new pushes against it indefinitely would lock the
            # member out of repaying at all.
            in_flight = (
                MpesaSTKTransaction.objects
                .filter(
                    loan_application=loan,
                    status__in=[
                        MpesaSTKTransaction.TransactionStatus.INITIATED,
                        MpesaSTKTransaction.TransactionStatus.PROCESSING,
                    ],
                    created_at__gte=timezone.now() - timezone.timedelta(minutes=2),
                )
                .order_by("-created_at")
                .first()
            )
            if in_flight is not None:
                logger.info(
                    "[STK] Duplicate push suppressed — in-flight STK transaction "
                    "already exists for loan=%s (existing pk=%s, status=%s)",
                    loan_id, in_flight.pk, in_flight.status,
                )
                return in_flight

            # ── Create INITIATED transaction row ───────────────────────────────
            stk_tx = MpesaSTKTransaction.objects.create(
                loan_application=loan,
                member=member,
                phone_number=phone_number,
                amount=amount,
                repayment_type=repayment_type,
                status=MpesaSTKTransaction.TransactionStatus.INITIATED,
                provider="kopokopo" if k2_config else "daraja",
            )
            logger.info(
                "[STK] Created STK transaction pk=%s | member=%s | loan=%s | "
                "amount=KES %s | type=%s",
                stk_tx.pk, member_id, loan_id, amount, repayment_type,
            )

            if k2_config is not None:
                from integrations.services.kopokopo_payments import start_stk
                return start_stk(k2_config, stk_tx, loan, member)

            # ── Call M-Pesa ────────────────────────────────────────────────────
            client = MpesaClient(config)
            try:
                result = client.stk_push_request(
                    phone_number=phone_number,
                    amount=amount,
                    account_reference=loan.application_ref,
                    transaction_desc=f"Loan repayment {loan.application_ref}",
                )
            except Exception as exc:
                stk_tx.mark_failed(
                    result_code=-1,
                    result_description=f"STK initiation error: {exc}",
                )
                logger.error(
                    "[STK] Failed to initiate STK push pk=%s: %s",
                    stk_tx.pk, exc, exc_info=True,
                )
                raise

            response_code = result.get("ResponseCode", "")

            if response_code == "0":
                # M-Pesa accepted — phone will ring shortly
                stk_tx.mark_processing(
                    merchant_request_id  = result.get("MerchantRequestID", ""),
                    checkout_request_id  = result.get("CheckoutRequestID", ""),
                    response_code        = response_code,
                    response_description = result.get("ResponseDescription", ""),
                    customer_message     = result.get("CustomerMessage", ""),
                )
                logger.info(
                    "[STK] Push accepted | checkout_request_id=%s | pk=%s",
                    stk_tx.checkout_request_id, stk_tx.pk,
                )
            else:
                stk_tx.mark_failed(
                    result_code        = int(response_code) if response_code.isdigit() else -1,
                    result_description = result.get("ResponseDescription", "Unknown M-Pesa error"),
                )
                logger.error(
                    "[STK] Push rejected by M-Pesa | code=%s | desc=%s | pk=%s",
                    response_code, result.get("ResponseDescription"), stk_tx.pk,
                )

            return stk_tx