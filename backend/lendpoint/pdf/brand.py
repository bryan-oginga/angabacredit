import base64
import io
from functools import lru_cache
from pathlib import Path

from django.conf import settings

GREEN = "#194335"       # brand primary: header bars, headings, table heads
GREEN_DEEP = "#0f2b22"  # body text
LIME = "#9AD147"        # brand secondary: the accent on the brand rule and totals
MINT = "#f3f8ee"        # card / totals background
ZEBRA = "#f6f9f7"       # alternate table rows
BORDER = "#dde6e0"
MUTED = "#6b8578"
RED = "#b42318"
AMBER = "#a15c07"

PLATFORM_NAME = "LendPoint"
PLATFORM_COMPANY = "Brilio Technologies"
PLATFORM_PHONE = "+254 799 043 853"

_MARK_PATH = Path(__file__).resolve().parents[2] / "staticfiles" / "lassets" / "images" / "lendpoint-mark.png"


def hex6(color, default):
    """ColorField stores #RRGGBBAA; reportlab and Excel want #RRGGBB. Anything unparsable → default."""
    c = (color or "").strip()
    if len(c) in (7, 9) and c.startswith("#"):
        try:
            int(c[1:7], 16)
            return c[:7].upper()
        except ValueError:
            pass
    return default


def is_light(color):
    """True for a colour too pale for white text on it (perceived luminance)."""
    r, g, b = (int(color[i:i + 2], 16) for i in (1, 3, 5))
    return (0.299 * r + 0.587 * g + 0.114 * b) > 170


def tint(color, share):
    """`color` mixed with white — share 0 is white, 1 the colour itself."""
    r, g, b = (int(color[i:i + 2], 16) for i in (1, 3, 5))
    mix = lambda v: round(255 - (255 - v) * share)  # noqa: E731
    return "#{:02X}{:02X}{:02X}".format(mix(r), mix(g), mix(b))


def platform_site():
    return getattr(settings, "BASE_DOMAIN", "angabalokolumcredit.com")


def platform_email():
    return getattr(settings, "SUPPORT_EMAIL", "info@briliotechnologies.com")


@lru_cache(maxsize=1)
def mark_data_uri():
    """The LendPoint mark as a data URI, or "" if the file isn't there (the letterhead then shows the name only)."""
    try:
        return "data:image/png;base64," + base64.b64encode(_MARK_PATH.read_bytes()).decode()
    except OSError:
        return ""


def qr_data_uri(text):
    """A brand-green QR code for `text`, as a PNG data URI."""
    import qrcode

    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=8, border=1)
    qr.add_data(text)
    qr.make(fit=True)
    buf = io.BytesIO()
    qr.make_image(fill_color=GREEN, back_color="white").save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def platform_letterhead():
    """LendPoint's own letterhead: for invoices and receipts sent to lenders."""
    return {
        "name": PLATFORM_NAME,
        "mark": mark_data_uri(),
        "lines": [
            f"A product of {PLATFORM_COMPANY}",
            f"{platform_site()}  ·  {platform_email()}  ·  {PLATFORM_PHONE}",
        ],
        "contacts": [("phone", PLATFORM_PHONE), ("email", platform_email()), ("website", platform_site())],
        "primary": GREEN.upper(), "secondary": LIME.upper(),
        "footer_name": f"{PLATFORM_NAME} by {PLATFORM_COMPANY}",
        "footer_contact": f"{platform_site()}  ·  {platform_email()}",
    }


def _logo_data_uri(profile):
    """The lender's uploaded logo as a data URI, or "" (no logo, or it couldn't be fetched)."""
    logo = getattr(profile, "logo", None)
    if not logo:
        return ""
    try:
        url = logo.url
        if url.startswith("http"):
            from urllib.request import urlopen
            with urlopen(url, timeout=5) as resp:
                data = resp.read(2_000_000)
        else:
            with logo.open("rb") as fh:
                data = fh.read()
    except Exception:
        return ""
    mime = "image/png" if data.startswith(b"\x89PNG") else "image/jpeg"
    return f"data:{mime};base64," + base64.b64encode(data).decode()


def tenant_letterhead(fallback_name=None, with_logo=True):
    """
    The current lender's letterhead, from its Settings → Organization profile.
    Call inside the tenant's schema (a request, or schema_context in Celery).
    """
    from django.db import connection

    profile = None
    try:
        from settings.models.organization_profile import OrganizationProfile
        profile = OrganizationProfile.objects.first()
    except Exception:
        pass

    tenant = getattr(connection, "tenant", None)
    name = (
        (profile and (profile.organization_name or getattr(profile, "trading_name", None)))
        or fallback_name
        or getattr(tenant, "organization_name", None)
        or "Organization"
    )
    address = ", ".join(
        " ".join(str(v).split())  # physical_address is free text, often multi-line
        for v in (getattr(profile, "physical_address", None), getattr(profile, "city", None)) if v
    )
    phone, email, website = (getattr(profile, f, None) for f in ("primary_phone", "primary_email", "website"))
    contact = "  ·  ".join(str(v) for v in (phone, email, website) if v)
    primary = hex6(getattr(profile, "brand_primary_color", None), GREEN.upper())
    secondary = hex6(getattr(profile, "brand_secondary_color", None), LIME.upper())
    return {
        "name": name,
        "mark": _logo_data_uri(profile) if with_logo else "",
        "lines": [line for line in (address, contact) if line],
        # Each contact on its own, for letterheads that draw an icon beside it.
        "contacts": [(kind, str(v).strip()) for kind, v in
                     (("address", address), ("phone", phone), ("email", email), ("website", website)) if v],
        # The organisation's brand colours (Settings → Branding), #RRGGBB.
        "primary": primary, "secondary": secondary,
        "footer_name": name,
        # Angaba's own documents: no "Powered by LendPoint" line, just the organisation's website.
        "footer_contact": str(website).strip() if website else platform_site(),
    }
