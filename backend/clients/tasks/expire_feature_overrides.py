import logging
from datetime import date

from celery import shared_task

logger = logging.getLogger(__name__)


@shared_task(name="clients.expire_feature_overrides")
def expire_feature_overrides():
    """
    Daily beat task — drop per-client feature overrides whose "until" date has
    passed and re-apply the client's plan, so e.g. a 3-month full-accounting
    offer ends on its own. Data is untouched; only the feature switch changes.
    """
    from clients.models.client import Client
    from subscriptions.preset_service import apply_plan_feature_preset

    today = date.today()
    expired = 0
    for client in Client.objects.exclude(feature_overrides={}).exclude(schema_name__isnull=True):
        overrides = dict(client.feature_overrides or {})
        gone = [k for k, o in overrides.items() if o.get("until") and date.fromisoformat(o["until"]) < today]
        if not gone:
            continue
        for k in gone:
            overrides.pop(k)
        client.feature_overrides = overrides
        client.save(update_fields=["feature_overrides"])
        try:
            apply_plan_feature_preset(client)
        except Exception:
            logger.exception("[FeatureOverrides] Re-applying plan for %s failed", client.schema_name)
            continue
        expired += len(gone)
        logger.info("[FeatureOverrides] %s: ended %s", client.schema_name, ", ".join(gone))
    return {"expired": expired}
