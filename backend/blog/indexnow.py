"""IndexNow: notify Bing and other participating search engines of changed URLs.

https://www.indexnow.org/documentation — one POST with up to 10,000 URLs on our
host. Failures are logged and swallowed: indexing pings must never break a save.
"""
import logging

import requests
from django.conf import settings

logger = logging.getLogger(__name__)

ENDPOINT = "https://api.indexnow.org/indexnow"


def submit_urls(urls):
    """POST `urls` to IndexNow. Returns the HTTP status, or None if skipped/failed."""
    urls = [u for u in dict.fromkeys(urls) if u]
    if not urls or not settings.INDEXNOW_ENABLED:
        return None
    host = settings.INDEXNOW_HOST
    payload = {
        "host": host,
        "key": settings.INDEXNOW_KEY,
        "keyLocation": f"https://{host}/{settings.INDEXNOW_KEY}.txt",
        "urlList": urls[:10000],
    }
    try:
        resp = requests.post(ENDPOINT, json=payload, timeout=15)
    except requests.RequestException:
        logger.warning("[IndexNow] request failed for %d url(s)", len(urls), exc_info=True)
        return None
    # 200 = accepted, 202 = accepted pending key check; anything else is worth a log line.
    log = logger.info if resp.status_code in (200, 202) else logger.warning
    log("[IndexNow] submitted %d url(s): HTTP %s", len(urls), resp.status_code)
    return resp.status_code
