"""
The real client IP behind nginx.

Django is only reachable through the nginx container (only nginx publishes
ports in docker-compose.yml), and every nginx proxy block sets
`X-Real-IP $remote_addr` — overwriting anything the client sent. So
X-Real-IP is trustworthy here, while REMOTE_ADDR is always nginx's own
Docker address (172.20.0.x).

Don't use the first X-Forwarded-For entry instead: nginx *appends* to it
($proxy_add_x_forwarded_for), so the first entry is whatever the caller
chose to send.

2026-11-19: django-axes was configured with AXES_IPWARE_PROXY_COUNT, but
python-ipware was never installed, so axes silently fell back to
REMOTE_ADDR — every lockout was keyed on nginx's IP. An attacker trying
an admin's email locked that admin out for everyone.
"""


def get_client_ip(request) -> str:
    real_ip = (request.META.get("HTTP_X_REAL_IP") or "").strip()
    if real_ip:
        return real_ip
    return request.META.get("REMOTE_ADDR", "") or ""
