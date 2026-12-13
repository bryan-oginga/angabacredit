from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from django.views.generic import TemplateView

# Public schema (www.<BASE_DOMAIN> and api.<BASE_DOMAIN>).
# No Django admin, blog, sitemap or LendPoint marketing pages: the public
# site is Angaba's landing page (home/angaba_urls.py, templates/angaba/).
urlpatterns = [
    path(
        "robots.txt",
        TemplateView.as_view(template_name="angaba/robots.txt", content_type="text/plain"),
        name="robots_txt",
    ),
    path("health/", include(("health.urls", "health"), namespace="health")),
    path("integrations/", include("integrations.urls")),
    path("banking/", include("banking.urls")),
    path("api/", include("api.urls")),
    # Last: the landing site's /<page>/ matches any one-segment path
    # (it once swallowed /health/, failing the web container's health check).
    path("", include(("home.angaba_urls", "home"), namespace="home")),
]

if settings.DEBUG:
    urlpatterns += static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
# JSON 404s for /api/ — see lendpoint/common/error_views.py
handler404 = "lendpoint.common.error_views.handler404"
