# loans/tasks/disburse_loan.py
import logging
from decimal import Decimal, ROUND_HALF_UP
from celery import shared_task
from django.db import transaction, connections
from django.utils import timezone
from django_tenants.utils import schema_context
from loans.models.loan_application import LoanApplication
from finance.models.b2c_transactions import MpesaB2CTransaction
from integrations.models import TenantMpesaConfig as MpesaConfig
from integrations.services.mpesa_service import MpesaClient
from clients.models.client import Client
from lendpoint.common.masking import mask_phone

logger = logging.getLogger('loans.disbursement_service')

# ── Safaricom B2C result-code → human-readable message ───────────────────────
# These codes appear in both the immediate B2C response and in the callback.
_MPESA_ERROR_MAP = {
    "1":    "M-Pesa account has insufficient funds. Please top up and retry.",
    "2":    "Less than minimum transaction value.",
    "3":    "More than maximum transaction value.",
    "4":    "Exceeded daily transfer limit.",
    "5":    "Exceeded minimum balance.",
    "6":    "Unresolved initiator (invalid initiator name or credentials).",
    "9":    "Request cancelled.",
    "10":   "Invalid amount. Please check the loan principal.",
    "11":   "M-Pesa system error. Please retry in a few minutes.",
    "12":   "Invalid M-Pesa access token. Contact support.",
    "13":   "M-Pesa did not respond in time. Safe to retry.",
    "14":   "Exceeded daily limit.",
    "17":   "M-Pesa did not respond in time. Safe to retry.",
    "20":   "Exceeded transactions per minute limit. Retry in a moment.",
    "26":   "Traffic blocking condition in effect.",
    "CB_AMT_INSUFFICIENT": "M-Pesa account has insufficient funds. Please top up and retry.",
    "CB_INV_MSISDN":        "Phone number is invalid or not registered on M-Pesa.",
    "CB_TIMEOUT":           "M-Pesa did not respond in time. Safe to retry.",
    "CB_SYS_ERROR":         "M-Pesa system error. Please retry in a few minutes.",
}

_DEFAULT_ERROR = "Disbursement failed. Contact support if issue persists."


def _human_readable_error(code: str | None, raw_desc: str | None) -> str:
    """Map a Safaricom result code or description to a user-facing message."""
    if code:
        msg = _MPESA_ERROR_MAP.get(str(code))
        if msg:
            return msg
    if raw_desc:
        desc_lower = raw_desc.lower()
        if "insufficient" in desc_lower or "balance" in desc_lower:
            return "M-Pesa account has insufficient funds. Please top up and retry."
        if "invalid" in desc_lower and ("msisdn" in desc_lower or "phone" in desc_lower):
            return "Phone number is invalid or not registered on M-Pesa."
        if "timeout" in desc_lower or "timed out" in desc_lower:
            return "M-Pesa did not respond in time. Safe to retry."
        if "system" in desc_lower or "internal" in desc_lower:
            return "M-Pesa system error. Please retry in a few minutes."
    return _DEFAULT_ERROR


@shared_task(name="loan_disbursement_task", bind=True, max_retries=3)
def loan_disbursement_task(self, loan_id: int, tenant_schema: str):
    """Disburse a loan via M-Pesa B2C and save transaction in DB."""
    logger.info("[Disbursement Task] ========== START ==========")
    logger.info("[Disbursement Task] Task ID: %s", self.request.id)
    logger.info("[Disbursement Task] Loan ID: %s", loan_id)
    logger.info("[Disbursement Task] Tenant Schema: %s", tenant_schema)

    connections.close_all()

    with schema_context(tenant_schema):
        # ── Step 1: Fetch loan ──────────────────────────────────────────
        logger.info("[Disbursement Task] Step 1: Fetching loan %s from DB...", loan_id)
        try:
            loan = LoanApplication.objects.get(id=loan_id)
            logger.info("[Disbursement Task] Loan found: %s", loan.application_ref)
            logger.info("[Disbursement Task] Current status: %s", loan.loan_status)
            logger.info("[Disbursement Task] Phone: %s", mask_phone(loan.applicant.phone_number))
            logger.info(
                "[Disbursement Task] Disbursement amount: KES %s (mode=%s, principal=KES %s)",
                loan.disbursement_amount, loan.loan_product.disbursement_type, loan.principal_amount,
            )
        except LoanApplication.DoesNotExist:
            logger.error("[Disbursement Task] Loan %s not found in schema %s", loan_id, tenant_schema)
            return {"status": "ERROR", "message": "Loan not found"}

        # ── Step 2: Validate status ─────────────────────────────────────
        logger.info("[Disbursement Task] Step 2: Validating loan status...")
        valid_statuses = [
            LoanApplication.LoanStatus.APPROVED,
            LoanApplication.LoanStatus.DISBURSING,
        ]
        if loan.loan_status not in valid_statuses:
            logger.warning(
                "[Disbursement Task] Invalid status '%s' for loan %s. Expected: %s",
                loan.loan_status, loan.application_ref,
                [s.value for s in valid_statuses],
            )
            return {"status": "SKIPPED", "message": f"Loan already in status: {loan.loan_status}"}
        logger.info("[Disbursement Task] Status valid: %s", loan.loan_status)

        # ── Step 3: Fetch M-Pesa config ─────────────────────────────────
        logger.info("[Disbursement Task] Step 3: Fetching M-Pesa configuration...")
        error_msg = "M-Pesa is not configured. Contact your system administrator."
        try:
            # Tills can't send money — disburse from a paybill.
            config = MpesaConfig.for_disbursement()
            if not config:
                if MpesaConfig.objects.exists():
                    error_msg = "Only an M-Pesa till is set up, and tills can't send money. Add a paybill for disbursements."
                raise ValueError("No M-Pesa paybill found")
            logger.info("[Disbursement Task] Config found:")
            logger.info("[Disbursement Task]   - Shortcode: %s", config.shortcode)
            logger.info("[Disbursement Task]   - Environment: %s", "Production" if "safaricom.co.ke" in config.base_url else "Sandbox")
            logger.info("[Disbursement Task]   - Initiator: %s", config.initiator_name)
        except Exception as e:
            logger.error("[Disbursement Task] Failed to load M-Pesa config: %s", e)
            with transaction.atomic():
                loan.loan_status = LoanApplication.LoanStatus.DISBURSEMENT_FAILED
                loan.disbursement_error_message = error_msg
                loan.disbursement_failure_code = "CONFIG_MISSING"
                loan.disbursement_failed_at = timezone.now()
                loan.save(update_fields=[
                    "loan_status", "disbursement_error_message",
                    "disbursement_failure_code", "disbursement_failed_at",
                ])
            return {"status": "ERROR", "message": str(e)}

        # ── Step 4: Mark loan as DISBURSING ─────────────────────────────
        logger.info("[Disbursement Task] Step 4: Updating loan status to DISBURSING...")
        with transaction.atomic():
            if loan.loan_status != LoanApplication.LoanStatus.DISBURSING:
                loan.loan_status = LoanApplication.LoanStatus.DISBURSING
                loan.save(update_fields=["loan_status"])
                logger.info("[Disbursement Task] Status updated to DISBURSING")
            else:
                logger.info("[Disbursement Task] Already in DISBURSING status")

        # ── Step 5: Call M-Pesa B2C API ─────────────────────────────────
        # Only for a payout a staff member confirmed with a code
        # (loans.services.disbursement_otp). A task queued any other way
        # stops here and the loan waits for a confirmed retry.
        from loans.services import disbursement_otp
        if not disbursement_otp.consume_ticket(loan.id):
            logger.error("[Disbursement Task] No payout ticket for loan %s, not sending", loan.application_ref)
            with transaction.atomic():
                loan.loan_status = LoanApplication.LoanStatus.DISBURSEMENT_FAILED
                loan.disbursement_error_message = disbursement_otp.NOT_AUTHORISED
                loan.disbursement_failure_code = "NOT_AUTHORISED"
                loan.disbursement_failed_at = timezone.now()
                loan.save(update_fields=[
                    "loan_status", "disbursement_error_message",
                    "disbursement_failure_code", "disbursement_failed_at",
                ])
            return {"status": "REFUSED", "message": "Payout not confirmed", "loan_ref": loan.application_ref}

        logger.info("[Disbursement Task] Step 5: Initiating M-Pesa B2C payment...")
        client = MpesaClient(config=config)
        # M-Pesa B2C only accepts whole-shilling amounts. Round HERE (once) so
        # the amount actually sent to Safaricom is the same value recorded in
        # MpesaB2CTransaction/the ledger below — previously the API call
        # truncated via int() while the DB kept the untruncated Decimal,
        # letting the two permanently disagree by up to KES 0.99.
        disbursement_amount = loan.disbursement_amount.quantize(Decimal("1"), rounding=ROUND_HALF_UP)
        try:
            logger.info("[Disbursement Task] Calling M-Pesa API...")
            logger.info("[Disbursement Task]   - Phone: %s", mask_phone(loan.applicant.phone_number))
            logger.info("[Disbursement Task]   - Amount: KES %s", disbursement_amount)
            logger.info("[Disbursement Task]   - Reference: %s", loan.application_ref)

            response = client.send_money(
                phone_number=loan.applicant.phone_number,
                amount=float(disbursement_amount),
                reference=loan.application_ref,
                occasion=f"Loan {loan.application_ref}",
            )

            logger.info("[Disbursement Task] M-Pesa response received:")
            logger.info("[Disbursement Task]   - Status: %s", response.get("status"))
            logger.info("[Disbursement Task]   - Response Code: %s", response.get("response_code"))
            logger.info("[Disbursement Task]   - Description: %s", response.get("response_description"))
            logger.info("[Disbursement Task]   - ConversationID: %s", response.get("transaction_id"))
            logger.info("[Disbursement Task]   - OriginatorConversationID: %s", response.get("originator_conversation_id"))

        except Exception as e:
            error_msg = _human_readable_error(None, str(e))
            logger.exception("[Disbursement Task] M-Pesa API call failed: %s", e)
            with transaction.atomic():
                loan.loan_status = LoanApplication.LoanStatus.DISBURSEMENT_FAILED
                loan.disbursement_error_message = error_msg
                loan.disbursement_failure_code = "API_EXCEPTION"
                loan.disbursement_failed_at = timezone.now()
                loan.save(update_fields=[
                    "loan_status", "disbursement_error_message",
                    "disbursement_failure_code", "disbursement_failed_at",
                ])
            return {"status": "ERROR", "message": f"M-Pesa API failed: {str(e)}", "loan_ref": loan.application_ref}

        # ── Step 6: Check M-Pesa accepted the request ───────────────────
        if response.get("status", "").upper() == "FAILED":
            raw_error = response.get("error", "")
            raw_code = response.get("response_code", "")
            error_msg = _human_readable_error(raw_code, raw_error)
            logger.error("[Disbursement Task] M-Pesa rejected the request: %s", raw_error)
            with transaction.atomic():
                loan.loan_status = LoanApplication.LoanStatus.DISBURSEMENT_FAILED
                loan.disbursement_error_message = error_msg
                loan.disbursement_failure_code = str(raw_code) if raw_code else "REJECTED"
                loan.disbursement_failed_at = timezone.now()
                loan.save(update_fields=[
                    "loan_status", "disbursement_error_message",
                    "disbursement_failure_code", "disbursement_failed_at",
                ])
            return {"status": "FAILED", "message": raw_error, "loan_ref": loan.application_ref}

        # ── Step 7: Save transaction in tenant schema (NO routing table) ─
        logger.info("[Disbursement Task] Step 7: Saving transaction...")
        originator_id = response.get("originator_conversation_id")
        conversation_id = response.get("transaction_id")

        try:
            with transaction.atomic():
                tenant = Client.objects.get(schema_name=tenant_schema)

                txn = MpesaB2CTransaction.objects.create(
                    loan_application=loan,
                    tenant=tenant,
                    originator_conversation_id=originator_id,
                    conversation_id=conversation_id,
                    amount=disbursement_amount,
                    phone_number=loan.applicant.phone_number,
                    status=MpesaB2CTransaction.TransactionStatus.PROCESSING,
                    response_code=response.get("response_code"),
                    response_description=response.get("response_description"),
                )

                logger.info("[Disbursement Task] Transaction saved (tenant schema)")
                logger.info("  - Txn ID: %s", txn.id)
                logger.info("  - OriginatorConversationID: %s", originator_id)

        except Exception as e:
            logger.exception("[Disbursement Task] Failed to save transaction: %s", e)
            return {"status": "ERROR", "message": f"Failed to persist transaction: {str(e)}", "loan_ref": loan.application_ref}

        # ── Step 8: Success ─────────────────────────────────────────────
        logger.info("[Disbursement Task] ========== SUCCESS ==========")
        logger.info("[Disbursement Task] Loan %s queued for disbursement", loan.application_ref)
        logger.info("[Disbursement Task] Waiting for M-Pesa callback at: %s", config.b2c_callback_url)
        logger.info("[Disbursement Task] Transaction will be updated when callback is received")

        return {
            "status": "SUCCESS",
            "message": "Disbursement initiated successfully",
            "loan_ref": loan.application_ref,
            "transaction_id": txn.id,
            "originator_conversation_id": txn.originator_conversation_id,
            "mpesa_conversation_id": txn.conversation_id,
            "amount": float(disbursement_amount),
            "phone": loan.applicant.phone_number,
        }
