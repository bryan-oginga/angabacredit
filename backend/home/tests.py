from django.template.loader import get_template
from django.test import SimpleTestCase


class ErrorTemplateTests(SimpleTestCase):
    def test_404_template_compiles(self):
        # A syntax error in 404.html turns every unknown URL into a 500
        # instead of a 404, since Django renders it for all unmatched paths.
        get_template("404.html")
