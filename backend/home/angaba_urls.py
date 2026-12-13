"""
Angaba's public landing site (www.<BASE_DOMAIN>): plain Django HTML templates
in templates/angaba/. The staff and client portal is the React app on
portal.<BASE_DOMAIN>; these pages only link to it.

The organisation's contact details come from env (ANGABA_* in env/.env.prod),
so they can be changed without touching the templates.
"""
import os

from django.conf import settings
from django.urls import path
from django.views.generic import TemplateView

app_name = "home"


def site_context():
    base = settings.BASE_DOMAIN
    return {
        "org_name": os.getenv("ANGABA_ORG_NAME", "Angaba Microfinance"),
        "org_short": os.getenv("ANGABA_SHORT_NAME", "Angaba Credit"),
        "org_phone": os.getenv("ANGABA_PHONE", ""),
        "org_whatsapp": os.getenv("ANGABA_WHATSAPP", "").lstrip("+").replace(" ", ""),
        "org_email": os.getenv("ANGABA_EMAIL", f"info@{base}"),
        "org_address": os.getenv("ANGABA_ADDRESS", "Kampala, Uganda"),
        "org_hours": os.getenv("ANGABA_HOURS", "Mon–Fri 8:00–17:00, Sat 9:00–13:00"),
        # Clients log in at clients.<domain>, staff at admin.<domain>
        # (same React app; the login page routes by role).
        "portal_url": f"https://clients.{base}" if not settings.DEBUG else os.getenv("PORTAL_DEV_URL", "http://localhost:5173"),
        "staff_url": f"https://admin.{base}" if not settings.DEBUG else os.getenv("PORTAL_DEV_URL", "http://localhost:5173"),
    }


def angaba_site(request):
    """Context processor (settings.TEMPLATES): the landing pages and the 404 page get site_context()."""
    return site_context()


AngabaPage = TemplateView


urlpatterns = [
    path("", AngabaPage.as_view(template_name="angaba/index.html"), name="home"),
    path("privacy/", AngabaPage.as_view(template_name="angaba/privacy.html"), name="privacy"),
]
