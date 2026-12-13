"""
Webhook plumbing: URL safety checks, payload building, signing, and
queueing deliveries once the triggering transaction has committed.
"""
import hashlib
import hmac
import ipaddress
import json
import logging
import socket
import time
from urllib.parse import urlparse

from django.conf import settings
from django.core.cache import cache
from django.db import connection, transaction
from django.utils import timezone

logger = logging.getLogger("partner_api.webhooks")

SIGNATURE_HEADER = "X-LendPoint-Signature"


class UnsafeWebhookUrl(ValueError):
    pass


def check_webhook_url(url):
    """
    Raises UnsafeWebhookUrl unless url is https and resolves only to public
    addresses — so a tenant can't point LendPoint at our own internal
    services (Redis, Postgres, cloud metadata). Called when the URL is saved
    and again before every delivery, since DNS can change in between.
    DEBUG allows http and private addresses for local testing.
    """
    parsed = urlparse(url)
    if parsed.scheme not in ("https", "http") or not parsed.hostname:
        raise UnsafeWebhookUrl("Enter a full URL, e.g. https://example.com/lendpoint-webhook.")
    if settings.DEBUG:
        return
    if parsed.scheme != "https":
        raise UnsafeWebhookUrl("Webhook URLs must use https.")
    try:
        infos = socket.getaddrinfo(parsed.hostname, parsed.port or 443, proto=socket.IPPROTO_TCP)
    except socket.gaierror:
        raise UnsafeWebhookUrl(f"Couldn't resolve {parsed.hostname}.")
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if not ip.is_global:
            raise UnsafeWebhookUrl("Webhook URLs must point to a public address.")


def sign(secret, body, timestamp):
    """Header value lenders verify: t=<unix time>,v1=<hex HMAC-SHA256 of "<t>.<body>">."""
    digest = hmac.new(secret.encode(), f"{timestamp}.{body}".encode(), hashlib.sha256).hexdigest()
    return f"t={timestamp},v1={digest}"


def build_request(delivery):
    """(body, headers) for a delivery."""
    body = json.dumps(delivery.payload, separators=(",", ":"), default=str)
    headers = {
        "Content-Type": "application/json",
        "User-Agent": "LendPoint-Webhooks/1.0",
        "X-LendPoint-Event": delivery.event,
        "X-LendPoint-Delivery": str(delivery.id),
        SIGNATURE_HEADER: sign(delivery.endpoint.secret, body, int(time.time())),
    }
    return body, headers


# ── Payloads ──────────────────────────────────────────────────────────────────

def _payload_data(kind, pk):
    from partner_api.serializers import (
        PartnerLoanSerializer, PartnerMemberSerializer, PartnerRepaymentSerializer,
    )
    if kind == "member":
        from members.models.member import Member
        obj = Member.objects.select_related("tenant_user").filter(pk=pk).first()
        return {"member": PartnerMemberSerializer(obj).data} if obj else None
    if kind == "loan":
        from loans.models.loan_application import LoanApplication
        obj = LoanApplication.objects.select_related("loan_product").filter(pk=pk).first()
        return {"loan": PartnerLoanSerializer(obj).data} if obj else None
    if kind == "repayment":
        from finance.models.general_ledger import GeneralLedger
        obj = GeneralLedger.objects.select_related("loan_application__loan_product").filter(pk=pk).first()
        if obj is None:
            return None
        data = {"repayment": PartnerRepaymentSerializer(obj).data}
        if obj.loan_application_id:
            data["loan"] = PartnerLoanSerializer(obj.loan_application).data
        return data
    if kind == "collateral":
        from loans.api.views.loan_records import LoanCollateralSerializer
        from loans.models.loan_collateral import LoanCollateral
        obj = LoanCollateral.objects.select_related("loan__loan_product").filter(pk=pk).first()
        if obj is None:
            return None
        return {"collateral": LoanCollateralSerializer(obj).data, "loan": PartnerLoanSerializer(obj.loan).data}
    return None


def _endpoints_cache_key(schema):
    return f"partner_api:has_webhooks:{schema}"


def forget_endpoints(schema):
    """Call when endpoints change, so emit() stops skipping (or starts)."""
    cache.delete(_endpoints_cache_key(schema))


def _has_active_endpoints(schema):
    """Cached for a minute — emit() runs on every loan/member/ledger save,
    and most tenants have no webhooks at all."""
    key = _endpoints_cache_key(schema)
    cached = cache.get(key)
    if cached is None:
        from partner_api.models import WebhookEndpoint
        cached = WebhookEndpoint.objects.filter(is_active=True).exists()
        cache.set(key, cached, 60)
    return cached


def emit(event, kind, pk):
    """
    Queue `event` for every active endpoint subscribed to it, after the
    current transaction commits (so the payload shows committed balances and
    a rolled-back change never fires). Never raises into the caller.
    """
    try:
        schema = connection.schema_name
        if schema == "public" or not _has_active_endpoints(schema):
            return
        transaction.on_commit(lambda: _dispatch(event, kind, pk, schema))
    except Exception:
        logger.exception("Failed to emit webhook %s", event)


def _dispatch(event, kind, pk, schema):
    try:
        from partner_api.models import WebhookDelivery, WebhookEndpoint
        endpoints = [e for e in WebhookEndpoint.objects.filter(is_active=True) if event in (e.events or [])]
        if not endpoints:
            return
        from settings.models.tenant_features import TenantFeatures
        if not TenantFeatures.for_tenant().is_enabled("api_access"):
            return
        data = _payload_data(kind, pk)
        if data is None:
            return

        from partner_api.tasks import deliver_webhook
        for endpoint in endpoints:
            delivery = WebhookDelivery(endpoint=endpoint, event=event)
            delivery.payload = {
                "id": str(delivery.id),
                "event": event,
                "created_at": timezone.now().isoformat(),
                "tenant": schema,
                "data": data,
            }
            delivery.save()
            deliver_webhook.delay(schema, str(delivery.id))
    except Exception:
        logger.exception("Failed to queue webhook %s for %s %s", event, kind, pk)
