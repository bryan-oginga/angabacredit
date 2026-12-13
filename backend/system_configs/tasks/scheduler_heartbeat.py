from celery import shared_task
from django.utils import timezone
import logging

logger = logging.getLogger(__name__)

@shared_task(bind=True)
def scheduler_heartbeat(self):
    now = timezone.now()
    logger.info(f"Scheduler heartbeat executed at {now}")
    return str(now)