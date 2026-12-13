"""Homepage blog cards leave out country-specific posts (home.views.is_country_specific)."""
from types import SimpleNamespace

from django.test import SimpleTestCase

from home.views import is_country_specific


def _post(title, slug):
    return SimpleNamespace(title=title, slug=slug)


class CountrySpecificPostTests(SimpleTestCase):
    def test_country_and_nationality_posts_are_flagged(self):
        for title, slug in [
            ("Loan Management Glossary: 36 Terms Every Kenyan Lender Should Know", "lending-glossary-kenya"),
            ("The In Duplum Rule in Kenya (2026)", "in-duplum-rule-kenya"),
            ("Money lending licences in Zambia", "zambia-money-lenders"),
            ("Microfinance in Côte d'Ivoire", "microfinance-ivory-coast"),
        ]:
            with self.subTest(title=title):
                self.assertTrue(is_country_specific(_post(title, slug)))

    def test_general_posts_pass(self):
        for title, slug in [
            ("How to Reduce Loan Defaults: 12 Steps That Work for African Lenders", "how-to-reduce-loan-defaults"),
            ("Collateral vs Guarantor: Which Security Should a Lender Ask For?", "collateral-vs-guarantor-lenders"),
        ]:
            with self.subTest(title=title):
                self.assertFalse(is_country_specific(_post(title, slug)))
