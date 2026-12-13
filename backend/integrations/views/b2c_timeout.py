# integrations/views/mpesa_callbacks.py
import json
import logging
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods
from django.utils.decorators import method_decorator
from django.views import View
from django.db import transaction
from django_tenants.utils import schema_context
from loans.models.loan_application import LoanApplication

logger = logging.getLogger(__name__)


class MpesaB2CTimeoutView(View):
    """Handle M-Pesa B2C payment timeout (QueueTimeOutURL) callbacks."""

    @method_decorator(csrf_exempt)
    @method_decorator(require_http_methods(["POST"]))
    def dispatch(self, *args, **kwargs):
        return super().dispatch(*args, **kwargs)

    def post(self, request, schema_slug=None, *args, **kwargs):
        """Process M-Pesa B2C timeout. `schema_slug` matches the <str:schema_slug>
        URL kwarg used by every other integrations callback view."""

        if not schema_slug:
            schema_slug = request.META.get('HTTP_X_TENANT_SCHEMA', 'public')

        logger.warning("[M-Pesa] B2C Timeout received for tenant: %s", schema_slug)

        from integrations.utils.mpesa_helpers import log_callback_source_ip
        log_callback_source_ip(request, "B2C Timeout", schema_slug)
        from integrations.utils.mpesa_helpers import callback_token_ok
        if not callback_token_ok("B2C Timeout", schema_slug, kwargs.get("token")):
            return JsonResponse({"ResultCode": 0, "ResultDesc": "Accepted"})

        try:
            timeout_data = json.loads(request.body.decode('utf-8'))
        except (json.JSONDecodeError, UnicodeDecodeError):
            logger.error("[M-Pesa] B2C Timeout: invalid JSON body")
            # Always ack with 200 so Safaricom doesn't keep retrying a malformed payload
            return JsonResponse({"ResultCode": "0", "ResultDesc": "Accepted"})

        logger.warning("[M-Pesa] B2C Timeout data: %s", timeout_data)

        result = timeout_data.get('Result', {}) or {}
        originator_conversation_id = result.get('OriginatorConversationID', '')

        if not originator_conversation_id:
            logger.error("[M-Pesa] B2C Timeout: missing OriginatorConversationID")
            return JsonResponse({"ResultCode": "0", "ResultDesc": "Accepted"})

        from finance.models.b2c_transactions import MpesaB2CTransaction

        with schema_context(schema_slug):
            try:
                with transaction.atomic():
                    # Match the exact request we initiated — the same unique key the
                    # result callback (b2c_callback.py) locks on. Do NOT fall back to
                    # "any DISBURSING loan" — under concurrent disbursements that could
                    # mark an unrelated loan as failed.
                    txn = (
                        MpesaB2CTransaction.objects
                        .select_for_update()
                        .get(originator_conversation_id=originator_conversation_id)
                    )

                    # Idempotency guard — the result callback may have already landed
                    # (success or failure) before this timeout notification arrived.
                    if txn.status in (
                        MpesaB2CTransaction.TransactionStatus.COMPLETED,
                        MpesaB2CTransaction.TransactionStatus.FAILED,
                    ):
                        logger.info(
                            "[M-Pesa] B2C Timeout: transaction %s already processed (status=%s). Skipping.",
                            originator_conversation_id, txn.status,
                        )
                        return JsonResponse({"ResultCode": "0", "ResultDesc": "Accepted"})

                    txn.mark_as_timeout()

                    loan = txn.loan_application
                    loan.loan_status = LoanApplication.LoanStatus.DISBURSEMENT_FAILED
                    loan.disbursement_error_message = (
                        "M-Pesa transaction timeout - payment request expired in queue"
                    )
                    loan.save(update_fields=["loan_status", "disbursement_error_message"])

                    logger.warning(
                        "[M-Pesa] Loan %s marked as DISBURSEMENT_FAILED (timeout)",
                        loan.application_ref,
                    )

            except MpesaB2CTransaction.DoesNotExist:
                logger.error(
                    "[M-Pesa] B2C Timeout: no transaction found for OriginatorConversationID=%s",
                    originator_conversation_id,
                )
            except Exception:
                logger.exception("[M-Pesa] B2C Timeout processing error")

        return JsonResponse({"ResultCode": "0", "ResultDesc": "Accepted"})
