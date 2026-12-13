from django.test import SimpleTestCase


class AnalyticsTenantGuardTests(SimpleTestCase):
    """
    Tenant-only endpoints like /api/v1/analytics/* must never execute against
    the public schema (it has no finance_* / analytics tables, since `finance`
    and `analytics` are TENANT_APPS). Missing/`public` X-Tenant headers should
    be rejected by APITenantMiddleware with a clean 4xx, not a 500.
    """

    def test_missing_x_tenant_header_returns_400(self):
        response = self.client.get(
            "/api/v1/analytics/overview/",
            SERVER_NAME="localhost",
        )
        self.assertEqual(response.status_code, 400)

    def test_public_x_tenant_header_returns_403(self):
        response = self.client.get(
            "/api/v1/analytics/overview/",
            SERVER_NAME="localhost",
            HTTP_X_TENANT="public",
        )
        self.assertEqual(response.status_code, 403)


from django.db import connection
from django.test import Client, override_settings

from insights.tests import _MigratedTenantTestCase


@override_settings(DEBUG=False)
class ApiNotFoundTests(_MigratedTenantTestCase):
    """
    API 404s on the tenant urlconf used to render the public HTML 404 page,
    whose home:* links don't exist there — NoReverseMatch turned every API 404
    into a 500, and with it the APPEND_SLASH redirect stopped working (the
    dashboard's slash-less calls failed in production).
    """

    def _get(self, path):
        return Client().get(path, HTTP_HOST="localhost", HTTP_X_TENANT=connection.schema_name,
                            HTTP_X_FORWARDED_PROTO="https", secure=True)

    def test_missing_slash_redirects_instead_of_500(self):
        response = self._get("/api/v1/analytics/overview")
        self.assertEqual(response.status_code, 301)
        self.assertTrue(response["Location"].endswith("/api/v1/analytics/overview/"))

    def test_unknown_api_path_is_a_json_404(self):
        response = self._get("/api/v1/no-such-endpoint/")
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json(), {"detail": "Not found."})
