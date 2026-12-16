"""
Notifications from banks.

  /banking/hooks/<schema>/<callback token>/                    money received
  /banking/hooks/<schema>/<callback token>/payout/<secret>/    result of a payout we sent
  /banking/hooks/<schema>/<callback token>/request/<uuid>/     result of a payment prompt (MTN MoMo)

Payout and prompt results from providers that can be asked (MTN MoMo) are not
taken from the callback body: the callback makes us ask the provider's API.
Some providers call back with PUT, so both methods are accepted.

The token picks the BankConnection (unguessable, one per bank account); the
provider then checks the bank's own authentication (Basic Auth for Equity) and
that the credited account is this connection's. Anything that fails is
refused with 401 and raises a security alert — a forged "payment received"
must never post to a loan.
"""
import json
import logging

from django.http import JsonResponse
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.csrf import csrf_exempt
from django_tenants.utils import schema_context

from clients.models.client import Client

logger = logging.getLogger("banking.webhooks")


def _alert(event, detail, key):
    try:
        from lendpoint.common.security_alerts import SecurityAlertService
        SecurityAlertService.alert(event, detail, key=key)
    except Exception:
        logger.exception("[Bank webhook] security alert failed")


def _same_account(a, b):
    norm = lambda s: "".join(c for c in (s or "") if c.isalnum()).upper()
    return norm(a) == norm(b)


def _feature_on():
    from settings.models.tenant_features import TenantFeatures
    return TenantFeatures.for_tenant().is_enabled("bank_integrations")


def _connection(token):
    from banking.models import BankConnection
    try:
        return BankConnection.objects.filter(callback_token=token).first()
    except Exception:
        return None


@method_decorator(csrf_exempt, name="dispatch")
class BankNotificationView(View):

    def get(self, request, *args, **kwargs):
        return JsonResponse({"status": "ok"})

    def post(self, request, schema_slug, token):
        if not Client.objects.filter(schema_name=schema_slug).exists():
            return JsonResponse({"status": "error", "message": "unknown"}, status=404)

        with schema_context(schema_slug):
            conn = _connection(token)
            if conn is None or conn.provider_class is None:
                _alert("Bank notification to unknown connection", f"tenant={schema_slug} token={token}", schema_slug)
                return JsonResponse({"status": "error", "message": "unknown"}, status=404)
            client = conn.client()
            if not client.verify_webhook(request):
                logger.error("[Bank webhook] Authentication failed | tenant=%s connection=%s", schema_slug, conn.pk)
                _alert("Bank notification failed authentication", f"tenant={schema_slug} connection={conn.pk}",
                       f"{schema_slug}:{conn.pk}")
                return JsonResponse({"status": "error", "message": "unauthorised"}, status=401)

            try:
                payload = json.loads(request.body.decode() or "{}")
                payments = client.parse_webhook(payload)
            except (ValueError, UnicodeDecodeError) as e:
                logger.error("[Bank webhook] Bad payload | tenant=%s connection=%s: %s", schema_slug, conn.pk, e)
                return JsonResponse({"status": "error", "message": "bad payload"}, status=400)

            for p in payments:
                if p.credited_account and not _same_account(p.credited_account, conn.account_number):
                    logger.error("[Bank webhook] Credited account %s isn't connection %s's — refused",
                                 p.credited_account, conn.pk)
                    _alert("Bank notification for another account",
                           f"tenant={schema_slug} connection={conn.pk} got_account={p.credited_account}",
                           f"{schema_slug}:{conn.pk}")
                    return JsonResponse({"status": "error", "message": "account mismatch"}, status=401)

            if not _feature_on():
                logger.warning("[Bank webhook] bank_integrations is off for %s — %d payment(s) not recorded",
                               schema_slug, len(payments))
                return JsonResponse(client.webhook_response(ok=True))

            from banking.services.collections import record_incoming
            for p in payments:
                try:
                    txn, created = record_incoming(conn, p)
                    logger.info("[Bank webhook] %s %s %s → %s (new=%s)", txn.bank_reference, txn.currency, txn.amount,
                                txn.status, created)
                except Exception:
                    # The bank will retry; the unique reference keeps that safe.
                    logger.exception("[Bank webhook] Could not record %s", p.bank_reference)
                    return JsonResponse(client.webhook_response(ok=False), status=500)
            return JsonResponse(client.webhook_response(ok=True))


@method_decorator(csrf_exempt, name="dispatch")
class BankPayoutCallbackView(View):

    def post(self, request, schema_slug, token, secret):
        if not Client.objects.filter(schema_name=schema_slug).exists():
            return JsonResponse({"status": "error"}, status=404)

        with schema_context(schema_slug):
            from banking.models import BankPayout
            from banking.services.payouts import apply_result

            payout = (BankPayout.objects.select_related("connection")
                      .filter(callback_secret=secret, connection__callback_token=token).first())
            if payout is None:
                _alert("Bank payout callback for unknown payout", f"tenant={schema_slug}", schema_slug)
                return JsonResponse({"status": "error"}, status=404)
            try:
                payload = json.loads(request.body.decode() or "{}")
            except (ValueError, UnicodeDecodeError):
                return JsonResponse({"status": "error", "message": "bad payload"}, status=400)

            logger.info("[Payout callback] %s: %s", payout.reference, payload)
            try:
                result = payout.connection.client().parse_payout_callback(payout, payload)
                apply_result(payout.pk, result, from_callback=True)
            except Exception:
                logger.exception("[Payout callback] Could not apply result for %s", payout.reference)
                return JsonResponse({"status": "error"}, status=500)
        return JsonResponse({"status": "received"})

    put = post


@method_decorator(csrf_exempt, name="dispatch")
class CollectionRequestCallbackView(View):
    """The provider says a payment prompt has an outcome; we ask its API what it is."""

    def post(self, request, schema_slug, token, request_id):
        if not Client.objects.filter(schema_name=schema_slug).exists():
            return JsonResponse({"status": "error"}, status=404)

        with schema_context(schema_slug):
            from banking.models import CollectionRequest
            from banking.services.collection_requests import refresh

            req = (CollectionRequest.objects.select_related("connection")
                   .filter(pk=request_id, connection__callback_token=token).first())
            if req is None:
                _alert("Payment prompt callback for unknown request", f"tenant={schema_slug}", schema_slug)
                return JsonResponse({"status": "error"}, status=404)
            if not _feature_on():
                return JsonResponse({"status": "received"})
            try:
                refresh(req)
            except Exception:
                logger.exception("[Request callback] Could not check %s", req.pk)
                return JsonResponse({"status": "error"}, status=500)
        return JsonResponse({"status": "received"})

    put = post
