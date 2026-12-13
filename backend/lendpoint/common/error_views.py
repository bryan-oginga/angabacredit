"""
404 handler for both urlconfs (tenant_urls, public_urls).

/api/ paths get a JSON 404. The HTML 404 page extends the public site and
links to home:* URLs, which only exist in the public urlconf — rendering it
for an API request on the tenant urlconf raised NoReverseMatch, turning every
API 404 into a 500. That also stopped CommonMiddleware's APPEND_SLASH
redirect (it only redirects a 404), so `GET /api/v1/analytics/overview`
(no slash) failed instead of redirecting to `overview/`.
"""
from django.http import HttpResponseNotFound, JsonResponse
from django.urls import NoReverseMatch
from django.views.defaults import page_not_found


def handler404(request, exception=None):
    if request.path.startswith("/api/"):
        return JsonResponse({"detail": "Not found."}, status=404)
    try:
        return page_not_found(request, exception)
    except NoReverseMatch:
        # The public 404 page on a tenant subdomain — no home:* URLs there.
        return HttpResponseNotFound("<h1>Page not found</h1>")
