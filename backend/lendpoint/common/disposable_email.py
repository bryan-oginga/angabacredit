"""
Throwaway-inbox email domains, rejected at public trial signup.

The welcome email carries the workspace's temporary password, so a readable
inbox is all an anonymous attacker needs to get a fully working tenant.
On 2026-11-19 both attacker trials (lakeview, rift) used one:
guerrillamailblock.com and euploading.com.

The base list is the `disposable-email-domains` package (~10k domains,
updated upstream; bump its pin in requirements.txt now and then). It
missed euploading.com, so domains seen in real abuse go in
EXTRA_DISPOSABLE_DOMAINS below, or in the DISPOSABLE_EMAIL_EXTRA_DOMAINS
env var (comma-separated) to block one without a deploy.
"""
import os

try:
    from disposable_email_domains import blocklist as _PACKAGE_BLOCKLIST
except ImportError:  # never take signup down over a missing list
    _PACKAGE_BLOCKLIST = frozenset()

EXTRA_DISPOSABLE_DOMAINS = frozenset({
    "euploading.com",
    # 2026-12-03 attack got a trial through with this one.
    "crowdmail.io",
})


def _env_domains():
    raw = os.getenv("DISPOSABLE_EMAIL_EXTRA_DOMAINS", "")
    return {d.strip().lower() for d in raw.split(",") if d.strip()}


def is_disposable_email(email: str) -> bool:
    """True for throwaway domains, and for their subdomains (x.mailinator.com)."""
    domain = (email or "").rsplit("@", 1)[-1].strip().lower().rstrip(".")
    if not domain:
        return False
    blocked = _env_domains()
    parts = domain.split(".")
    for i in range(len(parts) - 1):
        candidate = ".".join(parts[i:])
        if candidate in EXTRA_DISPOSABLE_DOMAINS or candidate in _PACKAGE_BLOCKLIST or candidate in blocked:
            return True
    return False
