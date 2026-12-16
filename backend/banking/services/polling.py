"""
Money in from banks that don't push notifications (collections_poll, e.g. Absa).

poll_connection() asks the provider for credits since the last successful
check and runs each through record_incoming() — the same path as a webhook,
deduped on the bank reference, so overlapping windows are harmless.
banking.tasks.poll_bank_collections calls poll_due() for every tenant.
"""
import logging
from datetime import datetime, time, timedelta

from django.core.cache import cache
from django.utils import timezone

from banking.models import BankConnection
from banking.providers.base import ProviderError
from banking.services.collections import record_incoming

logger = logging.getLogger("banking.polling")


def polls(conn) -> bool:
    cls = conn.provider_class
    return bool(cls and cls.available and "collections_poll" in cls.capabilities)


def is_due(conn, now=None) -> bool:
    if not conn.last_synced_at:
        return True
    now = now or timezone.now()
    minutes = conn.client().poll_minutes
    # A minute's slack so a 5-minute beat doesn't skip a 10-minute connection.
    return now - conn.last_synced_at >= timedelta(minutes=minutes) - timedelta(minutes=1)


def _start_of_today():
    return timezone.make_aware(datetime.combine(timezone.localdate(), time.min))


def poll_connection(conn):
    """Fetch and record new credits for one connection. Returns how many new payments were recorded."""
    lock = f"bank_poll:{conn.pk}"
    if not cache.add(lock, "1", timeout=600):
        return 0
    started = timezone.now()
    try:
        since = conn.last_synced_at or _start_of_today()
        payments = conn.client().poll_incoming(since)
        created = 0
        for payment in payments:
            _, new = record_incoming(conn, payment)
            created += int(new)
        BankConnection.objects.filter(pk=conn.pk).update(last_synced_at=started, sync_error="")
        if created:
            logger.info("[Bank poll] %s new payments on connection %s", created, conn.pk)
        return created
    except ProviderError as e:
        BankConnection.objects.filter(pk=conn.pk).update(sync_error=str(e)[:1000])
        logger.warning("[Bank poll] Connection %s: %s", conn.pk, e)
        raise
    finally:
        cache.delete(lock)


def poll_due():
    """
    Poll every active connection that reads statements and is due, and check
    open payment prompts and payouts with providers that answer status
    queries (MTN MoMo). Returns (checked, new_payments).
    """
    checked = new = 0
    new += _check_requests_and_payouts()
    for conn in BankConnection.objects.filter(is_active=True, collections_enabled=True):
        if not polls(conn) or not is_due(conn):
            continue
        checked += 1
        try:
            new += poll_connection(conn)
        except ProviderError:
            pass        # recorded on the connection; next check retries
        except Exception as e:
            BankConnection.objects.filter(pk=conn.pk).update(sync_error=f"Unexpected error: {e}"[:1000])
            logger.exception("[Bank poll] Connection %s crashed", conn.pk)
    return checked, new


def _check_requests_and_payouts():
    from banking.providers.base import BankProvider
    from banking.services.collection_requests import refresh_pending
    from banking.services.payouts import refresh_open

    paid = 0
    for conn in BankConnection.objects.filter(is_active=True):
        cls = conn.provider_class
        if cls is None or not cls.available:
            continue
        try:
            if "collections_request" in cls.capabilities:
                paid += refresh_pending(conn)
            if cls.check_payout is not BankProvider.check_payout:
                refresh_open(conn)
        except Exception:
            logger.exception("[Bank poll] Checking requests/payouts on connection %s failed", conn.pk)
    return paid
