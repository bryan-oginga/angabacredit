import json
import logging
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.utils.decorators import method_decorator
from django.views import View
from django.db import transaction
from django.utils import timezone
from django_tenants.utils import schema_context
from clients.models.client import Client
from loans.tasks.disbursement_notification import send_disbursement_sms_task

logger = logging.getLogger("integrations.disbursement_callback")


@method_decorator(csrf_exempt, name="dispatch")
class MpesaB2CCallbackView(View):
    """
    M-Pesa B2C Result Callback Handler

    Flow:
    1. Slug in URL identifies tenant
    2. Validate tenant exists
    3. Switch to tenant schema
    4. Match transaction via OriginatorConversationID (with row-level lock)
    5. Delegate to mark_as_completed / mark_as_failed on the model
    6. On success -> set disbursement_date + loan status DISBURSED + record ledger + audit log + send SMS
    7. On failure -> set loan status DISBURSEMENT_FAILED + audit log + send SMS
    """

    def dispatch(self, request, *args, **kwargs):
        if request.method in ("GET", "HEAD"):
            return JsonResponse({"ResultCode": 0, "ResultDesc": "Endpoint active"})
        return super().dispatch(request, *args, **kwargs)

    def post(self, request, schema_slug, *args, **kwargs):
        logger.info("=" * 80)
        logger.info("[B2C Callback] NEW CALLBACK RECEIVED | tenant: %s", schema_slug)

        from integrations.utils.mpesa_helpers import log_callback_source_ip
        log_callback_source_ip(request, "B2C Callback", schema_slug)
        from integrations.utils.mpesa_helpers import callback_token_ok
        if not callback_token_ok("B2C Callback", schema_slug, kwargs.get("token")):
            return JsonResponse({"ResultCode": 0, "ResultDesc": "Accepted"})

        # ── 1. Validate tenant ─────────────────────────────────────────────
        try:
            Client.objects.get(schema_name=schema_slug)
        except Client.DoesNotExist:
            logger.error("[B2C Callback] Unknown tenant slug: %s", schema_slug)
            # Always return 200 so M-Pesa doesn't keep retrying
            return JsonResponse({"ResultCode": 0, "ResultDesc": "Accepted"})

        # ── 2. Parse payload ───────────────────────────────────────────────
        try:
            raw_body = request.body.decode("utf-8")
            payload = json.loads(raw_body) if raw_body else {}
            logger.info("[B2C Callback] Raw Body: %s", raw_body)
        except json.JSONDecodeError:
            logger.error("[B2C Callback] Invalid JSON body")
            return JsonResponse({"ResultCode": 0, "ResultDesc": "Accepted"})

        result = payload.get("Result")
        if not result:
            logger.error("[B2C Callback] Missing 'Result' block in payload")
            return JsonResponse({"ResultCode": 0, "ResultDesc": "Accepted"})

        originator_id = result.get("OriginatorConversationID")
        result_code = result.get("ResultCode")
        result_desc = result.get("ResultDesc", "")

        if originator_id is None:
            logger.error("[B2C Callback] Missing OriginatorConversationID")
            return JsonResponse({"ResultCode": 0, "ResultDesc": "Accepted"})

        if result_code is None:
            logger.error("[B2C Callback] Missing ResultCode")
            return JsonResponse({"ResultCode": 0, "ResultDesc": "Accepted"})

        logger.info(
            "[B2C Callback] OriginatorConversationID=%s | ResultCode=%s | ResultDesc=%s",
            originator_id, result_code, result_desc,
        )

        # ── 3. Switch to tenant schema & process ───────────────────────────
        from finance.models.b2c_transactions import MpesaB2CTransaction

        with schema_context(schema_slug):
            try:
                with transaction.atomic():
                    txn = (
                        MpesaB2CTransaction.objects
                        .select_for_update()
                        .get(originator_conversation_id=originator_id)
                    )

                    # ── 4. Idempotency guard ───────────────────────────────
                    if txn.status in (
                        MpesaB2CTransaction.TransactionStatus.COMPLETED,
                        MpesaB2CTransaction.TransactionStatus.FAILED,
                    ):
                        logger.info(
                            "[B2C Callback] Transaction %s already processed (status=%s). Skipping.",
                            originator_id, txn.status,
                        )
                        return JsonResponse({"ResultCode": 0, "ResultDesc": "Accepted"})

                    # ── 5. Delegate to model methods ───────────────────────
                    if result_code == 0:
                        logger.info("[B2C Callback] SUCCESS — calling mark_as_completed")
                        # mark_as_completed parses all ResultParameters and saves the txn
                        txn.mark_as_completed(payload)
                        self._post_success_actions(txn, schema_slug)
                    else:
                        logger.warning(
                            "[B2C Callback] FAILURE — ResultCode=%s | ResultDesc=%s",
                            result_code, result_desc,
                        )
                        # mark_as_failed sets status, error_message and saves the txn
                        txn.mark_as_failed(result_code, result_desc)
                        self._post_failure_actions(txn, schema_slug)

            except MpesaB2CTransaction.DoesNotExist:
                logger.error(
                    "[B2C Callback] No transaction found for OriginatorConversationID=%s",
                    originator_id,
                )
            except Exception:
                logger.exception("[B2C Callback] Unexpected error during processing")

        logger.info("[B2C Callback] Callback processed successfully")
        logger.info("=" * 80)
        return JsonResponse({"ResultCode": 0, "ResultDesc": "Accepted"})

    # ── Private helpers ────────────────────────────────────────────────────────

    # Where the cash leaves in the books, and how logs describe the channel.
    # integrations.services.kopokopo_payments reuses the success/failure steps
    # below for Kopo Kopo Send Money with its own values.
    ledger_origin = "mpesa_b2c_callback"
    channel_label = "M-Pesa B2C"

    def _post_success_actions(self, txn, schema_slug):
        """
        Called inside the outer transaction.atomic() block after mark_as_completed().
        Order matters:
          1. Update loan status + disbursement_date  (fast, same DB)
          2. Record ledger entry (must happen before SMS so receipt is persisted)
          3. Write audit log
          4. Enqueue SMS  (Celery — outside DB concern)

        IMPORTANT: disbursement_date must be written HERE alongside loan_status.
        GeneralLedgerService.record_disbursement() skips its own disbursement_date
        write when it detects the loan is already DISBURSED, so if we only save
        loan_status without disbursement_date the field stays null permanently.
        """
        from finance.services.general_ledger_service import GeneralLedgerService
        from loans.models.loan_application import LoanApplication
        from loans.models.loan_audit_log import LoanAuditLog
        from loans.services.approval_service import LoanApprovalService
        from settings.utils import tenant_localdate

        loan = txn.loan_application

        # 1. Mark loan as ACTIVE, stamp disbursement_date, and compute due_date
        # Prefer the actual M-Pesa payout instant (txn.transaction_completed_at)
        # over timezone.now() (when we happened to process the callback) — keeps
        # this in sync with the ledger entry's transaction_date below, and keeps
        # due_date anchored to when the money actually moved.
        disbursement_dt = txn.transaction_completed_at or timezone.now()
        # tenant's local calendar day, not the UTC day disbursement_dt.date() would
        # give — M-Pesa callbacks can land at any hour, and using the UTC day makes
        # due_date/schedule land a day short whenever that's in the tenant's early
        # morning (UTC day already rolled over before the tenant's local day did).
        disbursement_local_date = tenant_localdate(disbursement_dt)
        loan.loan_status = LoanApplication.LoanStatus.ACTIVE
        loan.disbursement_date = disbursement_dt
        loan.due_date = loan.calculate_due_date(disbursement_local_date)
        loan.save(update_fields=["loan_status", "disbursement_date", "due_date"])
        logger.info(
            "[B2C Callback] Loan %s marked as ACTIVE | disbursement_date=%s | due_date=%s",
            loan.application_ref, loan.disbursement_date, loan.due_date,
        )

        # 1b. Build repayment schedule from actual disbursement date
        loan.repayment_schedule.all().delete()
        LoanApprovalService.create_repayment_schedule(loan, start_date=disbursement_local_date)
        logger.info(
            "[B2C Callback] Repayment schedule generated for loan %s",
            loan.application_ref,
        )

        # 2. Record ledger disbursement
        # transaction_date=txn.transaction_completed_at — the actual M-Pesa
        # payout instant from the callback, not the default timezone.now()
        # (when this callback happened to be processed). Falls back to None
        # (→ record_disbursement() defaults to now()) if M-Pesa omitted or
        # sent an unparseable TransactionCompletedDateTime.
        GeneralLedgerService.record_disbursement(
            member=loan.applicant,
            loan=loan,
            amount=txn.amount,
            b2c_transaction=txn,
            mpesa_receipt=txn.transaction_receipt,
            description=f"{self.channel_label} loan disbursement ({txn.transaction_receipt})",
            ledger_origin=self.ledger_origin,
            transaction_date=txn.transaction_completed_at,
        )
        logger.info(
            "[B2C Callback] Ledger entry recorded for loan %s | receipt=%s",
            loan.application_ref, txn.transaction_receipt,
        )

        # 3. Write audit log
        LoanAuditLog.record(
            loan=loan,
            event_type=LoanAuditLog.EventType.DISBURSED,
            description=(
                f"Loan disbursed via {self.channel_label}. "
                f"Amount: KES {txn.amount} | "
                f"Receipt: {txn.transaction_receipt} | "
                f"To: {txn.destination_label}"
            ),
            amount=txn.amount,
            metadata={
                "mpesa_receipt": txn.transaction_receipt,
                "conversation_id": txn.conversation_id,
                "originator_conversation_id": txn.originator_conversation_id,
                "phone_number": txn.phone_number,
            },
        )

        # 4. Enqueue SMS (outside atomic — Celery task runs after commit)
        send_disbursement_sms_task.delay(
            tenant_schema=schema_slug,
            loan_id=loan.id,
            success=True,
        )

    # ── Safaricom result-code → user-facing message (duplicated from disburse_loan.py
    #    for isolation — the callback path must not import task modules) ───────────
    _MPESA_CB_ERROR_MAP = {
        1:   "M-Pesa account has insufficient funds. Please top up and retry.",
        2:   "Less than minimum transaction value.",
        3:   "More than maximum transaction value.",
        4:   "Exceeded daily transfer limit.",
        5:   "Exceeded minimum balance.",
        6:   "Unresolved initiator (invalid initiator name or credentials).",
        9:   "Request cancelled by the user.",
        10:  "Invalid amount. Please check the loan principal.",
        11:  "M-Pesa system error. Please retry in a few minutes.",
        13:  "M-Pesa did not respond in time. Safe to retry.",
        14:  "Exceeded daily transfer limit.",
        17:  "M-Pesa did not respond in time. Safe to retry.",
        20:  "Exceeded transactions per minute limit. Retry in a moment.",
        26:  "Traffic blocking condition in effect.",
    }

    def _map_failure_reason(self, result_code, result_desc: str) -> str:
        """Return a human-readable disbursement failure message."""
        msg = self._MPESA_CB_ERROR_MAP.get(int(result_code) if result_code is not None else -1)
        if msg:
            return msg
        if result_desc:
            desc_lower = result_desc.lower()
            if "insufficient" in desc_lower or "balance" in desc_lower:
                return "M-Pesa account has insufficient funds. Please top up and retry."
            if "invalid" in desc_lower and ("msisdn" in desc_lower or "phone" in desc_lower):
                return "Phone number is invalid or not registered on M-Pesa."
            if "timeout" in desc_lower or "timed out" in desc_lower:
                return "M-Pesa did not respond in time. Safe to retry."
            if "system" in desc_lower or "internal" in desc_lower:
                return "M-Pesa system error. Please retry in a few minutes."
        return "Disbursement failed. Contact support if issue persists."

    def _post_failure_actions(self, txn, schema_slug):
        """
        Called inside the outer transaction.atomic() block after mark_as_failed().
        """
        from django.utils import timezone
        from loans.models.loan_application import LoanApplication
        from loans.models.loan_audit_log import LoanAuditLog

        loan = txn.loan_application
        if not loan:
            logger.warning("[B2C Callback] No loan linked to failed transaction %s", txn.id)
            return

        human_reason = self._map_failure_reason(txn.result_code, txn.result_description)

        loan.loan_status = LoanApplication.LoanStatus.DISBURSEMENT_FAILED
        loan.disbursement_error_message = human_reason
        loan.disbursement_failure_code = str(txn.result_code) if txn.result_code is not None else "UNKNOWN"
        loan.disbursement_failed_at = timezone.now()
        loan.save(update_fields=[
            "loan_status", "disbursement_error_message",
            "disbursement_failure_code", "disbursement_failed_at",
        ])
        logger.warning(
            "[B2C Callback] Loan %s marked as DISBURSEMENT_FAILED | code=%s | reason=%s",
            loan.application_ref, txn.result_code, human_reason,
        )

        # Write audit log
        LoanAuditLog.record(
            loan=loan,
            event_type=LoanAuditLog.EventType.STATUS_CHANGED,
            description=(
                f"Disbursement failed via {self.channel_label}. "
                f"Reason: {txn.error_message or 'Unknown'}"
            ),
            metadata={
                "originator_conversation_id": txn.originator_conversation_id,
                "error_message": txn.error_message,
            },
        )

        # Enqueue SMS
        send_disbursement_sms_task.delay(
            tenant_schema=schema_slug,
            loan_id=loan.id,
            success=False,
            error_message=txn.error_message,
        )
