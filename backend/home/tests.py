import re
from pathlib import Path

from django.conf import settings
from django.http import Http404
from django.template.loader import get_template
from django.test import RequestFactory, SimpleTestCase, override_settings

from home import angaba_urls as site

PAGES_DIR = Path(settings.ROOT_DIR) / "templates" / "angaba"


class ErrorTemplateTests(SimpleTestCase):
    def test_404_template_compiles(self):
        # A syntax error in 404.html turns every unknown URL into a 500
        # instead of a 404, since Django renders it for all unmatched paths.
        get_template("404.html")


@override_settings(ROOT_URLCONF="lendpoint.public_urls")
class LandingPageTests(SimpleTestCase):
    """Every theme page renders (views called directly: no tenant middleware or DB)."""

    def test_every_page_renders(self):
        rf = RequestFactory()
        self.assertEqual(site.home(rf.get("/")).status_code, 200)
        names = [p.stem for p in PAGES_DIR.glob("*.html") if p.stem not in site.NOT_PAGES]
        self.assertGreater(len(names), 20)
        for name in names:
            with self.subTest(page=name):
                html = site.page(rf.get("/"), name).content.decode()
                # Links and assets must have been converted to {% url %} / {% static %}.
                self.assertIsNone(re.search(r'(?:href|action|src)="[\w-]+\.html', html))
                self.assertIsNone(re.search(r'["\'(]assets/', html))

    def test_other_routes_win_over_landing_pages(self):
        # The web container's health check curls /health/; the landing site's
        # /<page>/ pattern must not catch it.
        from django.urls import resolve
        self.assertEqual(resolve("/health/").namespace, "health")
        self.assertEqual(resolve("/about/").namespace, "home")

    def test_unknown_page_404(self):
        for name in ("nope", "index"):
            with self.assertRaises(Http404):
                site.page(RequestFactory().get("/"), name)
