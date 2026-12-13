import logging

from celery import shared_task
from django.utils import timezone
from django_tenants.utils import schema_context

logger = logging.getLogger("notifications.bulk_sms")

CHUNK_SIZE = 200
LIMIT_ERROR = "SMS limit reached on LendPoint's SMS account — add your own SMS account to send"


@shared_task
def send_bulk_sms_campaign_task(tenant_schema: str, campaign_id: int):
    """Splits a bulk send into chunks so several workers can deliver it in parallel."""
    with schema_context(tenant_schema):
        from notifications.models import BulkSMSCampaign, BulkSMSRecipient

        campaign = BulkSMSCampaign.objects.filter(pk=campaign_id).first()
        if not campaign or campaign.status == BulkSMSCampaign.Status.CANCELLED:
            return
        BulkSMSCampaign.objects.filter(pk=campaign_id, status=BulkSMSCampaign.Status.QUEUED) \
            .update(status=BulkSMSCampaign.Status.SENDING)
        ids = list(campaign.recipients.filter(status=BulkSMSRecipient.Status.PENDING)
                   .order_by("id").values_list("id", flat=True))
        if not ids:
            campaign.refresh_counts()
            return
        for i in range(0, len(ids), CHUNK_SIZE):
            send_bulk_sms_chunk_task.delay(tenant_schema, campaign_id, ids[i:i + CHUNK_SIZE])


@shared_task
def send_bulk_sms_chunk_task(tenant_schema: str, campaign_id: int, recipient_ids: list):
    """
    Sends one chunk. No automatic retry — a retry would re-text people who
    already got it. Each row is claimed (pending → sending) before its SMS
    goes out, so a redelivered task never sends the same row twice.
    """
    with schema_context(tenant_schema):
        from clients.services.platform_sms import PlatformSMSLimitReached
        from notifications.models import BulkSMSCampaign, BulkSMSRecipient
        from notifications.services.sms_service import SMSService

        sms = SMSService()
        for r in BulkSMSRecipient.objects.filter(id__in=recipient_ids, campaign_id=campaign_id).order_by("id"):
            if BulkSMSCampaign.objects.filter(pk=campaign_id, status=BulkSMSCampaign.Status.CANCELLED).exists():
                break
            claimed = BulkSMSRecipient.objects.filter(id=r.id, status=BulkSMSRecipient.Status.PENDING) \
                .update(status=BulkSMSRecipient.Status.SENDING)
            if not claimed:
                continue
            try:
                sms.send_raw(phone_number=r.phone, message=r.text)
                BulkSMSRecipient.objects.filter(id=r.id).update(
                    status=BulkSMSRecipient.Status.SENT, sent_at=timezone.now(), error="")
            except PlatformSMSLimitReached:
                # Out of allowance on LendPoint's SMS account: nothing else in
                # this send can go out. Fail the rest so "Resend failed" picks
                # them up once they've added their own SMS account.
                BulkSMSRecipient.objects.filter(
                    campaign_id=campaign_id,
                    status__in=[BulkSMSRecipient.Status.PENDING, BulkSMSRecipient.Status.SENDING],
                ).update(status=BulkSMSRecipient.Status.FAILED, error=LIMIT_ERROR)
                logger.warning("[BulkSMS] campaign=%s stopped: SMS limit reached", campaign_id)
                break
            except Exception as exc:
                logger.warning("[BulkSMS] campaign=%s recipient=%s failed: %s", campaign_id, r.id, exc)
                BulkSMSRecipient.objects.filter(id=r.id).update(
                    status=BulkSMSRecipient.Status.FAILED, error=str(exc)[:300])

        campaign = BulkSMSCampaign.objects.filter(pk=campaign_id).first()
        if campaign:
            campaign.refresh_counts()
