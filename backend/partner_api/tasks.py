import logging
from datetime import timedelta

import requests
from celery import shared_task
from django.db.models import F
from django.utils import timezone
from django_tenants.utils import schema_context

logger = logging.getLogger("partner_api.webhooks")

TIMEOUT_SECONDS = 10


@shared_task(ignore_result=True)
def deliver_webhook(schema_name, delivery_id):
    """
    One delivery attempt. A 2xx response counts as delivered; anything else
    is retried on WebhookDelivery.RETRY_DELAYS, then marked failed. After
    MAX_CONSECUTIVE_FAILURES failed deliveries in a row the endpoint is
    switched off so a dead URL doesn't keep costing work.
    """
    from partner_api.models import WebhookDelivery, WebhookEndpoint
    from partner_api.webhooks import UnsafeWebhookUrl, build_request, check_webhook_url

    with schema_context(schema_name):
        delivery = WebhookDelivery.objects.select_related("endpoint").filter(pk=delivery_id).first()
        if delivery is None or delivery.status != WebhookDelivery.Status.PENDING:
            return
        endpoint = delivery.endpoint
        if not endpoint.is_active:
            delivery.status = WebhookDelivery.Status.FAILED
            delivery.error = "Endpoint is switched off."
            delivery.save(update_fields=["status", "error"])
            return

        delivery.attempts += 1
        code, body_text, error = None, "", ""
        try:
            check_webhook_url(endpoint.url)
            body, headers = build_request(delivery)
            resp = requests.post(endpoint.url, data=body, headers=headers,
                                 timeout=TIMEOUT_SECONDS, allow_redirects=False)
            code, body_text = resp.status_code, resp.text[:1000]
        except UnsafeWebhookUrl as exc:
            error = str(exc)
        except requests.RequestException as exc:
            error = f"{type(exc).__name__}: {exc}"[:255]

        delivery.response_code = code
        delivery.response_body = body_text
        delivery.error = error

        if code is not None and 200 <= code < 300:
            delivery.status = WebhookDelivery.Status.SUCCEEDED
            delivery.delivered_at = timezone.now()
            delivery.next_retry_at = None
            delivery.save()
            if endpoint.consecutive_failures:
                WebhookEndpoint.objects.filter(pk=endpoint.pk).update(consecutive_failures=0)
            return

        if delivery.attempts <= len(WebhookDelivery.RETRY_DELAYS):
            delay = WebhookDelivery.RETRY_DELAYS[delivery.attempts - 1]
            delivery.next_retry_at = timezone.now() + timedelta(seconds=delay)
            delivery.save()
            deliver_webhook.apply_async((schema_name, delivery_id), countdown=delay)
            return

        delivery.status = WebhookDelivery.Status.FAILED
        delivery.next_retry_at = None
        delivery.save()
        WebhookEndpoint.objects.filter(pk=endpoint.pk).update(consecutive_failures=F("consecutive_failures") + 1)
        endpoint.refresh_from_db(fields=["consecutive_failures"])
        if endpoint.consecutive_failures >= WebhookEndpoint.MAX_CONSECUTIVE_FAILURES:
            WebhookEndpoint.objects.filter(pk=endpoint.pk).update(
                is_active=False,
                disabled_reason=f"Switched off after {endpoint.consecutive_failures} failed deliveries in a row.",
            )
            logger.warning("Webhook endpoint %s switched off after repeated failures", endpoint.pk)
