"""
integrations/views/stk_callback.py

M-Pesa STK Push callback endpoint.

M-Pesa POSTs to:
    POST /api/mpesa/<schema_slug>/stk/callback/

M-Pesa expects HTTP 200 + {"ResultCode": 0} within a few seconds —
all heavy processing is deferred to a Celery task.

URL config (add to your urls.py):
    path(
        "api/mpesa/<slug:schema_slug>/stk/callback/",
        MpesaSTKCallbackView.as_view(),
        name="mpesa_stk_callback",
    ),
"""

import json
import logging

from django.http import JsonResponse
from django.views import View
from django.views.decorators.csrf import csrf_exempt
from django.utils.decorators import method_decorator

from clients.models.client import Client

logger = logging.getLogger("integrations.stk_callback")

_ACCEPTED = {"ResultCode": 0, "ResultDesc": "Accepted"}


@method_decorator(csrf_exempt, name="dispatch")
class MpesaSTKCallbackView(View):
    """
    Receive M-Pesa STK Push result, fire Celery task, return 200 immediately.

    Security note: M-Pesa does not sign callbacks. Restricting this endpoint
    to Safaricom's IP ranges was considered (see SECURITY_AUDIT.md #5) but
    dropped — no official Safaricom-published list exists to verify against,
    and their own Daraja docs say IP whitelisting isn't required/supported
    for the REST API. log_callback_source_ip() below logs (never blocks) any
    request outside the commonly-cited-but-unofficial ranges for visibility.
    Idempotency via OriginatorConversationID/CheckoutRequestID matching is
    the actual defense against a forged callback.
    """

    def dispatch(self, request, *args, **kwargs):
        # Allow HEAD/GET so uptime probes don't error
        if request.method in ("HEAD", "GET"):
            return JsonResponse(_ACCEPTED)
        return super().dispatch(request, *args, **kwargs)

    def post(self, request, schema_slug: str, *args, **kwargs):
        logger.info(
            "=" * 70 + "\n[STK Callback] Incoming | tenant=%s", schema_slug
        )

        from integrations.utils.mpesa_helpers import log_callback_source_ip
        log_callback_source_ip(request, "STK Callback", schema_slug)
        from integrations.utils.mpesa_helpers import callback_token_ok
        if not callback_token_ok("STK Callback", schema_slug, kwargs.get("token")):
            return JsonResponse(_ACCEPTED)

        # ── 1. Validate tenant (fast, public schema query) ─────────────────
        if not Client.objects.filter(schema_name=schema_slug).exists():
            logger.error("[STK Callback] Unknown tenant: %s", schema_slug)
            # Still return 200 — M-Pesa will retry on non-200
            return JsonResponse(_ACCEPTED)

        # ── 2. Parse JSON ──────────────────────────────────────────────────
        try:
            body = json.loads(request.body.decode("utf-8"))
            logger.info(
                "[STK Callback] Body: %s", json.dumps(body, indent=2)
            )
        except (json.JSONDecodeError, UnicodeDecodeError):
            logger.error("[STK Callback] Malformed JSON body")
            return JsonResponse(_ACCEPTED)

        # ── 3. Extract stkCallback ─────────────────────────────────────────
        try:
            stk_callback = body["Body"]["stkCallback"]
        except (KeyError, TypeError):
            logger.error(
                "[STK Callback] Missing Body.stkCallback in payload: %s", body
            )
            return JsonResponse(_ACCEPTED)

        checkout_request_id = stk_callback.get("CheckoutRequestID")
        if not checkout_request_id:
            logger.error("[STK Callback] Missing CheckoutRequestID")
            return JsonResponse(_ACCEPTED)

        result_code = stk_callback.get("ResultCode")
        logger.info(
            "[STK Callback] CheckoutRequestID=%s | ResultCode=%s",
            checkout_request_id, result_code,
        )

        # ── 4. Dispatch Celery task — return 200 immediately ───────────────
        try:
            from ussd.tasks.process_stk_repayment import process_stk_repayment_task

            process_stk_repayment_task.apply_async(
                kwargs={
                    "checkout_request_id": checkout_request_id,
                    "callback_data":       stk_callback,
                    "schema_name":         schema_slug,
                },
                countdown=2,   # tiny delay so the DB write from initiation is visible
            )
            logger.info(
                "[STK Callback] Task queued for checkout=%s", checkout_request_id
            )
        except Exception:
            # Log but still return 200 — M-Pesa must not retry due to our error
            logger.exception(
                "[STK Callback] Failed to enqueue task for checkout=%s",
                checkout_request_id,
            )

        logger.info("=" * 70)
        return JsonResponse(_ACCEPTED)