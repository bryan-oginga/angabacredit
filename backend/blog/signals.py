import logging

from django.conf import settings
from django.db import transaction
from django.db.models.signals import post_save
from django.dispatch import receiver
from django.urls import reverse
from django.utils import timezone

from .models import Post

logger = logging.getLogger(__name__)


@receiver(post_save, sender=Post)
def ping_indexnow_on_publish(sender, instance, **kwargs):
    """Tell IndexNow engines when a published post is created or changed."""
    if not settings.INDEXNOW_ENABLED:
        return
    if instance.status != Post.STATUS_PUBLISHED or not instance.published_at or instance.published_at > timezone.now():
        return
    url = f"https://{settings.INDEXNOW_HOST}" + reverse("blog:detail", kwargs={"slug": instance.slug}, urlconf="lendpoint.public_urls")

    def _queue():
        from .tasks import submit_indexnow
        try:
            submit_indexnow.delay([url])
        except Exception:
            # Broker down: indexing is best-effort, never block saving a post.
            logger.warning("[IndexNow] could not queue ping for %s", url, exc_info=True)

    transaction.on_commit(_queue)
