"""
Angaba's public landing site (<BASE_DOMAIN>): the MetroBank HTML template's
pages, kept as supplied, in templates/angaba/<page>.html, with assets in
staticfiles/angaba/ (source: backend/template/metrobank/).
The only changes from the theme's HTML: asset paths use {% static %} and links
between pages use {% url %} (the template's `about.html` is served at /about/,
`index.html` at /). Adding templates/angaba/<name>.html serves it at /<name>/.

The staff and client portal is the React app on admin./clients.<BASE_DOMAIN>.
site_context() holds the organisation's details from env (ANGABA_* in
env/.env.prod) for templates that use them.
"""
import os

from django.conf import settings
from django.http import Http404
from django.shortcuts import render
from django.template import TemplateDoesNotExist
from django.template.loader import get_template
from django.urls import path

app_name = "home"


def site_context():
    base = settings.BASE_DOMAIN
    return {
        "org_name": os.getenv("ANGABA_ORG_NAME", "Angaba Credit"),
        "org_short": os.getenv("ANGABA_SHORT_NAME", "Angaba Credit"),
        "org_phone": os.getenv("ANGABA_PHONE", "+256 772 757270"),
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


def home(request):
    return render(request, "angaba/index.html")


# Served at / instead (error.html is also the 404 page: templates/404.html).
NOT_PAGES = {"index"}


def page(request, page):
    if page in NOT_PAGES:
        raise Http404
    name = f"angaba/{page}.html"
    try:
        get_template(name)
    except TemplateDoesNotExist:
        raise Http404
    return render(request, name)


urlpatterns = [
    path("", home, name="home"),
    path("<slug:page>/", page, name="page"),
]
