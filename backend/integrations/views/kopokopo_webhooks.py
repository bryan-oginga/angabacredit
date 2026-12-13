"""
Kopo Kopo callbacks.

  /integrations/kopokopo/<schema>/<token>/payments/  till payments + reversals (webhook subscriptions)
  /integrations/kopokopo/<schema>/<token>/stk/       STK push results
  /integrations/kopokopo/<schema>/<token>/payout/    Send Money results
  /integrations/kopokopo/<schema>/<token>/poll/      polling results (missed-webhook replay)

The token picks the tenant's TenantKopoKopoConfig; then the body must carry
a valid X-KopoKopo-Signature (HMAC-SHA256 of the body). Kopo Kopo's docs and
SDK key it with the API key; their support (9 Nov 2026) said the client
secret — both are secrets only Kopo Kopo and we hold, so either is accepted.
Anything else is refused with 401 and raises a security alert — a forged
"payment received" must never post to a loan.
"""
import json
import logging

from django.http import JsonResponse
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.csrf import csrf_exempt
from django_tenants.utils import schema_context

from clients.models.client import Client
from integrations.services.kopokopo_service import verify_signature

logger = logging.getLogger("integrations.kopokopo")

KINDS = ("payments", "stk", "payout", "poll")


def _alert(event, detail, key):
    try:
        from lendpoint.common.security_alerts import SecurityAlertService
        SecurityAlertService.alert(event, detail, key=key)
    except Exception:
        logger.exception("[Kopo Kopo] security alert failed")


@method_decorator(csrf_exempt, name="dispatch")
class KopoKopoCallbackView(View):

    def get(self, request, *args, **kwargs):
        return JsonResponse({"status": "ok"})

    def post(self, request, schema_slug, token, kind):
        if kind not in KINDS or not Client.objects.filter(schema_name=schema_slug).exists():
            return JsonResponse({"status": "error", "message": "unknown"}, status=404)

        with schema_context(schema_slug):
            from integrations.models.kopokopo_config import TenantKopoKopoConfig

            config = TenantKopoKopoConfig.objects.filter(callback_token=token).first()
            if config is None:
                _alert("Kopo Kopo callback to unknown config", f"tenant={schema_slug} kind={kind}", schema_slug)
                return JsonResponse({"status": "error", "message": "unknown"}, status=404)
            signature = request.headers.get("X-KopoKopo-Signature", "")
            if not (verify_signature(config.api_key, request.body, signature)
                    or verify_signature(config.client_secret, request.body, signature)):
                logger.error("[Kopo Kopo] Bad signature | tenant=%s kind=%s", schema_slug, kind)
                _alert("Kopo Kopo callback failed signature check", f"tenant={schema_slug} kind={kind}",
                       f"{schema_slug}:k2sig")
                return JsonResponse({"status": "error", "message": "unauthorised"}, status=401)
            try:
                payload = json.loads(request.body.decode() or "{}")
            except (ValueError, UnicodeDecodeError):
                return JsonResponse({"status": "error", "message": "bad payload"}, status=400)

            logger.info("[Kopo Kopo] %s callback | tenant=%s", kind, schema_slug)
            try:
                return getattr(self, f"_{kind}")(config, payload, schema_slug)
            except Exception:
                logger.exception("[Kopo Kopo] Could not process %s callback for %s", kind, schema_slug)
                return JsonResponse({"status": "error"}, status=500)

    # ── Kinds ────────────────────────────────────────────────────────────────

    def _payments(self, config, payload, schema_slug):
        from integrations.services.kopokopo_payments import TillMismatch, handle_reversal, record_till_payment

        topic = payload.get("topic") or ""
        resource = (payload.get("event") or {}).get("resource") or {}
        if topic.endswith("_reversed"):
            handle_reversal(config, resource)
            return JsonResponse({"status": "received"})
        if topic not in ("buygoods_transaction_received", "b2b_transaction_received"):
            logger.info("[Kopo Kopo] Ignored webhook topic %r", topic)
            return JsonResponse({"status": "ignored"})
        if not config.is_active:
            logger.warning("[Kopo Kopo] Integration switched off for %s — payment %s not recorded "
                           "(the polling replay picks it up once it's back on)", schema_slug, resource.get("reference"))
            return JsonResponse({"status": "ignored"})
        try:
            record_till_payment(config, resource, topic=topic)
        except TillMismatch as e:
            _alert("Kopo Kopo payment for another till", f"tenant={schema_slug} till={e}", f"{schema_slug}:k2till")
            return JsonResponse({"status": "error", "message": "till mismatch"}, status=401)
        except ValueError as e:
            logger.error("[Kopo Kopo] Bad payment payload for %s: %s", schema_slug, e)
            return JsonResponse({"status": "error", "message": "bad payload"}, status=400)
        return JsonResponse({"status": "received"})

    def _stk(self, config, payload, schema_slug):
        from integrations.services.kopokopo_payments import apply_stk_result
        return JsonResponse({"status": "received", "result": apply_stk_result(payload)})

    def _payout(self, config, payload, schema_slug):
        from integrations.services.kopokopo_payments import apply_payout_result
        return JsonResponse({"status": "received", "result": apply_payout_result(payload)})

    def _poll(self, config, payload, schema_slug):
        from integrations.services.kopokopo_payments import ingest_poll_result
        if not config.is_active:
            return JsonResponse({"status": "ignored"})
        return JsonResponse({"status": "received", "recorded": ingest_poll_result(config, payload)})
