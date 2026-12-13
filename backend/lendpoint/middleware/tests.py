from unittest import mock

from django.http import HttpResponse
from django.test import RequestFactory, SimpleTestCase, override_settings

from lendpoint.middleware.tenant_api_middleware import APITenantMiddleware


class _NoTenantModel:
    class DoesNotExist(Exception):
        pass

    objects = mock.Mock()
    objects.get.side_effect = DoesNotExist


@override_settings(
    ALLOWED_HOSTS=["*"],
    BASE_DOMAIN="lendpoint.africa",
    PUBLIC_SCHEMA_URLCONF="lendpoint.public_urls",
)
class PublicHostRoutingTests(SimpleTestCase):
    def _call(self, host, path="/"):
        request = RequestFactory().get(path, HTTP_HOST=host)
        middleware = APITenantMiddleware(lambda r: HttpResponse("ok"))
        with mock.patch.object(middleware, "_get_public_tenant", return_value=object()), \
             mock.patch("lendpoint.middleware.tenant_api_middleware.connection"), \
             mock.patch(
                 "lendpoint.middleware.tenant_api_middleware.get_tenant_model",
                 return_value=_NoTenantModel,
             ):
            return middleware(request), request

    def test_bare_domain_serves_public_site_instead_of_redirect_loop(self):
        response, request = self._call("lendpoint.africa", "/sitemap.xml")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(request.urlconf, "lendpoint.public_urls")

    def test_www_serves_public_site(self):
        response, request = self._call("www.lendpoint.africa", "/blog/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(request.urlconf, "lendpoint.public_urls")

    def test_unknown_subdomain_still_redirects_to_base_domain(self):
        response, _ = self._call("nope.lendpoint.africa", "/")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], "https://lendpoint.africa")
