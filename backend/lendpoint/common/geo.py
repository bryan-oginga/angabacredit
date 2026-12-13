"""
Map pins: turn what staff paste (a Google Maps link, a short maps.app.goo.gl
link, or "-1.2921, 36.8219") into a latitude/longitude.

Short links are followed hop by hop, only to Google hosts, so this can't be
used to make the server fetch arbitrary URLs.
"""
import re
from decimal import Decimal, InvalidOperation
from urllib.parse import unquote, urlparse

import requests

_NUM = r"(-?\d{1,3}(?:\.\d+)?)"
_PATTERNS = [
    re.compile(r"!3d" + _NUM + r"!4d" + _NUM),            # place pages: the pin itself
    re.compile(r"[?&](?:q|query|ll|destination|daddr|center)=" + _NUM + r"\s*,\s*" + _NUM),
    re.compile(r"/place/" + _NUM + r"\s*,\s*\+?" + _NUM),
    re.compile(r"/search/" + _NUM + r"\s*,\s*\+?" + _NUM),
    re.compile(r"@" + _NUM + r"," + _NUM),                 # the map's centre
    re.compile(r"^\s*" + _NUM + r"\s*,\s*" + _NUM + r"\s*$"),
]
_SHORT_HOSTS = {"maps.app.goo.gl", "goo.gl", "g.co"}
_GOOGLE = re.compile(r"(^|\.)google\.[a-z.]+$|(^|\.)goo\.gl$|^g\.co$")
MAX_HOPS = 5


def valid(lat, lng) -> bool:
    try:
        lat, lng = Decimal(str(lat)), Decimal(str(lng))
    except (InvalidOperation, TypeError, ValueError):
        return False
    return -90 <= lat <= 90 and -180 <= lng <= 180 and not (lat == 0 and lng == 0)


def _round(v) -> Decimal:
    return Decimal(str(v)).quantize(Decimal("0.000001"))


def coords_in_text(text: str):
    """(lat, lng) found in a link or "lat, lng" text, or None. No network."""
    text = unquote(text or "").replace("%2C", ",")
    for pattern in _PATTERNS:
        m = pattern.search(text)
        if m and valid(m.group(1), m.group(2)):
            return _round(m.group(1)), _round(m.group(2))
    return None


def _follow_short_link(url: str) -> str:
    """The final Google Maps URL a short link redirects to (Google hosts only)."""
    current = url
    for _ in range(MAX_HOPS):
        host = (urlparse(current).hostname or "").lower()
        if not _GOOGLE.search(host):
            raise ValueError("That link doesn't lead to Google Maps.")
        resp = requests.get(current, allow_redirects=False, timeout=(5, 8),
                            headers={"User-Agent": "Mozilla/5.0 (LendPoint map pin)"})
        location = resp.headers.get("Location")
        if resp.status_code in (301, 302, 303, 307, 308) and location:
            current = requests.compat.urljoin(current, location)
            if coords_in_text(current):
                return current
            continue
        return current + " " + (resp.text[:20000] if resp.ok else "")
    return current


def parse_map_link(text: str):
    """(lat, lng) for what staff pasted. Raises ValueError with a message for staff."""
    text = (text or "").strip()
    if not text:
        raise ValueError("Paste a Google Maps link or coordinates.")
    found = coords_in_text(text)
    if found:
        return found
    host = (urlparse(text if "://" in text else f"https://{text}").hostname or "").lower()
    if host in _SHORT_HOSTS:
        try:
            found = coords_in_text(_follow_short_link(text if "://" in text else f"https://{text}"))
        except requests.RequestException:
            raise ValueError("Couldn't open that link. Try again, or paste the coordinates instead.")
        if found:
            return found
    raise ValueError("No location in that link. In Google Maps, drop a pin, tap Share → Copy link, and paste it here.")
