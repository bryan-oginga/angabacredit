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
import logging
import os

from django.conf import settings
from django.core.cache import cache
from django.http import Http404, HttpResponseNotAllowed
from django.shortcuts import redirect, render
from django.template import TemplateDoesNotExist
from django.template.loader import get_template
from django.urls import path, reverse

app_name = "home"


def site_context():
    base = settings.BASE_DOMAIN
    return {
        "org_name": os.getenv("ANGABA_ORG_NAME", "Angaba Credit"),
        "org_short": os.getenv("ANGABA_SHORT_NAME", "Angaba Credit"),
        "org_phone": os.getenv("ANGABA_PHONE", "+256 772 757270"),
        "org_whatsapp": os.getenv("ANGABA_WHATSAPP", "").lstrip("+").replace(" ", ""),
        "org_email": os.getenv("ANGABA_EMAIL", settings.SUPPORT_EMAIL),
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


def contact_submit(request):
    """
    The contact page's form (templates/angaba/contact.html, POST). Saves the
    message as a customer inquiry in Angaba's workspace (support.Inquiry):
    staff read and answer it on the portal's Support page. Back to
    /contact/?sent=1 (or 0) for the page to say how it went.
    """
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])
    def to(ok):
        return redirect(f"{reverse('home:page', args=['contact'])}?sent={int(ok)}#contact-form")

    p = request.POST
    if p.get("website"):  # hidden field: only bots fill it in
        return to(True)
    from lendpoint.common.client_ip import get_client_ip
    ip = get_client_ip(request) or None
    key = f"angaba:contact:{ip}"
    if cache.get(key, 0) >= 5:  # five messages an hour per address
        return to(False)
    from support.services.inquiries import create_from_contact_form
    try:
        create_from_contact_form({"name": p.get("username"), "email": p.get("email"), "phone": p.get("phone"),
                                  "subject": p.get("subject"), "message": p.get("message")}, ip=ip)
    except ValueError:
        return to(False)
    except Exception:
        logging.getLogger(__name__).exception("[Contact] Could not save a contact-form message")
        return to(False)
    cache.set(key, cache.get(key, 0) + 1, 3600)
    return to(True)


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
    path("contact/submit/", contact_submit, name="contact_submit"),
    path("<slug:page>/", page, name="page"),
]
