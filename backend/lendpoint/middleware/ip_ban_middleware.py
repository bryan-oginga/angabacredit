"""
First middleware in the stack: refuses banned IPs, and bans any IP that
probes for secrets or exploits (see publicaudit.services.ip_ban).

nginx forwards the same scanner paths here from every host (including the
SPA hosts, which would otherwise answer them with index.html) — see
nginx/conf.d/scanner_trap.inc. Keep SCANNER_PATH_RE and that file in step.
"""
import logging
import re

from django.http import HttpResponseNotFound, JsonResponse

from lendpoint.common.client_ip import get_client_ip

logger = logging.getLogger("security.ip_ban")

# Paths no real user or crawler requests from this app. Matched against the
# path only (no query string), case-insensitively.
SCANNER_PATH_RE = re.compile(
    r"(^|/)\.(env|git|svn|hg|aws|ssh|htaccess|htpasswd|ds_store)"
    r"|\.(php\d?|asp|aspx|jsp|cgi|sql|bak|old|swp)$"
    r"|\.sql\.gz$"
    r"|wp-(login|admin|content|includes)|xmlrpc"
    r"|phpmyadmin|/pma/|db\.sqlite3?|/backup\.(zip|tar|tgz|gz)"
    r"|id_rsa|/actuator|/server-status|/cgi-bin/|/vendor/phpunit",
    re.IGNORECASE,
)


BLOCKED_MESSAGE = (
    "Access from your network has been temporarily blocked after repeated failed "
    "sign-in attempts. Please contact LendPoint support to restore access."
)


def _allowed_origin(origin: str) -> bool:
    from django.conf import settings
    if not origin:
        return False
    if origin in getattr(settings, "CORS_ALLOWED_ORIGINS", []):
        return True
    return any(re.match(rx, origin) for rx in getattr(settings, "CORS_ALLOWED_ORIGIN_REGEXES", []))


def _blocked_response(request):
    """
    JSON 403 the SPA can read. This middleware runs before corsheaders, so
    the CORS headers are added here — without them the browser hides the
    response and the page can only say "network error".
    """
    resp = JsonResponse({"detail": BLOCKED_MESSAGE, "code": "ip_blocked"}, status=403)
    origin = request.META.get("HTTP_ORIGIN", "")
    if _allowed_origin(origin):
        resp["Access-Control-Allow-Origin"] = origin
        resp["Access-Control-Allow-Credentials"] = "true"
        resp["Vary"] = "Origin"
    return resp


class IPBanMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        from publicaudit.services import ip_ban

        ip = get_client_ip(request)
        try:
            # CORS preflights go through: they do nothing, and refusing them
            # made the browser report a bare network error, so a blocked
            # client saw "A system error occurred" with no idea why.
            if request.method != "OPTIONS" and ip_ban.is_banned(ip):
                ip_ban.record_blocked(ip)
                return _blocked_response(request)

            if SCANNER_PATH_RE.search(request.path):
                from django.conf import settings
                ip_ban.ban(ip, "scanner", f"{request.method} {request.path[:120]}",
                           days=getattr(settings, "IP_BAN_SCANNER_DAYS", 14))
                return HttpResponseNotFound("Not found", content_type="text/plain")
        except Exception:
            # A cache/DB hiccup must never take the whole site down.
            logger.exception("[IPBan] check failed for %s — letting the request through", ip)

        return self.get_response(request)
